# Hosted funding hedge | Starter 0.2.9

`main.py` is the unchanged official historical smoke example. `paper.py` is the
competition entrypoint. Never use the example's synthetic PnL to describe this
strategy. No network, credentials, model or writable state are required.

Run `python -IB paper.py < input.json` for the official synthetic contract and
`python -B -m unittest test_release` for the actual decision paths. With the
matching simulator and practice data installed locally, use
`uv run --offline --locked python practice.py` and `--spot-pair` or `--spot-basket`.

Core gross target 1.30x, combined target 1.70x. Check post-cost total absolute
exposure against 3x equity and absolute net and crypto spot against 1x each.
Stop new entries at 1.5% drawdown, halve at 2.2%, target flat at 2.6%.
Orders can fail; a target is not a guaranteed fill or drawdown bound.

Core uses current forecast and the bundled historical funding averages, with
cost-aware staged orders and exact platform underlying IDs. The explicitly
listed inverse ETF pairs are equal-dollar double shorts, not guaranteed neutral.
Ordinary pairs have equal quantities. Crypto spot legs are treated as an
availability risk as well as a carry source: new spot/perpetual entries require
at least $2 million of reported 24-hour spot dollar volume, existing thinner
spot pairs are reduced gradually, and supported reduce-only decisions close them
rather than leaving the whole book frozen. Settlement trades require fresh
forecasts on both venues for the same upcoming hour. The two books use distinct
quantity precision: whole micro-units for core, finer non-micro quantities for
events.
An event pair is closed on the next successful decision; while exiting, no
new spot buys are requested. Test exact position precision round-trip before
activation; do not migrate arbitrary existing positions into this strategy.

`signals.json` is a frozen 2026-12-27 13:56:13 UTC snapshot. After 8 days
live rates drive the ordinary exit test; after 35 days new core builds stop.
The sandbox cannot refresh this file or discover future splits. The built-in
calendar only includes SOXX, BITO and SNDK in November 2026. Check announcements
and update exact IDs and UTC dates before each release; requalify any changes.
When necessary quotes are missing the process fails closed unless the host
requests a supported explicit paired reduction. An outage can delay exits.
