"""Run from the Starter root: python -B -m unittest test_release."""

import json
import subprocess
import sys
import unittest
from decimal import Decimal as D

import paper

H = paper.HOUR
NOW = 499999 * H + 5000
BN, HL = "binance:BTCUSDT", "hyperliquid:BTC"
SPOT = "binance:spot:BTCUSDT"


def quote(k, rate="0", u="u:btc", px="100", vol="50000000"):
    venue = k.split(":")[0]
    q = dict(
        instrument=k,
        underlying=u,
        venue=venue,
        price=px,
        price_source="datahub",
        as_of_ms=NOW - 50,
        volume_24h_usd=vol,
        volume_end_ms=NOW - 5000,
        slippage_bps="1",
        fee_bps="5" if venue == "binance" else "4.5",
        impact_bps_per_million="20",
    )
    if ":spot:" in k:
        q.update(market="spot", bid="99.99", ask="100.01", ask_size="0.08", fee_bps="10")
    else:
        q.update(
            funding_rate_predicted=rate,
            funding_predicted_ms=NOW - 50,
            next_funding_ms=NOW - 5000 + H,
        )
    return q


def snapshot(quotes, positions=()):
    return dict(
        version=1,
        now_ms=NOW,
        quotes=quotes,
        account=dict(
            equity="10000000",
            peak="10000000",
            positions=[dict(p, price_source="datahub") for p in positions],
        ),
    )


def run(s):
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-IB", str(paper.ROOT / "paper.py")],
            input=json.dumps(s).encode(),
            timeout=10,
        )
    )


class Tests(unittest.TestCase):
    def setUp(self):
        self.q = [quote(BN, "-0.01"), quote(HL, "-0.001")]
        self.sig = dict(asof_ms=NOW - 1000, rates={}, hours={})

    def test_new_process_exit(self):
        bn, hl = "binance:ZZZUSDT", "hyperliquid:ZZZ"
        q = [quote(bn, "-0.01", "u:zzz"), quote(hl, "-0.001", "u:zzz")]
        first = run(snapshot(q))["targets"]
        self.assertEqual(len(first), 2)
        a, b = [D(p["quantity"]) for p in first]
        self.assertTrue(a > 0 and a == -b and a % paper.V.Q)
        s = snapshot(q, first)
        s["now_ms"] += H
        for x in s["quotes"]:
            x["as_of_ms"] += H
            del x["funding_rate_predicted"]
        self.assertEqual(run(s)["targets"], [])

    def test_no_unknown_rate_or_unmatched_due(self):
        for field, bad in [
            ("funding_predicted_ms", NOW),
            ("next_funding_ms", NOW - 5000 + 2 * H),
            ("funding_rate_predicted", None),
            ("underlying", "u:other"),
            ("close_only", True),
            ("as_of_ms", NOW - 60001),
        ]:
            s = snapshot([dict(self.q[0], **{field: bad}), self.q[1]])
            self.assertEqual(paper.decide(s, self.sig)["targets"], [])

    def test_same_pair_core_not_event(self):
        old = [dict(instrument=k, quantity=v) for k, v in [(BN, "2.000000"), (HL, "-2")]]
        s = snapshot(self.q, old)
        t = paper.decide(s, self.sig)["targets"]
        self.assertEqual([D(p["quantity"]) for p in t], [2, -2])
        self.sig["splits"] = {"u:btc": NOW + H}
        self.assertEqual(paper.decide(s, self.sig)["targets"], [])

    def test_missing_and_reduce_only(self):
        held = paper.decide(snapshot(self.q), self.sig)["targets"]
        held.append(dict(instrument="binance:ETHUSDT", quantity="1", underlying="u:eth"))
        s = snapshot(self.q, held)
        with self.assertRaises(ValueError):
            paper.decide(s, self.sig)
        s["reduce_only_required"] = True
        r = paper.decide(s, self.sig)
        self.assertTrue(r["reduce_only"])
        self.assertEqual({p["instrument"]: p["quantity"] for p in r["targets"]}, {BN: "0", HL: "0"})

    def test_spot_capacity_and_expired_history(self):
        s = snapshot([quote(BN, "0.001"), quote(SPOT)])
        self.sig.update(hours={BN: 8}, rates={BN: ["0.003"] * 3})
        t = paper.decide(s, self.sig)["targets"]
        a, b = [D(p["quantity"]) for p in t]
        self.assertTrue(a == -b and 0 < b <= D(".04"))
        self.sig["asof_ms"] -= 36 * 24 * H
        self.assertFalse(paper.decide(s, self.sig)["targets"])

    def test_thin_spot_migration(self):
        thin = quote(SPOT, vol="1000000")
        perp = quote(BN, "0.001")
        self.sig.update(hours={BN: 8}, rates={BN: ["0.003"] * 3})
        self.assertFalse(paper.decide(snapshot([perp, thin]), self.sig)["targets"])
        old = [dict(instrument=BN, quantity="-10000"), dict(instrument=SPOT, quantity="10000")]
        t = paper.decide(snapshot([perp, thin], old), self.sig)["targets"]
        got = {p["instrument"]: D(p["quantity"]) for p in t}
        self.assertTrue(D(-10000) < got[BN] < 0 < got[SPOT] < D(10000))
        self.assertEqual(got[BN], -got[SPOT])
        s = snapshot([perp, thin], old + [dict(instrument="binance:ETHUSDT", quantity="1", underlying="u:eth")])
        s["reduce_only_required"] = True
        r = paper.decide(s, self.sig)
        self.assertTrue(r["reduce_only"])
        self.assertEqual({p["instrument"]: p["quantity"] for p in r["targets"]}, {BN: "0", SPOT: "0"})

    def test_double_short(self):
        q = [
            quote("binance:" + k.upper() + "USDT", "0.002", "u:" + k + "-us")
            for k in ("soxl", "soxs")
        ]
        self.sig["rates"] = {p["instrument"]: ["0.006"] * 3 for p in q}
        t = paper.decide(snapshot(q), self.sig)["targets"]
        self.assertEqual(len(t), 2)
        self.assertTrue(all(D(p["quantity"]) < 0 for p in t))

    def test_post_cost_limits(self):
        book = {q["instrument"]: q for q in self.q + [quote(SPOT)]}
        eq = D("10000")
        for target in ({BN: D(100)}, {BN: D(-150), HL: D(150)}, {BN: D(-100), SPOT: D(100)}):
            with self.assertRaises(ValueError):
                paper.preflight(
                    target, target | {BN: target[BN] + D(".01").copy_sign(target[BN])}, book, eq, eq
                )
        with self.assertRaises(ValueError):
            paper.preflight({}, {BN: D(100)}, book, eq, eq)

    def test_stale_quote_and_duplicate(self):
        with self.assertRaises(ValueError):
            paper.decide(snapshot(self.q + self.q), self.sig)
        s = snapshot(self.q)
        s["account"]["equity"] = "9740000"
        self.assertEqual(paper.decide(s, self.sig)["targets"], [])

    def test_exit_suppresses_new_spot(self):
        old = paper.decide(snapshot(self.q), self.sig)["targets"]
        perp = "binance:ETHUSDT"
        q = self.q + [quote(perp, "0.002", "u:eth"), quote("binance:spot:ETHUSDT", u="u:eth")]
        self.sig.update(hours={perp: 8}, rates={perp: ["0.006"] * 3})
        self.assertTrue(paper.decide(snapshot(q[2:]), self.sig)["targets"])
        self.assertFalse(paper.decide(snapshot(q, old), self.sig)["targets"])

    def test_proxy_must_match(self):
        ref = quote(BN, "0.001")
        proxy = dict(
            ref,
            instrument="ibkr:usequity:123",
            venue="ibkr",
            mapped_instrument=BN,
            price_source="proxy",
        )
        self.assertTrue(paper.usable(proxy, {BN: ref}, NOW))
        self.assertFalse(paper.usable(dict(proxy, price="101"), {BN: ref}, NOW))

    def test_platform_precision_account(self):
        s = snapshot(self.q)
        s["account"]["equity"] = "9999928.3338815370201021160762813051496909755281487619"
        s["account"]["peak"] = "10000000.0000000000000000000000000000000000000000000001"
        self.assertEqual(len(paper.decide(s, self.sig)["targets"]), 2)

    def test_no_inferred_inverse_ticker(self):
        q = [quote("binance:" + k.upper() + "USDT", "0.002", "u:" + k) for k in ("soxl", "soxs")]
        self.sig["rates"] = {p["instrument"]: ["0.006"] * 3 for p in q}
        self.assertEqual(paper.decide(snapshot(q), self.sig)["targets"], [])
