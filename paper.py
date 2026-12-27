"""资金费对冲：做空高资金费永续，同时买入等量的同底层现货、美股代理或低资金费永续。

每天 UTC 0 点把所有组合排名：平台最新费差与近 7 天日均取低，扣往返成本后从高到低占用额度。
其余小时只续建和核对。老仓不因出现更高的机会而换掉，预计继续持有比平仓更亏才退出。
signals.json 只提供历史费率和结算间隔，每周更新一次。
"""

import json
import sys
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from examples.paper_starter import decide as synthetic_decide  # noqa: E402
from examples.paper_starter import amount, fresh, valid_perpetual_id, valid_spot_id  # noqa: E402

D = Decimal
GROSS = D("0.95")  # 多空绝对值合计上限，占净值
RANK_HOUR = 0  # 每天 UTC 0 点（北京时间 8 点）那次运行按最新费率重新排名
CAP = D("0.20")  # 第一轮每个底层每边最多占净值 20%；仍有剩余额度时，第二轮按排名继续加，不设单标的上限
SLICES = 72  # 冲击成本允许时，最快分几小时建满
BUILD_HOURS = 72  # 预留额度时只算这么多小时内买得到的现货，其余让给下一名
RANK_BY = "min"  # 排名费率：平台最新费差与近 7 天日均取低，防止追一时的高费率
HOLD_DAYS = 28  # 成本摊销天数
MIN_VOLUME = D(20_000_000)  # 双腿 24 小时成交额门槛
LIQ = D("0.02")  # 单组合每边不超过较小腿日成交额的比例
DUALS = (("soxl", "soxs"), ("tqqq", "sqqq"), ("tna", "tza"), ("spxl", "spxs"), ("upro", "spxu"))
DUAL_CAP = D("0.01")  # 双空每边占净值上限
DUAL_MIN_VOLUME = D(5_000_000)
DUAL_DRAG = D(1)  # 每天调平的估计成本，bp
MAX_BASIS = D("0.02")
DEEP_BOOK = 10  # 卖一不少于下单额的这么多倍才算稳；不稳的现货腿每小时最多做一条，否则一条不成交就整笔被拒
ASK_SHARE = D("0.5")  # 每次最多吃卖一数量的一半，防止成交前盘口变薄导致整笔被拒
MIN_TRADE = D(500)
DD_STOP, DD_HALF, DD_FLAT = D("0.028"), D("0.028"), D("0.029")
SIGNAL_TTL_MS = 35 * 86_400_000  # 历史只作否决参考，覆盖整个赛程
HISTORY_FRESH_MS = 8 * 86_400_000
STALE_EXIT = D(-3)  # 历史过期后，最新费差低于此值（bp/日）才退出
Q = D("0.000001")
BP = D(10_000)


def num(quote, field, default="0"):
    return amount(quote.get(field, default))


def volume(quote):
    return num(quote, "volume_24h_usd")


def impact(quote):
    raw = quote.get("impact_bps_per_million")
    if raw is not None:
        return amount(raw)
    v = volume(quote)
    return min(D(2000), max(D(1), D(10) ** 9 / v)) if v > 0 else D(2000)


def is_long_leg(quote):
    if quote.get("market") == "spot":
        return valid_spot_id(quote["instrument"], quote.get("venue", "")) and quote.get("price_source") == "datahub"
    return quote.get("venue") == "ibkr" and quote.get("price_source") in ("ibkr", "proxy")


def is_perp(quote):
    return (
        quote.get("market", "") == ""
        and not quote.get("mapped_instrument")
        and quote.get("price_source", "datahub") == "datahub"
        and valid_perpetual_id(quote["instrument"], quote.get("venue", ""))
    )


def leg_bps(quote):
    slip = num(quote, "slippage_bps")
    if quote.get("market") == "spot" and "bid" in quote and "ask" in quote:
        slip = max(slip, (num(quote, "ask") - num(quote, "bid")) / 2 / num(quote, "price") * BP)
    return num(quote, "fee_bps") + slip


def openable(quote, floor=None):
    if quote.get("close_only") or volume(quote) < (MIN_VOLUME if floor is None else floor):
        return False
    if quote.get("market") == "spot":
        if "bid" not in quote or "ask" not in quote:
            return False
        bid, ask = num(quote, "bid"), num(quote, "ask")
        return 0 < bid <= ask and (ask - bid) / num(quote, "price") <= D("0.01")
    return True


def live_rate(signals, quote, now):
    """平台最新预测费率，折成每日；没有或不新鲜返回 None。结算间隔不明时按 8 小时，宁可低估。"""
    raw, at, nxt = (quote.get(k) for k in ("funding_rate_predicted", "funding_predicted_ms", "next_funding_ms"))
    if raw is None or type(at) is not int or type(nxt) is not int:
        return None
    if at != quote["as_of_ms"] or not 0 <= now - at <= 60_000 or nxt <= now:
        return None
    hours = D(1)
    if quote["venue"] == "binance":
        hours = max(D(signals["hours"].get(quote["instrument"], 8)), D(nxt - now) / 3_600_000)
    return amount(raw) * 24 / hours


def day_rate(signals, quote, now):
    """最新费率优先；平台没给时才退回近 3 日历史。"""
    r = live_rate(signals, quote, now)
    if r is None and quote["instrument"] in signals["rates"]:
        r = D(str(signals["rates"][quote["instrument"]][0]))
    return r


def spreads(signals, short, long_quote):
    """空腿减多腿的历史日均资金费：近 3 日、近 7 日、再前 7 日。"""
    a = signals["rates"].get(short)
    b = signals["rates"].get(long_quote["instrument"]) if is_perp(long_quote) else (0, 0, 0)
    if a is None or b is None:
        return None
    return [D(str(x)) - D(str(y)) for x, y in zip(a, b, strict=True)]


def should_exit(signals, now, long_quote, short_quote):
    """近 3 日、7 日取高，若持有到期末的预计亏损仍大于平仓成本，则退出。"""
    row = spreads(signals, short_quote["instrument"], long_quote)
    latest_s = live_rate(signals, short_quote, now)
    latest_l = live_rate(signals, long_quote, now) if is_perp(long_quote) else D(0)
    latest = None if latest_s is None or latest_l is None else latest_s - latest_l
    if row is None or now - signals["asof_ms"] > HISTORY_FRESH_MS:
        return latest is not None and latest * BP < STALE_EXIT
    days = D(HOLD_DAYS)
    if signals.get("season_end_ms"):
        days = min(days, max(D(1), D(signals["season_end_ms"] - now) / 86_400_000))
    best = max(row[:2]) if latest is None else max(*row[:2], latest)
    return best * BP * days + leg_bps(short_quote) + leg_bps(long_quote) < 0


def holdings(account, book):
    """返回 {underlying: {instrument: qty}}；任何持仓缺新鲜报价就报错，由平台保留原仓。"""
    groups = {}
    for p in account["positions"]:
        quote = book.get(p["instrument"])
        if quote is None:
            raise ValueError("missing fresh holding quote")
        if any(p.get(k, "") != quote.get(k, "") for k in ("mapped_instrument", "price_source")):
            raise ValueError("holding source changed")
        groups.setdefault(quote["underlying"], {})[p["instrument"]] = amount(p["quantity"])
    return groups


def emit(targets, **options):
    rows = [{"instrument": k, "quantity": format(v, "f")} for k, v in sorted(targets.items())]
    return {**options, "targets": rows}


def drawdown(account):
    equity, peak = amount(account["equity"]), amount(account.get("peak", account["equity"]))
    return max(D(0), 1 - equity / peak) if peak > 0 else D(0)


def risk_scale(dd):
    return D(0) if dd >= DD_FLAT else D("0.5") if dd >= DD_HALF else D(1)


def reduce_only(account, book, dd):
    """有持仓缺价时，只在触发减仓线后，对报价齐全的组合两腿等量减。"""
    groups, blocked = {}, set()
    for p in account["positions"]:
        quote = book.get(p["instrument"])
        if quote is None:
            blocked.add(p.get("underlying"))
        else:
            groups.setdefault(quote["underlying"], {})[p["instrument"]] = amount(p["quantity"])
    if None in blocked:
        raise ValueError("unknown holding")
    groups = {u: legs for u, legs in groups.items() if u not in blocked}
    out = {}
    scale = risk_scale(dd)
    for legs in groups.values():
        if scale < 1 and sum(legs.values()) == 0 and sum(v < 0 for v in legs.values()) == 1:
            cut = {k: (v * scale).quantize(Q, ROUND_DOWN) for k, v in legs.items() if v > 0}
            short = next(k for k, v in legs.items() if v < 0)
            out.update(cut | {short: -sum(cut.values())})
    if not out:
        raise ValueError("no safe reduction")
    return emit({k: v if v else D(0) for k, v in out.items()}, reduce_only=True)


def decide(snapshot, signals):
    if snapshot["version"] != 1 or type(snapshot["now_ms"]) is not int:
        raise ValueError("unsupported snapshot")
    if snapshot.get("synthetic_practice") is True:
        return synthetic_decide(snapshot)  # 合成快照没有现货，只用官方样例验证协议
    now, account = snapshot["now_ms"], snapshot["account"]
    equity, dd = amount(account["equity"]), drawdown(account)
    if equity <= 0:
        raise ValueError("positive equity required")
    book = {q["instrument"]: q for q in snapshot["quotes"] if fresh(q, now)}
    if snapshot.get("reduce_only_required") is True:
        return reduce_only(account, book, dd)

    groups = holdings(account, book)
    live = 0 <= now - signals["asof_ms"] <= SIGNAL_TTL_MS
    scale = risk_scale(dd)
    price = lambda k: num(book[k], "price")  # noqa: E731
    duals = split_duals(groups, book)
    target, pairs = {}, {}  # 键为 (底层, 多腿)；同一底层共用一条空腿，可有多条多腿
    for u, legs in groups.items():
        shorts = [k for k, v in legs.items() if v < 0]
        if len(shorts) != 1:
            continue  # 单腿残留直接归零
        sk = shorts[0]
        left = -legs[sk]
        for lk in sorted(k for k, v in legs.items() if v > 0):
            full = size = min(legs[lk], left)
            left -= full
            if live and should_exit(signals, now, book[lk], book[sk]):
                size -= max(size / 3, D(20_000) / price(sk))
                size = size if size * price(sk) >= 2000 else D(0)
            elif live and abs(price(lk) / price(sk) - 1) > 3 * MAX_BASIS:
                size = D(0)
            size = max(D(0), size * scale)
            target[u, lk] = size if size == full else size.quantize(Q, ROUND_DOWN)
            pairs[u, lk] = (lk, sk)

    used = sum(target[p] * (price(a) + price(b)) for p, (a, b) in pairs.items())
    if live and dd < DD_STOP:
        used = grow(signals, now, book, groups, target, pairs, equity, used)

    out = {}
    for p, (lk, sk) in pairs.items():
        if target[p] > 0:
            out[lk] = target[p]
            out[sk] = out.get(sk, D(0)) - target[p]
    both = dual_targets(signals, now, book, duals, groups, equity, used, live, scale if dd < DD_STOP else D(0))
    used += sum(-v * price(k) for k, v in both.items())
    out.update(both)
    if not out and not account["positions"]:
        raise ValueError("no eligible carry pair")
    if used > equity * D("0.99"):
        shrink = equity * GROSS / used
        out = {k: (abs(v) * shrink).quantize(Q, ROUND_DOWN).copy_sign(v) for k, v in out.items()}
    return emit(out)


def dual_name(underlying):
    return underlying.removeprefix("u:").removesuffix("-us").lower()


def split_duals(groups, book):
    """取出正反向 ETF 双空：两个底层各只有一条永续空腿。"""
    found = {}
    names = {dual_name(u): u for u in groups}
    for pair in DUALS:
        if all(n in names for n in pair):
            legs = [groups[names[n]] for n in pair]
            if all(len(x) == 1 and next(iter(x.values())) < 0 for x in legs):
                found[pair] = {k: v for x in legs for k, v in x.items()}
                for n in pair:
                    del groups[names[n]]
    return found


def dual_legs(signals, now, book, pair):
    """每个 ETF 选最新费率最高的可用永续。"""
    legs = []
    for name in pair:
        usable = [
            k for k, q in book.items()
            if is_perp(q) and dual_name(q["underlying"]) == name and openable(q, DUAL_MIN_VOLUME)
            and k in signals["rates"] and day_rate(signals, q, now) is not None
        ]
        if not usable:
            return None
        legs.append(max(usable, key=lambda k: (day_rate(signals, book[k], now), k)))
    return legs


def dual_targets(signals, now, book, held, groups, equity, used, live, scale):
    """两腿费率之和的最新值与近 7 天都为正、扣成本后仍为正才开；每天 RANK_HOUR 调平。"""
    rank = now // 3_600_000 % 24 == RANK_HOUR
    out = {}
    for pair in DUALS:
        legs = held.get(pair)
        if legs:
            chosen = sorted(legs, key=lambda k: pair.index(dual_name(book[k]["underlying"])))
        elif live and rank and scale == 1 and not any(dual_name(u) in pair for u in groups):
            chosen = dual_legs(signals, now, book, pair)
        else:
            chosen = None
        if not chosen:
            continue
        a, b = chosen
        qa, qb = book[a], book[b]
        pa, pb = num(qa, "price"), num(qb, "price")
        ra, rb = signals["rates"].get(a), signals["rates"].get(b)
        la, lb = day_rate(signals, qa, now), day_rate(signals, qb, now)
        known = live and None not in (ra, rb, la, lb)
        week = D(str(ra[1])) + D(str(rb[1])) if known else D(0)
        net = D(-1)
        if known:
            net = min(la + lb, week) * BP - 2 * (leg_bps(qa) + leg_bps(qb)) / HOLD_DAYS - DUAL_DRAG
        have_a, have_b = (-legs[a], -legs[b]) if legs else (D(0), D(0))
        if scale == 0 or (rank and known and max(la + lb, week) <= 0):
            continue
        size_a, size_b = have_a * scale, have_b * scale
        if rank and size_a and abs(size_a * pa / (size_b * pb) - 1) > D("0.05"):
            level = min(size_a * pa, size_b * pb)
            size_a, size_b = level / pa, level / pb
        cap = min(equity * DUAL_CAP, LIQ * min(volume(qa), volume(qb)))
        room = min(cap - max(size_a * pa, size_b * pb), (equity * D("0.98") - used) / 2)
        if net > 0 and scale == 1 and openable(qa, DUAL_MIN_VOLUME) and openable(qb, DUAL_MIN_VOLUME):
            step = min(cap / SLICES, room)
            if step > 0:
                size_a, size_b = size_a + step / pa, size_b + step / pb
        if size_a > 0:
            out[a] = -(have_a if size_a == have_a else size_a.quantize(Q, ROUND_DOWN))
            out[b] = -(have_b if size_b == have_b else size_b.quantize(Q, ROUND_DOWN))
            used += -out[a] * pa - out[b] * pb
    return out


def grow(signals, now, book, groups, target, pairs, equity, used):
    """剩余额度按净资金费从高到低分配，约 72 小时建完。"""
    by_u = {}
    for q in book.values():
        if isinstance(q.get("underlying"), str) and q["underlying"]:
            by_u.setdefault(q["underlying"], []).append(q)
    ranked = []
    short_of = {p[0]: sk for p, (_, sk) in pairs.items()}
    pick_new = now // 3_600_000 % 24 == RANK_HOUR or not pairs
    for u, quotes in by_u.items():
        if (u in groups and u not in short_of) or not (pick_new or u in short_of):
            continue
        options = []
        for s in quotes:
            if not is_perp(s) or not openable(s):
                continue
            if short_of.get(u, s["instrument"]) != s["instrument"]:
                continue
            for lg in quotes:
                if lg is s or not (is_long_leg(lg) or is_perp(lg)) or not openable(lg):
                    continue
                if not pick_new and (u, lg["instrument"]) not in pairs:
                    continue
                if lg.get("mapped_instrument") and lg["mapped_instrument"] not in book:
                    continue
                if abs(num(lg, "price") / num(s, "price") - 1) > MAX_BASIS:
                    continue
                row = spreads(signals, s["instrument"], lg)
                rs, rl = day_rate(signals, s, now), day_rate(signals, lg, now) if is_perp(lg) else D(0)
                if row is None or row[1] <= 0 or rs is None or rl is None:
                    continue
                latest = rs - rl
                rate = {"latest": latest, "half": (latest + row[1]) / 2, "min": min(latest, row[1])}[RANK_BY]
                net = rate * BP - 2 * (leg_bps(s) + leg_bps(lg)) / HOLD_DAYS
                if net > 0:
                    options.append((net, lg["instrument"], s["instrument"]))
        if options:
            chosen = max(options)[2]
            ranked += [(net, lk, sk, u) for net, lk, sk in options if sk == chosen]
    ranked.sort(key=lambda x: (-x[0], x[3], x[1]))
    room = max(D(0), (equity * GROSS - used) / 2)
    plan, load = {}, {}
    for (u, _), (_lk, sk) in pairs.items():
        load[u] = sum(target[p] for p in pairs if p[0] == u) * num(book[sk], "price")
    for cap in (CAP, GROSS / 2):
        for net, lk, sk, u in ranked:
            p = (u, lk)
            best = net * HOLD_DAYS / (4 * (impact(book[lk]) + impact(book[sk])) / SLICES) * 1_000_000
            best = min(best, LIQ * min(volume(book[lk]), volume(book[sk])))
            have = target.get(p, D(0)) * num(book[sk], "price") + plan.get(p, D(0))
            extra = min(equity * cap - load.get(u, D(0)), best - have, room)
            if book[lk].get("market") == "spot":
                extra = min(extra, volume(book[lk]) / 14_400 * BUILD_HOURS - plan.get(p, D(0)))
            extra = max(D(0), extra)
            plan[p] = plan.get(p, D(0)) + extra
            load[u] = load.get(u, D(0)) + extra
            room -= extra
    steps, risky = [], []
    for _net, lk, sk, u in ranked:
        lg, p = book[lk], (u, lk)
        ps = num(book[sk], "price")
        step = min(plan[p], (target.get(p, D(0)) * ps + plan[p]) / SLICES)
        if lg.get("market") == "spot":
            step = min(step, volume(lg) / 14_400 * D("0.98"))
            if "ask_size" in lg:
                ask = num(lg, "ask_size") * ps
                step = min(step, ask * ASK_SHARE)
                if step >= MIN_TRADE and ask < step * DEEP_BOOK:
                    risky.append((step, lk, sk, p))
                    continue
        if step >= MIN_TRADE:
            steps.append((step, lk, sk, p))
    if risky:
        steps.append(max(risky))
    for step, lk, sk, p in steps:
        pl, ps = num(book[lk], "price"), num(book[sk], "price")
        add = (step / max(pl, ps)).quantize(Q, ROUND_DOWN)
        if add <= 0:
            continue
        target[p] = target.get(p, D(0)) + add
        pairs[p] = (lk, sk)
        used += add * (pl + ps)
    return used


if __name__ == "__main__":
    path = Path(__file__).resolve().parent / "signals.json"
    print(json.dumps(decide(json.load(sys.stdin), json.loads(path.read_text("utf-8"))), allow_nan=False))
