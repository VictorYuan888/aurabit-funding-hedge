"""Offline paper v1. Carry book plus one-settlement cross-venue hedges."""

import json
import re
import sys
from collections import defaultdict
from decimal import Decimal as D, ROUND_DOWN, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import carry
import venue as V
from examples import paper_starter as starter

getcontext().prec = 60
HOUR = 3600000
BP = D(10000)
EVENT_GRID = D("1e-12")
CORE = D("1.30")
TOTAL = D("1.70")
GROSS_LIMIT = D(3)
SPLITS = {"u:soxx-us": 1793836800000, "u:bito-us": 1795046400000, "u:sndk-us": 1795132800000}


def event_pair(legs, book):
    # Core orders always use whole micro-units. Never open an event
    # whose exact quantity could also be a core position.
    return (
        len(legs) == 2
        and sum(legs.values()) == 0
        and all(V.is_perp(book[k]) for k in legs)
        and {book[k]["venue"] for k in legs} == {"hyperliquid", "binance"}
        and all(q % V.Q and not q % EVENT_GRID for q in legs.values())
    )


def events(book, now, locked, room):
    options = []
    for a, b, dual in carry.structures(book):
        x, y = book[a], book[b]
        if dual or x["underlying"] in locked or not V.is_perp(y) or x["venue"] == y["venue"]:
            continue
        if not all(carry.eligible(q, now) for q in (x, y)):
            continue
        rates = [V.prediction(q, now) for q in (x, y)]
        if None in rates or x["next_funding_ms"] != y["next_funding_ms"]:
            continue
        if x["next_funding_ms"] - now < 60000:
            continue
        px, py = V.num(x, "price"), V.num(y, "price")
        if abs(px / py - 1) > V.MAX_BASIS:
            continue
        ratio = py / px
        fa, fb = [max(-200, min(200, r * BP)) for r in rates]
        fee = V.leg_bps(x) + ratio * V.leg_bps(y)
        edge = fa - fb * ratio - 2 * fee
        if edge <= 0 or fee >= 120:
            continue
        k = sum(
            max(D(1), V.impact(q), D(10**9) / V.volume(q)) * w for q, w in ((x, 1), (y, ratio**2))
        )
        size = min(edge / 4, 120 - fee) * 1000000 / k
        score = size * (edge - 2 * k * size / 1000000)
        options.append((score, a, b, size, px, py))
    out = {}
    for _, a, b, size, px, py in sorted(options, reverse=True):
        u = book[a]["underlying"]
        if u in locked or room <= 0:
            continue
        qty = min(size / px, room / (px + py)).quantize(EVENT_GRID, ROUND_DOWN)
        if not qty % V.Q:
            qty -= EVENT_GRID
        if qty <= 0:
            continue
        out[a], out[b] = -qty, qty
        locked.add(u)
        room -= qty * (px + py)
    return out


def usable(q, raw, now):
    if not starter.fresh(q, now) or not isinstance(q.get("underlying"), str) or not q["underlying"]:
        return False
    if q.get("price_source") == "datahub":
        if q.get("market") == "spot":
            try:
                starter.check_spot(q, {}, D(1))
                return 0 < V.num(q, "bid") <= V.num(q, "ask")
            except (ValueError, ArithmeticError):
                return False
        return V.is_perp(q)
    if (
        not V.is_long_leg(q)
        or q.get("venue") != "ibkr"
        or not re.fullmatch(r"ibkr:usequity:[1-9][0-9]*", q["instrument"])
    ):
        return False
    ref = raw.get(q.get("mapped_instrument"))
    return bool(
        ref
        and starter.fresh(ref, now)
        and V.is_perp(ref)
        and ref.get("price_source") == "datahub"
        and ref.get("underlying") == q["underlying"]
        and (
            q["price_source"] != "proxy"
            or (ref["as_of_ms"] == q["as_of_ms"] and V.num(ref, "price") == V.num(q, "price"))
        )
    )


def preflight(old, new, book, equity, peak, reducing=False):
    values = {}
    cost = D(0)
    for k in old.keys() | new.keys():
        q = book[k]
        p = V.num(q, "price")
        target = new.get(k, D(0))
        if abs(target) >= 10**18:
            raise ValueError("quantity out of range")
        delta = target - old.get(k, 0)
        values[k] = target * p
        if reducing and (not delta or target * old[k] < 0 or abs(target) >= abs(old[k])):
            raise ValueError("not strictly reducing")
        if q.get("market") == "spot":
            if target < 0 or (
                delta > 0
                and (
                    delta * p * 14400 > V.volume(q)
                    or ("ask_size" in q and delta > V.num(q, "ask_size"))
                )
            ):
                raise ValueError("spot capacity")
        if not delta:
            continue
        if abs(target) > abs(old.get(k, 0)) and q.get("close_only"):
            raise ValueError("close only")
        if "fee_bps" not in q or "slippage_bps" not in q:
            raise ValueError("missing costs")
        fee = V.num(q, "fee_bps")
        offset = (V.leg_bps(q) - fee + V.impact(q) * abs(delta) * p / 1000000) / BP
        if not 0 <= offset < 1 or fee < 0:
            raise ValueError("invalid transaction cost")
        cost += abs(delta) * p * (offset + fee * (1 + offset.copy_sign(delta)) / BP)
    after = equity - cost
    if not reducing and (
        sum(map(abs, values.values())) > GROSS_LIMIT * after
        or abs(sum(values.values())) > after
        or sum(v for k, v in values.items() if book[k].get("market") == "spot") > after
    ):
        raise ValueError("post-cost exposure")
    if after < peak * D(".97"):
        raise ValueError("post-cost drawdown")
    return cost


def decide(s, sig):
    if type(s.get("version")) is not int or s["version"] != 1 or type(s["now_ms"]) is not int:
        raise ValueError("invalid protocol")
    if s.get("synthetic_practice") is True:
        return starter.decide(s)
    now, acc = s["now_ms"], s["account"]
    equity = V.amount(acc["equity"])
    peak = max(equity, V.amount(acc["peak"]))
    if equity <= 0 or sig["asof_ms"] > now:
        raise ValueError("invalid account or future signals")
    dd = 1 - equity / peak
    raw = {q["instrument"]: q for q in s["quotes"]}
    if len(raw) != len(s["quotes"]) or not all(isinstance(k, str) and k for k in raw):
        raise ValueError("duplicate or empty quote")
    book = {k: q for k, q in raw.items() if usable(q, raw, now)}
    reducing = s.get("reduce_only_required") is True
    groups = defaultdict(dict)
    missing = set()
    old = {}
    for p in acc["positions"]:
        k = p["instrument"]
        qty = V.amount(p["quantity"])
        if k in old or not qty:
            raise ValueError("duplicate or zero position")
        old[k] = qty
        q = book.get(k)
        if q is None:
            if not reducing or not p.get("underlying"):
                raise ValueError("missing required holding quote")
            missing.add(p["underlying"])
            continue
        if (
            any(p.get(f, "") != q.get(f, "") for f in ("price_source", "mapped_instrument"))
            or p.get("underlying", q["underlying"]) != q["underlying"]
        ):
            raise ValueError("position identity mismatch")
        if q.get("market") == "spot":
            starter.check_spot(q, p, qty)
        groups[q["underlying"]][k] = qty
    calendar = SPLITS | sig.get("splits", {})
    blocked = {u for u, t in calendar.items() if abs(t - now) <= 48 * HOUR}
    for a, b in V.DUALS:
        pair = {f"u:{a}-us", f"u:{b}-us"}
        if pair & blocked:
            blocked.update(pair)
    closing = {u for u, g in groups.items() if u not in missing and event_pair(g, book)}
    if reducing:
        new = {
            k: D(0)
            for u, g in groups.items()
            if u not in missing
            and (
                u in closing
                or u in blocked
                or dd >= carry.DD_HALVE
                or any(not carry.spot_allowed(book[k]) for k in g)
            )
            and sum(g.values()) == 0
            for k in g
        }
        if not new:
            raise ValueError("no safe paired reduction")
        preflight({k: old[k] for k in new}, new, book, equity, peak, True)
    else:
        excluded = blocked | closing
        active = {k: q for k, q in book.items() if q["underlying"] not in excluded}
        core = dict(acc, positions=[p for p in acc["positions"] if p["instrument"] in active])
        new = carry.decide(now, core, active, sig, CORE, bool(closing))
        if dd < carry.DD_STOP_NEW and now + HOUR < sig.get("season_end_ms", now + 2 * HOUR):
            locked = set(groups) | {book[k]["underlying"] for k in new}
            room = equity * TOTAL - sum(abs(v) * V.num(book[k], "price") for k, v in new.items())
            new.update(events(active, now, locked, room))
        preflight(old, new, book, equity, peak)
    result = {
        "targets": [{"instrument": k, "quantity": format(v, "f")} for k, v in sorted(new.items())]
    }
    if reducing:
        result["reduce_only"] = True
    return result


if __name__ == "__main__":
    sig = json.loads((ROOT / "signals.json").read_text("utf8"), parse_float=D)
    result = decide(json.load(sys.stdin), sig)
    payload = json.dumps(result, allow_nan=False, separators=(",", ":"))
    if len(result["targets"]) > 3100 or len(payload) + 2 > 1048576:
        raise ValueError("output limit")
    print(payload)
