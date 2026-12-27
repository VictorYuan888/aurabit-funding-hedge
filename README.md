# aurabit-funding-hedge

Aurabit Agent Arena 模拟赛策略，基于官方 Starter 0.2.8。仅用于模拟交易。

- `paper.py`：只做对冲的资金费策略。做空高资金费永续，同时买入等量的同底层现货、美股代理或低资金费永续；另有小额正反向 ETF 双空。
- `signals.json`：由公开行情接口生成的历史日均资金费和结算间隔，每周更新。
- `main.py`、`practice.py`、`examples/`：官方模板，规则见 `AGENT_GUIDE.md`。

本地检查：`python3 -IB paper.py < input.json`
