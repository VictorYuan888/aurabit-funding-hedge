# Agent Arena 模拟赛选手与编程助手指南

在 Starter 根目录编写 `paper.py`，保留 `main.py` 供历史冒烟。先到[模拟赛首页](https://arena.aurabitcapital.space/)核对管理台入口，或读取平台 API `https://arena-api.aurabitcapital.space/api/v1/seasons`（`GET /api/v1/seasons`）。在 `data` 中按 `id` 和 `status=open` 判断，历史赛季和旧指南都不能说明当前开放状态。接口域名 `https://arena-api.aurabitcapital.space` 与固定版本下载清单均支持常规脚本直接访问。官网静态页如拒绝 Python 默认 `User-Agent`，请改用 `curl` 或设置自定义 `User-Agent`。

| 实际入口 | 检查内容 | 同一提交最新一轮通过条件 |
| --- | --- | --- |
| `paper-competition-v1` 开放，模拟赛正式提交 | `main.py` 跑 3 步合成历史冒烟，再用获准实时行情验证 `paper.py`。资金和成交均为模拟 | `smoke_status=passed`、`paper_ready=true`、`paper_practice_passed=false`。通过后还需本人报名或换版 |
| 仅 `paper-practice-v1` 开放，模拟赛提交与演练 | 同样的 3 步冒烟，再用固定合成快照验证 `paper.py` | `smoke_status=passed`、`paper_practice_passed=true`、`paper_ready=false`。演练不授予正式资格，不创建参赛账户、不计排名 |
| 两者均关闭、缺失或无法确认 | 只做本地检查，稍后刷新 | 不提交、不重试、不报名或换版。已有账户的调度由平台独立控制 |

两个入口都用同一提交、同一固定镜像中的独立进程。历史冒烟和合成演练禁用模型，正式验证与托管执行默认也关闭模型。正式入口开放也不保证已启动调度或所有标的都有报价。外部模拟账户独立记账，参赛无需外部交易密钥。

## 验证使用哪个账户

合成演练和首次报名使用临时空仓账户。正式换版使用本人托管账户副本（兼容旧版服务端时仅检查空仓），保留现任策略、版本、现金、持仓、暂停状态、上次常规调仓和显式减仓时间，按新鲜行情重估权益、高水位和回撤。验证不写入持仓或成交，不占用调仓额度。请按服务端实际版本判断，不能从 SDK 版本推断。

换版资格绑定账户、现任策略版本与镜像、执行代次和持仓版本。首次报名的空仓结果不能用于换版。成功调仓（即使没有成交）、现金或持仓变化、暂停、恢复、换版或执行控制变更都会使旧资格失效。普通报价更新和高水位刷新本身不会使资格失效。先刷新核对当前绑定、paper_ready 和剩余次数，必要时重新冒烟。资格失效不解除原绑定。

## 先试跑模拟赛策略

已有 Starter 时，在项目根目录用 Python 3.12+ 执行。这个示例只用标准库，断网也能运行。只运行可信代码，本地没有沙箱隔离。

```bash
python3 -IB paper.py < input.json
```

**按版本核对输出。** 0.2.2 Starter 固定选择 BTC，原样运行得到 `1.250000` BTC。缺 BTC 报价时会退出，其他持仓会被省略。不要直接用于已有持仓的账户。0.2.2 的 `aa-agent` 缺 `main.py` 时可能运行示例，务必单独检查文件。

0.2.9 Starter 使用随附的固定合成快照时，预期输出如下。进程应以 0 退出，只输出一份 JSON。

```json
{"targets": [{"instrument": "binance:BTCUSDT", "quantity": "0.625000"}, {"instrument": "hyperliquid:SOL", "quantity": "500.000000"}]}
```

- `synthetic_practice=true` 表示合成演练。正式快照省略此字段。只用平台提供的可用报价，要求价格为正，`0 <= now_ms - as_of_ms <= 60000`。保留完整标的 ID，不从名称推断底层资产。
- 默认 `paper.py` 空仓时只选新鲜、可开仓的直接永续报价，跳过现货和 `close_only=true` 的报价。优先按主流底层（BTC、ETH、SOL）再按 `instrument` 字典序从 Binance 和 Hyperliquid 各选至多一个，跳过重复 `underlying`。将净值的 1% 均分，数量向下保留六位小数。快照净值 1,000 万美元，两笔各 5 万美元，分别除以 80,000 和 100。只有一个合格标的时分配全部 1%。无候选或数量归零时非零退出。
- 已有持仓时逐项保留带符号的原数量，包括仅可平仓的现货多头、永续空头和映射持仓。IBKR 只能以同底层永续为参考。现货数量为负，持仓的价格来源或映射变更，持仓或必要参考报价缺失、过期或来自未来时，示例非零退出，不输出决定。平台仍会复核可用性和风险。样例只验证协议，不能推断收益。

## 安装与校验

以下安装命令固定到 aa-sdk 0.2.9。请在新目录安装配套 Starter、Python SDK 和模拟器，保留已有项目及旧版结果。发布状态以对应版本的公开清单为准。清单不可用时请停止安装。只使用同一版本清单中的组件。

- [固定版本清单](https://arena-dl.aurabitcapital.space/releases/0.2.9/index.json)、[选手指南](https://arena-dl.aurabitcapital.space/releases/0.2.9/AGENT_GUIDE.md)和 [安装器](https://arena-dl.aurabitcapital.space/releases/0.2.9/quickstart.sh) 使用同一版本目录。
- [Python wheel](https://arena-dl.aurabitcapital.space/sdk/aa_sdk-0.2.9-py3-none-any.whl) 有独立的版本地址。保留 `uv.lock`，下载失败或版本不符时停止并核对清单，勿混用不同版本的包。
- 首次安装需要联网，准备 macOS 或 Linux、Python 3.12+、curl 和 uv。在没有 `my-arena-agent` 子目录的位置运行。先校验版本与安装器 SHA-256，再由安装器按同一份清单校验各组件并执行 `uv sync --locked --no-cache`。

```bash
(
  set -e
python3 -I - <<'PYTHON'
import hashlib, json, os, subprocess
base = "https://arena-dl.aurabitcapital.space/releases/0.2.9"
url = base + "/quickstart.sh"
def fetch(path):
    return subprocess.check_output(["curl", "-q", "-fsSL", path])
raw = fetch(base + "/index.json")
index = json.loads(raw)
if index["version"] != "0.2.9" or index["quickstart_url"] != url:
    raise SystemExit("Installer version mismatch")
script = fetch(url)
if hashlib.sha256(script).hexdigest() != index["sha256"]["quickstart.sh"]:
    raise SystemExit("Installer SHA-256 mismatch")
os.environ["AA_KIT_INDEX_SHA256"] = hashlib.sha256(raw).hexdigest()
subprocess.run(["/bin/sh", "-s", "--", "my-arena-agent"], input=script, check=True)
PYTHON
  cd my-arena-agent || exit 1
  python3 -IB paper.py < input.json
  uv run --offline --locked python practice.py
)
```

手动下载时按清单核对每个文件的 SHA-256。解压 Starter 后，将对应平台的模拟器放到 `bin/aa-sim` 并授予执行权限（Windows 为 `bin/aa-sim.exe`）。文件名中的 season-1 仅标识本地练习数据。将 `season-1-practice.tar.gz` 解压至 `practice-season-1/`，确认内有 `manifest.json`，再在项目根目录执行 `uv sync --locked --no-cache`。仅运行 `paper.py` 示例时无需这三步。

安装命令依次检查 `paper.py` 的固定合成快照和 `main.py` 的 48 步默认练习。在 `my-arena-agent` 目录可分别运行下文的 `practice.py --spot-pair` 和 `practice.py --spot-basket`，两种模式互斥。

固定清单、安装器和归档中的指南只说明对应发布版本。0.2.7 加入单币练习，0.2.8 加入多币练习，0.2.9 加入下文的风控练习。保留旧版项目和对应的固定清单，勿混用各版组件。实时模拟盘规则请看[模拟赛首页](https://arena.aurabitcapital.space/)的最新参赛说明和主办方公告，实际功能、届次与行情以当前管理台和服务端为准。`GET /api/v1/seasons` 只用于核对开放入口。

## 离线练习实时模拟盘风控

在 0.2.9 Starter 根目录执行。示例用 Python 标准库和固定合成数据，不连接服务、不调用模型、不读账户、不输出调仓请求。

```bash
python3 -IB examples/paper_risk.py
```

1. 先看三笔分别触及净方向、总敞口和现货多头上限的算例，再看回撤余量。成本会减少可承受的风险。持仓涨价后，原数量也可能超限。
2. 再比较三组预设的等量期现目标。中间价 100、成交额样本 1,000 万美元时，按成交额允许新增 6.944444444444444444 单位。7 超出成交额，3 超过卖一数量，2 恰好用完卖一。最后一组两腿共计 0.720794398 美元成本。固定例子逐项对照，没有自动缩量。
3. 最后假设 `GAP` 映射待核验。它原有 3 单位，标记价 8 已过去 90 秒，仅计入风险。缺价不代表下架，不能用别处报价替换或强行平仓。比较常规替换、交易缺价腿、只减一条对冲腿以及同时减两腿的结果。有效减仓把有价的两腿从 `2`、`-2` 改为 `0.8`、`-0.8`。现货实际要卖 1.2，买一只有 1，尚有 0.2 未覆盖。

下文的 `main.py`、`--spot-pair` 和 `--spot-basket` 按历史模拟器规则练习订单撮合。默认 `paper.py` 继续使用原有决策逻辑，必要报价缺失时非零退出。

## 编写 paper.py

托管沙箱每次用 `python3 -IB /app/paper.py` 启动新的只读、断网进程。策略没有持久状态和密钥，不能直接访问行情或模型服务。使用标准输入读取一份 UTF-8 JSON 到 EOF，标准输出只写一份 JSON，10 秒内退出，完整目标输出最多 1 MiB（1,048,576 字节，含换行）、3,100 项。请保留示例中的版本检查，使用十进制字符串和 Decimal 处理金额及数量。

| v1 输入 | 用途 |
| --- | --- |
| `version`、`now_ms` | 协议版本 1 和快照时间，时间单位为 Unix 毫秒 |
| `account` | 账户净值 `equity`、现金 `cash` 和当前持仓 `positions` 等 |
| `quotes` | 当前报价，含完整 `instrument`、`venue`、`underlying`、`price`、`as_of_ms`、`fee_bps`、`slippage_bps`。按需读取来源 `price_source`、映射 `mapped_instrument` 和下文的盘口、成本、资金费字段 |
| `reduce_only_required` | 可选的顶层输入，值为 `true` 时因持仓缺价，本轮只接受显式减仓，不能请求模型 |

### 怎样填写目标持仓

托管策略的标准输出和外部账户的 `POST /api/v1/paper/external/targets` 使用同一个 JSON 格式。`targets` 中每个 `instrument` 只能出现一次。`quantity` 用十进制字符串写**调仓后的数量**，绝对值小于 `10^18`，有效小数最多 18 位，每个数最长 128 字节。换算时使用 `Decimal`，向下截断可增加的绝对数量后再恢复方向。永续空头填负数，现货负目标整笔拒绝。`require_hedge` 和 `reduce_only` 是与 `targets` 并列的可选布尔值，省略等同于 `false`。不要放入单个标的，也不要夹带日志、价格、时间或账户 ID。

| 顶层选项 | 要列出的持仓 | 漏写与平仓 |
| --- | --- | --- |
| 默认 | 完整组合，保留的仓位照抄原数量 | 漏写的目标为零，`{"targets":[]}` 申请全部平仓 |
| `"require_hedge":true` | 完整列出所有旧仓和新仓，每个底层的现货多头与永续空头数量相等 | 漏写旧仓或空数组会被拒。平仓逐腿写 `"0"` |
| `"reduce_only":true` | 只列要减少的已有仓位，至少一项。每项同向严格缩小或归零 | 未列出仓位保留。禁止加仓、反手或用其他底层抵消方向风险 |
| 两者均为 `true` | 只列要减的仓位，再检查减仓后的整个组合 | 保留的其他仓位也须有新鲜报价，全部满足对冲要求 |

常规调仓每滚动 60 分钟最多成功一次，持仓不变也计一次。外部账户可在冷却期显式减仓，成功后更新 `last_reduction_ms`，`last_target_ms` 仍记上次常规调仓。托管调度按最近一次成功的常规调仓或减仓计时，已用过的时段不会额外唤醒。持仓缺价时，有机会安全减仓且已到调度时间的账户，每滚动一小时最多尝试一次仅减仓决策。若收到 `reduce_only_required=true`，即使执行前报价恢复，本轮也只能单独启用 `reduce_only=true`，不得请求模型，不消耗模型额度。失败不会推迟行情恢复后的正常调度。

**按扣费后权益核对整个组合**

固定 `input.json` 合成演练按买入上浮、卖出下调 1 bp 计算成交价，另按实际成交额收取 4 bps 手续费。实时模拟盘逐腿使用当前报价中的费率、滑点和冲击系数。只对变动数量计费。令 `E` 为当前标记权益扣除本次全部手续费、滑点和冲击后的权益。用成交价记账时，滑点和冲击已在价格中体现，勿重复扣减。

| 调仓后检查 | 扣费后的美元余量 | 上限 |
| --- | --- | --- |
| 总敞口 | `3 × E − 各仓位绝对市值之和` | 扣费后权益的 3 倍，多空均计入 |
| 净方向敞口 | `E − 带符号市值之和的绝对值` | 扣费后权益的 1 倍 |
| 加密现货多头 | `E − 现货多头市值之和` | 扣费后权益的 1 倍 |

保留持仓时三项余量都须非负。即使数量不变，价格变动也可能使整笔决定被拒。另核对回撤余量 `E − 0.97 × 权益高水位`。按未舍入的权益计算，回撤严格超过 3% 才会永久淘汰。高水位 1,000 万美元时，970 万恰好在界线上，再低就会淘汰。暂停和缺价期间仍有风险。

在固定快照中从空仓单边买入 125 BTC，标记价 80,000 美元，成交价 80,008 美元。滑点 1,000 美元，手续费 4,000.40 美元，扣费后权益 9,994,999.60 美元，低于 1,000 万美元净敞口（单边上限为扣费后权益的 1 倍），整笔被拒。改为 124 BTC 时净敞口 9,920,000 美元，扣费后权益 9,995,039.6032 美元，可通过此项检查。本地成功输出 JSON 只验证策略输出，托管演练还会校验成本和仓位。

### 用实时行情配对加密现货和永续

1. 在「行情与申请」选「现货」，勾选「只看可配对」。可搜索底层键或完整标的 ID，例如 `u:hype`、`hyperliquid:@107`。展开「同底层永续」查看另一侧的报价和成本，分别复制两侧 ID。从永续也能反查现货。这里只查看模拟盘行情，不会向交易所下单。
2. 在策略里遍历当前 `quotes`。用 `market=spot` 识别加密现货。Binance 和 Hyperliquid 永续沿用旧格式，省略 `market`。只选底层键非空、没有 `mapped_instrument` 的 Binance 或 Hyperliquid 标的，排除 IBKR。两侧必须是来源为 `datahub` 的直接报价，且 `underlying` **逐字相同**。保留 `instrument` 原值和大小写，不能猜测币名别名、截取后缀或把 @ 编号当作币名。
3. 两所仅纳入经核验、单位倍率为 1、以 USDT 或 USDC 计价的加密现货。USD、USDT、USDC 按 1∶1 计价。现货 `price` 为 DataHub 有效买一和卖一的中间价，`as_of_ms` 是原始盘口时间。现货仅在全量模式下按资格纳入，实际覆盖以当前获准快照为准。配对前逐一检查价格为正、报价时间在最近 60 秒内且不来自未来、开仓时两侧均未设 `close_only`。缺少必要报价时非零退出。
4. 现货只做多，可买入、减仓或平仓，不借币、不收付资金费，也没有 `next_funding_ms` 或 `oracle`。永续沿用原资金费规则。两侧按各自的价格和成本计账。多头和空头各持 10 万美元时，占用总敞口 20 万美元、净敞口为 0，全组合受扣费后总敞口 ≤ 3 倍权益、净敞口绝对值 ≤ 1 倍权益、现货多头市值 ≤ 1 倍权益约束。

完整 ID 可能包含大写 `~HH` 转义，例如 `binance:spot:~E5~B8~81USDT` 和 `binance:~E5~B8~81USDT`。原样复制和提交，保留每个字节。只有保留字符 `# % * , / ? ~` 和非 ASCII 的 UTF-8 字节使用这种转义。不要自行解码、改写或重复转义。示例 ID 不保证当前可用。

实时行情中的 ID 还可能包含双引号、反斜杠、`&`、`=`、`+` 等字符，Hyperliquid HIP-3 的标的名中还可含冒号。直接把报价中的原值交给 JSON 序列化器，避免手工拼接。只按文本显示，不能当作 HTML、代码、路径或网址。公开历史包另有更严格的字符限制。

**持仓容量按标的去重。** 全部活跃和暂停的托管及外部模拟账户合计最多同时持有 **1,000 个不同现货标的**。服务端在写锁内按调仓后的完整现货 ID 去重，同一标的由多个账户持有也只计一次。超限新增会使整笔调仓被拒，外部接口返回 HTTP 409 `spot_capacity`，保留本小时调仓机会。请去掉超限的新增标的，核对要保留的仓位后再提交完整目标。仍可按交易规则减仓或退出。每份完整目标另限 3,100 项、1 MiB。

**从空仓建立对冲。** 下例假设两腿均获准且容量足够。服务端按每个 `underlying` 汇总单位倍率为 1 的基础资产数量，每个未平组的净数量必须精确为零。同组任一永续标记价须在任一现货中间价的 95% 至 105% 之间（含边界）。即便数量相同，也有基差风险。`cash` 记录交易现金流，卖空所得会增加现金。按 `3 × equity - Σ|数量 × 标记价|` 估算剩余总敞口额度，同时核对现货多头市值 ≤ 1 倍权益、净敞口绝对值 ≤ 1 倍权益，另给成交成本和两腿价差留余量。

```json
{"require_hedge":true,"targets":[{"instrument":"binance:spot:BTCUSDT","quantity":"0.1"},{"instrument":"binance:BTCUSDT","quantity":"-0.1"}]}
```

**其他持仓缺价时减仓。** 如已持有上述两腿，以下决定把每腿减至 0.04，其他仓位保持原数量。当前两腿与所需参考报价必须新鲜、来源和映射一致。按底层核对减仓前后的带符号净数量，不得扩大绝对值或反向。只减中性组合的一腿会被拒。旧仓可通过新鲜、已核验的直接报价补齐 `underlying`。若缺价的旧仓身份仍不明，即使看似无关，也可能限制单腿减仓。不得凭名称猜测。

```json
{"reduce_only":true,"targets":[{"instrument":"binance:spot:BTCUSDT","quantity":"0.04"},{"instrument":"binance:BTCUSDT","quantity":"-0.04"}]}
```

普通调仓、对冲校验与资格验证都需要全部相关报价。部分缺价时，只有单独启用 `reduce_only` 才能对有价仓位做安全减仓。旧价和原时间只供风控，其余持仓继续估值，仍有淘汰风险。行情中断、账户暂停或淘汰、届次截止、待结资金费等限制仍适用。与组合无关的现货上下架本身不会使托管决策或资格验证失效。必要报价中断后须重新决策或验证。

### 实时现货容量和成交成本

买卖只对变动部分收费。记 `d = 目标数量 - 当前数量`，参考金额 `N = |d| × price`，1 bp 等于 0.0001。现货按新鲜买一 `bid` 与卖一 `ask` 的中间价估值。报价可带 `bid_size`、`ask_size`，单位为基础资产。旧快照若没有盘口字段，仍可回放，原数量不变时可按有效标记价估值。任何主动成交都需要同一时刻的有效双边报价。

- **买入或加仓**须有当前 UTC 日首个有效的滚动 24 小时美元成交额样本。`volume_end_ms` 是样本窗口的结束时间，须在当日且不晚于成交时刻，`volume_24h_usd` 须为正。全价差 `(ask - bid) / price` 最多 100 bp，`N × 14400 <= volume_24h_usd`。按 `volume_24h_usd ÷ 14400 ÷ price` 向下截断到 18 位小数得到最大新增数量。有 `ask_size` 时新增数量还须不超过卖一数量。缺失时深度未知，仍按成交额限量。`close_only` 缺省不代表满足买入条件。
- **减仓或平仓**仍须有新鲜有效的买一和卖一，按卖出侧计价。卖出无需当日成交额或卖一数量，不受买入的价差和数量上限限制。若成本过高，可按允许的调仓节奏分步减仓。
- **成本取值**按报价中的 `slippage_bps` 和 `impact_bps_per_million` 计算。日成交额达到 5,000 万美元时基础滑点为 1 bp，低于该值为 3 bp。正成交额下，每百万美元冲击系数 `k = clamp(1, 2000, 1000000000 / volume_24h_usd)`。缺样本时沿用上次成本和限仓状态，现货从未校准时用 3 bp 和 2,000 bp/百万美元。明确零成交设 `close_only=true`，只可保持、同向减仓或平仓。
- **成交价**以每单位金额计算。现货取 `max(price × slippage_bps / 10000, (ask - bid) / 2)` 作为滑点，再加冲击 `price × k × N / 1000000 / 10000`。买入价为中间价加总偏移，卖出价为中间价减总偏移。买入不低于卖一，卖出不高于买一。其他市场仅用基础滑点再加冲击。总偏移达到价格的 100% 时整笔拒绝，空数组也受限。已计入成交价的成本不重复扣款。
- **手续费**按 `|d| × 成交价 × fee_bps / 10000` 另扣现金。Binance 和 Hyperliquid 现货买卖各 10 bp，两所永续分别为 5 bp 和 4.5 bp，IBKR 为 2 bp。

例如现货买一 99.8、卖一 100.2，当日样本为 1,000 万美元，卖一有 2 个单位。买入 2 个单位的参考金额为 200 美元，符合限额。每单位取半价差 0.2，加冲击 0.0002，成交价 100.2002，成交额 200.4004 美元，另扣手续费 0.2004004 美元。

**永续成本示例。** 假设 Binance 永续手续费为 5 bp，滚动 24 小时成交额为 1,000 万美元，`slippage_bps=3`、`k=100`。

- 单笔参考金额 100 万美元时，冲击 100 bp，总偏移 103 bp。买入成交额 1,010,300 美元，手续费 505.15 美元，合计成本 10,805.15 美元。卖出成交额 989,700 美元，手续费 494.85 美元，合计成本 10,794.85 美元。
- 参考金额 10 万美元时，冲击 10 bp，总偏移 13 bp。买入成交额 100,130 美元，手续费 50.065 美元，合计成本 180.065 美元。

### 区分预测、到期待结与已入账资金费

启用资金费的实时模拟盘可能随直连永续报价提供 `funding_rate_predicted`（带符号十进制比率）和 `funding_predicted_ms`。仅在预测时间等于 `as_of_ms`、距当前 0 至 60 秒且对应的 `next_funding_ms` 仍在未来时使用。Binance 须对应报价后 24 小时内已公布的 UTC 整点，Hyperliquid 须对应下一个 UTC 整点。缺失或不一致表示未知，不能按零处理。现货、IBKR 及映射报价没有此预测。

本人可在下文的 `GET /insights` 查看已到期的 `funding_pending_count` 和 `funding_pending`，超出返回范围的数量看 `funding_pending_omitted`。逐笔检查 `due_ms`、`state` 和 `blocking`。`missing_rate` 缺正式费率，`missing_basis` 缺结算依据，`conflict` 表示证据冲突，`ready` 表示已具备计算条件。可用时核对 `rate`、`price`、`basis`、`basis_ms` 和 `amount`。仍待结时不要把金额加进现金。是否限制调仓看 `blocking`，超时不会免除应结款项。

只用已入账流水核对现金。正费率下多头付、空头收，现金变动为 `−带符号持仓数量 × 结算价 × 正式费率`。Binance 实时模拟盘只采用常规结算 `regular`，排除特殊调整 `special`。Hyperliquid 使用正式资金费历史。历史练习可同时保留这两类结算。预测费率不入账。

### 正式验证与托管执行的可选输入

两项功能均由主办方按届次在服务端独立开关（默认关闭，合成演练禁用）。开启近期报价时数据随快照传入，策略应兼容字段缺省。原有单轮策略可以继续直接返回目标。

`recent_marks` 按当前可用的完整标的 ID 分组，取当前 UTC 小时及此前 24 个 UTC 小时各自的首帧，最多 25 帧。每条包含报价时间 `as_of_ms`、平台观测时间 `observed_ms` 和十进制字符串 `price`。只使用决策时已可见的记录，缺失不补。现货仅从纳入采样后逐小时积累，不回填历史，也不会沿用永续报价。每帧是一次报价快照，不能当作 K 线或当前执行价。

通常直接输出目标。主办方开启模型且本轮允许时，首轮也可以只输出一份最多 4 KiB 的请求，例如 `{"model_request":{"model":"default","prompt":"Choose buy or hold","choices":["buy","hold"]}}`。使用 `default`，提供非空且至多 2,048 字节的提示词，以及 2 至 8 个互异的选项，名称符合 `^[a-z][a-z0-9_]{0,31}$`。提示词会交给服务端代为处理，勿写入私密数据。第二轮在全新隔离进程中收到原账户、报价和 `model_response.choice`，过期的资金费预测会被移除。仅能输出带 `targets` 的最终决定。请在第二轮重新计算数量、检查成本和风险。模型不可用时本轮停止，正式检查失败码为 `model_unavailable`。

## 单独检查 main.py

```bash
uv run --offline --locked python practice.py
```

安装完成后，`practice.py` 在本机回环端口启动 `aa-sim --no-llm`，通过 `aa-agent` 执行 `main.py` 并清理进程。默认策略使用 48 小时合成行情，时间从 2026-10-15 00:00 UTC 开始，另有两天预热。检查 `out/result.json` 的 `metrics.status` 为 `finished`、`steps_completed` 为 48，并核对 `public_steps.jsonl` 每步 `llm_calls` 为 0。两个入口的托管冒烟都只执行 3 步。在 0.2.9 中，缺少 `main.py` 时，`aa-agent` 默认报错退出。仅在无该文件并显式设置 `AA_AGENT_MODE=momentum` 时运行本地演示，不能用于提交自检。

三种 `practice.py` 模式都只写新目录。重跑默认练习用 `uv run --offline --locked python practice.py --out out-2`。已存在的文件、空目录和软链接都会被拒绝。启动器在临时目录运行，进程成功结束并核对结果后才保存。缺少入口、提前退出或复制失败时保留原结果。自定义策略若触发强平，仍可查看状态为 `liquidated` 的完整报告。

**从委托核对到步末持仓**

- `place_order()` 成功只表示受理。第 `i` 步先看 `state()` 的步号、决策时间和期初权益，再保留首次 `commit_step(i)` 回执。按 `order_id` 核对 `step_fills` 与 `order_rejections`，资金费看 `funding`，步末持仓看 `result["state"]["positions"]`。数量为正表示持多，负数表示持空。缺失的回执不能按零成交处理。
- 默认合成练习从第 0 步开始。第 18 步 `hyperliquid:SOL` 的卖出意图遇到 `volume_cap_exceeded`，这笔卖单没有成交，步末仍持多。第 19 步再有卖出成交后才转为持空。判断是否平仓要看数量是否归零。
- 结束后再核对 `out/public_steps.jsonl` 与 `out/equity.jsonl`。第 `i` 步的 `clock_ms` 是决策时间，对应曲线第 `i` 点。该步的 `equity` 是步末权益，对应第 `i+1` 点。48 步有 49 个曲线点。账户与回执的权益显示到六位小数，曲线、公开步末权益和计分使用未舍入的结算值。

**核对历史计分 v2**

历史模拟器读取冻结清单，默认最大杠杆 5 倍、维持保证金率 5%。实时模拟盘的三项敞口与 3% 回撤淘汰单独生效。Starter 0.2.9 的 `metrics.scoring_version` 应为 `v2`。0.2.4 随附的模拟器使用旧规则。比较策略时请用同一版本和同一份冻结行情重新运行，保留原有成绩。参赛资格和排名以服务端结果为准。

- 每步按标的清单校验。下单数量（含仅减仓）须为 `lot_size` 的整数倍，限价和止损触发价须为 `tick_size` 的整数倍。同一标的同一分钟内，拆单共用已用成交额，吃单滑点按累计用量计算。
- 在 `out/fills.jsonl` 中，`placed_step` 是下单步，`step_index` 是成交步。调用 `ArenaClient.fills()` 时，`Fill.placed_step` 保留第 0 步。旧记录缺少该字段或值为 `null` 时返回 `None`，表示下单步未知，不能用成交步代替。
- 按下单步和标的 ID 合并挂单与吃单成交，跨步成交也归入原组。同一底层的现货与永续分组计算。买卖相抵后，非零净数量的绝对值乘以该组成交量加权均价，达到赛季门槛计一次。强平和终盘结算仅计入总成交。默认完整练习的 `eos_close` 可能记在第 48 步，不会多出一次决策。
- `metrics.qualifying_trade_count` 表示达标决策次数。完成整季且次数达到赛季要求才具备入榜资格。v2 按结算收益与初始权益的比值排名，展示时的四舍五入不影响排序。

历史策略只用模拟器 API 在当前时钟下可见的数据。请将本地输出目录与策略隔离，包括 `public_steps.jsonl` 在内的文件仅供可信人员在运行结束后离线审计。正式服务将选手策略与模拟器分开运行，策略无法读取模拟器的输出目录。

回测结束后，在 `out/public_steps.jsonl` 按 `step_index` 核对该步公开的 `order_rejections`。`items` 记录拒单和异常撤单的标的、方向、委托数量和原因，成交额超限时还包含当时的上限和比例。`omitted` 是未列出的条数。旧记录缺少该字段时，拒单情况未知。配对订单还须保存 `commit_step()` 的客户端回执。公开回放保留原有格式、原始拒因和超限计算，不列出配对的联动撤单。

仅历史模拟器支持 `ArenaClient`。用 `state()` 读取时钟和步号，`instruments()` 核对标的与规则，`klines(instrument_id, "1m")` 与 `funding(instrument_id)` 获取已可见行情和永续资金费率，`indicator_series()` 和 `indicator_values(series)` 读取普通技术指标。只用 `available_at_ms <= clock_ms` 的指标。用 `account()` 查询持仓，`place_order()` 和 `commit_step()` 带当前步号。遇到 `409 stale_step` 时丢弃过期决定并重新取状态，遇到 `409 not_running` 时结束。保留 `examples/` 及其依赖，不要把历史接口用于 `paper.py`。

## 单独练习 BTC 现货与永续配对

在 Starter 0.2.9 根目录执行以下命令。这个练习不需要账户、密钥或额外下载行情。

```bash
uv run --offline --locked python practice.py --spot-pair
```

`practice.py` 调用 `bin/aa-sim spot-practice --out DIR`，在新目录生成独立的 schema 3 合成数据包。随后用 `--no-llm` 在本机回环地址启动模拟器，通过已安装的 Python SDK 运行 `examples/spot_pair.py`。`season_id=spot-pair-practice`，预热 2 小时，运行 6 个小时步。此练习不会改写 `season-1` 或默认练习的 `out/`。

配对练习拒绝覆盖已有目录。再次运行时可在命令末尾加 `--out out-spot-pair-2` 指定新目录。首次运行后，在默认结果目录 `out-spot-pair/` 逐项核对。

| 文件 | 预期结果 |
| --- | --- |
| `out-spot-pair/result.json` | `metrics.status` 为 `finished`，`steps_completed` 为 6 |
| `out-spot-pair/fills.jsonl` | 同一底层 `u:btc` 的现货 `binance:spot:BTCUSDT` 先买后卖，永续 `binance:BTCUSDT` 先卖后买。每侧数量均为 0.01，第 0 步开仓、第 4 步平仓，共 4 笔成交，结束时空仓 |
| `out-spot-pair/public_steps.jsonl` | 每步 `llm_calls` 为 0 |

按标的清单确认 `market=spot`、`long_only=true`、`spot_fee_bps=10` 和 `rules_source=synthetic`。现货每次成交按实际成交额收取 10 bp，只允许卖出已有数量，不能通过多笔卖单建立空仓，也不参与资金费结算。永续使用合约费率和独立的资金费事件。练习不产生正式参赛资格。

历史强平按各标的分别计费。现货强平费仍为 10 bp（0.10%），永续强平费按赛季清单，默认 50 bp（0.50%）。实时模拟盘在回撤严格超过 3% 时淘汰。

## 多币期现练习

在同一个 Starter 根目录单独运行，安装后全程离线。

```bash
uv run --offline --locked python practice.py --spot-basket
```

启动器用 `bin/aa-sim spot-basket --out DIR` 生成独立的 schema 3 合成包 `spot-basket-practice`，以 `--no-llm` 在本机回环地址运行 `examples/spot_basket.py`。预热 2 小时后执行 6 个小时步。成功后结果写入 `out-spot-basket/`。重跑时加 `--out out-spot-basket-2` 选择新目录，不覆盖已有结果。

**第 0 步等行情，第 1 步定数量。** 每腿取最近 60 根已可见的 1m K 线，可跨小时。至少 45 根且逐分钟连续，最新收盘允许滞后 0 至 2 分钟，更早则跳过。按成交额从小到大排列，保留零值，取第 `ceil(n / 10)` 项作为第 10 百分位数（P10，从 1 起算）。每腿限额取自身 P10 的 5%，现货再受 `min(cash, equity)` 的 1% 限制。用各腿最新可见的分钟或小时收盘价换算基础资产数量，同一时刻优先分钟线。取两腿较小值，向下取整到两个 `lot_size` 的最小公倍数，复核双方最低金额。撮合分钟的真实可成交额可能更低。

| 核对位置 | 预期结果 |
| --- | --- |
| 第 1 步终端输出 | DOGE 的 P10 为零，XRP 不足最低金额，LINK 最新现货收盘滞后 3 分钟。三组均跳过。SOL 现货 6.5 个单位的参考金额为 780，撮合时超出上限 12，永续联动撤单，两腿均无成交 |
| `out-spot-basket/fills.jsonl` | BTC 每腿 0.012，ETH 每腿 0.35。第 1 步买现货、卖永续，第 4 步按持仓反向减至零，共 8 笔 `taker` 成交 |
| 第 2 步资金费回执 | 确认收到 BTC 的 `regular` 和 ETH 的 `special` 两笔永续资金费。上一步结束时还不可见 |
| `equity.jsonl`、`result.json`、`public_steps.jsonl` | 第 5 步开始前 `gross_notional` 已为零，`metrics.status=finished`、`metrics.scoring_version=v2`、`metrics.steps_completed=6`，每步 `llm_calls=0` |

终端应显示 `Spot basket finished with 8 fills and no open positions`。如有不符，保留本轮结果，核对模拟器和 SDK 版本及每一步的回执，换新目录重跑。

### 历史练习的配对下单与确认

`--spot-pair` 沿用两笔独立的 `place_order()`，其中一腿可能单独成交。多币示例用 `ArenaClient.place_pair()` 一次提交一对市价单，仅适用于 schema 3 混合练习。下列请求示例假定当前为第 1 步，已核验两腿的完整 ID、相同的非空 `underlying`、单位倍率 1 和数量步长。

首次调用 `POST /arena/v1/orders/pair` 和用同一编号重试时，都须带唯一的本地模拟器请求头 `Authorization: Bearer aa-local-run`。SDK 默认提供这个本地运行标记。标记缺失、重复或不匹配时，配对下单返回 HTTP 401。用同一标记提交步骤才能收到可选拒单明细。原有单笔下单及提交接口仍兼容旧客户端。不要把模拟盘交易密钥或登录凭据传给历史模拟器。

```json
{"step_index":1,"pair_id":"btc-open-1","spot_id":"binance:spot:BTCUSDT","perp_id":"binance:BTCUSDT","qty":"0.012"}
```

`qty` 是两腿共用的正十进制基础资产数量，最多 8 位小数。默认买现货、卖永续，不能冲抵旧永续多头。用新的 `pair_id` 和可减数量，另加 `"reduce_only":true`（Python 用 `reduce_only=True`）可卖现货、买回等量永续。请勿把失败请求拆成两单重发。

1. HTTP 成功响应在 `data.spot` 和 `data.perp` 返回订单，SDK 返回 `OrderPair`。保存两侧 `order_id`。`open` 仅表示受理。提交该步后，撮合逐对检查当分钟额度、价格、手续费、现金、杠杆及可减数量。每对要么两侧全额成交，要么都不成交。其他配对可以独立成交。成交后仍可能因基差、费用或资金费触发强平。
2. 在带本次运行认证的 `POST /arena/v1/step/commit` 或 `client.commit_step(step_index)` 中查看 `order_rejections`。SDK 的 `CommitResult` 保留字典访问。`order_rejections` 格式为 `{"items":[],"omitted":0}`，`result.order_rejections.items` 每步最多 100 条，按订单逐条计数，`omitted` 为超出条数。多币练习中 SOL 的撮合行情在回执时已全部可见，现货为 `rejected`、`volume_cap_exceeded`，对应永续为 `cancelled`、`pair_leg_rejected`。公开轨迹只列出这次现货超限。
3. 按两个订单号核对 `result.step_fills` 和 `client.fills()` 的方向与数量，复查 `client.account().positions` 的两侧余额及强平状态。拒单明细缺失或截断时先停下核账。空拒单列表也不能单独证明成交。完整用法见 `examples/spot_basket.py`。

请保存第一次提交的回执。完整回测结束后重复提交终步只返回 `state` 和 `finished`。SDK 对缺失的 `result.step_fills`、`result.funding` 和 `result.order_rejections` 返回 `None`。旧服务也可能省略拒单明细。正常回执中 `step_fills` 或 `funding` 明确为 `null` 或 `[]` 时，对应属性是空元组 `()`，表示该步没有成交或没有资金费入账。若响应丢失，先同步时钟并核对成交、持仓和资金费，切勿盲目重试。

### 撮合行情延迟时如何查单

普通单和配对单的拒单明细都受模拟时钟限制。按返回的 `state.clock_ms` 判断撮合所用的 1m K 线是否可见。配对单要核对两腿的行情。若撮合时的风控检查还用到了其他持仓的标记价，也要核对这些行情。之后的持仓变化不影响判断。

- 只要仍有一项不可见，有明确原因的撮合拒单或撤单都暂时显示 `state=rejected`、`reason=matching_data_unavailable`，省略 `volume`。失败配对的两腿都这样显示，各自保留 `order_id`，明细固定先现货、后永续。无法据此判断哪一腿失败。若 `omitted` 大于零，不要推断缺失项的状态。
- 运行中可用当前 `step_index` 重查原单。配对用原 `pair_id` 调用 `place_pair()`，普通单用原 `client_order_id` 调用 `place_order()`，其余参数保持不变。所需行情尚未全部可见时，重查得到的订单也只显示 `reject_reason=matching_data_unavailable`。
- 所需行情全部可见后，重查会返回实际状态和原始原因。配对响应的 `data.spot` 和 `data.perp` 中，失败腿为 `rejected` 并带原 `reject_reason`，联动腿为 `cancelled`、`reject_reason=pair_leg_rejected`。若普通现货买单在撮合时因现金不足被拒，所需行情尚未全部可见时重查返回 HTTP 200 和临时状态，全部可见后重查返回 HTTP 422 `spot_cash_exceeded`。
- `order_rejections.items[].volume` 是提交步骤回执的可选字段，缺失时 SDK 的 `OrderRejection.volume` 为 `None`。行情已可见时，`zero_volume_bar` 表示零成交量，`volume_cap_exceeded` 可附订单金额、已用金额、上限和上限比例。重查订单不会补写先前的回执。

### 历史现货与永续拒单如何排查

提交现货订单时，`POST /arena/v1/orders` 检查可卖持仓和可用现金，未通过会返回 HTTP 422。撮合时按实际持仓、成交价和手续费复核，即使下单成功，也可能因相同原因被拒。看到 `spot_cash_exceeded` 时，先核对清单中的标的类型和拒单时间。

| 原因 | 如何核对 |
| --- | --- |
| 现货卖出 `spot_short_rejected` | 卖出数量超过可卖持仓。扣除其他未成交卖单占用的数量，尚未成交的买单不能增加可卖数量。 |
| 现货买入 `spot_cash_exceeded` | 可用现金不足以支付现货买入金额及手续费。下单和撮合时都要扣除已有现货占用的本金，保留跨标的其他未成交现货买单的本金和手续费。撤单或到期后释放相应预留，不预支卖单收入。 |
| 永续买入或卖出 `spot_cash_exceeded` | 仅在 schema 3 混合历史包的撮合阶段发生。永续开仓、加仓或反向开仓时，计入实际手续费和已实现盈亏后，现金不足以覆盖已有现货本金和未成交现货买单预留的本金及手续费。记录为 `state=rejected`、`updated_at_ms > clock_ms`，没有 `volume` 字段。 |

这项资金保护不阻断单纯减仓、强制退出（含强平）或实际资金费结算。若已实现亏损、手续费或资金费支出导致现金减少，后续现货买单在撮合时仍可能因资金不足被拒。纯永续包和旧版 schema 1 / 2 规则不变。

在相应结果目录的 `public_steps.jsonl` 查看 `order_rejections.items`。按 `placed_step` 找到下单步，按 `updated_at_ms` 核对拒单时间。与该条记录的 `clock_ms` 相同表示下单时拒绝，晚于该时刻表示撮合时拒绝。回放仅在有权限且有记录时展示原因。实际成交以 `fills.jsonl` 为准。实时模拟盘提交目标持仓，现货负目标会导致整笔调仓被拒。

### 如何核对历史覆盖和来源

实时模拟盘的现货覆盖与历史包相互独立。已冻结的 schema 1 / 2 练习包、盲测包及既有成绩保持不变，`season-1` 默认练习仍使用原合成数据。真实历史配对需要另行获准的 schema 3 数据包。0.2.9 的配对练习只生成合成行情，不提供上游行情或私有数据。

- 获准使用真实历史练习包时，按源码仓库 `docs/historical-spot.md` 核对两侧完整 ID、同一个 `underlying` 和各自成交。从预热开始至评估结束须有完整且一致的交易状态、映射和行情记录。区间结束后才下架的标的仍可按该段历史核验。实时准入规则保持不变。
- 历史标的清单提供 `market`、`underlying`、`quote_asset`、`long_only`、`spot_fee_bps` 和来源字段。`rules_source=historical_specs` 表示历史交易规格。若自动规格查询返回 404，导出本地练习包时可显式用 `--instrument-metadata` 提交涵盖所有标的的 CSV，表头为 `id,tick_size,lot_size,min_notional`。`rules_source=practice_csv` 表示数量步长、价格步长和最小金额为练习模拟规则，不能当作交易所历史规格。
- 真实历史包中的 `quote_volume_source=reported` 表示原始成交额。经核验的 Hyperliquid 现货及新版 schema 3 混合练习中的 Hyperliquid 直连线性加密永续（`market=perp`，按报价币结算，排除 HIP-3）才允许估算。要求该标的所有 1h 和 1m 分页的 `quote_volume` 均显式为 `null`，其他量价数据完整有效。逐根按 `volume × close` 估算，标为 `volume_x_close`，用于成交上限和冲击。缺字段、部分为空、负值或缺行均拒绝。Binance 仍须有原始成交额。

### 如何核对期末结算

- 完整 schema 3 回测结束时，各剩余仓位按本标的最后一根已确认的 1m 收盘价结算，即使该根初版延迟到达。下单参考价、策略估值、超时处理仍按当时可见的价格。截短的冒烟只按市值计价。
- schema 3 的历史永续按 `period_end_ms` 固定带符号持仓，`regular`、`special` 可在同一边界各结算一次。`client.funding(instrument_id)` 只返回当时已可见的费率。可见时间取 `max(period_end_ms, funding_ts_ms, recv_ts_ms)`。用 `result.funding` 核对入账金额 `payment` 和 `available_ms`。缺少交易所标记价时，通常取该边界当时可见的最近收盘价，无可见价时取入场价。
- 默认不接受结束后才可见的资金费。只有新导出的含现货 schema 3 练习能显式选择 `aa-dataset export --allow-late-terminal-funding`，只允许 `period_end_ms == end_ms` 的事件晚到至多 5 分钟。确有延迟时清单以 `terminal_settlement_ms` 记录最晚可见时刻。迟到的期末事件缺标记价时取该永续在边界已确认的 1m 收盘价。用 `result.funding` 逐笔核对期末回执的 `recv_ts_ms` 和 `settled_at_ms`，每笔按各自实际可见时间入账。策略时钟仍截止于 `end_ms`，没有额外决策。未提供的可选元数据在 SDK 中为 `None`。

### 如何判断历史 K 线何时可用

schema 3 的 1m 和 1h K 线及 `GET /arena/v1/klines` 每行新增三个整数。`revision` 是版本号，`recv_ts_ms` 是接收时间，`finalized_at_ms` 是最终确认时间。时间单位为 Unix 毫秒。两种合成练习都用 `revision=1`。BTC 单币练习 `--spot-pair` 的接收和最终确认时间均等于 `close_ms`。`--spot-basket` 刻意延迟部分分钟线的接收，决策时 BTC 现货和永续最新可见收盘分别滞后 2 分钟和 1 分钟，ETH 永续只有 45 根可见分钟线。旧 schema 1 / 2 省略这三个字段，沿用收盘时间。

- 策略只能看到 `max(close_ms, recv_ts_ms, finalized_at_ms) <= clock_ms` 的记录，价格参考也受同一时钟约束。先逐根筛选，再取请求条数。接收顺序可能与收盘顺序不同。最新一根已收盘 K 线可能尚不可见，请核对两侧实际返回的时间。缺少策略所需数据时跳过该步，不能用未来数据补齐。
- 上游只提供最新版本时，无法还原被覆盖的旧价。对 `revision > 1` 的修订行，按标的和周期单独统计迟到情况。预热期修订须在第 0 步前或当时可见，交易期修订最晚须在收盘后的首个整点决策边界可见（含恰逢整点，最迟为 `end_ms`）。晚到的修订仍会报错，期末资金费开关不延长这个期限。模拟器可用实际发生的分钟行情撮合该区间开始前已提交的订单，策略无法提前读取这些行情。
- 赛后公开回放按赛季结束时刻判断可见性。翻页参数 `before_ms` 只限制 `close_ms`，不会改变可见性时钟。查看回放时请将该版本的最早可见时间与当步决策时间对照。

## 提交与核对结果

1. 在选手自己的仓库检查 `git ls-files main.py paper.py examples/ pyproject.toml uv.lock`。两个入口都必须在根目录并进入镜像。不要用 `.dockerignore` 排除它们。禁止软链接。排除虚拟环境、行情包、模拟器、日志、私有结果和凭证。
2. 仓库和提交历史将可公开读取。仅在本人确认可公开并授权后推送。用 `git rev-parse HEAD` 取得 40 位小写提交 SHA，提供可匿名拉取的公开 HTTPS 仓库地址，末尾加 `#` 和完整 SHA。提交前刷新入口状态。
3. 正式入口开放时，在「托管参赛」点「提交正式版本」，再点「添加正式提交」和「冒烟并验证正式资格」。仅演练开放时，在「Agent 管理台 · 演练」点「添加到演练阵容」和「冒烟测试」。演练提交不能转入正式比赛。
4. 在管理台或已登录的 `GET /api/v1/seasons/{id}/submissions` 按提交 ID、`image_digest` 和 `latest_smoke_run_id` 核对上表。历史冒烟通过后，请先等待管理台自动刷新。演练的 `paper_practice_passed` 为 `false` 或正式的 `paper_ready` 为 `false` 时，可能尚未开始、正在检查、未通过或资格已失效，不能据此判定失败。检查入口、必要报价、超时及 JSON。每提交最多冒烟 5 次，重新冒烟会消耗一次测试机会，旧通过记录立即失效。遇到 `409 stale_smoke_run` 先刷新，该次被拒的请求不扣次数。代码改变或次数用尽时新建提交。
5. 正式资格通过后，由本人在「托管参赛」选择「确认参赛」或「更换策略」。平台重新核对入口、镜像和目标所需的新鲜报价。正式换版还会核对当前账户绑定、持仓及映射报价和淘汰状态。即使 paper_ready=true，缺价也可能阻止换版。换版失败保留原绑定。请核对账户绑定版本，勿将资格通过当作已报名或已成交。

管理台分别显示历史冒烟和正式资格。`smoke_remaining` 是本提交剩余的冒烟次数，0 次时仍可使用有效资格，再次验证须新建提交。正式入口的 `paper_qualification_status` 为 `not_checked` 时先核对冒烟，`pending` 时等待刷新，`failed` 时按 `paper_qualification_failure_code` 排查，`stale` 时先查账户绑定、持仓和报价，`passed` 时仍要核对 `paper_ready=true`。旧服务缺少上述字段时以实际通过标记为准，不从轮次 ID 推算余额。

本人可在当前届的 `GET /insights` 查看可选 `ranking`。首届要求未淘汰、赛期内至少有一笔模拟开仓成交且非空仓累计满 24 小时。`held_ms` 按非空仓时间的并集累计，多仓重叠只计一次，暂停持仓和换版前后的持仓时间都计入，截止后停止累计。`86,400,000` 毫秒刚好满足时长，`86,399,999` 毫秒仍差 1 毫秒。核对 `opened`、`required_ms`、`remaining_ms` 和 `eligible`。`reason` 可为 `not_opened`、`insufficient_time`、`eligible`、`eliminated`。连续模式和外部账户没有届次排名，缺证据时进度未知。封榜后在 `GET /api/v1/paper/results` 查看本人行，可能带冻结进度。按结算后精确的截止权益降序，同额并列。最终名次以冻结结果为准。

持仓的 `entry_price` 和 `unrealized_pnl` 分别是均价和未实现盈亏，缺失表示未知。未实现盈亏按标记价与持仓均价之差乘以带符号数量计算。账户累计盈亏还包括已平仓损益、手续费和已入账的资金费。

## 本人如何预演和核对决定

服务端支持时，在管理台或独立外部客户端核对。本人登录会话使用 `/api/v1/paper/accounts/{id}`，外部账户专属密钥只用 `/api/v1/paper/external`。下表路径接在对应前缀后。托管 `paper.py` 不调用这些接口，安装和本地练习也无需它们。旧服务缺少接口或字段时请保留未知状态，按持仓与流水核对。

| 操作 | 先核对什么 |
| --- | --- |
| `POST /preview` | 只传上文完整决定，大小限制与外部 `targets` 相同。按同一快照直接返回 `now_ms`、`ok`、可选 `code` 和 `legs`。逐腿看 `quantity`、`delta`、`issues`、`warnings`，再看 `fee`、`slippage`、`impact` 和总 `cost`。只有已知时才显示估算。 |
| `GET /insights` | 核对账户版本 `revision` 和服务端 `now_ms`。看 `missing` 中的完整标的、`reason`，有记录时核对原 `as_of_ms` 和 `age_ms`。`missing`、`stale` 分别表示缺价、过期，也可能给出具体中断环节。`can_reduce=true` 只表示按快照风控至少有一种可行减仓，省略时未知。仍要检查调度时间、账户状态和资金费限制。 |
| `GET /decisions` | `data` 按时间倒序，默认 10 条，`limit` 最多 20 条。用 `decision_id` 精查，外部账户还可改用 `request_id`。每次最多返回 100 笔成交。若有 `fills_omitted`，用同一编号精查，把该笔决定已读取的成交数填入 `fill_offset` 继续翻页。 |

预演中的 `turnover_cap` 和 `add_cap` 是新增数量上限，先核对 `ask_size`。卖出时看 `bid_size` 和买一未覆盖的 `uncovered`、`uncovered_usd`，缺少数量表示未知。模拟结果不保证真实成交。再看 `margin` 的 `gross_remaining`、`net_remaining`、`spot_remaining`、`drawdown_remaining` 和 `violations`。缺少余量不能按零或通过处理。

从空仓预演简单的等量期现组合时，可显式选择 `require_hedge=true`。逐组核对 `hedges` 中的净数量和美元差额。若只有现货成交额或卖一限制，且两腿能明确配对、卖一数量已知、调整后整组通过检查，可能返回 `suggested_targets`。原请求仍被拒。请保留其他腿、顺序和保护选项，检查卖一余量，再预演整个组合。预演不会自动缩量、下单、占用机会或更新账户。实际执行会重新检查。

成功决定 `status=accepted` 有 `decision_id`、`at_ms`、`revision`、`fill_count`、`fills` 和下次常规机会 `next_target_ms`，可带 `reduce_only`、`require_hedge`。`fill_count=0` 也可能是成功维持持仓，照常计时。托管本人还可能看到当前版本最近一次失败 `status=rejected`、`code` 和可选 `violations`。失败不等于已换版或已成交，先核对实际绑定和持仓。

## 独立外部模拟账户

在「外部账户」核对完整地址。Aurabit 的服务地址为 `https://arena-api.aurabitcapital.space/api/v1/paper/external/`。外部客户端仅用该账户的专属 Bearer 交易密钥。禁止使用登录口令，禁止向托管策略提供密钥。先用 GET 读取 `account`、`market`、`fills`，再用 POST 向 `targets` 提交上文的目标对象。先确认服务端支持所选选项。核对 `last_target_ms` 与 `last_reduction_ms`，切勿去掉保护选项重试。整份请求最多 1 MiB（1,048,576 字节）、3,100 项。该上限包括 2,000 个原有动态标的、1,000 个现货标的和 100 个固定标的，实时可用数量随行情变化。外部账户不参赛。

使用支持幂等请求的服务端时，可在每次新决定的 `POST /targets` 头中提供唯一的 `Idempotency-Key`，格式为 32 位小写十六进制。自行保存原编号、原请求和账户版本，回执列表不回显请求编号。

- 成功响应体仍为当前账户。保存 `X-Paper-Decision-ID`、`X-Paper-Fill-Count`、`X-Paper-Next-Target-MS` 和 `Link`。响应丢失时先用 `GET /decisions?request_id=原编号` 查回执，同时核对持仓与流水。`{"data":[]}` 只表示暂未查到，勿盲目重发或换号重试。
- 已成功的同一编号、同一版本和相同内容再次提交时返回当前账户与原回执头，另有 `X-Paper-Replayed: true`，不会二次成交。更改内容或版本会收到 `409 request_conflict`。旧服务未确认支持前不能依赖去重。
- 拒绝时读取 `error.code` 和 `error.message`，再看可选的 `preview`、`now_ms`、`next_target_ms`。遇到 `429` 按 `Retry-After` 等待。`503 funding_pending` 可在响应体顶层带 `funding_block`，在 `Link` 头提供本人 `insights` 链接。`schedule` 表示缺开仓所需日程，查看预演腿的 `funding_schedule`。`settlement` 表示到期结算受阻，查看待结明细。
- HTTP 413 `target_capacity` 表示目标项数或请求字节数超限。核对后提交单个合规请求，不能拆分追加。默认模式漏写的目标为零。
- HTTP 409 `spot_capacity` 表示新增现货将超出全体账户共享的持仓容量。整笔调仓未执行，保留本小时机会。核对新增标的和原有仓位后再决定是否提交。

「行情与申请」按去除首尾空白后的 UTF-8 字节数限制标的和理由，分别为 128 和 2,048 字节。获准清单可包含 Binance 和 Hyperliquid 加密现货、加密货币及美股/ETF 永续合约，以及与永续配对的 IBKR 美股/ETF 代理标的（`price_source=proxy`，主映射合约优先按 Binance USDT 合约、其次 Hyperliquid 确定性配对，手续费 2 bp，沿用主映射合约的成交额样本、滑点、冲击系数和限仓状态）。批准后还须核对市场、完整标的 ID、报价时间和映射来源。

## 可交给编程助手的任务

> 请按 aa-sdk 0.2.9 的清单校验版本和 SHA-256，在新目录初始化 Starter。配套安装说明见 https://arena-dl.aurabitcapital.space/releases/0.2.9/AGENT_GUIDE.md。以管理台或 https://arena-api.aurabitcapital.space/api/v1/seasons（GET /api/v1/seasons）的实际 open 入口为准。正式 paper-competition-v1 用获准实时行情模拟，核对 smoke_status=passed 和 paper_ready=true，报名或换版须本人另行确认。首次报名和演练使用空仓，正式换版使用本人托管账户副本（兼容旧版服务端时仅验空仓）。调仓、暂停、恢复或换版后旧资格失效，先刷新核对。演练 paper-practice-v1 只用合成快照，核对 smoke_status=passed 和 paper_practice_passed=true，不授予正式资格。关闭或无法确认时只做本地检查。先确认根目录 main.py 存在，保留依赖和锁文件。运行 python3 -IB paper.py < input.json 和 uv run --offline --locked python practice.py，分别解释结果。另用 uv run --offline --locked python practice.py --spot-pair 检查本地合成 BTC 现货与永续的开仓和平仓，核对 out-spot-pair/。只在本地修改 paper.py，从快照选择新鲜可用报价，输出完整 targets，保留其他持仓，缺少必要报价时非零退出。本次合成演练按 1 bp 滑点和 4 bps 手续费预留成本，扣费后总敞口不超过权益的 3 倍、净敞口绝对值与现货多头市值各不超过扣费后权益的 1 倍。实际市场按各交易标的适用的规则计算滑点和手续费。按相同的 underlying 配对，现货只做多，买卖各收 10 bp，无资金费，两侧绝对市值相加。不要联网决策、调用模型、使用密钥、提交、报名、换版或发布。多币期现练习用 uv run --offline --locked python practice.py --spot-basket，结果写入 out-spot-basket/。
