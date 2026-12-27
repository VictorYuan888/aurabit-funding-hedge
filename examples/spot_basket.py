"""Run the six-step synthetic exercise with practice.py --spot-basket."""

import os
import re
import urllib.request
from decimal import Decimal, localcontext
from itertools import pairwise
from math import lcm

from aa_sdk import (
    AccountState,
    ArenaClient,
    CommitResult,
    Fill,
    FundingRecord,
    Instrument,
    Kline,
    OrderPair,
)

MINUTE = 60_000
HOUR = 60 * MINUTE
SYMBOLS = {
    "u:btc": "BTCUSDT",
    "u:eth": "ETHUSDT",
    "u:sol": "SOLUSDT",
    "u:doge": "DOGEUSDT",
    "u:xrp": "XRPUSDT",
    "u:link": "LINKUSDT",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_client() -> ArenaClient:
    url = os.environ.get("AA_API_URL", "")
    port = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", url)
    if not port or int(port[1]) > 65535:
        raise SystemExit("Run practice.py --spot-basket with a local loopback simulator")
    # This isolated process must never forward requests to a proxy or follow a redirect.
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    )
    return ArenaClient(api_url=url, api_key="aa-local-run", llm_base_url=url + "/llm/v1")


def catalogue(instruments: list[Instrument]) -> dict[str, tuple[Instrument, Instrument]]:
    # Pin this exercise's IDs and verify the pairing key supplied by the simulator.
    by_id = {i.id: i for i in instruments}
    if len(by_id) != len(instruments) or len(instruments) != 2 * len(SYMBOLS):
        raise SystemExit("Unexpected basket catalogue")
    pairs = {}
    for key, symbol in SYMBOLS.items():
        spot = by_id.get(f"binance:spot:{symbol}")
        perp = by_id.get(f"binance:{symbol}")
        if not (
            spot
            and perp
            and spot.market == "spot"
            and spot.long_only
            and spot.spot_fee_bps == 10
            and perp.market == "usdm"
            and not perp.long_only
            and perp.spot_fee_bps == 0
            and spot.underlying == perp.underlying == key
            and all(
                i.venue == "binance"
                and i.id == f"{i.venue}:{i.symbol}"
                and i.quote_asset == "USDT"
                and i.rules_source == "synthetic"
                and i.quote_volume_source == "reported"
                and i.lot_size > 0
                and i.lot_size % Decimal("0.00000001") == 0
                and i.min_notional > 0
                for i in (spot, perp)
            )
        ):
            raise SystemExit(f"Unexpected practice terms for {key}")
        pairs[key] = spot, perp
    return pairs


class SkipPair(ValueError):
    """An entry filter failed before either order was sent."""


def capacity(bars: list[Kline], instrument: str, clock: int) -> tuple[Kline, Decimal]:
    # The endpoint returns the newest visible bars in chronological order.
    # A publication delay can push the oldest observation beyond one hour ago.
    visible = [b for b in bars if b.available_at_ms <= clock][-60:]
    if len(visible) < 45:
        raise SkipPair("fewer than 45 visible minutes")
    if any(a.close_ms != b.open_ms for a, b in pairwise(visible)):
        raise SkipPair("discontinuous minute sample")
    if any(
        b.instrument_id != instrument
        or b.open_ms % MINUTE
        or b.close_ms != b.open_ms + MINUTE
        or not b.close.is_finite()
        or b.close <= 0
        or not b.quote_volume.is_finite()
        or b.quote_volume < 0
        for b in visible
    ):
        raise SkipPair("invalid minute sample")
    latest = visible[-1]
    if clock - latest.close_ms > 2 * MINUTE:
        raise SkipPair("stale last minute")
    # Nearest rank ceil(n / 10), converted to a zero-based index. Keep zeros.
    p10 = sorted(b.quote_volume for b in visible)[(len(visible) - 1) // 10]
    if not p10:
        raise SkipPair("zero P10")
    return latest, p10 * Decimal("0.05")


def reference_price(client: ArenaClient, latest: Kline, clock: int) -> Decimal:
    # Like the broker, prefer a fresher visible hourly close and let minutes win ties.
    if latest.close_ms < clock:
        hours = client.klines(latest.instrument_id, "1h", limit=1, to_ms=clock)
        if hours and hours[-1].close_ms > latest.close_ms:
            bar = hours[-1]
            if (
                bar.instrument_id != latest.instrument_id
                or bar.available_at_ms > clock
                or bar.open_ms + HOUR != bar.close_ms
                or not bar.close.is_finite()
                or bar.close <= 0
            ):
                raise SkipPair("invalid hourly reference")
            return bar.close
    return latest.close


def entry_qty(
    client: ArenaClient, spot: Instrument, perp: Instrument, account: AccountState
) -> Decimal:
    clock = account.clock_ms
    with localcontext(prec=160):
        # Both lot sizes are exact multiples of 1e-8. Integer LCM also covers
        # non-nested grids such as 0.002 and 0.003. Divide in whole steps only.
        step = Decimal(lcm(*(int(i.lot_size * 10**8) for i in (spot, perp)))) / 10**8
        budget = min(account.cash, account.equity) * Decimal("0.01")
        sizes = []
        for i in (spot, perp):
            bars = client.klines(i.id, "1m", limit=60, to_ms=clock)
            latest, cap = capacity(bars, i.id, clock)
            price = reference_price(client, latest, clock)
            if i == spot:
                cap = min(budget, cap)
            sizes.append((price, cap // (price * step)))
        qty = min(units for _, units in sizes) * step
        if qty <= 0 or any(
            qty * price < i.min_notional for i, (price, _) in zip((spot, perp), sizes, strict=True)
        ):
            raise SkipPair("below minimum after rounding")
        return qty


def reconcile(
    result: CommitResult,
    orders: dict[str, OrderPair],
    step: int,
    clock: int,
    ledger: list[Fill] | None = None,
) -> dict[str, Decimal]:
    """Match receipts by server order ID. Reject any mixed, missing or extra outcome."""
    fills = result.step_fills
    if fills is None:
        raise SystemExit(f"Cannot reconcile basket at step {step} without fill evidence")
    evidence = result.order_rejections
    if evidence is None or evidence.omitted:
        raise SystemExit("Missing or truncated order rejection evidence")
    by_id = {f.order_id: f for f in fills}
    rejects = {r.order_id: r for r in evidence.items}
    if len(by_id) != len(fills) or len({f.fill_id for f in fills}) != len(fills):
        raise SystemExit("Duplicate basket fill")
    executed = {}
    for key, pair in orders.items():
        legs = (pair.spot, pair.perp)
        if all(o.order_id in rejects for o in legs):
            reasons = []
            for o in legs:
                r = rejects.pop(o.order_id)
                if (
                    (r.instrument_id, r.side, r.qty) != (o.instrument_id, o.side, o.qty)
                    or r.placed_step != step
                    or r.updated_at_ms != clock + MINUTE
                    # This fixture publishes the SOL bar on time. A late bar can omit volume.
                    or (r.reason == "volume_cap_exceeded") != (r.volume is not None)
                ):
                    raise SystemExit(f"Inconsistent rejection for {o.order_id}")
                reasons.append((r.state, r.reason))
            if reasons != [("rejected", "volume_cap_exceeded"), ("cancelled", "pair_leg_rejected")]:
                raise SystemExit(f"Unexpected atomic rejection for {key}: {reasons}")
            print(f"step {step} atomic reject {key} volume_cap_exceeded + pair_leg_rejected")
            continue
        for o, bps in zip(legs, (10, 5), strict=True):
            fill = by_id.pop(o.order_id, None)
            if not (
                fill
                and fill.client_order_id == o.client_order_id
                and (fill.instrument_id, fill.side, fill.qty) == (o.instrument_id, o.side, o.qty)
                and fill.placed_step == fill.step_index == step
                and fill.clock_ms == clock + MINUTE
                and fill.liquidity == "taker"
                and fill.price > 0
                and fill.notional > 0
            ):
                raise SystemExit(f"Missing or inconsistent paired fill for {o.order_id}")
            with localcontext(prec=160):
                if fill.fee != round(fill.notional * bps / 10_000, 8):
                    raise SystemExit(f"Wrong fee for {o.order_id}")
        executed[key] = pair.spot.qty
        print(f"step {step} {key} {pair.spot.side} spot + {pair.perp.side} perp {pair.spot.qty}")
    if by_id or rejects:
        raise SystemExit("Unmatched basket fill or rejection")
    if ledger is not None:
        ledger.extend(fills)
    return executed


def funding_check(
    client: ArenaClient,
    funding: tuple[FundingRecord, ...],
    positions: dict[str, Decimal],
    boundary: int,
) -> None:
    payments = {record.instrument_id: record for record in funding}
    if len(payments) != 2 or len(funding) != 2:
        raise SystemExit("Expected exactly two perpetual payments after receipt")
    for symbol, kind in (("binance:BTCUSDT", "regular"), ("binance:ETHUSDT", "special")):
        rows = client.funding(symbol)
        record = payments.get(symbol)
        if len(rows) != 1 or not record:
            raise SystemExit(f"Missing funding receipt for {symbol}")
        event = rows[0]
        with localcontext(prec=160):
            if not (
                record.rate_type == event.rate_type == kind
                and record.period_end_ms == event.period_end_ms == boundary
                and record.funding_ts_ms == event.funding_ts_ms == boundary + 1
                and record.available_ms
                == event.available_at_ms
                == event.recv_ts_ms
                == boundary + 1000
                and event.revision == 1
                and record.rate == event.rate
                and record.position_qty == positions[symbol]
                and record.payment == round(-record.position_qty * record.mark_px * event.rate, 8)
            ):
                raise SystemExit(f"Inconsistent funding for {symbol}")
        print(f"{symbol} {kind} funding={record.payment}")


def run(client: ArenaClient) -> None:
    state = client.state()
    if not (
        state.season_id == "spot-basket-practice"
        and state.mode == "practice"
        and state.status == "running"
        and not state.finished
        and state.total_steps == 6
        and state.step_index == 0
        and state.llm_budget_usd == state.llm_spent_usd == 0
    ):
        raise SystemExit("Expected a fresh offline spot-basket-practice simulation")
    pairs = catalogue(client.instruments())
    account = client.account()
    if (
        account.status != state.status
        or account.clock_ms != state.clock_ms
        or account.step_index != 0
        or account.total_steps != state.total_steps
        or account.open_orders
        or account.positions
        or account.gross_notional
        or client.fills()
    ):
        raise SystemExit("Expected an empty practice account")

    held: dict[str, Decimal] = {}
    ledger: list[Fill] = []
    for step in range(state.total_steps):
        # Trading minutes start at step zero. Wait one full hour before entering.
        closing = step == state.total_steps - 2
        orders = {}
        if step == 1 or closing:
            for key, (spot, perp) in pairs.items():
                if closing and key not in held:
                    continue
                try:
                    qty = held[key] if closing else entry_qty(client, spot, perp, account)
                except SkipPair as exc:
                    print(f"step {step} skip {key} {exc}")
                    continue
                pair = client.place_pair(
                    step_index=step,
                    pair_id=f"basket-{step}-{key[2:]}",
                    spot_id=spot.id,
                    perp_id=perp.id,
                    qty=qty,
                    reduce_only=closing,
                )
                if pair.spot.state != "open" or pair.perp.state != "open":
                    raise SystemExit(f"Expected two fresh order receipts for {key}")
                orders[key] = pair

        result = client.commit_step(step, rationale="Close basket" if closing else "Spot basket")
        funding = result.funding
        if funding is None or "liquidated" not in result:
            raise SystemExit(f"Cannot reconcile basket at step {step} without a full receipt")
        executed = reconcile(result, orders, step, account.clock_ms, ledger)
        if step == 1:
            if orders.keys() != {"u:btc", "u:eth", "u:sol"} or executed.keys() != {
                "u:btc",
                "u:eth",
            }:
                raise SystemExit("Unexpected basket entries, skips or atomic rejection")
            held = executed
        if closing:
            if held != executed or client.fills() != ledger:
                raise SystemExit("Incomplete exit or inconsistent fill ledger")
            held = {}
        expected = {
            i.id: qty if i.long_only else -qty for key, qty in held.items() for i in pairs[key]
        }
        if step == 1 and any(client.funding(pairs[key][1].id) for key in held):
            raise SystemExit("Funding visible before receipt")
        if step == 2:
            funding_check(client, funding, expected, account.clock_ms)
        elif funding:
            raise SystemExit("Unexpected funding payment")
        account = AccountState.from_dict(result["state"])
        final = step + 1 == state.total_steps
        if (
            result["liquidated"] is not False
            or result["finished"] is not final
            or account.status != ("finished" if final else "running")
            or account.step_index != step + 1
            or account.total_steps != state.total_steps
            or account.clock_ms != state.clock_ms + (step + 1) * HOUR
            or account.open_orders
            or len(account.positions) != len(expected)
            or {p.instrument_id: p.qty for p in account.positions} != expected
            or (not expected and account.gross_notional != 0)
        ):
            raise SystemExit("Unexpected practice state or unpaired positions")
    print(f"Spot basket finished with {len(ledger)} fills and no open positions")


if __name__ == "__main__":
    run(local_client())
