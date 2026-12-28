"""Offline arithmetic for fixed synthetic paper cases. No strategy or order submission."""

import json
import sys
from dataclasses import dataclass
from decimal import Decimal, localcontext

D = Decimal
BP = D("0.0001")
MILLION = D("1000000")
EQUITY = D("10000000")
NOW = 1_800_000_000_000
SPOT = "binance:spot:DEMOUSDT"
PERP = "binance:DEMOUSDT"
OTHER = "hyperliquid:DEMO"
GAP = "hyperliquid:GAP"


@dataclass(frozen=True)
class Quote:
    underlying: str
    price: Decimal
    fee_bps: Decimal
    slip_bps: Decimal = D(1)
    impact_per_million: Decimal = D(1)
    as_of_ms: int = NOW - 1000
    bid: Decimal | None = None
    ask: Decimal | None = None
    bid_size: Decimal | None = None
    ask_size: Decimal | None = None
    turnover: Decimal | None = None
    volume_end_ms: int | None = None


# Only these synthetic direct instruments have an executable quote. GAP's last mark
# predates a mapping review. Another venue's price cannot restore its eligibility.
BOOK = {
    SPOT: Quote(
        "u:demo",
        D(100),
        D(10),
        D(3),
        D(100),
        bid=D("99.8"),
        ask=D("100.2"),
        bid_size=D(1),
        ask_size=D(2),
        turnover=D("10000000"),
        volume_end_ms=NOW - 1000,
    ),
    PERP: Quote("u:demo", D(100), D(5)),
    OTHER: Quote("u:demo", D(100), D("4.5")),
}
CARRIED = {GAP: (D(8), NOW - 90_000)}


def turnover_cap(q: Quote) -> Decimal:
    """Floor the available increment to 18 decimals without rounding a quotient up."""
    day = 86_400_000
    if (
        not q.turnover
        or q.turnover <= 0
        or not q.volume_end_ms
        or not NOW // day * day <= q.volume_end_ms <= NOW
    ):
        raise ValueError("缺少当日成交额样本")
    return (q.turnover * 10**18 // (q.price * 14_400)).scaleb(-18)


def costs(key: str, q: Quote, delta: Decimal) -> dict:
    """Estimate only the changed units, with the fixture's calibrated coefficients."""
    size = abs(delta)
    reference = size * q.price
    slip = q.price * q.slip_bps * BP
    info = {"变动数量": delta, "参考金额": reference}
    if key == SPOT:
        if q.bid is None or q.ask is None or q.bid <= 0 or q.ask < q.bid:
            raise ValueError("现货成交需要新鲜双边报价")
        spread = q.ask - q.bid
        slip = max(slip, spread / 2)
        if delta > 0:
            cap = turnover_cap(q)
            if spread > q.price * 100 * BP:
                raise ValueError("现货价差超过 100 bp")
            if size > cap:
                raise ValueError(f"超过成交额允许的新增数量 {cap}，整组不成交")
            if q.ask_size is not None and size > q.ask_size:
                raise ValueError("超过卖一数量，整组不成交")
            info["成交额允许新增"] = cap
            info["卖一数量"] = q.ask_size if q.ask_size is not None else "未知"
            info["卖一剩余"] = q.ask_size - size if q.ask_size is not None else "未知"
        else:
            info["买一未覆盖数量"] = "未知" if q.bid_size is None else max(D(0), size - q.bid_size)
    impact = q.price * q.impact_per_million * reference / MILLION * BP
    if slip + impact >= q.price:
        raise ValueError("成交价偏移达到标记价的 100%")
    price = q.price + (slip + impact).copy_sign(delta)
    fee = size * price * q.fee_bps * BP
    return {**info, "成交价估算": price, "滑点": size * slip, "冲击": size * impact, "手续费": fee}


def margins(equity: Decimal, peak: Decimal, values: dict[str, Decimal]) -> dict:
    gross = sum(map(abs, values.values()), D(0))
    net = sum(values.values(), D(0))
    return {
        "总敞口余量": 3 * equity - gross,
        "净敞口余量": equity - abs(net),
        "现货多头余量": equity - values.get(SPOT, D(0)),
        "回撤余量": equity - max(peak, equity) * D("0.97"),
    }


def estimate(held: dict[str, Decimal], targets: dict[str, Decimal], *, reduce_only=False) -> dict:
    """Illustrate known units in the fixed book, starting from marked equity."""
    if held.keys() & CARRIED.keys() and not reduce_only:
        raise ValueError("持仓缺价，本轮只可显式减仓")
    if reduce_only:
        if not targets:
            raise ValueError("须明确要减的仓位")
        for key, qty in targets.items():
            old = held.get(key, D(0))
            if old * qty < 0 or abs(qty) >= abs(old):
                raise ValueError("只可同向严格减仓或平仓")
        # GAP is a distinct, untraded unit. Never use it to offset the fresh legs.
        for unit in {q.underlying for q in BOOK.values()}:
            keys = [k for k, q in BOOK.items() if q.underlying == unit]
            before = sum(held.get(k, D(0)) for k in keys)
            after = sum(targets.get(k, held.get(k, D(0))) for k in keys)
            if before * after < 0 or abs(after) > abs(before):
                raise ValueError("单腿减仓会破坏对冲或翻转方向")
    final = held | targets if reduce_only else targets
    if final.get(SPOT, D(0)) < 0:
        raise ValueError("现货只能做多")
    legs, values, carried = {}, {}, {}
    equity = EQUITY
    for key in sorted(held.keys() | targets.keys()):
        qty = final.get(key, D(0))
        delta = qty - held.get(key, D(0))
        if key in CARRIED and reduce_only and key not in targets:
            mark, stamp = CARRIED[key]
            carried[key] = {
                "原数量": qty,
                "原标记价": mark,
                "原时间": stamp,
                "年龄毫秒": NOW - stamp,
            }
            values[key] = qty * mark
            continue
        q = BOOK.get(key)
        if not q or q.price <= 0 or not 0 < q.as_of_ms <= NOW or NOW - q.as_of_ms > 60_000:
            raise ValueError("该腿缺少新鲜报价，旧价只能估值")
        values[key] = qty * q.price
        if delta:
            leg = legs[key] = costs(key, q, delta)
            equity -= leg["滑点"] + leg["冲击"] + leg["手续费"]
    room = margins(equity, EQUITY, values)
    return {
        "估算": legs,
        "仅估值": carried,
        "总成本": EQUITY - equity,
        "扣费后权益": equity,
        **room,
        "负余量": [k for k, v in room.items() if v < 0],
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("固定合成算例，金额单位为美元。仅做本地估算，无下单或成交。")
    print("每例从已估值权益和高水位 1000 万开始。")
    print("按扣费后权益核对总额 3 倍、净额绝对值和现货多头各 1 倍。")
    print("任一敞口余量为负则整笔拒绝。回撤余量低于零表示回撤严格超过 3%，触发淘汰。")
    print("现货新增上限按 1000 万 ÷ 14,400 ÷ 100 向下截断，另受卖一 2 单位限制。")
    print("各组目标均已预设，未自动缩量。GAP 映射待核验，原标记价只用于估值。")
    pair = {SPOT: D(2), PERP: D(-2)}
    gap = {**pair, GAP: D(3)}
    large = {SPOT: D(100_001), PERP: D(-100_001)}
    cases = [
        ("单边净额触线后扣费", {}, {PERP: D(100_000)}, False),
        ("双永续总额触线后扣费", {}, {PERP: D(150_000), OTHER: D(-150_000)}, False),
        ("涨价后原量维持仍超现货上限", large, large, False),
        ("等量期现超过成交额", {}, {SPOT: D(7), PERP: D(-7)}, False),
        ("等量期现超过卖一", {}, {SPOT: D(3), PERP: D(-3)}, False),
        ("等量期现刚好用完卖一", {}, pair, False),
        ("映射待核验，常规替换受阻", gap, pair, False),
        ("缺价腿不可成交", gap, {GAP: D(0)}, True),
        ("中性组合只减一腿", gap, {SPOT: D(0)}, True),
        ("保留缺价仓位，等量减仓", gap, {SPOT: D("0.8"), PERP: D("-0.8")}, True),
    ]
    with localcontext(prec=128):
        for label, held, targets, reduce_only in cases:
            print(label, f"reduce_only={str(reduce_only).lower()}")
            if GAP in held:
                print("reduce_only_required=true，缺价的 GAP 不可交易")
            print("原数量", as_text(held), "目标数量", as_text(targets))
            try:
                print(as_text(estimate(held, targets, reduce_only=reduce_only)))
            except ValueError as error:
                print("受阻", error)
        for equity in (D("9700000"), D("9699999.999999999999999999")):
            room = margins(equity, EQUITY, {})["回撤余量"]
            print("权益", equity, "回撤余量", format(room, "f"), "淘汰" if room < 0 else "存续")


def as_text(values: dict) -> str:
    return json.dumps(values, ensure_ascii=False, default=lambda v: format(v, "f"))


if __name__ == "__main__":
    main()
