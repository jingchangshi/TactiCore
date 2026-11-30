# EXP-V3-15：V3.5.0 正交架构（E1 相位空间预算 / E2 盾⊕凸性预算 / E3 保 β 标的规范化）预注册协议 V1

状态：`FROZEN_PROTOCOL_V1 / PRE_RESULT`。日期：`2026-11-30`。

冻结声明：本文件在**任何 EXP-V3-15 回测、消融或组合回放运行之前**提交。提交后只允许修正错别字、失效链接或补充运行环境事实，**不得**修改状态定义、阈值、窗口、成本、G1..G7 门禁或晋级规则；任何实质变更必须以新的 `PROTOCOL_V2.md` 版本预注册，V1 产物与结论保持可审计。本实验不得读取已冻结的 `research/results/EXP_V3_15_*` 结果来调整本协议——这些结果在本协议提交时不存在。

预注册前修订：`2026-11-30` 在读取原始任务总纲后、任何 EXP-V3-15 回测运行之前，对齐两处口径：① `THRUST` 仅在空头/调整结构生效；② `G5` 恢复 `±5%` 参数高原并将 `N_cum` 更新为 `65`。修订当时不存在任何 EXP-V3-15 结果。

## 0. 目标与不变量

- **目标**：在 `v3.4.1`（`CASH_EQUIVALENT` 蓄水池）已有签名语义之上，检验三个**经济上正交**的原语能否在**不增加 overlay 分支**的前提下，同时改善反顺周期踏空（V 反转捕获）与风险调整收益：
  - **E1**：单一二维相位空间预算 `resolve_phase_space_budget(L_t, V_t, b1_state)`，取代 `classifyRawRegime` + `ICE_10` 15 日计时器 + `M2` 双悬崖分支；
  - **E2**：`Shield ⊕ Convexity` 分离预算，取代固定 `CORE_40`（15% 低波 + 10% 黄金 + 15% 防御蓄水池）在低预算时把全部权益压成低波的路径；
  - **E3**：保 β 标的规范化，将“超预算降风险（去杠杆到现金）”与“预算内换标的（行业 ETF → 免五成长卫星）”拆成两个独立动作。
- **不变量**：
  1. `v3.1.0..v3.4.1` 已签发布、历史结果、历史夹具 `parity_fixtures_v331/v340/v341.json` 一律只读不可变；历史 `build_v3_release --version <v> --check` 必须保持 `rc=0`。
  2. 不复活 `B2_IMPLIED_EXPECTATION_TILT`、`B1_G5_DIAG`（5% 黄金）、`BP2_BREAKOUT`、黄金/低波 `MA40/60/90` 择时（`RL-066 D2`）、`skfolio ERC` 底盘替换（`RL-067`）。
  3. 不在 `marketRegime.ts` / `v34_reference_engine.py` 上追加第 4 个 if-else overlay；新原语写入独立 `tacticore/v35_reference_engine.py`，v3.4.1 签名路径只作为 A0 基线被调用，不被修改。
  4. `TWO_STAGE_GRADUAL` 控撤（`-8% -> 50%`、`-11% -> 25%`、`-13.5% -> 10 日锁` + 10 日爬坡）、`B1` 756 日 `ERP+B/P` 包络、纯标量 `FVO`、`QualityCore v2`、`BP1` 门槛全部保持不变。
  5. 信号只使用 `T` 日收盘及以前的数据；收盘信号最早 `T+1` 执行。

## 1. External Evidence Gate（8 字段）

三条原语已在 `research/strategy_evidence/STRATEGY_EVIDENCE_REGISTRY.yaml` 登记为 `V35_PHASE_SPACE_BUDGET`、`V35_SHIELD_CONVEXITY_BUDGET`、`V35_BETA_PRESERVING_CANONICALIZATION`（`evidence_as_of = 2026-11-30`）。摘要如下。

### 1.1 E1 二维趋势×宽度相位空间

- **Canonical mapping**：time-series / GTAA 趋势状态 × 市场宽度推力（Zweig breadth thrust）的联合状态映射；本地为 A 股 `pct_above_ma60` / `pct_above_ma20` 的二维化与去计时器化。
- **External tier**：`E3_MIXED_CONDITIONAL`。
- **External conclusion**：趋势与宽度各自有成熟或实践级证据，但“二维联合状态 + 单函数预算”没有可直接迁移的 canonical 论文；Zweig 宽度推力只有实践记录，无同行评审的独立验证。
- **Relevant contradictions**：宽度推力在 A 股熊市高频死猫跳中易假触发；Cederburg 等（2020）证明波动率管理在可投资样本外可因错过反弹而失效；本实验的核心正是检验“去掉冰点前置悬崖 + 5 日快速风格”能否改善踏空而不恶化回撤。
- **Upstream implementation**：`VectorBT` 快速组合研究、`RQAlpha 6.3.0` 原生执行；无现有框架提供本相位空间语义。
- **Existing TactiCore evidence**：`EXP_V3_08_ICEPOINT_RECOVERY`（`M2` 7 触 0 假突破）、`EXP_V3_11_V330_INTEGRATION`、`EXP_V3_12_V331_ARCHITECTURE_R2`。
- **Remaining local gap**：二维状态能否在不使用 `ICE_10` 计时器、不使用“先前 <15% 冰点”前置的条件下，保持或提升 `v3.4.1` 的 Calmar 与 V 反转捕获。
- **Research action**：`LOCAL_ADJUDICATION`。

### 1.2 E2 盾⊕凸性分离预算

- **Canonical mapping**：core-satellite / barbell 构造；`CPPI` 的“floor + multiplier”暴露语义；正偏度使“错过少数反弹月”主导长期结果（Bessembinder 2018）。
- **External tier**：`E3_MIXED_CONDITIONAL`。
- **External conclusion**：core-satellite、CPPI、正偏度均是成熟构造/统计事实，但“低预算下仍常驻 ≥50% 权益预算的高 β 凸性种子”是本地约束，外部无同参数证据。
- **Relevant contradictions**：高 β 种子直接增加回撤风险；`EXP-V3-07` 证明静态低波底盘抗熊有效、底盘内 ERC 未过门槛；`EXP-V3-09` 证明 CPPI 可 0 穿线但压缩正常反弹。
- **Upstream implementation**：`VectorBT` / `RQAlpha` 承担模拟与执行；无外部组合构造器实现本规则。
- **Existing TactiCore evidence**：`EXP_V3_07_LOWVOL_RISK_BUDGET`、`EXP_V3_09_DRAWDOWN_CONTROL_V2`、`EXP_V3_11_V330_INTEGRATION`。
- **Remaining local gap**：`gold 10%`（`±400bps` 带）之外，`E_t = max(0, eff_total - gold_w)` 按 `LOW_VOL <= 50% * E_t` 且 `<= 15%` 切分、卫星 `>= 50% * E_t` 的约束，能否提升 V 反转捕获而不恶化 TrueDD。
- **Research action**：`LOCAL_ADJUDICATION`。

### 1.3 E3 保 β 标的规范化

- **Canonical mapping**：portfolio transition management / implementation shortfall（Perold 1988）——换标的的机会成本与显性成本必须分开计量。
- **External tier**：`E4_OPEN_LOCAL`。
- **External conclusion**：机构级 transition management 承认“保持 β 暴露”是执行目标，但没有针对中国东财免五 ETF 零售账户、以行业 ETF 换成长卫星的 canonical 规则或实证。
- **Relevant contradictions**：`v3.3.1` 的 `REGIME_ONLY` 低换手与“先卖后买”曾产生同日洗盘环路；`EXP-V3-12 R2` 已用 `post-P3-SELL buy_headroom` 修复；本原语不得重新引入高频往返。
- **Upstream implementation**：`RQAlpha 6.3.0` 原生撮合、整手、T+1 与费用；无上游实现本规则。
- **Existing TactiCore evidence**：`EXP_V3_12_V331_ARCHITECTURE_R2`。
- **Remaining local gap**：把“超预算降风险（35%/日到现金，且 `V_t != THRUST`）”与“预算内行业 ETF → `159205.SZ/159337.SZ/589850.SH` 免五成长卫星”分离后，是否能在不增加换手的前提下保留 β、减少现金拖累。
- **Research action**：`NEW_HYPOTHESIS`。

## 2. PIT Tradability Gate（6 要素）

1. **Date-aware universe**：ETF 使用 `v3_snapshot_20261126` 的逐日 `fund_daily_bars` 与 `fund_basic` 上市日；2018–2023 年尚未上市的超级 ETF 按既有冻结替补链映射（`LOW_VOL_CHAIN_TS` / `VALUE_CHAIN_TS` / `GROWTH_CHAIN_TS` / `GOLD_TS` / `BOND_SET_TS`），且替补/目标上市满 20 个交易日后才允许正权重。个股仅作为 A0 的 `BP1` 旁路，不进入 E1/E2/E3 的 ETF 预算原语。
2. **Asset lifetime metadata**：每个标的绑定 `listed_date` / `delisted_date`；早于上市日或晚于退市日的价格强制 `NaN`，不可交易；`NaN` 不得解释为现金、持有或跳过。
3. **Pre-listing fallback handling**：替补链是完整目标契约的一部分；替补未上市或未满足 20 个交易日观察期时，该桶没有可执行正目标，权重留存现金/蓄水池，不得零填充或前向填充。
4. **Missing execution price / suspension & limit-up/down**：`NaN` 保持 `NaN`；停牌（`suspend` / `is_suspended` / `volume == 0`）不可交易；次日开盘涨停或高开 `> +2%` 跳过买入，跌停顺延卖出；绝不虚构涨跌停成交。
5. **Strategy inception**：完整冻结目标首次可合法形成并执行的日期为策略 inception，而非 dataframe 首日。统一窗口：`2018-01-02..2026-11-26`（VBT，`v3_snapshot_20261126` + `v3_aux_20261126`）；RQAlpha 使用 `bundle_20261126_root/bundle`，冻结前核对 bundle 覆盖上界并记录路径与 hash。IS = `2018-01-02..2023-12-29`；OOS = `2024-01-02..2026-11-26`。
6. **Executability of every positive target**：所有 VBT 运行前经 `validate_execution_targets` 零容忍校验；所有 RQAlpha 运行核对 `order_creation_rejected = 0`、现金拒单原因、100 股/份整手、`¥5` 最低佣金、印花税、过户费与 5bp 滑点。任何正目标在 execution timestamp 不可交易即 `NO BACKTEST` / `INVALID_RUN`，不得静默解释。

## 3. 数据契约、窗口与成本

- **冻结数据快照**：`/home/jcshi/.local/share/finance-mcp-ashare/exports/v3_snapshot_20261126` + `v3_aux_20261126`（manifest hash 在运行产物中记录）。如 Wave 2 运行时存在更新的 FinanceMCP research-export，必须先提交 `PROTOCOL_V2.md` 显式更换快照并记录新 manifest hash，**不得**在运行脚本里静默替换。
- **RQAlpha bundle**：`/home/jcshi/.rqalpha/bundle_20261126_root/bundle`；运行时记录 `rqalpha` 版本（必须 `6.3.x`）与 bundle 路径。
- **窗口**：
  - 全窗 VBT：`2018-01-02..2026-11-26`；
  - 全窗原生 RQAlpha 底盘：`2018-01-02..bundle 上界`（不晚于 `2026-11-26`），`¥69,000` 与 `¥100,000` 两档；
  - 统一账户 6 格：`OOS_CASH` 自 `2024-02-01`、`CORE25` / `LEGACY70` 自 `2024-07-01`，均至冻结上界，`¥69,000` 与 `¥100,000`；单一半导体 ETF 起始种子 `0% / 25% / 70%`；
  - 2026H2 压力切片：`2026-07-01..` 冻结上界；
  - `REAL_HOLDINGS_V_REVERSAL` 压力切片：以所有者确认的实盘 **5 只科技/医药 ETF** 最新持仓快照（只读）作为起始组合，回放 `2024-09-02..2024-10-31`「深跌 → 政策放量反转」窗口；V 反转捕获定义：组合在反弹腿 `2024-09-24..2024-10-08` 的累计收益 ÷ 沪深 300 同期累计收益，同时报告完整窗口的真实峰值 TrueDD。`2020-01-20..2020-03-31`（新冠 V 反）仅作为非门禁诊断切片。若运行日无法取得所有者确认的真实持仓快照，该切片判 `BLOCKED_DATA`，**不得**用 `LEGACY70` 或其他种子静默替代。
- **成本与执行**：超级 ETF 佣金 `0.5bp`、最低 `0` 元；普通 ETF 佣金 `2.5bp`、最低 `5` 元、主动单腿 `>= ¥5,000`（`518880.SH`、`159649.SZ` 等非免五 ETF 适用）；主板个股 `2.5bp` 最低 `5` 元 + 卖出印花税 `5bp` + 过户费 `0.1bp`、单笔建仓 `>= ¥8,000`；RQAlpha 双边 `5bp` 显式滑点；100 股/份整手；T+1；收盘信号下一交易日开盘执行。VBT 使用同一费率映射，不得零成本。
- **数据缺失规则**：未知值保持缺失；缺失动量不得零填充参与排名；数据缺口导致的降风险不得归因于策略。

## 4. 基线 A0_V341_CASH

A0 是已签 `v3.4.1` 语义的只读调用：`evaluate_v340_decision` 且 `defensive_reservoir_mode = CASH_EQUIVALENT`。包括：

- `CORE_40`：`15%` 免五低波（`159549.SZ/159207.SZ`）+ `10%` 黄金 `518880.SH`（`±400bps` 带 `[6%,14%]`、单腿 `>= ¥5,000`）+ `15%` 防御蓄水池（天天宝现金，`159649.SZ` 不产生自动买入）；
- `60%` 动态卫星：`1 VALUE + 1 GROWTH` 向上粘性；
- `ICE_10` 15 日 `35%` 阻尼地板（`P0 L2` 锁定时禁用）；
- `B1` 756 日 `ERP+B/P` 双确认包络（`5%` 滞回；`DEFENSIVE` 常态 `25%`）；
- `REGIME_ONLY` 低换手执行（`10%` 卫星漂移带）；
- `TWO_STAGE_GRADUAL` 控撤、纯标量 `FVO`、`QualityCore v2`、`BP1` 门槛。

A0 的参数、规则字节与 `v3.4.1` 发布 `content_hash = 58f5b5acca881d95da364caf6c802efa936e005ce239415483283860b4db4bbe` 完全一致，不重新签名。

## 5. E1 规格：二维相位空间预算

### 5.1 状态定义（全部 stateless，无 2 日确认、无计时器、无冷却）

- **单锚趋势**（价值锚 `000300.SH`；成长锚由 `000905.SH` 与 `399006.SZ` 合成，沿用 FinanceMCP `synthesizeGrowthState`）：
  - `BULL`：`Close > MA60` 且 `MA20 > MA60` 且 `MA20 > MA20[t-5]`；
  - `BEAR`：`Close < MA60` 且 `MA20 <= MA20[t-5]`；
  - 其余 `RANGE`。
- **L_t**：`TrendLevel(value_anchor, growth_anchor)`，两者均取 `BULL/BEAR/RANGE`。
- **V_t** 由以下顺序唯一决定（阈值全部继承已签 `v3.4.1` 参数，不新增调参）：
  1. `THRUST`：`pct_above_ma20[t] - pct_above_ma20[t-5] >= 30pp` 且 `pct_above_ma20[t] >= 40%` 且 `amount_vs_ma20 >= 1.15`，且未被硬失效。**不要求**“近 10 日曾出现 `pct60 < 15%` 且 `pct20 < 15%`”的冰点前置。仅在空头/调整结构（`L_t` 不是“至少一锚 `BULL` 且无 `BEAR`”）时成立；若双锚处于多头结构则按普通广度状态（`EXPANDING/NEUTRAL/WEAK/ICE`）归类，不进入 `THRUST`。
  2. `ICE`：`pct_above_ma60 < 10%`。
  3. `EXPANDING`：`pct_above_ma60 >= 45%` 且 `amount_vs_ma20 >= 0.85`。
  4. `WEAK`：`pct_above_ma60 < 30%`。
  5. 其余 `NEUTRAL`。
- **THRUST 硬失效**：当价值锚与成长锚的 `T` 日收盘**同时**低于各自前 5 个交易日（`t-5..t-1`）的最低收盘价时，`V_t` 不得为 `THRUST`，按上表其余分支重分类。该规则继承 `M2` 的“双锚同日破前 5 日低点”语义，不使用触发日低点的未来信息。
- **风格**：`THRUST` 状态下改用 5 日快速相对强度 `growth_ret5 - value_ret5`：`> +3%` 为 `GROWTH_LEADING`、`< -3%` 为 `VALUE_LEADING`、否则 `BALANCED`（50/50）；非 `THRUST` 状态沿用 20 日风格。该规则用于消除 20 日相位反转在 V 反转初期的踏空。

### 5.2 预算映射

单一函数 `resolve_phase_space_budget(L_t, V_t, b1_state)`：

| 条件（按顺序） | 相位类 | `NEUTRAL` B1 预算 |
|---|---|---:|
| `V_t == THRUST` | `RECOVERY` | `40%` |
| `n_bear == 2`，或 `n_bear >= 1` 且 `V_t == WEAK` | `DEFENSIVE`；若 `V_t == ICE` 则 `ICE` | `25%` / `35%` |
| `n_bull >= 1`、`n_bear == 0` 且 `V_t == EXPANDING` | `OFFENSIVE` | `85%` |
| 其余 | `STRUCTURAL` | `60%` |

`b1_state` 的 `EXTREME_UNDERVAL` / `EXTREME_BUBBLE` 乘子矩阵与 `v3.4.1` 逐项相同（`ICE` 对应已签 `ICE_10` 列）。`ICE` 只在 `DEFENSIVE` 相位类内生效；`THRUST` 优先于 `ICE`。`ICE` 无 15 日窗口，`pct60 >= 10%` 当日即退出。

E1 的预算随后仍经纯标量 `FVO` 与 `TWO_STAGE_GRADUAL` 有效上限截断（语义与 A0 相同），再进入配置构建。E1 的配置构建沿用 A0 的 `CORE_40` 形状（15% 低波 + 10% 黄金 + 卫星），仅预算来源不同。

## 6. E2 规格：Shield ⊕ Convexity 分离预算

单一函数 `resolve_shield_convexity_budget(eff_total, l2_locked)`（`eff_total` 为经 `FVO` 与控撤截断后的有效预算）：

- `l2_locked = True`：`gold_w = low_vol_w = satellite_w = 0`（`L2` 生命线，全部现金；与 A0 锁定态一致）。
- 非 `L2`：
  - `gold_w = min(10%, eff_total)`，保留 `±400bps` 带 `[6%,14%]` 与单腿 `>= ¥5,000` 的既有执行语义；
  - `E_t = max(0, eff_total - gold_w)`；
  - `low_vol_w = min(15%, 50% * E_t)`；
  - `satellite_w = E_t - low_vol_w`，因此恒有 `satellite_w >= 50% * E_t`（高 β 凸性种子）；
  - 单一资产槽（低波或卫星 ETF）目标金额 `< ¥1,000` 时不建立该槽；低波槽不可交易时其权重优先并入 SATELLITE（保持 `E_t` 风险预算与凸性种子），若卫星槽也不可交易则留存现金。不得拆成灰尘仓。
- 卫星内部仍为 `1 VALUE + 1 GROWTH`；`THRUST` 风格按 E1 的 5 日规则。黄金仍为 `518880.SH`，低波链与价值/成长链沿用 A0 冻结身份。
- E2 与 A0 的差异**仅**在预算切分；E1 的相位空间预算与 A0 的 `TWO_STAGE_GRADUAL` / `B1` / `FVO` 保持不变。

## 7. E3 规格：保 β 标的规范化

单一规划器 `plan_beta_preserving_canonicalization(...)`，把两个动作严格分离：

1. **去风险（de-risking）**：仅当 `risk_w > eff_cap + 2pp deadband` 且 `V_t != THRUST` 时触发；每日卖出 **35%** 的超额风险权重到现金，直到回到 `eff_cap`。按“非目标行业 ETF → 其他非目标风险资产 → 目标资产按比例”的固定顺序选卖出标的，结果与输入顺序无关。
2. **标的规范化（canonicalization）**：当 `risk_w <= eff_cap + 2pp` 时，若持有非目标高 β 行业 ETF 且免五成长卫星 `159205.SZ -> 159337.SZ -> 589850.SH`（按优先级取第一只可买）低于 E2 卫星目标，则卖出行业 ETF 并以**等额名义金额**买入成长卫星；总风险预算不下降，不得先卖到现金或低波再买。
3. **THRUST 抑制**：`V_t == THRUST` 时禁止触发第 1 条去风险卖出（保留 β 参与右侧反转），但允许第 2 条等 β 换标的。
4. 单笔换仓名义金额 `< ¥1,000` 不生成；`T+1` 不可卖份额不得卖出；不实现订单 sizing、整手、撮合或费用（由 RQAlpha 原生执行）。

## 8. 严格单步消融

四个臂必须共享同一数据、同一窗口、同一费率与同一执行语义，只按下列顺序增加原语：

- `A0_V341_CASH`：已签 `v3.4.1` `CASH_EQUIVALENT` 路径（只读调用）。
- `E1_PHASE_SPACE`：A0 + E1（只替换状态/预算解析；配置形状仍为 A0）。
- `E2_SHIELD_CONVEXITY`：E1 + E2（替换配置切分；相位预算不变）。
- `E3_BETA_PRESERVING`：E2 + E3（替换超预算与换标的的排序；预算与切分不变）。

不得跨步重基（例如 E2 失败后把 E3 直接叠加到 E1 上）。晋级规则见 §10。

## 9. 评测矩阵与 G1..G7

所有臂均在以下矩阵上评测，G1..G6 逐臂输出作为诊断，`G7` 对每一步跃迁 `A0->E1->E2->E3` 输出边际。

### 9.1 评测矩阵

1. 全窗 VBT `2018-01-02..2026-11-26`（全窗 / IS / OOS / 2026H2 压力）；
2. 全窗原生 RQAlpha `6.3.0` 底盘 `¥69,000` / `¥100,000`（全窗 / IS / OOS / 2026H2）；
3. 统一账户 6 格 `OOS_CASH/CORE25/LEGACY70 × ¥69,000/¥100,000`（净 CAGR、净 MaxDD、真实峰值 TrueDD、穿 `-15%` 天数、Calmar、Sharpe、摩擦、`BP1` 笔数与盈亏）；
4. `REAL_HOLDINGS_V_REVERSAL` 压力切片（见 §3）；
5. LOYO（逐年留一，重点 `ex_2025`）、6 段锚定 Walk-Forward（OOS 年 `2021..2026`）、**18 组 ±5% 参数高原**（E1 8 组：THRUST 跳升/下限/量比与 ICE 阈值；E2 6 组：黄金权重、LOW_VOL 上限与占 `E_t` 比例；E3 4 组：去风险比例与 deadband）、双口径 CSCV PBO（`S=16`）与累积 `N_cum` DSR。高原扰动只用于稳健性评估，绝不回选为新默认参数。

### 9.2 G1..G7（与 `EXP-V3-14` 的七门模板同构，先写死、后看数）

- **G1 IS/OOS + 全窗 Calmar×1.35**：VBT 与 RQAlpha `69k` 同时满足 `IS CAGR > A0`、`IS Calmar > A0`、`OOS CAGR > A0`、`OOS Calmar > A0`，且全窗 Calmar `>= A0 × 1.35`。
- **G2 TrueDD**：全窗 VBT、RQAlpha `69k`/`100k` 的 MaxDD 均 `>= -12%`；6 个统一账户真实峰值 TrueDD 均 `>= -12%`；其中 `¥69k` 三格均 `>= -10%`；全部账户穿 `-15%` 天数之和 `= 0`。
- **G3 2026H2 与 V 反转压力**：
  - G3a：2026H2 压力切片 VBT 与 RQAlpha `69k` 的累计收益 `>= -1.5%` 且 MaxDD `>= -6%`；
  - G3b：`REAL_HOLDINGS_V_REVERSAL` 两段反弹腿的捕获率均 `>= A0` 同腿捕获率 `- 1pp`，且两段完整压力窗口的真实峰值 TrueDD 均不劣于 A0（容差 `10bp`）。`BLOCKED_DATA` 时 G3b 记 `BLOCKED`，最终候选不得因此自动通过，须在结果中显式披露。
- **G4 LOYO ex-2025**：VBT 与 RQAlpha `69k` 的 `ex_2025` Calmar 均严格高于 A0。
- **G5 Walk-Forward + ±5% 参数高原**：RQAlpha `69k` 的 6 段锚定 WF 中，OOS Calmar `>= A0` 的窗口数 `>= 4/6`；最终候选的 18 组 `±5%` 参数高原（见 §9.1 第 5 条）须满足最小增益保留率 `>= 85%`（`retention = (Calmar_variant - Calmar_A0) / (Calmar_candidate - Calmar_A0)`，以 VBT 全窗 Calmar 计算；候选相对 A0 的增益 `<= 0` 时 G5 直接失败）。高原扰动只用于稳健性评估，绝不回选为新默认参数。
- **G6 多重检验**：累积 DSR `>= 0.50`（`N_cum = 44` 历史 V3 试验 + E1/E2/E3 三次新试验 + 18 组参数高原扰动 `= 65`，试验台账随结果提交）且 `PBO_distinct <= 0.50`；同时报告 `PBO_with_perturb`，`> 0.50` 必须在结论中披露为风险，不得隐藏。
- **G7 奥卡姆逐层边际**（每步 `prev -> next`，以 RQAlpha `69k` 与统一账户为准）：
  - `hurdle_ok = (ΔCalmar >= +0.03) OR (TrueDD 改善 >= 0.8pp AND ΔCAGR >= -0.05pp)`；
  - `no_deg = ΔIS CAGR >= -0.15pp AND ΔOOS CAGR >= -0.15pp`；
  - `no_dd_deterioration = 6 个统一账户真实峰值 TrueDD 均不劣于上一层（容差 10bp）`；
  - `pass = hurdle_ok AND no_deg AND no_dd_deterioration`。

## 10. 晋级、拒绝与归档规则

1. 按 `A0->E1`、`E1->E2`、`E2->E3` 顺序逐步计算 G7。**只有 G7 通过的原语才晋级**；未通过者记 `REJECTED`，最终候选固定为最后一个连续通过的层（最简通过组合）。
2. 最终候选（即最简通过组合）必须再通过 G1..G6 才具备 `v3.5.0` 发布候选资格；若最终候选为 A0，则本实验归档为 `NEGATIVE / NO_V350`。
3. 若所有原语都失败，`EXP-V3-15` 整体归档为负结果，不签发 `v3.5.0`、不生成 `parity_fixtures_v350.json`、不改 `MASTER_PLAN_V3.md`。
4. 若 `REAL_HOLDINGS_V_REVERSAL` 为 `BLOCKED_DATA`，可以完成其余评测并输出结果，但最终裁决必须显式标注该缺口；不得用其他场景替代。
5. **禁止**在看到结果后修改任何阈值、窗口、门禁或重跑窗口以追求通过；唯一允许的重跑是完整性 `INVALID_RUN`（数据/框架/整手/费用错误）且必须原样记录原因与新运行。

## 11. 产物

- `research/results/EXP_V3_15_V350_ORTHOGONAL.json`
- `research/results/EXP_V3_15_V350_ORTHOGONAL.md`
- 试验台账（`N_cum=47` 的逐项来源）与所有运行参数、bundle / snapshot hash、rqalpha 版本；
- 若存在通过 G1..G7 的最终候选：另行提交 `PROTOCOL` 结果记录、`AShareInvestor` 策略修订草案与跨仓夹具草案；正式签名与部署留给协调者/所有者，不在本实验自动执行。

## 12. 明确禁止

- 不修改 `research/results/EXP_V3_01..V3_14*`、`parity_fixtures_v331/v340/v341.json`、`v3_offensive_policy_release_v3.1.0..v3.4.1.json`。
- 不对黄金/低波加均线择时，不复活 5% 黄金 `B1_G5_DIAG`，不复活 `B2` / `BP2_BREAKOUT`。
- 不以 `skfolio` ERC 替换底盘，不以本地现金/整手/撮合引擎替换 RQAlpha。
- 不把 E3 的“保 β 换标的”写成变相择时；不把 E1 的 `THRUST` 写成无失效条件的左侧抄底。
