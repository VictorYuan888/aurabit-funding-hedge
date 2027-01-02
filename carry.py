"""Long-lived hedges ranked by marginal net carry."""

from collections import defaultdict
from decimal import Decimal as D, ROUND_DOWN
from itertools import product
import venue as P

ZERO = D(0)
BP = D(10000)
DAY = 86400000
SPOT_MIN_VOLUME = D("2000000")
# Aggressive risk tiers: stop adding at 2.0%, halve at 2.5%, exit at 2.8%.
# The platform elimination line is a strict 3% drawdown.
DD_STOP_NEW = D(".020")
DD_HALVE = D(".025")
DD_EXIT = D(".028")
# Entry income uses trailing spreads only: the lesser of the 3-day and 7-day
# mean. Live predictions never justify an entry. Practice-round evidence:
# live-spike entries (MINIMAX/ZHIPU/BANANA) faded within hours and the
# round-trip cost ~12.6 bp dwarfed the captured funding, while structural
# premiums (stock-token perp shorts) persist for weeks, so waiting for
# trailing confirmation costs little and noise spikes never trigger entries.
# The live spread still gates entry timing below (never enter an active bleed).


def spot_allowed(q):
    return q.get("market") != "spot" or P.volume(q) >= SPOT_MIN_VOLUME


def structures(book):
    groups = defaultdict(list)
    for k, q in book.items():
        if q.get("underlying") and (P.is_perp(q) or P.is_long_leg(q)):
            groups[q["underlying"]].append(k)
    etfs = {}
    for u, keys in groups.items():
        shorts = [k for k in keys if P.is_perp(book[k])]
        etfs[u] = shorts
        for a, b in product(shorts, keys):
            if a != b:
                yield a, b, False
    for x, y in P.DUALS:
        for a, b in product(etfs.get(f"u:{x}-us", ()), etfs.get(f"u:{y}-us", ())):
            yield a, b, True


def eligible(q, now):
    if q.get("close_only") or P.volume(q) <= 0:
        return False
    if q.get("market") != "spot":
        return True
    stamp = q.get("volume_end_ms", 0)
    return now // DAY == stamp // DAY and stamp <= now and P.volume(q) > 0 and P.openable(q, ZERO)


US_HOLIDAYS_2027 = {20270101, 20270118}


def ibkr_session_open(now):
    """Time gate for increasing ibkr stock legs.

    Practice-round incident 2027-01-01: mid-holiday the platform activated
    stock_session enforcement — any decision batch that increases an ibkr
    position while the US stock session is closed is rejected wholesale as
    invalid_target, which also blocks every exit in the same batch (the book
    was paralyzed for 11 hours during a funding regime flip). Reductions stay
    legal at all times, so entries/top-ups are the only thing gated here.

    No market-data signal exists (ibkr legs are permanently price_source
    'proxy', open or closed), so gate on time: allow increases only during US
    regular hours 14:45-20:45 UTC Monday-Friday, minus season holidays. The
    15-minute buffers cover enforcement boundary uncertainty. Overnight and
    extended-hours trading was possible before the enforcement patch, but its
    current status is unknown — the conservative regular-hours window costs at
    most opportunity, never paralysis.
    """
    import datetime

    dt = datetime.datetime.fromtimestamp(now / 1000, datetime.timezone.utc)
    if dt.weekday() > 4:
        return False
    if int(dt.strftime("%Y%m%d")) in US_HOLIDAYS_2027:
        return False
    minutes = dt.hour * 60 + dt.minute
    return 14 * 60 + 45 <= minutes <= 20 * 60 + 45


def opportunity(pair, book, sig, now):
    a, b, dual = pair
    x, y = book[a], book[b]
    if not spot_allowed(x) or not spot_allowed(y):
        return None
    if (x.get("venue") == "ibkr" or y.get("venue") == "ibkr") and not ibkr_session_open(now):
        return None
    if (
        not eligible(x, now)
        or not eligible(y, now)
        or (y.get("mapped_instrument") and y["mapped_instrument"] not in book)
    ):
        return None
    px, py = P.num(x, "price"), P.num(y, "price")
    if not dual and (abs(px / py - 1) > P.MAX_BASIS or (P.is_perp(y) and px < py)):
        return None
    sy = 1 if dual else -1
    live_a = P.live_rate(sig, x, now)
    live_b = P.live_rate(sig, y, now) if P.is_perp(y) else ZERO
    wa = sig["rates"].get(a)
    wb = sig["rates"].get(b) if P.is_perp(y) else (0, 0, 0)
    if wa is None or wb is None or live_a is None or live_b is None:
        return None
    current = (live_a + sy * live_b) * BP
    week = (D(str(wa[0])) + sy * D(str(wb[0]))) * BP
    week7 = (D(str(wa[1])) + sy * D(str(wb[1]))) * BP
    if current <= 0:
        return None
    fees = P.leg_bps(x) + P.leg_bps(y)
    days = min(D(28), D(sig.get("season_end_ms", now + 28 * DAY) - now) / DAY)
    if days <= 0:
        return None
    income = min(week, week7) - (1 if dual else 0)
    edge = income - 2 * fees / days
    if edge <= 0:
        return None
    return edge, days, fees


def decide(now, acc, book, sig, core_limit, exiting):
    dd, eq = P.drawdown(acc), D(acc["equity"])
    groups = P.holdings(acc, book)
    held = {}
    for legs in groups.values():
        if len(legs) == 2 and sum(legs.values()) == 0:
            a, b = sorted(legs, key=legs.get)
            held[a, b, False] = (-legs[a], legs[b])
    for a, b, d in structures(book):
        if d and all(
            groups.get(book[k]["underlying"], {}).get(k, 0) < 0
            and len(groups[book[k]["underlying"]]) == 1
            for k in (a, b)
        ):
            held[a, b, d] = tuple(-groups[book[k]["underlying"]][k] for k in (a, b))
    if sum(map(len, groups.values())) != 2 * len(held):
        raise ValueError("unsupported legacy or unpaired holding")
    if dd >= DD_EXIT:
        return {}
    # Frozen history can veto but never replace a live forecast.
    fresh = 0 <= now - sig["asof_ms"] <= 35 * DAY
    rank = True
    locked, targets = set(), {}
    prices = {k: P.num(q, "price") for k, q in book.items()}
    used = ZERO
    for pair, (qa, qb) in held.items():
        a, b, dual = pair
        pa, pb = prices[a], prices[b]
        locked.update(book[k]["underlying"] for k in (a, b))
        if dual and rank:
            level = min(qa * pa, qb * pb)
            qa, qb = level / pa, level / pb
        if dd >= DD_HALVE or (not dual and abs(pa / pb - 1) > D(".06")):
            qa, qb = qa / 2, qb / 2
        else:
            if dual:
                la, lb = P.live_rate(sig, book[a], now), P.live_rate(sig, book[b], now)
                leave = rank and la is not None and lb is not None and la + lb <= 0
            else:
                leave = (
                    not spot_allowed(book[a])
                    or not spot_allowed(book[b])
                    or P.should_exit(sig, now, book[b], book[a])
                )
            if leave:
                size = max(qa * pa, qb * pb)
                cut = max(size / 48, D(4_000_000) / (P.impact(book[a]) + P.impact(book[b])))
                fraction = max(ZERO, 1 - cut / size)
                qa, qb = qa * fraction, qb * fraction
        targets[pair] = (qa, qb)
        used += qa * pa + qb * pb
    chunks = []
    if fresh and dd < DD_STOP_NEW:
        for pair in structures(book) if rank else held:
            a, b, dual = pair
            if pair not in held and any(book[k]["underlying"] in locked for k in (a, b)):
                continue
            if exiting and book[b].get("market") == "spot":
                continue
            row = opportunity(pair, book, sig, now)
            if not row:
                continue
            edge, days, fees = row
            pa, pb = prices[a], prices[b]
            qa, qb = targets.get(pair, (ZERO, ZERO))
            if pair in held and (qa, qb) != held[pair]:
                continue
            before = max(qa * pa, qb * pb)
            impact = P.impact(book[a]) + P.impact(book[b])
            # A full one-step unwind must consume <=60 bp of gross across
            # the book, including both legs' fees and linear impact.
            # Do not treat Arena's 2000 bp impact coefficient ceiling as
            # executable liquidity in a nearly empty market.
            stress = sum(max(P.impact(book[k]), D(10**9) / P.volume(book[k])) for k in (a, b))
            ceiling = (120 - fees) * 1_000_000 / stress
            if dual:
                # 5% adverse move on both legs: budget 30 bp per pair.
                ceiling = min(ceiling, eq * D(".003") / D(".10"))
            slices = min(D(72), days * 6)
            if slices < 1:
                continue
            slope = 4 * impact / (slices * days * 1_000_000)
            limit = min(ceiling, edge / slope, eq / 2)
            if book[b].get("market") == "spot":
                limit = min(limit, before + P.volume(book[b]) * slices / 14400)
            if limit <= before:
                continue
            step = (limit - before) / 12
            for n in range(12):
                marginal = edge - slope * (before + (D(n) + D(".5")) * step)
                chunks.append((marginal, pair, step, slices))
    room = max(ZERO, (eq * core_limit - used) / 2)
    spot_room = max(
        ZERO,
        eq * D(".94")
        - sum(
            qb * prices[b]
            for (_, b, _), (_, qb) in targets.items()
            if book[b].get("market") == "spot"
        ),
    )
    plan = {}
    for score, pair, step, slices in sorted(chunks, reverse=True):
        if room <= 0:
            break
        a, b, _ = pair
        if (
            pair not in held
            and pair not in plan
            and any(book[k]["underlying"] in locked for k in (a, b))
        ):
            continue
        amount = min(step, room)
        if book[b].get("market") == "spot":
            amount = min(amount, spot_room)
            if not amount:
                continue
            spot_room -= amount
        locked.update(book[k]["underlying"] for k in (a, b))
        plan[pair] = (plan.get(pair, (ZERO,))[0] + amount, slices)
        room -= amount
    thin_used = False
    for pair, (budget, slices) in plan.items():
        a, b, dual = pair
        pa, pb = prices[a], prices[b]
        qa, qb = targets.get(pair, (ZERO, ZERO))
        budget = min(budget, (max(qa * pa, qb * pb) + budget) / slices)
        if book[b].get("market") == "spot":
            budget = min(budget, P.volume(book[b]) / 14400 * D(".98"))
            if "ask_size" in book[b]:
                available = P.num(book[b], "ask_size") * pb
                budget = min(budget, available / 2)
                if available < 10 * budget:
                    if thin_used:
                        continue
                    thin_used = True
        targets[pair] = (
            qa + budget / (pa if dual else max(pa, pb)),
            qb + budget / (pb if dual else max(pa, pb)),
        )
    out = {}
    gross = sum(qa * prices[a] + qb * prices[b] for (a, b, _), (qa, qb) in targets.items())
    scale = min(D(1), eq * (core_limit + D(".005")) / gross) if gross else D(1)
    spots = sum(
        qb * prices[b] for (_, b, _), (_, qb) in targets.items() if book[b].get("market") == "spot"
    )
    if spots:
        scale = min(scale, eq * D(".95") / spots)
    for (a, b, dual), (qa, qb) in targets.items():
        qa, qb = [(v * scale).quantize(P.Q, ROUND_DOWN) for v in (qa, qb)]
        if qa and qb:
            out[a], out[b] = -qa, -qb if dual else qb
    return out
