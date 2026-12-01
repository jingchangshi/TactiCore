# V3 策略规格与执行架构修订记录：`v3.3.1`（Execution Architecture v2，2026-11-27）

- **生效日期**：`2026-11-27`（所有者批准基线决定 + `@architect-opus` 与 `@coordinator` 联合终审有条件批准）
- **取代基线**：`v3.3.0`（canonical `e192ffc764f2bcf5ccd020e62254d1e1b518a6ab7a9074acd1d91c74a5462051`；已签发 `v3.1.0`、`v3.2.0`、`v3.2.1`、`v3.3.0` 保持只读不可变，既成 `v3.2.1` 台账 `~/.local/share/tacticore-v3-prospective-ledger` 不改写）
- **实证依据**：
  - `TactiCore` V1 全口径对照 [`EXP_V3_12_V331_ARCHITECTURE.md`](file:///home/jcshi/workspace/TactiCore/research/results/EXP_V3_12_V331_ARCHITECTURE.md)（[`EXP_V3_12_V331_ARCHITECTURE.json`](file:///home/jcshi/workspace/TactiCore/research/results/EXP_V3_12_V331_ARCHITECTURE.json)）
  - `TactiCore` R2 严格单开关消融 [`EXP_V3_12_V331_ARCHITECTURE_R2.md`](file:///home/jcshi/workspace/TactiCore/research/results/EXP_V3_12_V331_ARCHITECTURE_R2.md)（[`EXP_V3_12_V331_ARCHITECTURE_R2.json`](file:///home/jcshi/workspace/TactiCore/research/results/EXP_V3_12_V331_ARCHITECTURE_R2.json)，[`PROTOCOL_V2.md`](file:///home/jcshi/workspace/TactiCore/research/batches/exp_v3_12_v331_architecture/PROTOCOL_V2.md)）
  - 执行架构联合裁决（[`architect_rulings_v331.md`](file:///home/jcshi/.gemini/antigravity-cli/brain/15af61f5-2e10-4c9d-a32a-b023840948e8/architect_rulings_v331.md)）

---

## 一、`v3.3.1` 正式启用规则与执行架构 2.0 规格

1. **关闭 20% 行业先导并回并免五底盘核心（`sector_pioneer_enabled = false`）**
   - 20% 先导预算并回底盘宽基核心：`OFFENSIVE` 85%（含 `BP1` 留白时底盘上限 65%）、`STRUCTURAL` 60%（含 `BP1` 留白时底盘上限 50%）、`RECOVERY` 40%、`DEFENSIVE` 15%。
   - **归因与保留条件**：在无状态对齐引擎中，行业先导存在“与无状态对齐引擎存在 P1 离场后立刻再入的洗盘环路不兼容，将来若重新启用须先设计 P1 再入冷却规则并另做实验”（V1 与 R2 两次实验均支持在 `v3.3.1` 关闭先导）。
2. **取消 `159558.SZ` `BOTTOM_GRIND_25` 降浓状态机（`deconcentration_plan_enabled = false`）**
   - `deconcentration_mode` 保留合法枚举值 `BOTTOM_GRIND_25`，通过 `deconcentration_plan_enabled = "false"` 关闭；实盘 `deconcentration_plan` 置为 `CANCELLED`（保留历史行）。
   - `deconcentrationActive` 强制为 `false`，消除 12% 前置悬崖，回撤控制器统一为标准 `TWO_STAGE_GRADUAL`（工作高水位回撤 `-8% -> 50%`、`-11% -> 25%`、`-13.5% -> 10%` 锁定 10 个交易日后重锚工作峰值并 10 日线性爬坡；历史全周期真实峰值 `true_peak` 永不重锚）。
3. **声明式双向组合对齐 + 无状态 2 日平滑收敛（`align_glide_carryover_bps = 3500`）**
   - 档位目标对**全部存量风险权益持仓**双向生效（所有非目标风险持仓含 `UNMANAGED_LEGACY` 显式记为 `target_bps = 0`）。
   - 无状态 2 日收敛公式：记 `excess` 为各持仓超出自身目标之超额总和、`cap = align_glide_carryover_bps / 10000`（`0.35`），若 `excess <= cap + 2%` 则全卖，否则当日卖出 `max(cap, excess - cap)`（剩余 `< 2%` 零碎仓整只清零），数学保证 2 个交易日内收敛。
   - **P0 与 P3-SELL 同日协同**：当日总卖出额 = `max(P0 必须卖出额, 平滑卖出额)`（不相加、P3 绝不截断 P0）；P0 优先按比例卖非目标遗留仓（零碎仓整只清），不足再对目标内风险仓等比例压降；`L2_LOCKED` 统一使用可投资净值（剔除理财）；同代码每日最多 1 条合并 `SELL` 腿，且当日已有卖出腿的代码严禁买入。
   - **Day-1 严格买入约束**：`P3-BUY` 必须严格满足 `post_buy_total_risk_equity <= router_effective_cap`（计入剩余 `UNMANAGED_LEGACY`）。当前 71.8% 遗留权益、`DEFENSIVE 15%` 状态下，Day-1 只卖出约 36.8% 遗留（零碎仓 `159241/159278` 全清）并用空闲现金买入 `159649.SZ` 债基、**当天不买 `LOW_VOL`**；Day-2 清完剩余约 35% 遗留后再以回款建 15% `LOW_VOL` 并补足债基（作废原交接文档 §4.5 Day-1 买入 `159549/159207` 的两条委托）。
4. **无条件 `1+1+2`（≤ 4 只）底盘 + 只向高优先级粘性保留（Upward-Only Sticky）**
   - 取消 150k 切换线，全资金规模统一 `1 VALUE + 1 GROWTH + 2 LOW_VOL`（`chassis_single_etf_per_style_bucket = true`）：
     - `VALUE` 优先序：`159330.SZ > 530050.SH > 510140.SH`（回测含 PIT 备选 `510300.SH`）
     - `GROWTH` 优先序：`159205.SZ > 159337.SZ > 589850.SH > 159290.SZ > 589060.SH > 589330.SH`（回测含 PIT 备选 `510500.SH`；更正旧文档将 `159337` 误作首选的表述，成长首选为 `159205.SZ` 创业板）
     - `LOW_VOL`：`159549.SZ` + `159207.SZ`（回测含 PIT 备选 `512890.SH`/`510880.SH`）
   - **只向高优先级粘性规则**：每个桶按优先级从高到低遍历，选择第一只满足 `(已持有且可持有) 或 (当前可买)` 的成员（`LOW_VOL` 填满 2 名额）。已持有的高优先级标的若仅暂时受阻（如溢价拦截 / `buy_blocked`）则保留不换标；若之前持有的低优先级备选遇到更高优先级主选上市可买，仅升级一次，不来回震荡。
5. **`P1` ETF 移动止盈边界与 `-8%` 硬止损修复**
   - `p1_etf_trailing_sleeves = "SECTOR_PIONEER"`（`v3.3.1` 中行业先导已关闭，故 ETF `P1` 实际处于休眠）；`CHASSIS_*`、`BOND_RESERVOIR`、`UNMANAGED_LEGACY` 均不进 `P1`、不自动建 `position_stop_tracker`。
   - `-8%` 硬止损（`hardStopHit`）严格仅对 `STOCK_BP1` 生效，绝不对 ETF 触发（该修复同步修正了旧版对已建 tracker ETF 误触发 `-8%` 硬止损的 Bug）。
6. **统一无状态 `align_due` 口径与 `v3.3.1` 严格 Schema**
   - 取消 10 日固定周期，满足任一条件即 `align_due = true`：① 持有非目标/遗留风险仓（`target == 0 && held > 0`）；② 档位/风格切换、当日解锁或 P0 触发；③ 任一目标权益标的偏离 `>= 500 bps`（`equity_align_drift_band_bps = 500`）或债基偏离 `>= 1000 bps`（`defensive_bond_reservoir_drift_band_bps = 1000`）。
   - **Schema 严格校验（`>= 3.3.1`）**：所有被读取键显式存在，枚举未知值报错，冗余别名键必须相等（`l1_warn_drawdown_bps = drawdown_stage1_bps = 800`、`l2_normal_trigger_drawdown_bps = drawdown_lock_trigger_bps = l2_hard_lifeline_drawdown_bps = 1350`、`l2_normal_post_breaker_equity_bps = drawdown_normal_post_lock_cap_bps = 1000`、`l2_deconcentration_post_breaker_equity_bps = drawdown_conc_post_lock_cap_bps = 0`、`l2_lock_trade_days = 10`）；彻底移除 `l2_lock_allow_m2_early_release`（不交付 V1 0 触发的死分支，schema 显式拒收该键）。
7. **费率口径更正（F8）**
   - 核验 `super_etf_whitelist_20261115.json`：`159558.SZ` 实际在 33 只东财免五超级 ETF 白名单内（万 0.5 免五，`fee-159558-sz-20261117-v2`）；**`159649.SZ` 不在免五白名单内**，按普通 ETF 计费（万 2.5 最低 5 元）。

---

## 二、`EXP-V3-12` V1 与 R2 实证汇总与人工终审裁决

### 1. R2 JSON 原状与人工有条件批准裁决

- **`EXP-V3-12 R2` 自动结论原状保留**：`EXP_V3_12_V331_ARCHITECTURE_R2.json` 的机器裁决为 **`V3_3_1_NEEDS_REVIEW`**（`exit_code = 1`），原因为 `PROTOCOL_V2` 第 1 条写了 `LEGACY70 穿 -15% 天数 <= 5` 而未限定 `69k`，导致 `LEGACY70_100000` 因 `BP1` 个股 71 笔净亏 `-¥4,986`（已实现 `-¥10,539`）出现 `45` 个穿线日。4 项完整性门槛（`chassis_order_dates`、`chassis_lots_and_capture`、`chassis_commissions`、`account_zero_violations`）全部 `True`（`0` 违规）。
- **人工有条件批准裁决（适用于净值 `< ¥100,000`）**：
  1. 6 个统一账户场景真实峰值回撤 `6/6` 优于 `v3.3.0`（`LEGACY70_100k` True Peak DD `-16.82%` 仍优于 `v3.3.0` `-17.09%`）；
  2. `¥69k` 三组（实盘 6.3 万元、`BP1` 休眠）Calmar 分别为 `1.053` / `1.128` / `1.109`，全部直接超过 `v3.3.0` 的 `0.932` / `1.118` / `0.863`（MaxDD 约 `-9.0%`）；
  3. `BP1` 在 `v3.3.0` 与 `v3.3.1` 之间未改动，两个版本在 `>= ¥100,000` 净值下均未通过 `BP1` 稳定性验证。
- **治理条款（必守，不改参数）**：当账户可投资净值回升至 **`>= ¥95,000`** 时，在 `BP1` 下第一笔主板个股买入指令前**必须先重新验证个股腿**。

### 2. 全窗 VBT 分段审计与 IS / OOS 分拆（`EXP-V3-12` V1，2018-01-02 .. 2026-11-26）

| Arm | Full CAGR / DD / Calmar | IS (`2018-2023`) CAGR / DD | OOS (`2024-2026-11`) CAGR / DD / Calmar | 2026 H2 熊市 |
|---|---:|---:|---:|---:|
| `V3_3_0_WITH_PIONEER` | 6.07% / -13.73% / 0.442 | 4.45% / -13.73% | 9.50% / -11.83% / 0.803 | -1.81% |
| `V3_3_1_CLEAN_NO_PIONEER` | 5.07% / -12.88% / 0.394 | 2.95% / -12.88% | 9.58% / -10.38% / 0.923 | +0.01% |
| `V3_3_1_M2_EARLY_RELEASE` | 5.07% / -12.88% / 0.394 | 2.95% / -12.88% | 9.58% / -10.38% / 0.923 | +0.01% |
| `SHADOW_B_STATIC_4SLEEVE` | 5.04% / -21.91% / 0.230 | 3.33% / -15.95% | 8.65% / -21.91% / 0.395 | -17.42% |
| `SHADOW_B_GRADUAL` | 4.56% / -18.65% / 0.245 | 2.20% / -12.20% | 9.59% / -18.65% / 0.514 | -11.07% |

### 3. 全窗底盘 `RQAlpha 6.3.0` 原生回放（`2018-01-02 .. 2026-10-30`）

| 回放 | Full CAGR | IS CAGR | OOS CAGR | MaxDD | Sharpe | Calmar | 笔数 | 佣金(元) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `V3_3_0_WITH_PIONEER_69000` | 5.29% | 3.56% | 9.03% | -12.30% | 0.522 | 0.430 | 1510 | 5597.27 |
| **`V3_3_1_CLEAN_69000`** | **4.70%** | **3.22%** | **7.88%** | **-11.46%** | **0.541** | **0.410** | **1165** | **4523.01** |
| `SHADOW_B_STATIC_4SLEEVE_69000` | 5.37% | 3.06% | 10.41% | -18.34% | 0.545 | 0.293 | 31 | 138.43 |
| `SHADOW_B_GRADUAL_69000` | 4.41% | 1.48% | 10.87% | -13.69% | 0.545 | 0.322 | 392 | 1674.38 |
| `V3_3_0_WITH_PIONEER_100000` | 5.48% | 3.58% | 9.61% | -12.91% | 0.520 | 0.425 | 1577 | 6433.49 |
| **`V3_3_1_CLEAN_100000`** | **4.65%** | **2.54%** | **9.25%** | **-12.51%** | **0.518** | **0.371** | **1270** | **5392.09** |
| `SHADOW_B_STATIC_4SLEEVE_100000` | 5.49% | 3.17% | 10.56% | -18.26% | 0.558 | 0.300 | 30 | 143.73 |
| `SHADOW_B_GRADUAL_100000` | 4.53% | 1.69% | 10.78% | -13.57% | 0.563 | 0.334 | 404 | 1728.45 |

> **口径局限披露**：上述底盘 RQA 回放仍沿用桶内多只等权老底盘结构，未启用 `1+1+2`、向上粘性与 `align_due`，仅用于验证档位叠加加回撤控制；`v3.3.1` 选标引擎与执行架构检验以下方统一账户回放为准。

### 4. 统一账户原生回放对照（`2024-02/07 .. 2026-10-30`，含双边万 5 滑点，补全漏列的 `CORE25_100000`）

| 场景 | 臂组 | CAGR(净) | MaxDD(净) | 真实Peak DD | 穿-15%天 | Calmar | Sharpe | 摩擦(元) | BP1平仓笔数 / 盈亏(元) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `OOS_CASH_69000` | `V3_3_0_WITH_PIONEER` (V1) | 11.06% | -11.87% | -11.87% | 0 | 0.932 | 0.909 | 726.37 | — |
| `OOS_CASH_69000` | **`V3_3_1_CLEAN_UPWARD_STICKY` (R2)** | **9.54%** | **-9.05%** | **-9.05%** | **0** | **1.053** | **0.966** | **565.02** | 0 / 0.00 |
| `OOS_CASH_69000` | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 3.62% | -11.96% | -11.96% | 0 | 0.303 | 0.367 | 1002.56 | 0 / 0.00 |
| `CORE25_69000` | `V3_3_0_WITH_PIONEER` (V1) | 15.16% | -13.55% | -13.49% | 0 | 1.118 | 1.094 | 626.85 | — |
| `CORE25_69000` | **`V3_3_1_CLEAN_UPWARD_STICKY` (R2)** | **10.15%** | **-9.00%** | **-9.00%** | **0** | **1.128** | **0.974** | **402.91** | 0 / 0.00 |
| `CORE25_69000` | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 4.61% | -12.22% | -12.22% | 0 | 0.377 | 0.436 | 731.11 | 0 / 0.00 |
| `LEGACY70_69000` | `V3_3_0_GRIND25` (V1) | 11.20% | -12.98% | -12.98% | 0 | 0.863 | 0.819 | 462.99 | — |
| `LEGACY70_69000` | **`V3_3_1_CLEAN_UPWARD_STICKY` (R2)** | **9.99%** | **-9.00%** | **-9.00%** | **0** | **1.109** | **0.962** | **418.34** | 0 / 0.00 |
| `LEGACY70_69000` | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 4.82% | -12.12% | -12.12% | 0 | 0.398 | 0.451 | 777.14 | 0 / 0.00 |
| `OOS_CASH_100000` (参考) | `V3_3_0_WITH_PIONEER` (V1) | 11.02% | -14.70% | -14.39% | 0 | 0.750 | 0.859 | 2893.84 | — |
| `OOS_CASH_100000` (参考) | `V3_3_1_CLEAN_UPWARD_STICKY` (R2) | 3.31% | -13.60% | -13.40% | 0 | 0.243 | 0.341 | 3007.93 | 69 / -5041.52 |
| `OOS_CASH_100000` (参考) | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 11.24% | -14.49% | -14.20% | 0 | 0.776 | 0.861 | 3423.24 | 53 / +27339.21 |
| `CORE25_100000` (补列/参考) | `V3_3_0_WITH_PIONEER` (V1) | 8.90% | -14.15% | -13.96% | 0 | 0.629 | 0.642 | 2969.81 | — |
| `CORE25_100000` (补列/参考) | `V3_3_1_CLEAN_UPWARD_STICKY` (R2) | 14.58% | -10.83% | -10.59% | 0 | 1.346 | 1.066 | 2799.89 | 61 / +20534.15 |
| `CORE25_100000` (补列/参考) | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 8.42% | -12.04% | -11.80% | 0 | 0.699 | 0.656 | 3344.47 | 76 / +5055.49 |
| `LEGACY70_100000` (参考) | `V3_3_0_GRIND25` (V1) | 18.37% | -17.29% | -17.09% | 28 | 1.062 | 1.090 | 2916.76 | — |
| `LEGACY70_100000` (参考) | `V3_3_1_CLEAN_UPWARD_STICKY` (R2) | 5.45% | -17.05% | -16.82% | 45 | 0.319 | 0.469 | 2953.05 | 71 / -4986.44 |
| `LEGACY70_100000` (参考) | `V3_3_1_WITH_PIONEER_ABLATION` (R2) | 6.34% | -12.97% | -12.79% | 0 | 0.489 | 0.539 | 3204.41 | 56 / -1021.03 |

- 注：`V3_3_1_NO_STICKY_REF` 在 R2 全部 6 组中与 `V3_3_1_CLEAN_UPWARD_STICKY` 逐笔完全一致；V1 中采用旧版绝对粘性的 69k 结果为 `6.59% / 6.70% / 6.53%`（已由 R2 向上粘性规则修复）。

---

## 三、投资者预期披露与 3 个月治理期

1. **真实收益与回撤预期**：
   - `¥69k` 账户回放（2024-02..2026-10）：年化约 **`9.5%–10.2%`**，MaxDD 约 **`-9%`**，Calmar 约 **`1.05–1.13`**（需明示：**向上粘性规则系见 V1 结果后才修改，故 R2 并非纯样本外结果，存在轻度选择偏差**）。
   - 底盘全窗口（2018-01..2026-10）：`4.70% / -11.46%`，同期静态四桶 `B` 为 `5.37% / -18.34%`。**系统定位仍然是降回撤控制体系，长期收益率并不高于静态四桶基准。**
2. **3 个月策略冻结期与前瞻复盘（至 `2027-02-26`）**：
   - 冻结期内只允许修复工程 Bug（须过跨仓一致性黄金快照测试），不得修改策略参数或新增因子；
   - 新建独立前瞻台账 `~/.local/share/tacticore-v3-prospective-ledger-v331`，每日同步记录 `v3.3.1` 与 **Shadow B（静态四桶）**、**Shadow C（ERC）** 净值；
   - **2027-02-26 复盘判定**：若 `v3.3.1` 收益落后 Shadow B 超过 `5pp` 且最大回撤不更小，启动系统降维简化评估。
