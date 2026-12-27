"""Run the synthetic BTC pair with practice.py --spot-pair and the installed SDK."""

import os
import re
import urllib.request
from decimal import Decimal, localcontext

from aa_sdk import AccountState, ArenaClient, Fill, Order

SPOT = "binance:spot:BTCUSDT"
PERP = "binance:BTCUSDT"
QTY = Decimal("0.01")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_client() -> ArenaClient:
    url = os.environ.get("AA_API_URL", "")
    port = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", url)
    if not port or int(port[1]) > 65535:
        raise SystemExit("Run practice.py --spot-pair with a local loopback simulator")
    # This script runs in a dedicated process. Keep all SDK requests on this listener.
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    )
    return ArenaClient(api_url=url, api_key="aa-local-run", llm_base_url=url + "/llm/v1")


def check_pair(client: ArenaClient) -> None:
    instruments = client.instruments()
    by_id = {i.id: i for i in instruments}
    if len(instruments) != 2 or by_id.keys() != {SPOT, PERP}:
        raise SystemExit("Expected exactly the two BTC practice instruments")
    spot, perp = by_id[SPOT], by_id[PERP]
    if not (
        spot.market == "spot"
        and spot.long_only
        and spot.spot_fee_bps == 10
        and perp.market == "usdm"
        and not perp.long_only
        and spot.underlying == perp.underlying == "u:btc"
        and all(
            i.venue == "binance"
            and i.id == f"{i.venue}:{i.symbol}"
            and i.quote_asset == "USDT"
            and i.rules_source == "synthetic"
            and i.quote_volume_source == "reported"
            and i.lot_size > 0
            and QTY % i.lot_size == 0
            for i in instruments
        )
    ):
        raise SystemExit("Unexpected BTC practice terms")
    print(f"{spot.underlying} {spot.quote_asset} rules_source={spot.rules_source}")
    print(
        f"{spot.id} market={spot.market} long_only={spot.long_only} {spot.spot_fee_bps} bp per side"
    )
    print(f"{perp.id} market={perp.market}")


def check_fills(step: int, orders: dict[str, Order], fills: list[Fill]) -> None:
    for fill in fills:
        order = orders.pop(fill.instrument_id, None)
        if not (
            order
            and fill.order_id == order.order_id
            and fill.client_order_id == order.client_order_id
            and fill.side == order.side
            and fill.placed_step == fill.step_index == step
            and fill.liquidity == "taker"
            and fill.qty == QTY
            and fill.notional > 0
        ):
            raise SystemExit("Unexpected practice fill")
        # This exercise has a 5 bp perpetual taker fee and one fill per market per minute.
        fee_bps = 10 if fill.instrument_id == SPOT else 5
        with localcontext(prec=80):
            if fill.fee != round(fill.notional * fee_bps / 10_000, 8):
                raise SystemExit("Unexpected practice fee")
        print(f"step {step} {fill.instrument_id} {fill.side} {fill.qty} fee={fill.fee}")
    if orders:
        raise SystemExit("Missing paired fill")


def main() -> None:
    client = local_client()
    state = client.state()
    if not (
        state.mode == "practice"
        and state.season_id == "spot-pair-practice"
        and state.status == "running"
        and not state.finished
        and state.step_index == 0
        and state.total_steps == 6
        and state.llm_budget_usd == state.llm_spent_usd == 0
    ):
        raise SystemExit("Expected a fresh offline spot-pair-practice simulation")
    check_pair(client)
    account = client.account()
    if (
        account.status != state.status
        or account.step_index != state.step_index
        or account.clock_ms != state.clock_ms
        or account.total_steps != state.total_steps
        or account.positions
        or account.open_orders
        or client.fills()
    ):
        raise SystemExit("Expected an empty practice account")

    # Close explicitly before the final step so automatic end-of-run fills cannot pass.
    close_step = state.total_steps - 2
    for step in range(state.total_steps):
        orders = {}
        closing = step == close_step
        if step == 0 or closing:
            for instrument, side in (
                (SPOT, "sell" if closing else "buy"),
                (PERP, "buy" if closing else "sell"),
            ):
                order = client.place_order(
                    step_index=step,
                    client_order_id=f"pair-{step}-{side}",
                    instrument_id=instrument,
                    side=side,
                    order_type="market",
                    qty=QTY,
                    reduce_only=closing,
                )
                if order.state != "open" or order.side != side or order.instrument_id != instrument:
                    raise SystemExit("Practice order was not accepted")
                orders[instrument] = order

        result = client.commit_step(step, rationale="Close BTC pair" if closing else "BTC pair")
        if "step_fills" not in result or "liquidated" not in result:
            raise SystemExit(f"Cannot reconcile BTC pair at step {step} without a full receipt")
        check_fills(step, orders, [Fill.from_dict(f) for f in result["step_fills"] or []])
        account = AccountState.from_dict(result["state"])
        final = step + 1 == state.total_steps
        expected = {SPOT: QTY, PERP: -QTY} if step < close_step else {}
        if (
            result["liquidated"] is not False
            or result["finished"] is not final
            or account.status != ("finished" if final else "running")
            or account.step_index != step + 1
            or account.total_steps != state.total_steps
            or account.open_orders
            or len(account.positions) != len(expected)
            or {p.instrument_id: p.qty for p in account.positions} != expected
        ):
            raise SystemExit("Unexpected practice state or unpaired positions")
    print("BTC pair finished with four fills and no open positions")


if __name__ == "__main__":
    main()
