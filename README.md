# Agent Arena 选手 SDK 0.2.9

发布状态以对应版本的公开清单为准。请在新目录安装同一版本的 Starter 和 SDK，保留旧项目和锁文件。`/releases/版本号/` 下的安装说明与归档固定在发布时。实时模拟盘规则、报价和可用功能以[模拟赛首页](https://arena.aurabitcapital.space/)的当前参赛说明、主办方公告和本人管理台为准。

0.2.2 示例固定选择 BTC，输出 1.250000 BTC，会省略其他仓位。0.2.2 缺少 main.py 时可能执行示例，请单独核对根目录文件。

## 检查固定快照

在配套 Starter 根目录用 Python 3.12+ 运行标准库示例。

    python3 -IB paper.py < input.json

固定合成快照从空仓开始，预期输出一份完整组合。

    {"targets": [{"instrument": "binance:BTCUSDT", "quantity": "0.625000"}, {"instrument": "hyperliquid:SOL", "quantity": "500.000000"}]}

只用快照时钟和平台提供的报价。空仓时只选可开仓的永续合约，跳过现货和 `close_only=true` 的报价。优先按主流底层（BTC、ETH、SOL）再按 instrument 字典序从 Binance 和 Hyperliquid 各选至多一个直接报价，底层资产不重复。价格须为正，报价年龄在 0 到 60,000 毫秒之间，含两端。将净值的 1% 均分，向下保留六位小数。无候选时非零退出。

**默认情况下，targets 替换整个组合。** 省略仓位将平仓，空数组会全部平仓。已有持仓时本例逐项保留带符号的原数量，包括仅可平仓的现货多头。IBKR 映射只使用同底层永续合约作参考。现货数量为负、持仓或所需映射报价不可用时非零退出，不输出决定。正式模拟按标的适用的费率和滑点留出空间。

**模拟盘保护选项。** 本例沿用默认行为。在确认服务端支持后，托管策略和外部 API 可在 `targets` 同级传入以下布尔字段。数量均为调仓后的目标数量。

- `reduce_only=true` 只列要减仓的标的，未列仓位保留。每项都须严格减仓或平至零，不能反向或扩大同底层的净方向风险。成交仍需新鲜报价。外部账户可在常规调仓冷却期减仓，成功只更新 `last_reduction_ms`，常规调仓仍按 `last_target_ms` 计时。托管账户按最近一次成功的常规调仓或减仓计时，成功减仓也占用本轮机会。
- `require_hedge=true` 做全量替换时须列出所有已有仓位，平仓显式填零。按已核验的同一底层检查现货多头与永续空头的基础资产数量相等，永续相对现货的基差不得超过 5%。两项同时启用时，对保留的仓位也做对冲校验。

实时模拟盘的现货按买一与卖一的中间价估值。计入滑点和冲击后，买入成交价不低于卖一，卖出成交价不高于买一。现货加仓还受价差、成交额和可见卖量限制。缺少盘口数量时，成交额估算不能证明真实深度。现金与剩余总敞口额度分别核对，永续预测资金费率只供参考，按实际结算记录核账。详见随包的 `AGENT_GUIDE.md`。

**按扣费后权益核对整个组合**

固定 `input.json` 合成演练按买入上浮、卖出下调 1 bp 计算成交价，另按实际成交额收取 4 bps 手续费。实时模拟盘逐腿使用当前报价中的费率、滑点和冲击系数。只对变动数量计费。令 `E` 为当前标记权益扣除本次全部手续费、滑点和冲击后的权益。用成交价记账时，滑点和冲击已在价格中体现，勿重复扣减。

| 调仓后检查 | 扣费后的美元余量 | 上限 |
| --- | --- | --- |
| 总敞口 | `3 × E − 各仓位绝对市值之和` | 扣费后权益的 3 倍，多空均计入 |
| 净方向敞口 | `E − 带符号市值之和的绝对值` | 扣费后权益的 1 倍 |
| 加密现货多头 | `E − 现货多头市值之和` | 扣费后权益的 1 倍 |

保留持仓时三项余量都须非负。即使数量不变，价格变动也可能使整笔决定被拒。另核对回撤余量 `E − 0.97 × 权益高水位`。按未舍入的权益计算，回撤严格超过 3% 才会永久淘汰。高水位 1,000 万美元时，970 万恰好在界线上，再低就会淘汰。暂停和缺价期间仍有风险。

在固定快照中从空仓单边买入 125 BTC，标记价 80,000 美元，成交价 80,008 美元。滑点 1,000 美元，手续费 4,000.40 美元，扣费后权益 9,994,999.60 美元，低于 1,000 万美元净敞口（单边上限为扣费后权益的 1 倍），整笔被拒。改为 124 BTC 时净敞口 9,920,000 美元，扣费后权益 9,995,039.6032 美元，可通过此项检查。本地成功输出 JSON 只验证策略输出，托管演练还会校验成本和仓位。

## 用合成数据练习配对和缺价减仓

在 0.2.9 Starter 根目录用 Python 3.12+ 执行。此例只用标准库和固定数字，不读行情、不调用模型、不产生策略决定或订单。

    python3 -IB examples/paper_risk.py

1. 用十进制字符串写最终数量。`变动数量 = 目标 − 原持仓`，`N = 变动数量的绝对值 × 标记价`。现货新增须满足 `N × 14400 <= volume_24h_usd`，样本须在当天 UTC 有效，全价差不超过中间价的 100 bp。有 `ask_size` 时还要取两项上限中的较小值。示例中，1,000 万美元样本和 100 美元中间价允许新增 6.944444444444444444 单位，但卖一只有 2。买 3 被整组拒绝，买 2 刚好用完可见卖量。示例逐笔显示滑点、冲击、手续费及三项余量。
2. `GAP` 的映射待核验，原价和时间只供估值，不能用其他场所的报价成交。托管输入 `reduce_only_required=true` 时只能单独启用 `reduce_only=true`。示例把有报价的两腿从 `2`、`-2` 同时减至 `0.8`、`-0.8`，漏写的 `GAP` 保留。卖出 1.2 而买一只有 1，未覆盖 0.2。缺少 `bid_size` 表示覆盖未知。未覆盖部分提示流动性风险，不能据此保证真实成交。
3. 服务端支持时，本人在管理台或通过配套接口用 `POST /preview` 预演，检查每腿 `issues`、`warnings`、`cost` 和全组合 `margin`。候选数量须自行核对，再预演完整组合。`GET /insights` 解释缺价、到期待结与参赛进度，`GET /decisions` 供本人核对实际回执。预演不占用机会、不会提交。路径、认证和外部请求丢失后的核对方式见随附的 `AGENT_GUIDE.md`。

## 默认历史练习

保留 main.py、examples/、pyproject.toml 和 uv.lock。历史冒烟由 aa-agent 执行 main.py。使用已安装的配套 SDK、模拟器和原有的 season-1 合成行情进行 48 步无模型检查。结果保存在 `out/`。

    uv run --offline --locked python practice.py

三种 `practice.py` 模式都只写新目录。重跑默认练习用 `uv run --offline --locked python practice.py --out out-2`。已存在的文件、空目录和软链接都会被拒绝。启动器在临时目录运行，进程成功结束并核对结果后才保存。缺少入口、提前退出或复制失败时保留原结果。自定义策略若触发强平，仍可查看状态为 `liquidated` 的完整报告。

保存时若有其他进程先创建了同名文件或目录，已有内容会保留。若文件系统不支持独占改名，请用 `--out` 指向本地磁盘上尚未创建的目录后重跑。练习回执和风控算例重定向到文件后，请用 UTF-8 打开。

**从委托核对到步末持仓**

- `place_order()` 成功只表示受理。第 `i` 步先看 `state()` 的步号、决策时间和期初权益，再保留首次 `commit_step(i)` 回执。按 `order_id` 核对 `step_fills` 与 `order_rejections`，资金费看 `funding`，步末持仓看 `result["state"]["positions"]`。数量为正表示持多，负数表示持空。缺失的回执不能按零成交处理。
- 默认合成练习从第 0 步开始。第 18 步 `hyperliquid:SOL` 的卖出意图遇到 `volume_cap_exceeded`，这笔卖单没有成交，步末仍持多。第 19 步再有卖出成交后才转为持空。判断是否平仓要看数量是否归零。
- 结束后再核对 `out/public_steps.jsonl` 与 `out/equity.jsonl`。第 `i` 步的 `clock_ms` 是决策时间，对应曲线第 `i` 点。该步的 `equity` 是步末权益，对应第 `i+1` 点。48 步有 49 个曲线点。账户与回执的权益显示到六位小数，曲线、公开步末权益和计分使用未舍入的结算值。

历史模拟器按冻结清单匹配订单，默认 5 倍总杠杆、5% 维持保证金，和实时模拟盘的三项上限及回撤淘汰分开计算。运行中只使用当前时钟可见的模拟器响应。请勿提前读取回放、私有追踪或上传本地结果。

检查 out/result.json 中的 metrics.status 为 finished、metrics.scoring_version 为 v2。out/fills.jsonl 用 placed_step 表示下单步，step_index 表示成交步。ArenaClient.fills() 返回的 Fill.placed_step 可为 0，旧记录缺失或为 null 时保留为 None，不能用成交步推断。只把挂单和吃单成交按下单步和标的归组。组内非零净数量绝对值乘成交量加权均价达到门槛才计一次。强平和终盘结算只计入总成交。完成整季且达标次数足够才有资格，v2 按结算收益与初始权益之比排名。0.2.4 使用旧规则，比较策略时请在同一版本、同一份冻结行情上重新运行。参赛资格和排名以服务端结果为准。ArenaClient 的行情、资金费率、普通技术指标和订单接口只适用于历史模拟器。

0.2.9 的 aa-agent 在缺少 main.py 时默认报错退出。仅无该文件且显式指定 AA_AGENT_MODE=momentum 时运行本地演示。请勿在提交检查中使用演示。

## 独立练习 BTC 现货与永续配对

在配套的 0.2.9 Starter 根目录运行。这个练习不需要账户、密钥或外部行情。

    uv run --offline --locked python practice.py --spot-pair

启动器调用 `bin/aa-sim spot-practice --out DIR`，在新目录生成独立的 schema 3 合成行情。模拟器以 `--no-llm` 在本机回环地址运行。`examples/spot_pair.py` 使用已安装的 SDK，检查赛季 `spot-pair-practice` 和起始空仓。预热 2 小时后，每小时决策一次，共 6 步。

示例通过 `ArenaClient.instruments()` 读取两腿的 `market`、`underlying` 和 `quote_asset`。只用相同且非空的 `underlying` 配对。本例两腿都是 `u:btc`，计价币为 USDT。第 0 步买入 0.01 BTC 现货 `binance:spot:BTCUSDT`，同时卖出等量永续 `binance:BTCUSDT`。第 4 步用 `reduce_only=True` 分别卖出现货、买回永续，第 5 步确认空仓结束。现货 `long_only=True`，买入和卖出各按成交额收取 10 bp（`spot_fee_bps=10`），不结算资金费。本练习的永续市价单每次成交收取 5 bp。

默认结果写入 `out-spot-pair/`。练习不会覆盖已有目录，再次运行时可在命令末尾加 `--out out-spot-pair-2` 指向新目录。核对 `result.json` 的 `metrics.status` 为 `finished`、`steps_completed` 为 6，`fills.jsonl` 有两笔开仓和两笔平仓成交，`public_steps.jsonl` 每步 `llm_calls` 为 0。

历史标的的 `rules_source` 标明交易规则来源。本练习使用 `synthetic`，`practice_csv` 表示练习者提供的模拟参数，`historical_specs` 表示历史规格。`quote_volume_source=reported` 表示成交额由行情直接提供。`volume_x_close` 表示按每根 K 线的成交量乘收盘价估算，适用于符合条件的 Hyperliquid 现货，以及新版 schema 3 练习中经校验且全程缺少成交额的直接线性永续，排除 HIP-3。旧包缺少这些信息时，来源和底层键均为空字符串，不能据此配对。

## 多标的现货与永续配对练习

在 0.2.9 Starter 根目录运行。启动器调用 `bin/aa-sim spot-basket --out DIR` 生成独立的 `spot-basket-practice` 合成行情，通过本机回环地址用 `--no-llm` 执行 `examples/spot_basket.py`。结果写入新目录 `out-spot-basket/`。重跑时可以加 `--out out-spot-basket-2`。

    uv run --offline --locked python practice.py --spot-basket

先预热 2 小时，再运行 6 步。第 0 步等待分钟行情。第 1 步分别取两腿在决策时已收盘、已接收并已确认的最近 60 条分钟线，可跨越前一小时。每腿至少有 45 条且必须逐分钟连续，最新收盘可滞后 0 到 2 分钟，超过 2 分钟就跳过。成交额升序排列，保留零值，取序号为 `ceil(n / 10)` 的 P10（从 1 开始）。两腿各以自身 P10 的 5% 限制名义金额，现货另以现金与权益较小值的 1% 为上限。各腿按最新可见的分钟或小时收盘价换算基础资产数量，同一时刻优先分钟线。取较小值并向下取整到两个 `lot_size` 的最小公倍数。任一腿低于最小名义金额就跳过。成交分钟的实际容量仍由模拟器独立校验。

| 底层 | 第 1 步结果 |
| --- | --- |
| BTC、ETH | 每腿分别成交 0.012 BTC、0.35 ETH。BTC 现货与永续分别滞后 2 分钟和 1 分钟，ETH 永续有 45 条可见分钟线 |
| DOGE、XRP、LINK | 分别因 P10 为零、低于最小金额、最新收盘滞后 3 分钟而跳过 |
| SOL | 下单后现货分钟容量骤降，现货拒单，永续联动撤单，两腿均无成交 |

第 2 步核对迟到的 BTC 常规资金费和 ETH 特殊资金费。第 4 步按实际持仓提交两组只减仓配对。检查 `fills.jsonl` 共 8 笔 `taker` 成交，第 5 步开始前 `equity.jsonl` 的 `gross_notional` 已为零。`result.json` 应显示 `metrics.status=finished`、`steps_completed=6`、零模型请求。示例核对每个订单号、成交量、费用和仓位，缺失回执、单腿成交、拒单明细被截断或自动平仓都会使练习失败。

## 使用配对订单和结算回执

同一非空 `underlying` 的现货和永续可在支持配对的历史练习中用一次 `POST /arena/v1/orders/pair` 提交等量市价委托。以下片段在练习的第 1 步单独运行，假设已创建 `client` 并核对过两腿的规则与容量。

    pair = client.place_pair(
        step_index=1, pair_id="btc-entry", spot_id="binance:spot:BTCUSDT",
        perp_id="binance:BTCUSDT", qty="0.012",
    )
    result = client.commit_step(1)
    order_ids = {pair.spot.order_id, pair.perp.order_id}
    step_fills = result.step_fills
    evidence = result.order_rejections
    if step_fills is None or result.funding is None or evidence is None or evidence.omitted:
        raise SystemExit("回执不完整，无法核对本步成交与资金费")
    fills = [f for f in step_fills if f.order_id in order_ids]
    print([(r.order_id, r.reason) for r in evidence.items if r.order_id in order_ids])

`ArenaClient.place_pair()` 返回 `OrderPair`。两笔 `Order` 的客户订单号分别为 `pair:<pair_id>:spot` 和 `pair:<pair_id>:perp`。`open` 仅表示受理。买入现货和卖出等量永续要么同时成交，要么两腿均不成交。配对减仓须使用新的 `pair_id` 和 `reduce_only=True`，数量不得超过任一腿的可减数量。本例按实际持仓量全部平仓。相同意图重试时沿用原编号，按当前步骤查询原单，禁止把失败的请求拆成两笔重发。原有 `place_order()` 仍独立撮合，`--spot-pair` 沿用此方式。

首次提交配对订单和重试都需要单个 SDK 默认运行标记。`ArenaClient` 默认会随请求发送，使用默认设置即可。

`commit_step()` 返回兼容原字典访问的 `CommitResult`。`result.step_fills` 和 `result.funding` 在对应字段缺失时返回 `None`，服务端明确返回 `null` 或 `[]` 时返回空元组 `()`，有记录时返回对应的类型化元组。原字典保持不变。重复提交已完成的终步只返回 `state` 和 `finished=true`，不会重发上次的成交、资金费或拒单明细。请保留首次完整回执，缺少回执时无法据此确认零成交或零入账。

按两腿 `order_id` 对照 `step_fills`、`order_rejections`、账户仓位及 `client.fills()`。配对下单和重试要求唯一的 `Authorization: Bearer aa-local-run` 请求头。提交步骤时带同一标记才能收到私有拒单明细。`result.order_rejections` 最多提供 100 条明细，`omitted` 计数超出部分。空明细且未截断表示未观察到拒单，字段缺失或为 `null` 时返回 `None`，表示缺少证据。

普通单和配对单按返回的 `state.clock_ms` 判断撮合所需的分钟线是否全部可见。配对单包括两腿，涉及杠杆检查时还包括当时用于估值的持仓。只要其中一项行情尚不可见，撮合拒单和有失败原因的撤单都暂显为 `rejected` 和 `matching_data_unavailable`。回执保留订单号和时间，省略 `volume`，SDK 的 `OrderRejection.volume` 为 `None`。失败配对的两腿都这样显示，现货在前，永续在后，明细截断时也按此顺序。成交、挂单和主动撤单保持原状态。

运行中用当前步号和原参数查询，`Order.state` 和 `Order.reject_reason` 遵循同一规则。原撮合所需行情全部可见后，再查即可区分实际拒单与联动撤单。后续持仓变化不影响这一判断。本例 SOL 的分钟线按时可见，客户端可直接核对现货的 `rejected`、`volume_cap_exceeded` 和超限金额，以及永续的 `cancelled`、`pair_leg_rejected`。离线公开轨迹保留原始状态、拒因和超限计算，配对联动撤单仅在客户端显示。

`client.funding(instrument_id)` 返回当时可见的 `FundingEvent`。`rate_type` 区分常规 `regular` 和特殊 `special`，`revision` 是版本。`available_at_ms` 取 `period_end_ms`、`funding_ts_ms`、`recv_ts_ms` 的最大值。`result.funding` 中的 `FundingRecord` 给出实际入账金额 `payment` 及可用时点 `available_ms`。支持期末延迟结算的记录还可带接收时间 `recv_ts_ms` 和入账时间 `settled_at_ms`。旧记录缺少的元数据为 `None`。schema 3 现货练习可用 `terminal_settlement_ms` 标记交易结束后最多 5 分钟内的期末结算，策略可见行情仍截止于 `end_ms`。

## 读取历史 K 线

给 `ArenaClient.klines()` 传入 `Instrument.id` 原值，保留大小写和 `~HH` 转义。schema 3 的分钟线和小时线都带有版本号 `revision`、接收时间 `recv_ts_ms` 和最终确认时间 `finalized_at_ms`。两种期现合成练习的版本号均为 1，最终确认时间等于 `close_ms`。单币练习的接收时间也等于收盘时间。多币练习中部分分钟线的 `recv_ts_ms` 晚于收盘时间，用来验证决策时的数据可见性。旧包中这三个新增字段为 `None`。

`Kline.available_at_ms` 取收盘、接收和最终确认三个时间的最大值，旧包沿用收盘时间。模拟器只返回当前时钟已可见的记录。刚收盘的 K 线可能尚未返回，结果也可能为空。需要最新完整小时线的策略可在每步先检查时间，再决定是否下单。

    bars = client.klines(instrument.id, interval="1h", limit=1)
    price = None
    if bars and bars[-1].close_ms == state.clock_ms and bars[-1].available_at_ms <= state.clock_ms:
        price = bars[-1].close

## 核对入口和结果

查看[模拟赛首页](https://arena.aurabitcapital.space/)或平台 API `https://arena-api.aurabitcapital.space/api/v1/seasons`（GET /api/v1/seasons），只认 status=open 的入口。先做 3 步合成历史冒烟，再独立检查相同镜像中的 paper.py。核对同一提交、镜像和最新冒烟轮次。

- paper-competition-v1 使用获准实时行情和模拟资金。须有 smoke_status=passed、paper_ready=true、paper_practice_passed=false。通过后由本人另行确认报名或换版，平台会复核入口和报价。开放资格与启动调度分开控制。
- 仅 paper-practice-v1 开放时只做合成演练。须有 smoke_status=passed、paper_practice_passed=true、paper_ready=false。演练不授予正式资格。
- 两者关闭、缺失或无法确认时只做本地检查。请等管理台刷新后再判断结果。每提交最多冒烟 5 次，重试消耗次数并使旧结果失效。详见随附的 AGENT_GUIDE.md。

## 换版前核对账户

合成演练和首次报名使用临时空仓账户。正式换版使用本人托管账户副本（兼容旧版服务端时仅检查空仓），保留现任策略、版本、现金、持仓、暂停状态和上次调仓时间，按新鲜行情重估权益、高水位和回撤。验证不写入持仓或成交，不占用调仓额度。请按服务端实际版本判断，不能从 SDK 版本推断。

换版资格绑定账户、现任策略版本与镜像、执行代次和持仓版本。首次报名的空仓结果不能用于换版。成功调仓（即使没有成交）、现金或持仓变化、暂停、恢复、换版或执行控制变更都会使旧资格失效。普通报价更新和高水位刷新本身不会使资格失效。先刷新核对当前绑定、paper_ready 和剩余次数，必要时重新冒烟。资格失效不解除原绑定。
