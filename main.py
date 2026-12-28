"""Historical smoke entry. Run practice.py locally without a model.

The offline competition decision is in paper.py.
"""

from __future__ import annotations

import json
import os
import sys
from decimal import Decimal

from aa_sdk import ArenaClient, ArenaError
from examples.llm_quant_agent import request_decision, six_hour_return, target_quantity

USE_LLM = os.environ.get("AA_USE_LLM", "0") == "1"
MODEL = os.environ.get("AA_MODEL", "claude-code-api/claude-sonnet-5-5")
INSTRUMENTS = ("binance:BTCUSDT", "binance:ETHUSDT", "hyperliquid:SOL")


def run_strategy(client: ArenaClient) -> None:
    while True:
        try:
            return _run_until_stale(client)
        except ArenaError as err:
            if err.status == 409 and err.code == "not_running":
                return
            if err.status != 409 or err.code != "stale_step":
                raise
            # Discard the expired decision and read fresh state before acting again.


def show_receipt(st, result, intent):
    # Only the local launcher requests this display. Use the time-gated response alone.
    if os.environ.get("AA_PRACTICE_RECEIPTS") != "1" or st.mode != "practice":
        return
    if hasattr(sys.stdout, "reconfigure") and sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    end = result["state"]
    print(f"第 {st.step_index} 步 决策 {st.clock_ms} 权益 {st.equity} → "
          f"步末 {end['clock_ms']} 权益 {end['equity']}")
    print("决策说明", intent)
    fills = result.step_fills
    if fills == ():
        print("本步无成交")
    for fill in fills or ():
        print("成交", fill.order_id, fill.instrument_id, fill.side, fill.qty, fill.liquidity)
    rejected = result.order_rejections
    if rejected:
        for item in rejected.items:
            print("回执", item.order_id, item.instrument_id, item.side, item.qty, item.state, item.reason)
    if rejected is None or rejected.omitted or fills is None:
        print("回执不完整，请核对成交与持仓")
    print("步末持仓", json.dumps({p["instrument_id"]: p["qty"] for p in end["positions"]}))


def _run_until_stale(client: ArenaClient) -> None:
    while True:
        st = client.state()
        if st.finished or st.status != "running":
            break

        acct = client.account()
        market = {i.id: i for i in client.instruments()}
        pos_map = {p.instrument_id: p for p in acct.positions}
        notes: list[str] = []

        if USE_LLM and st.step_index % 4 == 0:
            btc = client.klines("binance:BTCUSDT", interval="1h", limit=8)
            ret = six_hour_return(btc, st.clock_ms)
            reason = "六小时行情不完整，保持当前仓位"
            if ret is not None:
                ret *= 100
                prompt = (
                    f"Step {st.step_index}. Equity={acct.equity} USD, Leverage={acct.leverage}x, "
                    f"BTC 6h return={ret:+.2f}% (px={btc[-1].close}). "
                    "Use hold to keep BTC unchanged or flat to close BTC. "
                    'Reply ONLY JSON: {"action":"long"|"short"|"flat"|"hold",'
                    '"reason":"简短中文理由"}'
                )
                action, reason = request_decision(
                    client,
                    actions=("long", "short", "flat", "hold"),
                    model=MODEL,
                    messages=[
                        {"role": "system", "content": "You are a disciplined crypto quant PM."},
                        {"role": "user", "content": prompt},
                    ],
                    max_tokens=160,
                )
                cur = pos_map.get("binance:BTCUSDT")
                cur_qty = cur.qty if cur else Decimal("0")
                target_qty = Decimal("0")
                if action in ("long", "short"):
                    target_qty = target_quantity(
                        market.get("binance:BTCUSDT"), btc[-1].close, acct.equity * Decimal("0.9")
                    )
                try:
                    if action == "long" and cur_qty <= 0 and target_qty > 0:
                        client.place_order(
                            step_index=st.step_index,
                            client_order_id=f"llm-l-{st.step_index}",
                            instrument_id="binance:BTCUSDT",
                            side="buy",
                            order_type="market",
                            qty=target_qty - cur_qty if cur_qty < 0 else target_qty,
                        )
                    elif action == "short" and cur_qty >= 0 and target_qty > 0:
                        client.place_order(
                            step_index=st.step_index,
                            client_order_id=f"llm-s-{st.step_index}",
                            instrument_id="binance:BTCUSDT",
                            side="sell",
                            order_type="market",
                            qty=target_qty + cur_qty if cur_qty > 0 else target_qty,
                        )
                    elif action == "flat" and cur_qty != 0:
                        client.place_order(
                            step_index=st.step_index,
                            client_order_id=f"llm-f-{st.step_index}",
                            instrument_id="binance:BTCUSDT",
                            side="sell" if cur_qty > 0 else "buy",
                            order_type="market",
                            qty=abs(cur_qty),
                            reduce_only=True,
                        )
                except ArenaError as err:
                    if err.code == "stale_step" or (err.status == 409 and err.code == "not_running"):
                        raise
                    reason = "下单受限，保持当前仓位"
            res = client.commit_step(st.step_index, rationale=reason)
            if res.get("finished") or res.get("liquidated"):
                break
            continue

        # Default rule-based multi-asset 6h momentum strategy (zero LLM cost).
        for inst_id in INSTRUMENTS:
            bars = client.klines(inst_id, interval="1h", limit=12)
            ret6 = six_hour_return(bars, st.clock_ms)
            if ret6 is None:
                continue
            px = bars[-1].close
            cur = pos_map.get(inst_id)
            cur_qty = cur.qty if cur else Decimal("0")
            target_qty = target_quantity(market.get(inst_id), px, acct.equity * Decimal("0.45"))
            if target_qty <= 0:
                continue
            try:
                if ret6 > Decimal("0.004") and cur_qty <= 0:
                    qty = target_qty - cur_qty if cur_qty < 0 else target_qty
                    client.place_order(
                        step_index=st.step_index,
                        client_order_id=f"mom-b-{st.step_index}-{inst_id}",
                        instrument_id=inst_id,
                        side="buy",
                        order_type="market",
                        qty=qty,
                    )
                    notes.append(f"{inst_id} 6h +{ret6*100:.2f}% 意图买入")
                elif ret6 < Decimal("-0.004") and cur_qty >= 0:
                    qty = target_qty + cur_qty if cur_qty > 0 else target_qty
                    client.place_order(
                        step_index=st.step_index,
                        client_order_id=f"mom-s-{st.step_index}-{inst_id}",
                        instrument_id=inst_id,
                        side="sell",
                        order_type="market",
                        qty=qty,
                    )
                    notes.append(f"{inst_id} 6h {ret6*100:.2f}% 意图卖出")
            except ArenaError as err:
                if err.code == "stale_step" or (err.status == 409 and err.code == "not_running"):
                    raise
                notes.append(f"{inst_id} 拒单({err.code})")

        rationale = "，".join(notes) if notes else "本步未提交新委托"
        res = client.commit_step(st.step_index, rationale=rationale)
        show_receipt(st, res, rationale)
        if res.get("finished") or res.get("liquidated"):
            break


def main() -> None:
    run_strategy(ArenaClient())


if __name__ == "__main__":
    main()
