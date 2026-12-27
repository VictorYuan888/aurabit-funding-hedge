"""Offline paper v1 example. Enter a small basket once, then hold it."""

import json
import re
import sys
from decimal import ROUND_DOWN, Decimal, InvalidOperation, localcontext


def amount(raw: str) -> Decimal:
    # Decimal alone also accepts underscores, whitespace and non-ASCII numerals.
    if (
        not isinstance(raw, str)
        or len(raw) > 128
        or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?", raw)
    ):
        raise ValueError("invalid paper decimal")
    value = Decimal(raw)
    with localcontext(prec=40):
        if value.copy_abs() >= 10**18 or value != value.quantize(Decimal("1e-18")):
            raise ValueError("paper decimal out of range")
    return value


def fresh(quote: dict, now: int) -> bool:
    stamp = quote.get("as_of_ms")
    if type(stamp) is not int or stamp <= 0 or not 0 <= now - stamp <= 60_000:
        return False
    if type(quote.get("close_only", False)) is not bool:
        return False
    try:
        return amount(quote.get("price", "")) > 0
    except (InvalidOperation, ValueError):
        return False


def spot_namespace(key: str) -> bool:
    # Reserve these IDs even if a quote loses its market tag.
    name = key.lower()
    return name.startswith(("binance:spot:", "hyperliquid:@")) or name == "hyperliquid:purr/usdc"


def canonical_symbol(symbol: str) -> bool:
    # Live venue keys are opaque JSON strings. Decode only to verify the bytes.
    if not re.fullmatch(r"[!-~]+", symbol):
        return False
    raw = bytearray()
    for part in re.findall(r"~[0-9A-F]{2}|.", symbol):
        if len(part) == 1:
            if part in "#%*,/?~":
                return False
            raw.append(ord(part))
            continue
        value = int(part[1:], 16)
        if value < 128 and value not in b"#%*,/?~":
            return False
        raw.append(value)
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def valid_spot_id(key: str, venue: str) -> bool:
    if venue == "hyperliquid":
        return re.fullmatch(r"hyperliquid:@(?:0|[1-9][0-9]{0,8})", key) is not None
    if venue != "binance" or not key.startswith("binance:spot:"):
        return False
    symbol = key.removeprefix("binance:spot:")
    return len(symbol) <= 59 and ":" not in symbol and canonical_symbol(symbol)


def valid_perpetual_id(key: str, venue: str) -> bool:
    prefix, _, native = key.partition(":")
    if prefix != venue or len(native) > 64:
        return False
    if venue == "binance":
        return ":" not in native and canonical_symbol(native)
    if venue != "hyperliquid":
        return False
    dex, separator, coin = native.partition(":")
    if not separator:
        return re.fullmatch(r"[A-Za-z0-9]{1,16}", native) is not None
    return (
        dex != "dex" and re.fullmatch(r"[a-z0-9]{1,16}", dex) is not None and canonical_symbol(coin)
    )


def check_spot(quote: dict, position: dict, quantity: Decimal) -> None:
    underlying = quote.get("underlying")
    if (
        quantity <= 0
        or quote.get("market") != "spot"
        or not valid_spot_id(quote["instrument"], quote.get("venue", ""))
        or not isinstance(underlying, str)
        or len(underlying) > 64
        or not re.fullmatch(r"u:[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", underlying)
        or quote.get("price_source") != "datahub"
        or quote.get("mapped_instrument", "") != ""
        or quote.get("fee_bps") != "10"
        or "next_funding_ms" in quote
        or "oracle" in quote
    ):
        raise ValueError("invalid spot holding or quote")
    if "as_of_ms" in position or "mark" in position:
        stamp = position.get("as_of_ms")
        if type(stamp) is not int or not 0 < stamp <= quote["as_of_ms"]:
            raise ValueError("spot quote predates the holding mark")
        mark = amount(position["mark"])
        if mark <= 0 or (stamp == quote["as_of_ms"] and mark != Decimal(quote["price"])):
            raise ValueError("invalid or conflicting spot mark")


def decide(snapshot: dict) -> dict:
    if snapshot["version"] != 1:
        raise ValueError("unsupported paper version")
    account = snapshot["account"]
    if type(snapshot["now_ms"]) is not int or not isinstance(account["positions"], list):
        raise ValueError("invalid paper snapshot")
    equity = Decimal(account["equity"])
    if not equity.is_finite() or equity <= 0:
        raise ValueError("positive equity required")

    # The host supplies eligible listings. Recheck freshness against the snapshot clock.
    quotes = {q["instrument"]: q for q in snapshot["quotes"]}
    if len(quotes) != len(snapshot["quotes"]) or not all(isinstance(k, str) and k for k in quotes):
        raise ValueError("duplicate or empty instrument")
    book = {key: q for key, q in quotes.items() if fresh(q, snapshot["now_ms"])}
    # New entries and IBKR references remain direct perpetuals, even in mixed books.
    perpetuals = {
        key: q
        for key, q in book.items()
        if valid_perpetual_id(key, q.get("venue", ""))
        and isinstance(q.get("underlying"), str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}", q["underlying"])
        and q.get("market", "") == ""
        and q.get("mapped_instrument", "") == ""
        # Only a direct DataHub quote can attest the wider live alphabet.
        and (
            q.get("price_source") == "datahub"
            or (q.get("price_source", "") == "" and re.fullmatch(r"[A-Za-z0-9._&=+:~-]+", key))
        )
    }

    # Targets replace ALL holdings. Never filter positions down to available quotes.
    held = {}
    for position in account["positions"]:
        key = position["instrument"]
        quote = book.get(key)
        if quote is None:
            raise ValueError("missing fresh holding quote")
        if any(
            position.get(field, "") != quote.get(field, "")
            for field in ("mapped_instrument", "price_source")
        ):
            raise ValueError("holding source changed")
        quantity = position["quantity"]
        size = amount(quantity)
        if key in held or not size:
            raise ValueError("invalid holding")
        if quote.get("market") == "spot" or spot_namespace(key):
            check_spot(quote, position, size)
        elif key not in perpetuals:
            ref = perpetuals.get(quote.get("mapped_instrument"))
            if (
                quote.get("venue") != "ibkr"
                or not re.fullmatch(r"ibkr:usequity:[1-9][0-9]*", key)
                or ref is None
                or quote.get("price_source") not in ("ibkr", "proxy")
                or ref["underlying"] != quote.get("underlying")
            ):
                raise ValueError("missing fresh holding reference")
            if quote["price_source"] == "proxy" and (
                Decimal(quote["price"]) != Decimal(ref["price"])
                or quote["as_of_ms"] != ref["as_of_ms"]
            ):
                raise ValueError("proxy differs from reference")
        held[key] = quantity
    if held:
        return {"targets": [{"instrument": k, "quantity": held[k]} for k in sorted(held)]}

    # One direct listing per venue, never double up on the same underlying.
    # Prefer liquid major underlyings (BTC/ETH/SOL) so live demos pick recognizable
    # assets, falling back to exact instrument-ID alphabetical order otherwise.
    major_order = ("u:btc", "u:eth", "u:sol", "btc", "eth", "sol")

    def selection_key(instrument: str) -> tuple[int, str]:
        underlying = str(perpetuals[instrument].get("underlying", "")).lower()
        try:
            return (major_order.index(underlying), instrument)
        except ValueError:
            return (len(major_order), instrument)

    selected = []
    for key in sorted(perpetuals, key=selection_key):
        quote = perpetuals[key]
        if quote.get("close_only"):
            continue
        if any(
            q["venue"] == quote["venue"] or q["underlying"] == quote["underlying"] for q in selected
        ):
            continue
        selected.append(quote)
    selected.sort(key=lambda q: q["instrument"])
    if not selected:
        raise ValueError("no fresh eligible direct quote")
    targets = []
    with localcontext() as ctx:
        ctx.prec = 80
        budget = equity * Decimal("0.01") / len(selected)
        for quote in selected:
            quantity = (budget / Decimal(quote["price"])).quantize(Decimal("0.000001"), ROUND_DOWN)
            if not 0 < quantity < 10**18:
                raise ValueError("target out of range")
            targets.append({"instrument": quote["instrument"], "quantity": format(quantity, "f")})
    return {"targets": targets}


if __name__ == "__main__":
    print(json.dumps(decide(json.load(sys.stdin)), allow_nan=False))
