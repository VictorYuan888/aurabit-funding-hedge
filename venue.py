"""Venue primitives for the offline hosted strategy."""

from decimal import Decimal as D

from examples.paper_starter import amount, valid_perpetual_id, valid_spot_id

BP = D(10000)
Q = D("0.000001")
MAX_BASIS = D(".02")
DUALS = (("soxl", "soxs"), ("tqqq", "sqqq"), ("tna", "tza"), ("spxl", "spxs"), ("upro", "spxu"))
HISTORY_FRESH_MS = 8 * 86400000
HOLD_DAYS = 28
STALE_EXIT = D(-3)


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
        return (
            valid_spot_id(quote["instrument"], quote.get("venue", ""))
            and quote.get("price_source") == "datahub"
        )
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


def openable(quote, floor=D(0)):
    if quote.get("close_only") or volume(quote) < floor:
        return False
    if quote.get("market") == "spot":
        if "bid" not in quote or "ask" not in quote:
            return False
        bid, ask = num(quote, "bid"), num(quote, "ask")
        return 0 < bid <= ask and (ask - bid) / num(quote, "price") <= D("0.01")
    return True


def prediction(quote, now):
    at = quote.get("funding_predicted_ms")
    due = quote.get("next_funding_ms")
    if type(at) is not int or type(due) is not int or at != quote.get("as_of_ms"):
        return None
    if not 0 <= now - at <= 60000 or due <= now or due % 3600000:
        return None
    if due - at > (3600000 if quote["venue"] == "hyperliquid" else 86400000):
        return None
    try:
        return amount(quote.get("funding_rate_predicted"))
    except (ValueError, ArithmeticError):
        return None


def live_rate(signals, quote, now):
    """平台最新预测费率，折成每日；没有或不新鲜返回 None。结算间隔不明时按 8 小时，宁可低估。"""
    raw = prediction(quote, now)
    if raw is None:
        return None
    nxt = quote["next_funding_ms"]
    hours = D(1)
    if quote["venue"] == "binance":
        hours = max(D(signals["hours"].get(quote["instrument"], 8)), D(nxt - now) / 3_600_000)
    return raw * 24 / hours


def spreads(signals, short, long_quote):
    """空腿减多腿的历史日均资金费：近 3 日、近 7 日、再前 7 日。"""
    a = signals["rates"].get(short)
    b = signals["rates"].get(long_quote["instrument"]) if is_perp(long_quote) else (0, 0, 0)
    if a is None or b is None:
        return None
    return [D(str(x)) - D(str(y)) for x, y in zip(a, b, strict=True)]


FAST_EXIT_DAYS = D(2)


def should_exit(signals, now, long_quote, short_quote):
    """近 3 日、7 日取高，若持有到期末的预计亏损仍大于平仓成本，则退出。"""
    row = spreads(signals, short_quote["instrument"], long_quote)
    latest_s = live_rate(signals, short_quote, now)
    latest_l = live_rate(signals, long_quote, now) if is_perp(long_quote) else D(0)
    latest = None if latest_s is None or latest_l is None else latest_s - latest_l
    cost = leg_bps(short_quote) + leg_bps(long_quote)
    if latest is not None and latest * BP * FAST_EXIT_DAYS + cost < 0:
        return True
    if row is None or now - signals["asof_ms"] > HISTORY_FRESH_MS:
        return latest is not None and latest * BP < STALE_EXIT
    days = D(HOLD_DAYS)
    if signals.get("season_end_ms"):
        days = min(days, max(D(1), D(signals["season_end_ms"] - now) / 86_400_000))
    best = max(row[:2]) if latest is None else max(*row[:2], latest)
    return best * BP * days + cost < 0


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


def drawdown(account):
    equity, peak = amount(account["equity"]), amount(account.get("peak", account["equity"]))
    return max(D(0), 1 - equity / peak) if peak > 0 else D(0)
