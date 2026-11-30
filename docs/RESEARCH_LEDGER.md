# TactiCore 研究账本

本文件是轻量、只追加的研究知识账本，用于避免后续 Goal 重复已关闭问题；它不是治理框架，也不配套软件。条目状态只使用 `CLOSED`、`REJECTED`、`ACTIVE`、`SUPERSEDED`。

通用重开条件：只有底层策略语义变化、canonical 数据契约变化、框架变化使相关假设失效，或出现新的矛盾证据时，才可重开已关闭条目。每项更窄的重开条件在条目内补充。

## RL-001 Tushare canonical 来源与复权

- 策略：S1 / S2
- 问题：Tushare canonical 数据来源以及 `fund_daily` / `fund_adj` 应如何解释？
- 状态：CLOSED
- 范围：ETF 日收盘、复权因子、交易日历、基金元数据和来源记录。
- 结论：后复权价格定义为 `fund_daily.close × fund_adj.adj_factor`；请求参数、下载时间、质量检查和文件哈希均已保存。`fund_daily` 缺失而 `fund_adj` 存在不等于价格为零，也不授权填补价格。
- 证据：[canonical 数据说明](../data/canonical/README.md)、[来源清单](../data/canonical/provenance.json)、[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)
- 数据快照：2012-01-01 至 2026-08-31 请求；价格 SHA-256 `0ab40b9cf12cb900fa1c3ff53afc35f9963e44e10f67157a007f3fd7e15d8e93`。
- 框架/版本：Tushare Pro；RQAlpha 5.6.5 仅用于缺失日有界对照。
- 重开条件：Tushare 接口/复权定义改变、快照重建产生矛盾，或 canonical 契约变化。

## RL-002 缺失值保持未知

- 策略：S1 / S2
- 问题：缺失行情是否可以静默填充？
- 状态：CLOSED
- 范围：上市前空白、上市后无行情和策略读取。
- 结论：缺失值保持为空；不得前向填充、插值、置零或猜测。
- 证据：[canonical 数据说明](../data/canonical/README.md)、[数据测试](../tests/test_data.py)
- 数据快照：同 RL-001。
- 框架/版本：不适用。
- 重开条件：canonical 数据契约明确变化。

## RL-003 S2 可用性与负信号语义

- 策略：S2 V2
- 问题：`UNAVAILABLE` 是否等于 `NEGATIVE_SIGNAL`，以及 200 日窗口如何取值？
- 状态：CLOSED
- 范围：逐资产趋势均线与信号日资格。
- 结论：两种状态不等价。每个资产独立使用截至信号日最近 200 个有效观测；信号日自身必须有有效价格，否则为不可用。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[策略实现](../tacticore/strategies/multi_asset_trend.py)、[策略测试](../tests/test_multi_asset_trend.py)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x 负责经济筛选，不负责定义信号。
- 重开条件：S2 可用性或窗口语义改变，或出现矛盾数据证据。

## RL-004 月末信号执行时点

- 策略：S1 / S2
- 问题：月末收盘形成的信号何时可执行？
- 状态：CLOSED
- 范围：信号到目标执行日期的映射。
- 结论：不能使用同一收盘价生成并执行信号；最早在下一 canonical 观测日执行。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[策略实现](../tacticore/strategies/multi_asset_trend.py)、[策略测试](../tests/test_multi_asset_trend.py)
- 数据快照：同 RL-001。
- 框架/版本：不适用。
- 重开条件：交易时点或可用信息假设改变。

## RL-005 S2 V1 连续行行为

- 策略：S2 V1
- 问题：连续 200 个 dataframe 行的缺失处理是否可接受？
- 状态：REJECTED
- 范围：V1 严格连续行均线与每月精确目标提交。
- 结论：少量缺失会使资产长期不可用并混杂防御效果；V1 证据与机械月月重平衡不符合要求。
- 证据：[S2 V1 报告](../research/results/S2_BASELINE_ECONOMIC_SCREEN_V1.md)、[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)
- 数据快照：同 RL-001；510500.SS 在 2015-04-13/14 缺失。
- 框架/版本：VectorBT 0.28.x。
- 重开条件：不重开；新语义必须作为新版本研究。

## RL-006 V1 到 V2A 的可用性影响

- 策略：S2 V1 / V2A
- 问题：逐资产有效观测语义对目标和结果影响多大？
- 状态：CLOSED
- 范围：只改变可用性语义，保持每月提交目标。
- 结论：增加 40 个合格资产月，改变 32 个月/40 个资产月的状态和 30 个目标月；影响已完整量化，不再重复。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[变体比较](../research/results/s2_v2_variant_comparison.csv)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x。
- 重开条件：V1/V2A 语义或数据快照改变。

## RL-007 V2A 到 V2B 的提交语义

- 策略：S2 V2A / V2B
- 问题：仅在目标变化时提交是否改变经济信号？
- 状态：CLOSED
- 范围：相同月末目标，不同目标提交频率。
- 结论：V2A 与 V2B 的信号目标相同；V2B 只省略不变目标的重复提交，绩效差异来自不再把组合漂移机械重置，而非新信号。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[变体比较](../research/results/s2_v2_variant_comparison.csv)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x。
- 重开条件：目标生成或 `SIGNAL_CHANGE_ONLY` 定义改变。

## RL-008 S2 VectorBT 经济筛选

- 策略：S2 V2B
- 问题：冻结基线是否具备继续做权威执行验证的经济证据？
- 状态：CLOSED
- 范围：完整期、基准、分期和基本风险收益。
- 结论：经济筛选已完成并支持进入 RQAlpha；这不等于生产可用或参数稳健。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[基准比较](../research/results/s2_v2_benchmark_comparison.csv)、[分期结果](../research/results/s2_v2_period_performance.csv)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x。
- 重开条件：策略语义、数据快照或 VectorBT 核心执行假设改变。

## RL-009 S2 滚动区间证据

- 策略：S2 V2B
- 问题：既有滚动 3 年/5 年表现如何？
- 状态：CLOSED
- 范围：已定义的全部滚动窗口。
- 结论：滚动证据已生成并完成解释；当前 Goal 不重复计算或扩展。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[滚动结果](../research/results/s2_v2_rolling_performance.csv)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x。
- 重开条件：策略语义、数据快照或滚动检验设计改变。

## RL-010 S2 成本敏感性

- 策略：S2 V2B
- 问题：既有 15/30/50 bps 成本敏感性是否完成？
- 状态：CLOSED
- 范围：既定单边总成本情景。
- 结论：成本敏感性已完成；成本提高会削弱表现，但既有范围内未单独否定策略。
- 证据：[S2 V2 审计](../research/results/S2_DECISION_AUDIT_V2.md)、[成本结果](../research/results/s2_v2_cost_sensitivity.csv)
- 数据快照：同 RL-001。
- 框架/版本：VectorBT 0.28.x 原生成本参数。
- 重开条件：策略换手语义、成本假设或执行工具改变。

## RL-011 S2 通用信号可信度

- 策略：S2 V2B
- 问题：是否还需要通用信号可信度审计？
- 状态：CLOSED
- 范围：数据、缺失、可用性、时点、V1/V2 和一般经济筛选。
- 结论：上述问题均已关闭；后续只在新矛盾证据指向具体条目时有界重开，不再做宽泛审计。
- 证据：RL-001 至 RL-010。
- 数据快照：同 RL-001。
- 框架/版本：见各引用条目。
- 重开条件：通用重开条件之一成立，并指出具体矛盾条目。

## RL-012 S2 V2B 冻结目标日程

- 策略：S2 V2B
- 问题：执行实验的固定输入是什么？
- 状态：CLOSED
- 范围：仅目标变化后的下一观测日与十个资产目标权重。
- 结论：冻结日程共 103 个执行日；执行实验不得在 RQAlpha 内重算信号。
- 证据：[冻结目标](../research/results/s2_v2_frozen_targets.csv)、[冻结日程测试](../tests/test_s2_rqalpha_validation.py)
- 数据快照：CSV SHA-256 `9cc5a8e70751f274cb7c4f900784400bd8de684450833ba6d4034fd75ca70b61`。
- 框架/版本：输入由 TactiCore 策略语义生成，与 RQAlpha 版本无关。
- 重开条件：S2 V2B 策略语义明确变更并建立新版本。

## RL-013 RQAlpha 5.6.5 冻结目标回放

- 策略：S2 V2B
- 问题：RQAlpha 5.6.5 原生执行能否忠实实现冻结目标？
- 状态：SUPERSEDED
- 范围：相同初始资金、费用、滑点、撮合、区间与冻结目标。
- 结论：经济性仍在，但 34 个现金相关失败状态与 `SIGNAL_CHANGE_ONLY` 共同造成持久留空；主导问题是资金不足整单拒绝。该执行版本已被 RL-014 的上游能力取代，历史证据不改写。
- 证据：[5.6.5 执行报告](../research/results/S2_RQALPHA_EXECUTION_VALIDATION_V1.md)、[原生汇总](../research/results/s2_rqalpha_native_summary.csv)
- 数据快照：同 RL-012；评价区间 2013-03-29 至 2026-08-31。
- 框架/版本：RQAlpha 5.6.5。
- 重开条件：仅当需要复核控制组完整性或新证据与控制结果矛盾。

## RL-014 RQAlpha 上游原生执行闭环

- 策略：S2 V2B
- 问题：上游原生能力能否关闭主导资金不足执行缺口？
- 状态：CLOSED
- 范围：冻结输入下比较 5.6.5 控制、6.3.0 兼容控制、6.3.0 原生部分成交，并检查 6.4.0 上游标签。
- 结论：6.3.0 的 `partial_fill_on_insufficient_cash` 将现金整单拒绝降为 0、显著偏离执行日由 34 降至 5、现金权重大于 5% 的检查月由 49 降至 2，同时未实质破坏经济证据；采用上游，不做本地现金预留。
- 证据：[上游执行闭环报告](../research/results/S2_RQALPHA_UPSTREAM_EXECUTION_CLOSURE_V1.md)、[版本比较](../research/results/s2_rqalpha_upstream_comparison.csv)、[上游原生汇总](../research/results/s2_rqalpha_upstream_native_summary.csv)
- 数据快照：同 RL-012；评价区间 2013-03-29 至 2026-08-31。
- 框架/版本：采用 RQAlpha 6.3.x；检查 RQAlpha 6.4.0 标签但不将未发布到 PyPI 的版本纳入依赖。
- 重开条件：RQAlpha 升级改变该开关、订单/撮合/账户语义，或新执行证据出现实质矛盾。

## RL-015 S2 粗粒度参数平台与稳健性

- 策略：S2 V2B / Research Candidate R1
- 问题：200 个有效观测的趋势窗口是否处于宽泛、经济稳定的参数平台，而非孤立历史最优点？
- 状态：CLOSED
- 范围：仅比较预先声明的 `160/180/200/220/240`；冻结 canonical 数据、资产池、防御资产、有效观测、月末信号、下一观测日执行、`SIGNAL_CHANGE_ONLY`、等额 sleeve、成本、滑点、初始资金和 VectorBT 路径。
- 结论：五点全样本收益风险差异平滑，四个既有分期均保持正 CAGR 和 Sharpe，3 年/5 年滚动中位数及运营负担相近；决策为 `PASS_S2_PARAMETER_PLATEAU`，保持透明基线 `trend_window = 200`，不选择历史表现最好的邻点。S2 冻结为 Research Candidate R1，但不构成生产批准或真正前瞻样本外证据。
- 证据：[参数平台报告](../research/results/S2_PARAMETER_PLATEAU_V1.md)、[全样本与运营汇总](../research/results/s2_parameter_plateau_summary.csv)、[固定分期](../research/results/s2_parameter_periods.csv)、[滚动证据](../research/results/s2_parameter_rolling.csv)
- 数据快照：同 RL-001；评价区间 2013-03-29 至 2026-08-31，前瞻证据截止线为 2026-08-31。
- 框架/版本：VectorBT 0.28.5；仅使用原生组合记录，参数判定编排保留在一次性实验中。
- 重开条件：S2 R1 冻结语义或 canonical 数据契约变化，VectorBT 变更使结果不可复现，或未来前瞻影子证据与平台结论发生实质矛盾。

## RL-016 S2 Research Candidate R1 冻结

- 策略：S2 V2B / Research Candidate R1
- 问题：进入真正前瞻观察前，R1 的可复现身份、输入边界与替换规则是什么？
- 状态：CLOSED
- 范围：200 个有效观测、月末收盘信号、下一 canonical 观测日执行、`SIGNAL_CHANGE_ONLY`、既有资产池/防御资产/成本/缺失值语义，以及 RQAlpha 6.3 原生资金不足部分成交。
- 结论：S2_R1 于 commit `68c31b88e8432bee8078aa233a2b95ab414afdb6` 的已验证历史基线冻结；historical cutoff 为 2026-08-31，prospective start 为 2026-09-01。身份、框架版本与关键输入 SHA-256 见 [manifest](../research/shadow/s2_r1/candidate_manifest.json)。任何实质语义或数据契约变更均创建下一顺序候选版本，不改写 R1。
- 证据：[R1 前瞻协议报告](../research/results/S2_R1_PROSPECTIVE_PROTOCOL_V1.md)、[协议](../research/shadow/s2_r1/README.md)。
- 数据快照：RL-001 的冻结 canonical；价格 SHA-256 `0ab40b9cf12cb900fa1c3ff53afc35f9963e44e10f67157a007f3fd7e15d8e93`，交易日历 SHA-256 `ad942a3e1e3e3ae4b7703ea5319ec12793d484b4c49423181682357a1a9d7512`。
- 框架/版本：VectorBT 0.28.5；RQAlpha 6.3.0。
- 重开条件：不重开 R1；新语义、新 canonical 契约或不兼容框架变化必须产生新的候选版本。

## RL-017 S2 前瞻影子协议 V1

- 策略：S2 Research Candidate R1
- 问题：如何在不重做历史研究的前提下，积累真正前瞻 evidence？
- 状态：ACTIVE
- 范围：候选专属 data vintages、as-of 驱动的月度 decision record、追加式 execution evidence、评审资格与候选完整性规则。
- 结论：协议 V1 已预注册。中期完整性复核不得早于 12 个日历月；production-candidate review 资格为至少 18 个日历月且至少 10 个真实 target-change 执行事件。没有预设收益门槛；当前尚无足够前瞻 observation。
- 证据：[协议](../research/shadow/s2_r1/README.md)、[记录表](../research/shadow/s2_r1/observations.csv)、[R1 前瞻协议报告](../research/results/S2_R1_PROSPECTIVE_PROTOCOL_V1.md)。
- 数据快照：historical cutoff 2026-08-31；前瞻数据仅接受严格晚于该日期的 candidate-specific vintage。
- 框架/版本：不新增框架；决策沿用冻结策略语义，执行证据沿用 RQAlpha 6.3.x 原生结果。
- 重开条件：只在 manifest/协议无法保持身份、历史/前瞻隔离或 as-of 正确性时有界修订协议；不得因短期表现重开或优化 R1。

## RL-018 S3A 透明行业轮动基线

- 策略：S3A China Sector Rotation V1
- 问题：预声明的 120 有效观测、top-3、月频正动量行业 ETF 轮动是否值得进入稳健性研究？
- 状态：REJECTED
- 范围：11 个按非收益 metadata 规则选取的 A 股行业 ETF；独立 Tushare canonical，截止 2026-08-31；`SIGNAL_CHANGE_ONLY`、1/3 固定 sleeve、511010.SS 防御、VectorBT 经济筛选。
- 结论：覆盖门槛和低触达约束成立，但 after-cost CAGR 5.81%、Sharpe 0.363、最大回撤 -52.43% 未达预声明 floor，且相对行业等权的 CAGR/回撤/Sharpe/Calmar 均不优，决策 `REJECT_S3A_BASELINE`。不得通过参数微调重开。
- 证据：[S3A 报告](../research/results/S3_SECTOR_BASELINE_V1.md)、[universe](../research/results/s3_sector_universe_v1.csv)、[benchmark 比较](../research/results/s3_sector_benchmark_comparison_v1.csv)。
- 数据快照：价格 SHA-256 `337c28cc52c04f8b5257a8feffb7d1c508248cab10595466c8c69d758556a4a6`；日历 SHA-256 `13f4240ee6531415e3ea7638d9691af01290e97da3607446246d3dc8f96e51e6`。
- 框架/版本：Tushare Pro；VectorBT 0.28.5。
- 重开条件：仅当 S3A V1 语义、universe 契约或 canonical 数据契约改变时作为新版本研究；不得以本轮收益结果或更优参数重开。

## RL-019 S3B 行业趋势广度状态过滤基线

- 策略：S3B China Sector Breadth Regime Filter V1
- 问题：严格多数行业处于正 120 有效观测趋势时持有广泛行业篮子，能否改善同机制 ungated basket？
- 状态：REJECTED
- 范围：复用 RL-018 的冻结 universe/data；120 observation、严格 `breadth > 0.50`、至少 8 eligible、月频、`SIGNAL_CHANGE_ONLY`、511010.SS 防御。
- 假设来源：在已观察 S3A 失败及行业等权更强后提出，属于 historical follow-up hypothesis，不是 OOS。
- 结论：最大回撤相对 ungated 改善 8.52pp，但 CAGR 低 2.64pp（超过预声明 2pp 上限），Sharpe/Calmar 也未提高，决策 `REJECT_S3B_BREADTH_BASELINE`。
- 证据：[S3B 报告](../research/results/S3B_SECTOR_BREADTH_BASELINE_V1.md)、[状态](../research/results/s3b_sector_breadth_states_v1.csv)、[比较](../research/results/s3b_sector_breadth_comparison_v1.csv)。
- 数据快照：复用 RL-018；价格 SHA-256 `337c28cc52c04f8b5257a8feffb7d1c508248cab10595466c8c69d758556a4a6`。
- 框架/版本：VectorBT 0.28.5。
- 重开条件：仅当 S3B 语义、universe 或 canonical 契约作为新版本变化；不得调 threshold/lookback 重开。

## RL-020 S3C 行业固定 Sleeve 趋势过滤基线

- 策略：S3C China Sector Sleeve Trend Filter V1
- 状态：REJECTED
- 问题：逐行业 120 有效观测绝对趋势能否改善同机制 fixed-sleeve basket？
- 范围：复用 RL-018 universe/data；每行业固定 1/11，正趋势持有、负或不可用 sleeve 转 511010.SS，月频 `SIGNAL_CHANGE_ONLY`。
- 假设来源：在观察 S3A/S3B 后提出，仅属 historical follow-up，不是 OOS。
- 结论：回撤改善 10.30pp，但 CAGR sacrifice 2.51pp，Sharpe/Calmar 未提高，`REJECT_S3C_BASELINE`。
- 证据：[S3C 报告](../research/results/S3C_SECTOR_SLEEVE_BASELINE_V1.md)、[比较](../research/results/s3c_sector_sleeve_comparison_v1.csv)。
- 重开条件：仅新策略版本或数据/universe 契约变化；不得参数救援。

## RL-021 S4A inverse-volatility baseline

- 策略：S4A_INVERSE_VOL_V1；状态：REJECTED。
- 问题/范围：60 个有效日收益 inverse-vol 是否优于同 eligible set 的等权多资产配置；少于 6 个资产全防御。
- 结论：CAGR 10.88%、Sharpe 0.981 均高于等权，但最大回撤 -22.48% 略差于 -22.33%，未达到预注册的 3pp 改善门槛，`REJECT_S4A_BASELINE`。
- 证据：[报告](../research/results/S4A_INVERSE_VOL_BASELINE_V1.md)；冻结协议 `0d245b9`；canonical 同 RL-001。
- 重开条件：新策略语义、canonical 或 universe 契约变化；不得以 cap/optimizer/参数调优重开。

## RL-022 S8A equity/bond trend baseline

- 策略：S8A_EQUITY_BOND_TREND_V1；状态：REJECTED。
- 问题/范围：510300 的 200 有效观测趋势能否在 511010 之间形成低维护股债切换。
- 结论：CAGR 1.80%、最大回撤 -51.92%、Sharpe 0.193，弱于股票与静态 50/50 comparator，`REJECT_S8A_BASELINE`。
- 证据：[报告](../research/results/S8A_EQUITY_BOND_TREND_BASELINE_V1.md)；冻结协议 `0d245b9`；canonical 同 RL-001。
- 重开条件：新策略语义或 canonical 契约变化；不得调趋势窗口重开。

## RL-023 S27A trend + inverse-vol baseline

- 策略：S27A_TREND_INVERSE_VOL_V1；状态：CLOSED。
- 问题/范围：保持 S2 同一趋势状态和 P/N 风险预算，仅用 60 日 inverse-vol 重分配 active sleeves 是否改善风险调整效率。
- 假设来源：已观察 S2 evidence 后的 historical follow-up，不是 OOS。
- 结论：相对已修正为 `SIGNAL_CHANGE_ONLY` 的只读 S2 reproduction，CAGR 7.79% vs 6.16%、最大回撤 -12.50% vs -26.18%、Sharpe 1.015 vs 0.628；`ADVANCE_S27A_TO_ROBUSTNESS`，基线问题关闭。此前账本遗留 R1 comparator 数字，现仅作事实一致性更正，不重跑、不改变策略或决策。
- 证据：[报告](../research/results/S27A_TREND_INVERSE_VOL_BASELINE_V1.md)；correctness revision Protocol V2 `ae218d7`；canonical 同 RL-001。
- 重开条件：下一问题仅可为预注册 robustness；不得修改本基线以追逐结果。

## RL-024 S30 static strategic-allocation reference

- 策略：S30_REFERENCE_V1；状态：CLOSED。
- 范围：510300/513500/518880/511010 固定各 25%，年频再平衡的复杂度基准。
- 结论：CAGR 9.92%、最大回撤 -15.04%、Sharpe 1.114、Calmar 0.660；`REFERENCE_BASELINE`，不作 alpha pass/fail。
- 证据：[报告](../research/results/S30_STATIC_STRATEGIC_ALLOCATION_V1.md)；冻结协议 `0d245b9`；canonical 同 RL-001。
- 重开条件：只有静态配置或 canonical 契约明确变化。

## RL-025 S27A inverse-vol sizing robustness

- 策略：S27A_TREND_INVERSE_VOL_V1；状态：CLOSED。
- 问题/范围：在冻结 S27A 基线周围，仅以 160/180/200/220/240 趋势窗口和 40/60/80 波动窗口的单因素邻域，检验 inverse-vol active sizing 是否稳定；复用既有固定分期、3Y/5Y 滚动和 15/30/50 bps 成本语义。
- 外部映射：`VOL_SCALED_TREND`，E3；Kim/Tse/Wald 的缩放反证保留，问题仅为本地 ETF sizing transfer。
- 结论：实验层 evaluator 精确复现修正后的 200/60 基线；所有预声明参数、分期、滚动和 50 bps 成本门槛均通过，决策 `ADVANCE_S27A_TO_EXECUTION_REVIEW`。它不授权 RQAlpha、前瞻或生产。
- 证据：[报告](../research/results/S27A_ROBUSTNESS_V1.md)、[协议](../research/batches/batch_02/PROTOCOL.md)；canonical 同 RL-001。
- 重开条件：执行 review 发现具体矛盾，或 S27A 语义、canonical 契约或 VectorBT 核心假设变化；不得选择邻域最佳参数。

## RL-026 S4B canonical ERC ETF transfer

- 策略：S4B_ERC_RISK_PARITY_V1；状态：CLOSED。
- 问题/范围：官方上游 Riskfolio-Lib 是否能在 TactiCore 声明的 Python 环境可靠安装，从而开始预注册的无杠杆 ERC ETF transfer。
- 外部映射：`ERC_RISK_PARITY`，E2 established method；软件可用性不等同于经济优越性。
- 结论：当前 7.3.0 需要 `scipy>=1.16.1`，与项目 `>=3.10,<3.13` 的跨版本解析不兼容；决策 `BLOCK_S4B_UPSTREAM_DEPENDENCY`。没有本地 solver、旧版替代、ERC 权重或历史绩效证据。
- 证据：[报告](../research/results/S4B_ERC_TRANSFER_V1.md)、[协议](../research/batches/batch_02/PROTOCOL.md)。
- 重开条件：官方当前上游依赖在项目 Python 范围可靠解析；届时必须新建协议，不能把本 block 当作 ERC 经济失败。

## RL-027 S10A unlevered volatility-targeting adjudication

- 策略：S10A_UNLEVERED_VOL_TARGETING_V1；状态：CLOSED。
- 问题/范围：固定 25/25/25/25 base、20 个有效对齐日收益、10% target、[0,1] 无杠杆 scale，是否相对同 timing/cost 的月频静态控制带来本地风险调整增量。
- 外部映射：`VOL_TARGETING`，E3；Moreira/Muir 支持与 Cederburg 等反证均保留，结论不外推至文献争议。
- 结论：R1 因默认前填充违反有效对齐收益语义而无效；Protocol V2 后的唯一 rerun 以 `fill_method=None` 通过绝对、相对与非退化门槛，决策 `ADVANCE_S10A_VOL_TARGETING_TO_ROBUSTNESS`。结果不是前瞻或生产资格。
- 证据：[报告](../research/results/S10A_VOL_TARGETING_V1.md)、[无效运行记录](../research/results/INVALID_RUN_BATCH_02_R1.md)、[Protocol V2](../research/batches/batch_02/PROTOCOL_V2.md)；canonical 同 RL-001。
- 重开条件：仅 robustness、语义/canonical/VectorBT 变化或具体正确性矛盾；不得由历史结果改 target 或 lookback。

## RL-028 S27A frozen-target RQAlpha execution review

- 策略：S27A_TREND_INVERSE_VOL_V1；状态：BLOCKED。
- 问题/范围：171 个冻结的月频 S27A execution targets 能否在 RQAlpha 6.3.0 原生账户中覆盖全期回放，并满足 fidelity、现金与经济门槛。
- 结论：VectorBT 从首个 execution date 精确复现 Batch 02 baseline；但本地 RQAlpha bundle 在首个 frozen date `2012-06-01` 不识别 511010.XSHG，未产生可信原生指标。决策 `BLOCK_S27A_EXECUTION_ENVIRONMENT`，不创建候选。
- 证据：[报告](../research/results/S27A_RQALPHA_EXECUTION_REVIEW_V1.md)、[冻结 schedule](../research/results/s27a_v1_frozen_targets.csv)、[Protocol V2](../research/batches/batch_03/PROTOCOL_V2.md)。
- 重开条件：可覆盖完整冻结 schedule 的 RQAlpha bundle，或明确的原生数据契约变化；不得改 target 或以本地执行替代。

## RL-029 S10A unlevered volatility-targeting robustness

- 策略：S10A_UNLEVERED_VOL_TARGETING_V1；状态：REJECTED。
- 问题/范围：对冻结 20 日/10% 无杠杆 overlay 做单因素窗口与 target 邻域、固定分期、3Y/5Y rolling 和 15/30/50 bps 成本审查。
- 结论：V4 有效重跑的绝对、相对邻域、scale、rolling 与 50 bps 门槛通过；按冻结字面固定分期 MaxDD `<=` static MaxDD 规则，只有 1/4 分期通过，未达 3/4。决策 `REJECT_S10A_ROBUSTNESS`，不运行 RQAlpha。
- 证据：[报告](../research/results/S10A_ROBUSTNESS_V1.md)、[Protocol V4](../research/batches/batch_03/PROTOCOL_V4.md)、[R2](../research/results/INVALID_RUN_BATCH_03_R2.md)、[R3](../research/results/INVALID_RUN_BATCH_03_R3.md)。
- 重开条件：仅新策略语义、canonical/VectorBT 契约变化或具体新矛盾证据；不得调 window 或 target 救援。

## RL-030 S4C canonical ERC skfolio transfer

- 策略：S4C_CANONICAL_ERC_SKFOLIO_TRANSFER_V1；状态：CLOSED。
- 问题/范围：在 Python 3.10–3.12 可解析的官方 skfolio `RiskBudgeting` variance long-only/equal-budget 路径下，对 S2 risk universe 以 61 对齐价格/60 收益做无杠杆 ERC transfer，并与同 eligible set equal/inverse-vol 比较。
- 结论：3.10/3.11/3.12 resolver 均通过；风险覆盖 87.13%，ERC CAGR 10.91%、MaxDD -18.35%、Sharpe 1.058，满足绝对和 inverse-vol 相对门槛，决策 `ADVANCE_S4C_ERC_TRANSFER_TO_ROBUSTNESS`。S4B Riskfolio-Lib block 保持不变；没有本地 solver。
- 证据：[报告](../research/results/S4C_ERC_SKFOLIO_TRANSFER_V1.md)、[比较](../research/results/s4c_erc_skfolio_comparison_v1.csv)、[Protocol](../research/batches/batch_03/PROTOCOL.md)。
- 重开条件：下一问题仅可为预注册 S4C robustness；不得通过 ERC 参数调优、替换 S4B 历史或跳过 upstream 路径重开。

## RL-031 PIT tradability contract

- 状态：CLOSED。RQAlpha lifecycle 与 local universe 12/12 一致；正执行目标必须同时 active 和有有限正 canonical price，完整 target 的首个合法 execution date 定义 strategy inception。
- 证据：[影响审计](../research/results/PIT_TRADABILITY_IMPACT_AUDIT_V1.md)、[lifetime audit](../research/results/asset_lifetime_audit_v1.csv)。

## RL-032 signed MaxDD semantics

- 状态：CLOSED。MaxDD 为负值，较少负值更好；no-worse 统一为 `candidate >= comparator`，不得用裸反向比较。

## RL-033 Batch 04 corrected local decisions

- 状态：CLOSED。S2 R1 PIT integrity pass；S27A Batch 03 environment block 与 S10A robustness reject 均被 correctness review supersede，分别恢复 execution-review eligibility；S4C 恢复 robustness eligibility。没有运行后续阶段。
- 证据：[Batch 04](../research/results/BATCH_04_COMMUNITY_BACKED_PIT_CORRECTNESS_CLOSURE.md)。

## RL-034 VectorBT PIT validation enforcement

- 状态：CLOSED。`run_target_weights` 必须显式接收 lifecycle-derived tradability mask 与 lifetimes；遗漏 PIT context 立即失败，不提供通用绕过开关。
- 结论：此为研究 contract plumbing，不改变 S2 冻结策略、数据、targets 或历史经济语义。

## RL-035 S27A PIT-corrected native execution review

- 状态：CLOSED。161 个 PIT-legal frozen targets 严格重现 Batch 04 VectorBT baseline；RQAlpha 6.3.0 target-only replay 全日期处理、无额外日期、零 cash rejection，所有预注册 fidelity 和经济 gates 通过。
- 结论：`ADVANCE_S27A_TO_CANDIDATE_FREEZE_REVIEW`，不创建 candidate 或 shadow。
- 证据：[报告](../research/results/S27A_RQALPHA_EXECUTION_REVIEW_V2.md)。

## RL-036 S10A PIT-corrected native execution review

- 状态：CLOSED。161 个 PIT-legal frozen targets 严格重现 Batch 04 VectorBT baseline，tracking 与经济门槛通过；但 RQAlpha 原生记录一个 cash rejection，违反零容忍 gate。
- 结论：`DO_NOT_ADVANCE_S10A_EXECUTION`；不得以本地现金缓冲、手工 sizing 或 retry 修补。
- 证据：[报告](../research/results/S10A_RQALPHA_EXECUTION_REVIEW_V1.md)。

## RL-037 S4C bounded ERC robustness

- 状态：CLOSED。固定中心 60-return 严格重现 Batch 04，40/60/80 return windows、固定 periods、3Y/5Y rolling 与 50bps cost gates 均通过；P95 maximum weight 51.84% 作为 concentration 风险保留。
- 结论：`ADVANCE_S4C_TO_EXECUTION_REVIEW`，本批不运行其 RQAlpha。
- 证据：[报告](../research/results/S4C_ROBUSTNESS_V1.md)。

## RL-038 Batch 05 earned stage decisions

- 状态：CLOSED。Protocol V1/V2 的实现缺陷均作为 INVALID_RUN 由 V3 完整 rerun 取代；外部 evidence tier 未变，S2 R1 未改动。
- 证据：[Batch 05](../research/results/BATCH_05_EARNED_STAGE_VALIDATION.md)、[Protocol V3](../research/batches/batch_05/PROTOCOL_V3.md)。

## RL-039 Batch 05 principal architect review

- 状态：CLOSED。独立复核 Batch 05 冻结证据、Windows 开发引导与权威文档后，选定唯一下一 Goal 为 `S4C_AUTHORITATIVE_EXECUTION_REVIEW`；`AWAIT_BATCH_05_ARCHITECT_REVIEW` 前沿关闭。
- 范围：S2 / S27A / S10A / S4C 阶段处置、开发解释器固定与归属正确的文档同步。不重跑、不修改冻结结果、不创建候选、不运行 S4C RQAlpha。
- 结论：S2 保持 `FROZEN / PROSPECTIVE_SHADOW_ACTIVE` 且仍是唯一前瞻候选；S27A 保留 candidate-freeze review 资格但推迟（与 S2 趋势信号机制重叠度高）；S10A 维持 `DO_NOT_ADVANCE_S10A_EXECUTION`，不得以本地现金/retry/sizing 修补；S4C 获得 execution review 并被选为下一 Goal，集中度作为执行审查诊断证据保留。Windows 开发引导为 resolver/toolchain skew 而非项目 typing 缺陷，处置为固定 Python 3.11 开发解释器并记录于 README。
- 证据：[Batch 05 principal architect review](../research/results/BATCH_05_PRINCIPAL_ARCHITECT_REVIEW_V1.md)、[Batch 05](../research/results/BATCH_05_EARNED_STAGE_VALIDATION.md)。
- 重开条件：仅当 Batch 05 冻结证据出现矛盾、S2 候选完整性失败、canonical 数据契约或框架语义变化时才可重开；不得以历史收益、参数偏好或“换名重做”重开。

## RL-040 S4C authoritative RQAlpha execution review

- 状态：CLOSED。Protocol V2 下对 committed 161 个 S4C 冻结目标执行一次 RQAlpha 6.3.0 原生 target-only 回放，全部预注册 gate 通过。
- 范围：冻结 60-return center、既有 S4C 经济语义与 PIT 契约。不重跑 40/80、不添加集中度 cap、不在 RQAlpha 内重算信号/波动/ERC 权重。
- 结论：`ADVANCE_S4C_TO_CANDIDATE_FREEZE_REVIEW`。RQAlpha CAGR 12.0929%、signed MaxDD -18.3512%、Sharpe 0.7758、cash rejection 0、平均 execution-date total absolute weight deviation 0.3246%、material dates 3/161（1.86%：两个 >5pp 单资产差异都有具体 native 原因，第三个是最大单资产偏差 3.84pp、现金残差 3.80% 的组合层偏离，不产生 5pp 条目）、平均现金 0.1399%。V1 的 `1e-12` reproduction 判据不可跨平台达成，作为 INVALID_RUN R1 保留并由 Protocol V2 的数值 portability 容差替代；该项替代不放松任何 native gate。集中度（P95 max weight 51.84%、maximum 66.35%）仍是未消除的风险特征。本条目只授予 candidate-freeze review 资格，不授权启动该阶段。
- 证据：[S4C execution review V2](../research/results/S4C_RQALPHA_EXECUTION_REVIEW_V2.md)、[Protocol V2](../research/batches/s4c_execution_review/PROTOCOL_V2.md)、[INVALID_RUN R1](../research/results/INVALID_RUN_S4C_EXECUTION_R1.md)。
- 重开条件：仅在 canonical 数据契约、S4C 经济语义或 RQAlpha 订单/撮合/账户语义变化，或出现具体矛盾证据时；不得以集中度、历史收益或参数偏好为由改参数、加 cap 或重跑窗口。

## RL-041 研究优先级决策（Batch 05 之后的首个独立选择）

- 状态：CLOSED。在候选实现之前完成一次独立 RESEARCH_PRIORITY_DECISION，比较 A（S4C candidate-freeze review）、B（S27A candidate-freeze review）、C（只保留 S2 前瞻影子并等待）、D（开启新的经济正交本地缺口），并把结果作为 Commit 先行提交。
- 范围：只做优先级裁决与 Goal 授权；不实现候选、不激活前瞻、不重跑历史、不修改任何冻结产物或 S2。
- 结论：选定 **A**，唯一主 Goal 为 `S4C_CANDIDATE_FREEZE_REVIEW`。判据与 `STRATEGY_RESEARCH_MAP` 的未来选择规则一致（相关性、证据质量、经济正交、低实现自由度、机制区分度），历史 CAGR 不参与排序。S4C 同时满足阶段已获得资格、实现自由度接近零、机制与 S2 不同；S27A 与 S2 共用趋势信号故继续推迟；C 不减少任何当前可减少的不确定性；D 需先过 External Evidence Gate 与 PIT Tradability Gate，成本与数据挖掘风险更高。它同时确认候选人名额是稀缺预算：是否占用取决于 S4C 冻结审查自身的终局裁决，而不是本次优先级决策。
- 证据：[research priority decision](../research/results/RESEARCH_PRIORITY_DECISION_V1.md)、[Goal](goal.md)。
- 重开条件：仅当 S4C 冻结审查终局裁决出现新矛盾证据、S2 候选完整性失败，或候选预算/前瞻注意力分配需要用户决策时；不得用历史收益或“换名重做”重开本次排序。

## RL-042 S4C 候选冻结审查与 S4C R1 身份

- 状态：CLOSED。对已通过 transfer、PIT correctness、bounded robustness 与 RQAlpha 6.3.0 原生执行的 S4C 经济身份做一次只读候选冻结审查，不作任何优化。
- 范围：只读核对冻结目标 SHA-256、结构与 PIT、canonical/config/策略 hash、框架版本与已接受机器产物的一致性。不重跑 40/80、VectorBT 历史或 RQAlpha 历史。
- 结论：`FREEZE_S4C_RESEARCH_CANDIDATE_R1`。存在唯一无歧义的权威证据链；经济身份全部维度可从源代码与冻结产物核对；canonical provenance 完整（截至 `2026-08-31`）；PIT inception 为 `2013-04-01`；upstream/execution 语义可固定（skfolio 1.0.6 / RQAlpha 6.3.0）；historical/prospective 边界可干净划定。集中度裁决为 `ACCEPT_AS_KNOWN_CANDIDATE_RISK`（P95 最大权重 51.84%、历史最大 66.35%、effective assets median 6.23 / P05 3.24），不得以 cap 消除或据此改参。同时明确 `material_asset_difference`（单资产 >5pp）与 `material_portfolio_tracking_date`（组合层总绝对偏差 >5pp）是两个不同的量，历史条件下后者多于前者，不得声称每个组合层跟踪日期都有已记录的原生单资产原因；历史结论与 V2 gate 不改写。
- 结论边界：S4C R1 为**已冻结研究候选**，`prospective_activation = NOT_ACTIVE`；前瞻影子激活是独立的下一项决策，本条目不授权。候选身份与预注册前瞻协议见 [S4C R1](../research/shadow/s4c_r1/README.md) 与 [manifest](../research/shadow/s4c_r1/candidate_manifest.json)，审查记录见 [S4C candidate-freeze review](../research/results/S4C_CANDIDATE_FREEZE_REVIEW_V1.md)。RL-001 到 RL-041 的内容未改写。
- 重开条件：仅在 canonical 数据契约、S4C 经济语义或 RQAlpha 订单/撮合/账户语义变化，或出现具体矛盾证据时；不得以集中度、历史收益、短期前瞻回撤或参数偏好为由改参数、加 cap 或重跑窗口。前瞻期出现连续亏损或跑输基准只能是 `STRATEGY_PERFORMANCE_WEAK`。

## RL-043 10% portfolio objective 可行性历史诊断

- 状态：CLOSED。
- 问题/范围：只使用**已经冻结**的 `S2_R1` 与 `S4C_R1` 目标，按其提交日并集上的粗粒度固定权重
  （100/0、75/25、50/50、25/75、0/100）构造**派生组合目标**，是否已经构成可信的无杠杆 ~10%
  历史路径。不重跑组件、不搜索权重、不加杠杆、不加集中度 cap、不创建候选。
- 外部映射：组合构造本身不是新策略族，不创建新 canonical mapping；S2 `E1_MATURE`、
  S4C `E2_ESTABLISHED_METHOD`、S30 `E1_MATURE` 均不变。
- 结论：`OBJECTIVE_FEASIBILITY_DECISION = FEASIBLE_WITH_EXISTING_COMPONENTS`。主窗口
  （2013-04-01 至 2026-08-31）内部固定 blend 最高 after-cost CAGR 为 10.4849%（25/75）；50/50 为
  9.2696%，且 signed MaxDD -15.9165% 优于任一单独 anchor。共同窗口（2014-01-15 起，含 S30）
  50/50 为 10.8404%、25/75 为 11.8127%，S30 为 9.9249%，预注册规则给出
  `COMPLEXITY_CLEARS_S30_HURDLE`。两个冻结机制的日收益相关性 0.7835、下行相关性 0.6541；
  所有 blend 的分期与 3Y/5Y 滚动 CAGR positive share 均为正（滚动占比 100%）。派生 blend 使用
  `DERIVED_UNION_TARGET_SUBMISSION`，**不**保持 S2 单独执行政策，也**不**等于 standalone `S2_R1`；
  两个 anchor 单独回放并作为各自候选的 correctness 参照。
- 结论边界：历史可行性不等于未来收益；不激活 `S4C_R1` 前瞻影子、不创建任何组合候选、不构成生产
  批准。当前最大缺口是**前瞻证据**，不是缺少 alpha 策略：S30 单独即达 9.92%，25% 权重的 S2 相对
  加权 anchor 只抬高约 0.11–0.18pp，其价值主要体现在回撤与机制分散。
- 证据：[可行性报告](../research/results/PORTFOLIO_OBJECTIVE_10P_FEASIBILITY_V1.md)、
  [协议 V3](../research/batches/portfolio_objective_10p/PROTOCOL_V3.md)、
  `research/results/portfolio_objective_10p_*.csv`。
- 数据快照：canonical 同 RL-001；组件冻结目标 SHA-256 `9cc5a8e7…0b61`（S2）与
  `f7bf398d…7e47`（S4C）保持不变。
- 框架/版本：VectorBT 0.28.5 组合记录；skfolio 1.0.6 / RQAlpha 6.3.0 仅作为组件既有证据的版本。
- 重开条件：仅在 canonical 数据契约、组件经济语义或框架语义变化，或出现具体矛盾证据时；不得以
  历史收益、集中度或短期前瞻表现为由改参数、加 cap、搜索权重或重跑组件。

## RL-044 研究优先级决策 V2（10% portfolio objective 之后）

- 状态：CLOSED。
- 问题/范围：在组合可行性历史诊断完成、且未创建任何组合候选之后，决定下一单位研究预算投向
  A（S4C R1 前瞻影子激活决策）、B（只保留 S2 前瞻影子）、C（组合候选/执行审查）、D（新的经济
  正交 return source）还是 E（只改进组合/风险度量）。
- 结论：选定 **A**，唯一主 Goal 为 `S4C_R1_PROSPECTIVE_SHADOW_ACTIVATION_DECISION`。判据是本地
  remaining gap 的减少量、证据质量、机制区分度与实现自由度；历史 CAGR 未参与排序。S2 前瞻影子
  已在运行，因此 B 不减少最大不确定性；组合可行性依赖较高的 S4C 权重而 S4C 前瞻观测为零；S4C 与
  S2 机制不同，前瞻信息更具区分度；C 在缺少 S4C 前瞻证据时过早且会叠加不确定性；D 无本地 gap
  支持且数据挖掘风险高；E 缺乏具体 correctness gap。
- 时间价值：`S4C_R1` 的 `first_eligible_prospective_signal = 2026-09-30` 且不可回溯；本决策记录
  该时间价值，但时间压力不得覆盖 research correctness。
- 边界：本条目**不**激活前瞻影子、**不**修改 R1 manifest、**不**生成 observation、**不**创建组合
  候选；激活（若获授权）必须由独立 activation artifact / state 记录生命周期转换。
- 证据：[RESEARCH_PRIORITY_DECISION_V2](../research/results/RESEARCH_PRIORITY_DECISION_V2.md)、
  [可行性报告](../research/results/PORTFOLIO_OBJECTIVE_10P_FEASIBILITY_V1.md)。
- 重开条件：仅当 S4C 激活决策被明确否决、出现新矛盾证据，或候选/前瞻注意力分配需要用户决策时；
  不得用历史收益、叙事或"换名重做"重开本次排序。

## RL-045 S4C R1 前瞻影子激活与前瞻 readiness 闭环

- 策略：S4C Research Candidate R1
- 状态：ACTIVE
- 问题/范围：`S4C_R1` 是否已满足全部 activation correctness 条件，可以从某个明确时刻开始按
  预注册协议收集未来 prospective evidence。只做生命周期裁决与证据契约；不重跑历史、不生成
  observation、不创建 vintage。
- 结论：`ACTIVATION_IMPLEMENTATION_GATE = PASS`（对 corrective commit `4c14281`）之后，独立
  activation 裁决为 `ACTIVATE_S4C_R1_PROSPECTIVE_SHADOW`。候选身份、historical/prospective
  边界、first eligible signal（`2026-09-30`）、vintage 契约、decision/execution 分离、
  append-only 与 idempotency 契约、candidate-integrity 与 performance-weakness 分离、
  冻结框架版本全部通过；无必须在 activation 前解决的 correctness blocker。S2 与 S4C 双 shadow
  的合并维护负担评估为月频、机械、无新增依赖，因此不构成 `DEFER` 理由。
- 生命周期表示：activation 由候选级 lifecycle artifact
  [activation.json](../research/shadow/s4c_r1/activation.json) 记录；
  `candidate_manifest.json` 的 `prospective_activation = NOT_ACTIVE` 作为**历史冻结身份**保持不变，
  不得原地改写。activation 不创建 `S4C_R2`，不改变经济/执行/数据语义，不添加集中度 cap。
- 证据契约：`research/batches/s4c_activation/PROTOCOL.md`（V1）冻结 activation state schema、
  机器可读 `ACTIVATION_DECISION:` 裁决行、canonical vintage 位置（`research/shadow/s4c_r1/vintages/<as-of>/`，
  位置校验先于任何 vintage 文件访问）、显式 `--as-of`、decision 先行与 append-only 记录契约。
  最小 runner 为 `research/experiments/run_s4c_r1_shadow.py`（只读校验 + 唯一写入门）。
- 结论边界：`prospective observations = 0`；本条目**不是**前瞻绩效结论、不是生产批准、不是组合建议，
  也**不**消除集中度（P95 最大权重 51.84%、历史最大 66.35%、median effective assets 6.23 / P05 3.24，
  仍为 `ACCEPT_AS_KNOWN_CANDIDATE_RISK`，前瞻期只记录不修补）。Commit A 的三个提交
  （`29933f8` 预注册、`23c5cf6` 与 `4c14281` corrective pre-decision）均先于任何真实前瞻运行。
- 证据：[activation decision V1](../research/results/S4C_R1_PROSPECTIVE_ACTIVATION_DECISION_V1.md)、
  [预注册协议](../research/batches/s4c_activation/PROTOCOL.md)、[S4C R1 候选协议](../research/shadow/s4c_r1/README.md)、
  [manifest](../research/shadow/s4c_r1/candidate_manifest.json)、[lifecycle artifact](../research/shadow/s4c_r1/activation.json)、
  [research priority decision V2](../research/results/RESEARCH_PRIORITY_DECISION_V2.md)。
- 数据快照：canonical 同 RL-001；冻结目标 SHA-256 `f7bf398d…1227e47` 未变；candidate manifest
  SHA-256（归一化）`09469df0…6cd908` 未变。
- 框架/版本：skfolio 1.0.6 / RQAlpha 6.3.0 / VectorBT 0.28.5 / pandas 2.3.3 / numpy 1.26.4 /
  tushare 1.4.29（与冻结 manifest 一致）；无新增依赖。
- 重开条件：仅当 canonical 数据契约、S4C 经济语义或 RQAlpha 订单/撮合/账户语义变化，或出现具体
  矛盾证据时；不得以集中度、历史收益、短期前瞻表现或时间压力为由改参数、加 cap、改写 R1 或
  重写 activation 语义。真实前瞻 observation 只能按协议在 `2026-09-30` 及之后的月末 signal 形成。

## RL-046 双候选前瞻证据路径审计

- 策略：S2 Research Candidate R1 与 S4C Research Candidate R1（跨候选结构审计）
- 状态：CLOSED
- 问题/范围：两个活动前瞻候选的 prospective path 是否存在**相同或候选级**的正确性缺口；
  不实现修复、不激活候选、不生成 observation、不下载数据。
- 结论：审计识别出 7 项共享阻塞——机器可验证 provenance、`price_as_of` 与 `calendar_as_of`
  区分、阻止晚到 decision 重建的时间上界、Git 分离的 decision/execution 证据、append 前
  完整的 execution 行、RQAlpha evidence path/hash 绑定、失败/重复操作不改变 evidence bytes。
  候选级差异：S2 的 canonical vintage 位置与 observation 路径未被 CLI 授权、provenance 不透明、
  decision 时间未 seal、无 execution 写入器；S4C 的 lifecycle 与写入路径控制更强，但 activation
  review 曾高估 `record_generated_at >= signal_date` 的证明力，且 provenance 真实性与 execution
  完整性同样未关闭。已有 S4C activation 仍是有效 lifecycle 授权，但**不**证明 Foundation V1 正确性。
- 结论边界：S2 **不得**补造 S4C 风格的历史 activation artifact；S4C 候选 README 的 pre-activation
  行文与 `verify_s4c_r1_candidate.py` 的 header-only 假设登记为**非阻塞**历史文档/实现不一致，
  不得仅为"当前化"改写候选历史或削弱不可变 manifest 契约。
- 证据：[双候选前瞻审计 V1](../research/results/DUAL_CANDIDATE_PROSPECTIVE_AUDIT_V1.md)、
  [Foundation 预注册协议](../research/batches/prospective_evidence_foundation/PROTOCOL.md)。
- 数据快照：canonical 同 RL-001；两个 `observations.csv` 均仅表头（`0` 行）；不存在任何
  candidate vintage 目录；未下载、未冻结、未查看任何真实 2026-09 市场数据。
- 重开条件：仅当出现新的候选级矛盾证据，或 canonical 数据契约/框架语义变化使本次审计失效时；
  不得以"再审计一次"为由重做本次通用审计。

## RL-047 研究优先级决策 V3（双候选前瞻证据 foundation）

- 策略：N/A（研究优先级裁决，不涉及策略语义）
- 状态：CLOSED
- 问题/范围：在选项 A（S2+S4C 双候选 Foundation V1）、B（只修 S4C）、C（新策略/S27A/Theme）、
  D（现在创建 portfolio candidate）、E（等到 2026-09-30）之间独立排序。
- 结论：`DECISION = A`，`SELECTED_NEXT_GOAL = PROSPECTIVE_EVIDENCE_FOUNDATION_V1_FOR_S2_AND_S4C`
  （加权 95 / 100）。拒绝 B，因为一个严格的 S4C 加一个宽松的 S2 不等于可信的双候选前瞻证据；
  拒绝 C/D，因为在现状证据链可信之前扩大自由度或叠加组合层不确定性；拒绝 E，因为它会在证据路径
  仍有缺陷时不可逆地浪费第一个合格前瞻周期。
- 授权范围：只授权 Foundation 实现与 readiness 判定（provenance 机器验证、as-of 语义分离、
  signal-day temporal seal、decision/execution 分离 append-only、execution 完整性、RQAlpha
  evidence 绑定、候选 CLI 授权收紧、只读 verifier 未来兼容性）；**不**授权任何 observation、
  vintage 证据形成、候选身份/语义修改、组合候选或新策略工作。
- 证据：[研究优先级决策 V3](../research/results/RESEARCH_PRIORITY_DECISION_V3.md)、
  [双候选前瞻审计 V1](../research/results/DUAL_CANDIDATE_PROSPECTIVE_AUDIT_V1.md)、
  [Foundation 预注册协议](../research/batches/prospective_evidence_foundation/PROTOCOL.md)。
- 数据快照：canonical 同 RL-001；两个候选 `prospective observations = 0`。
- 重开条件：仅当 Foundation 被判为 `BLOCKED_BY_PROSPECTIVE_CORRECTNESS`，或出现新的独立
  correctness/优先级证据时；不得以历史收益、叙事或 2026-09-30 的时间压力重开本次排序。

## RL-048 Prospective Evidence Foundation V1 实现闭环与 readiness 判定

- 策略：N/A（前瞻证据机制，不涉及策略经济语义）
- 状态：CLOSED
- 问题/范围：在两个活动候选产生第一条真实前瞻 observation 之前，把 prospective path 收紧到
  machine-verified 正确性标准：冻结 universe 身份、vintage provenance 真实性、decision 与
  execution 的 temporal seal、append 前完整的 execution 行，以及 authoritative RQAlpha
  evidence 到 execution 行的派生绑定。不产生 observation、不创建 vintage、不接触 2026-09 数据。
- 结论：`PROSPECTIVE_FOUNDATION_DECISION = PROSPECTIVE_FOUNDATION_READY_WITH_NONBLOCKING_LIMITATIONS`。
  独立 C2C review 对 `a3c01c1` 判定的三处 P1 与后续审计发现的 native 生产链缺口均已关闭：
  P1-A 生产 snapshot 只能使用 `config/universe.csv` 与 canonical provenance，且下载前必须与候选
  manifest 冻结 hash 一致，provenance 逐项绑定 symbol → tushare_symbol → 两端点 ts_code；
  P1-B execution_date 由 artifact execution_timestamp 的上海本地日历日派生，并强制
  `decision seal < execution_timestamp <= artifact_generated_at <= execution record_generated_at`
  与 `execution_close <= execution_timestamp`，生产时钟不可注入；
  P1-C/P1-D execution 行只由 SHA-bound artifact 派生，artifact 内嵌 RQAlpha native facts 且解析时
  重新推导校验，native 生产链直接消费 callback 形状的 analyser / order events / replayed_dates。
- 结论边界：Foundation READY 只表示机制足以开始收集真实 forward evidence，**不**表示 S2_R1、S4C_R1
  或任何组合具备生产资格；portfolio promotion 继续禁止，且不得据此重开新 alpha、Theme Rotation、
  S27A 或组合候选工作。
- 证据：[Foundation V1 完成与 readiness 判定](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1.md)、
  [Foundation 预注册协议](../research/batches/prospective_evidence_foundation/PROTOCOL.md)、
  [双候选前瞻审计 V1](../research/results/DUAL_CANDIDATE_PROSPECTIVE_AUDIT_V1.md)。
- 数据快照：canonical 同 RL-001；两个候选 `observations.csv` 均仅表头（`0` 行）；不存在任何
  candidate vintage 目录；未下载、未冻结、未查看任何真实 2026-09 市场数据。
- 重开条件：仅当出现新的候选级 contradiction、canonical 数据契约/框架语义变化，或真实前瞻 cycle
  暴露具体 correctness 缺陷时；不得以"再审计一次"、历史收益或时间压力重做本次闭环。
- 后续状态：本条的 readiness 判定已被 **RL-049 撤销**（clean Linux CI 失败）。本条作为审计历史
  保持不变，不重写；替代记录见 [Foundation V1 errata / revocation](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1_ERRATA.md)。

## RL-049 Foundation V1 readiness 撤销与最终更正闭包

- 策略：N/A（前瞻证据机制，不涉及策略经济语义）
- 状态：CLOSED（由 RL-050 关闭）
- 问题/范围：RL-048 宣布的 `PROSPECTIVE_FOUNDATION_READY_WITH_NONBLOCKING_LIMITATIONS` 是否被
  可执行证据支持。范围限定为 clean-environment correctness closure：S4C 冻结语义的跨平台可重现性
  契约、production execution artifact 的生成时间权威、一条集成的 dual-candidate
  production-path readiness drill，以及 GitHub HEAD CI。不产生 observation、不创建 vintage、
  不接触 2026-09 数据、不修改候选身份或策略经济语义。
- 结论：readiness **撤销**。GitHub Actions 在审计时的 `main` HEAD
  `74613246aab3d93cf381239f3ab499a58f96b555` 上 `pytest = 6 failed / 436 passed`、workflow
  `conclusion = failure`（run `34854103876`；前一 run `34853395374` 同样失败）。失败全部指向
  「S4C 冻结语义无法再现 committed 冻结目标日程」，其判据是**跨环境逐字节 / `1e-12` 精确相等**。
  同一源码在 clean Linux（WSL Ubuntu + `uv sync --frozen`，Python 3.11.16）逐项复现该结果，
  而在本地 Windows 为 `442 passed`，即 RL-048 的 READY 只由单一平台证据支撑。
  当前真实状态：
  `FOUNDATION_V1_READINESS_STATUS = READINESS_REVOKED_PENDING_CORRECTION`、
  `PROSPECTIVE_FOUNDATION_IMPLEMENTATION_GATE = FAIL`、
  `PROSPECTIVE_FOUNDATION_DECISION = BLOCKED_BY_PROSPECTIVE_CORRECTNESS`、
  `CURRENT_FRONTIER = PROSPECTIVE_FOUNDATION_V1_FINAL_CORRECTIVE_CLOSURE`。
- 结论边界：这不否证 Foundation 已实现的不变量（snapshot 身份、temporal seal、artifact→metrics
  绑定），也不代表策略语义变化；它只说明 readiness 断言超出了证据。差异的**可接受性**尚未裁决，
  必须先做有界的 `S4C_PORTABILITY_DIAGNOSIS`，之后才允许预注册可移植 reproduction 契约；
  不得跳过诊断直接放宽容差，也不得跳过、xfail、平台条件禁用或删除精确身份检查。
  本条**不**授权任何候选提升、组合候选、portfolio promotion、S27A 或新策略工作。
- 证据：[Foundation V1 errata / revocation](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1_ERRATA.md)、
  [原始 readiness 判定](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1.md)（历史，不修改）、
  [INVALID_RUN R1](../research/results/INVALID_RUN_S4C_EXECUTION_R1.md)（同类 platform-bound
  reproduction 判据的先例）、[Platform evidence](../research/results/PHASE_A_WINDOWS_NATIVE_PORTABILITY_AUDIT_V1.md)。
- 数据快照：canonical 同 RL-001；两个候选 `observations.csv` 仍仅表头（`0` 行）；无候选 vintage
  目录；未下载、未冻结、未查看任何真实 2026-09 市场数据；冻结目标文件与两个 candidate manifest
  未被本次更正触碰。
- 重开条件：本条在更正闭包完成并由独立 review 判定 `PROSPECTIVE_FOUNDATION_IMPLEMENTATION_GATE`
  后才可关闭；不得以历史收益、时间压力或"再审计一次"替代可执行证据，也不得在未完成诊断的情况下
  以容差调整关闭本条。

## RL-050 Foundation V1 最终 revalidation 与 READY 恢复

- 策略：N/A（前瞻证据机制，不涉及策略经济语义）
- 状态：CLOSED
- 问题/范围：RL-049 撤销后的有界更正闭包是否真的把 readiness 恢复到可执行证据支持的状态。
  范围只含 S4C 跨环境可移植性契约、production execution artifact 时间权威、集成
  dual-candidate production-path drill、本地质量门与 clean Linux CI 的复核；不产生 observation、
  不创建 vintage、不接触 2026-09 数据、不修改候选身份或策略经济语义。
- 结论：`PROSPECTIVE_FOUNDATION_IMPLEMENTATION_GATE = PASS`、
  `PROSPECTIVE_FOUNDATION_DECISION = PROSPECTIVE_FOUNDATION_READY`。
  更正链（`3183387..c70e74e`）逐条复核自 repository history。关键判定：
  (1) S4C 跨环境差异被独立分类为 `NUMERICALLY_EQUIVALENT`——两个环境的求解器输入指纹逐位相同
  （`450a6619…1903c`，149 RISK / 23 fallback），solver 为显式 CLARABEL（tol_gap 1e-9），
  Linux max |Δw| `2.7996468267524333e-05`、mean `6.891444410562036e-07`、support 与
  maximum-weight 身份变化均为 0，同路径经济指标差异落在已冻结 V2 尺度内；
  (2) 以预注册的 `S4C_PORTABLE_REPRODUCTION_CONTRACT_V1` 分离「artifact identity 精确」与
  「cross-platform solver re-derivation 允许 `ABS_TOL = 1e-4`、`REL_TOL = 0`」，结构不变量
  继续精确，历史 byte-exact audit 保留为平台绑定的历史证据路径；
  (3) production execution artifact 不再接受调用方对 `artifact_generated_at`、
  `execution_timestamp`、`execution_date` 或目标位置的权威，未来观测在收盘前不可能被封存；
  (4) 集成 production-path drill 与 clean Linux CI 均通过：run `34873004632`（head `c70e74e`）
  `conclusion = SUCCESS`、`pytest = 462 passed / 0 failed`、无跳过/xfail/平台条件禁用步骤。
- 结论边界：READY 只表示前瞻证据机制可信，**不**表示 S2_R1、S4C_R1 或任何组合具备生产资格；
  prospective observations 仍为 `0`，S4C 集中度仍是已登记 known risk（不得以 cap 修补）。
  真实 RQAlpha execution adapter 尚未在真实输出上运行；它的首次真实使用仍是 future cycle 的边界，
  不构成 Foundation correctness limitation。本条不授权任何候选提升、组合候选或新策略工作。
- 证据：[Foundation V1 revalidation V1](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1_REVALIDATION_V1.md)、
  [Portable reproduction contract V1](../research/batches/prospective_evidence_foundation/PORTABLE_REPRODUCTION_CONTRACT_V1.md)、
  [Foundation V1 errata / revocation](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1_ERRATA.md)、
  [原始 readiness 判定](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1.md)（历史，不修改）。
- 数据快照：canonical 同 RL-001；两个候选 `observations.csv` 仍仅表头（`0` 行）；无候选 vintage、
  无 execution artifact；未下载、未冻结、未查看任何真实 2026-09 市场数据；两个 candidate manifest、
  S4C activation、S4C 冻结目标文件与 historical canonical 数据均未被更正闭包触碰。
- 重开条件：仅当出现新的候选级 correctness contradiction、canonical 数据契约/框架语义变化，
  或真实前瞻 cycle 暴露具体 Foundation correctness 缺陷时；不得以历史收益、集中度、时间压力或
  "再审计一次"重开本条，也不得据此启动新 alpha、S27A、Theme Rotation 或组合候选工作。

## RL-051 Foundation V1 READY 的独立本地复现验证

- 策略：N/A（前瞻证据机制验证，不涉及策略经济语义）
- 状态：CLOSED
- 问题/范围：RL-050 恢复 READY 的本地可执行判据，在治理 closeout（`ab8916b`）之后的独立会话中
  是否仍可在本地 Windows 完整重现。范围只含 CI 同构验证链执行、S4C portability 诊断数值交叉核对
  与冻结 identity 逐项复核；不修改实现代码、不修改候选身份、不产生 observation、不创建 vintage、
  不接触真实 2026-09 数据。这是确认性验证，不重开也不修改 RL-050 的判定。
- 起因：可观察的环境事实——本地 `.venv` 失效（其 python.exe 指向已不存在的 uv CPython 3.11.15），
  使 RL-050 的本地声明在修复前不可测试；修复仅作用于 gitignored 本地环境
  （`uv sync` 重供给 CPython 3.11.16，仓库文件零改动）。
- 结论：`FOUNDATION_V1_LOCAL_WINDOWS_REVALIDATION_GATE = PASS`、
  `NEW_CORRECTNESS_BLOCKER_FOUND = NO`。8/8 验证链命令 exit 0：ruff check、ruff format --check、
  mypy、S4C portability diagnostic（`within_contract = true`、1932 elements、0 exceeding、
  max |Δw| `1.1102230246251565e-16`）、pytest `462 passed / 0 failed / 0 skipped`、三项 candidate
  verification。本地诊断 `returns_window_sha256` 与 committed Linux 基线逐位一致（`450a6619…`）；
  冻结目标 `observed_normalized_sha256 f7bf398d…1227e47` 未变；S4C manifest 13 个
  `frozen_identity_artifacts` 按官方 CRLF→LF 规范化口径 13/13 一致；两个 `observations.csv`
  仍仅表头；无 `vintages/`、无 `execution_artifacts/`。
- 结论边界：READY 判定不变，候选资格不变，开发冻结
  （`FROZEN_PENDING_REAL_PROSPECTIVE_TIME`）不变；本条不授权任何候选提升、组合候选或新策略工作。
- 证据：[Foundation V1 本地 Windows 独立 revalidation 审计 V1](../research/results/FOUNDATION_V1_LOCAL_WINDOWS_REVALIDATION_V1.md)、
  [Foundation V1 revalidation V1](../research/results/PROSPECTIVE_EVIDENCE_FOUNDATION_V1_REVALIDATION_V1.md)（RL-050）、
  [committed Linux 诊断基线](../research/results/S4C_NUMERICAL_PORTABILITY_DIAGNOSTIC_LINUX_V1.json)。
- 数据快照：canonical 同 RL-001；审计起点 `ab8916b1fdd574e01479dcb53fe62714e01aa81d`
  （governance closeout），working tree clean。
- 重开条件：仅当推送后 CI 失败、后续同链重现出现 mismatch，或真实前瞻 cycle 暴露具体
  Foundation correctness 缺陷时；"再验证一次"本身不构成重开理由。

## RL-052 所有者授权：仓库外月度编排器与有界迁移研究 Goal
- 状态：CLOSED（授权记录；不是研究结论）
- 日期：2026-11-12。授权人：仓库所有者（用户），原话要点：前瞻周期要按月可靠执行；迁移研究应尽早启动而不是等到 2026-11-30；同意豁免"禁止调度器"；DECISION 提交同时推送到远程。
- 授权 1（豁免）：Foundation V1 文本"禁止调度器、daemon、通知"的适用范围是本仓库内。允许在仓库**外**（AShareInvestor `scripts/forward-cycle/`）放一个只调用冻结 CLI 的编排器，按月末交易日触发 EXACT_2026_09_30_DECISION_RUNBOOK 的各步；不得修改本仓库任何文件语义；失败即停、不重试写入、不回填；DECISION 提交同时推送。2026-09-30 与 2026-10-30 两个窗口已错过，**永久不回填**（观测数 0，前瞻时钟自首个真实 DECISION 起算）。
- 授权 2（有界 Goal）：`ACCOUNT_INVESTABLE_ALLOCATION_TRANSFER_V1`，范围仅限验证趋势/风险状态倾斜在本账户可买品种集、约 6.9 万元规模、真实费率与整手约束下是否成立。引用 RL-043（S8A 反证）、RL-036；重开理由：资产池契约变化（QDII 溢价不可买，新增 512890/511360），不是同一问题改名。协议必须先于任何结果提交（预注册）；新文件仅放 `research/batches/transfer_v1/`、`data/transfer_v1/`、`research/results/ACCOUNT_*_V1.*`。
- 仍然禁止：修改 S2_R1/S4C_R1 的 manifest、activation、冻结目标、策略/可交易性/RQAlpha 适配器源码、冻结身份内 runner；覆盖 `data/canonical/`；搜索融合权重；给 S4C 加上限；把本研究结果称为 S2/S4C 的版本。
- 结论边界：本条不授权任何候选提升或生产使用；S2_R1、S4C_R1 仍非生产候选。
- 证据：AShareInvestor `docs/design-20261111/30_DECISIONS_20261111.md`、`31_TRANSFER_RESEARCH_GOAL.md`；`scripts/forward-cycle/README.md`。
- 重开条件：编排器写入了违反协议的记录；或迁移研究越出 §1 边界。

## RL-053 ACCOUNT_INVESTABLE_ALLOCATION_TRANSFER_V1：A2 趋势倾斜历史配对裁决

- 策略：A0 静态基座（核心 512890/515450 各 12.5%、债券 511360 15%、黄金 518880 10%、现金 50%）对 A2 同基座的 200 日趋势倾斜（±2% 滞回、连续两月末确认、单标的/袖子月度变化 ≤10pp）。
- 状态：CLOSED（历史研究裁决：`REJECT`）。日期：2026-11-14。研究编号不是 S2/S4C 新版本，不改变其冻结身份。
- 预注册：[PROTOCOL_V1.md](../research/batches/transfer_v1/PROTOCOL_V1.md)，SHA-256 `95e2a2b673cec030ffcc3980029a5e1697de465beb80dd9ea50ea27f96dfaa7a`；AMENDMENT_1 将主窗口终点改为 RQAlpha bundle 覆盖的 2026-08-31；AMENDMENT_2 将债券袖子从不可执行的 10%+10% 改为 511360 15% + 现金，均在任何有效裁决前记录。
- 数据：`data/transfer_v1/snapshot_20261114T050648Z`，审计 `PASS`；512890 与 513100 各有一个孤立缺失日标为待核实疑似停牌，不填充。数据审计不构成 PIT vintage 或全市场质量保证。
- 执行：RQAlpha 6.3 原生回放，最低佣金 5 元、佣金 2.5bp、单边滑点 5bp；68,826 元初始现金；2020-10-01–2026-08-31；A0/A2 各 6/6 笔成交，0 现金/整手拒单，日程收敛。
- 结果：A0 CAGR 4.9726%、最大回撤 6.0797%、CVaR5 0.6994%、年化换手 8.459%；A2 CAGR 5.1273%、最大回撤 6.1797%、CVaR5 0.7116%、年化换手 8.618%。风险改善为 −0.1000pp（MDD）与 −0.0123pp（CVaR），未达到 +2pp 预注册门槛，故 `REJECT`。CAGR 损失、换手与拒单条件均通过；主风险条件失败。
- 结论边界：只否定本协议冻结的 A2 映射在该账户规模、资产池、成本和样本期内的历史表现；不证明趋势策略普遍无效，不构成前瞻证据或生产批准。A1 未运行且不可识别；2026-09/2026-10 未被 bundle 覆盖；海外 QDII 为 0。
- 证据：[ACCOUNT_TRANSFER_V1 结果](../research/results/ACCOUNT_TRANSFER_V1.md)、[结果 JSON](../research/results/ACCOUNT_TRANSFER_V1.json)、[数据审计](../data/transfer_v1/snapshot_20261114T050648Z/ACCOUNT_TRANSFER_DATA_AUDIT_V1.json)。
- 重开条件：新资产映射、新趋势/风险定义、不同账户规模或前瞻影子必须以新版本预注册；不得对同一版本调参重跑，不得把历史结果写成前瞻。

## RL-054 V3_OFFENSIVE_SYSTEM_PHASE2：双锚超级 ETF 轮动、主板右侧强势股波段与重仓四批换马实证裁决

- 研究域：账户专属进取型低频攻防系统（V3 Offensive System Phase 2，正交于冻结前瞻候选 `S2_R1`、`S4C_R1` 与 `RL-053` `ACCOUNT_TRANSFER_V1`；不修改任何冻结研究资产、适配器或历史前瞻口径）。
- 状态：CLOSED（部分通过并签发版本化规格包：`V3_DUAL_ANCHOR_SUPER_ETF` `PASS_WITH_IS_WHIPSAW_DISCLOSURE`；`EXP-V3-02` **保留 `BP1_PULLBACK`、淘汰 `BP2_BREAKOUT`**；`EXP-V3-03` **证伪滞后 `-15% -> 15%` 熔断，锁定前置 `-12% -> 0%` L2 熔断**）。日期：2026-11-15。
- 数据与严谨口径：PIT 快照 `v3_snapshot_20261113`（`snapshot_id = ca43f6393393056d6b318bba792c3f6c70c7c5d786f72a7ec6beab366d5b5a78`，经 `verify_content=True` 校验）与 `v3_aux_20261113`（`index_daily.csv` 7,680 行），联合只读 `~/.rqalpha/bundle`（截至 `2026-08-31`）与东财 33 只超级 ETF 白名单（SHA-256 `d0c30ecc2c4f18de21827b02bff1db78cc29b853fe40481a17ad8d9facbb07c0`）。重叠窗 `2026-06..08` 指数最大日收益差 `0.00e+00`，ETF 复权日收益最大差 `8.36e-06`；快照缺失 `fund_adj_factor` 的 `37/42` ETF 已显式披露并采用 `close / pre_close` 除权日收益链式接续。
- **`EXP-V3-01`（双锚三档动态仓位 + 东财 33 只超级 ETF + 511010.SH 国债蓄水池）**：
  - 核心实证：`V3_SUPER_ETF_BOND_RESERVE_0.5BP`（0.5bp 免 5，2018-01-02..2026-11-13）全期 CAGR `4.79%`、MaxDD `-13.79%`、IS MaxDD `-13.79%`、OOS CAGR `12.57%`、OOS MaxDD `-12.38%`、年换手 `7.31x`（`< 12x`）、OOS 牛市捕获 `122.4%`；原生 RQAlpha 6.3.0（2018-01-02..2026-08-31，¥100,000）全期 CAGR `4.31%`、MaxDD `-13.13%`、IS MaxDD `-13.13%`、OOS CAGR `11.57%`、OOS MaxDD `-12.14%`、`842` 笔成交 `0` 拒单；优于沪深 300 死拿（`1.59%` / `-42.16%`）与静态 60/40（`2.75%` / `-24.39%`），也显著优于 `0%` 现金空置消融（`-17.32%` MaxDD）。
  - 诚实披露：IS Bull1（2019-01..2021-02）捕获率 `39.2% < 75%`，源自 2020-02 疫情 V 形闪跌触发双锚 `crash_override` 切换 DEFENSIVE 的滞回效应（不事后改参追高），OOS 超级 ETF 完整上线后表现达标，3×3 参数高原（`0.40..0.50` × `0.02..0.04`）均维持 OOS MaxDD `-11.93%..-12.79%`、Bull2 `111.7%..126.0%`。
- **`EXP-V3-02`（10万/7万主板高质量右侧强势股波段，原生 RQAlpha `open_auction` + 5元低消 + 印花税 + 5bp 滑点）**：
  - 分路实证：叠加 PIT `QualityCore`（`ROE>5%`、`EPS>0`、`ocf_to_profit>50%`，`ann_date <= T`）后，**`BP1_PULLBACK`（缩量回踩 MA20）**在 ¥100k OOS `N=76` 胜率 `26.3%`、盈亏比 `4.85`、**单笔净期望 `+2.329%`**（CAGR `12.19%`，MaxDD `-15.38%`），在 ¥70k OOS `N=78` **单笔净期望 `+0.592%`**（CAGR `3.89%`）-> **`KEEP_ENABLED`**；**`BP2_BREAKOUT`（15日窄幅放量突破）**在 ¥100k OOS `N=50` 胜率 `36.0%`、盈亏比 `1.69`、**单笔净期望 `-0.187%`**，¥70k `-0.001%` -> **`REJECTED_DROP`**（Phase 3 禁入实盘）。无 `QualityCore` 纯技术端 IS/OOS 均负期望（`-1.328%` / `-2.023%`），证明 `QualityCore` 不可或缺。
- **`EXP-V3-03`（重仓 70% 高波行业 ETF 四批换马路径对比）**：
  - 证伪与锁定：在 5 段历史及 2026 暴跌/高波窗口（`512480` 2021-2022 / 2023-2024、`515790` 光伏、`512170` 医疗、`159558` 2026）下，被动持有回撤 `-32.93%..-47.44%`；滞后到 `-15%` 收盘再按 `T+1` 保留 `15%` 权益（`V3_4TRANCHE_LAGGING_L2_15_TO_15`）因跳空与残余敞口在 **`4/5`** 窗口击穿 `-15%`（VBT `-16.44%..-19.38%`，RQAlpha `-15.92%..-19.10%`）；改为前置 **`-12%` 收盘触发 + 次日清零权益转入 `511010.SH` 锁定 15 日**（`V3_4TRANCHE_PREEMPTIVE_L2_12_TO_0`）在 VBT（`-11.02%..-12.85%`）与原生 RQAlpha（`-8.70%..-12.48%`）**全部 `5/5` 窗口严格守住 `-15%` 红线**，并在 `159558_CSI2000_2026` 保留 `+12.15%` 收益（对比 `DAY1_CUT_18` `+8.78%`）。
- 证据与规格包：
  - [EXP_V3_01](../research/results/EXP_V3_01_REGIME_SUPER_ETF.md) | [EXP_V3_02](../research/results/EXP_V3_02_MAINBOARD_STOCK_SWING.md) | [EXP_V3_03](../research/results/EXP_V3_03_DECONCENTRATION_PATHS.md)
  - 发布规格包（`production_admission = APPROVED_FOR_ACCOUNT`）：[v3_offensive_policy_release_v3.1.0.json](../research/ashare/releases/v3_offensive_policy_release_v3.1.0.json)
- 结论边界：本规格包仅批准面向用户本人东财 ¥100,000（当前约 ¥69,000）低频账户按 Phase 3 工单接入；不改变 `S2_R1`、`S4C_R1` 非生产身份，亦不允许绕开 `EXP-V3-02` 对 `BP2_BREAKOUT` 的 OOS 否定结论。

### RL-055 · `EXP-V3-04` 重仓 `159558.SZ` 留存 25% 底仓震荡磨底降本策略研究与正期望边界验证（`v3.2.0`）

- 实验结论：`PASS_GUARDED_BOTTOM_GRIND_25`；在 5 个半导体芯片（`512480` 2019–2026 / `159558` 2024–2026）及 4 个高波板块（`159995`/`512760`/`515030`/`515790`）共计 9 个历史与样本外窗口中，`V32_GUARDED_BOTTOM_GRIND_25`（25% 战略底仓 + 取消低位 `MONTHLY_SCHEDULE` 强制割肉 + 支撑跌破连续 2 日确认 + 单槽 +10% 至 35% 严格四门槛战术回补 + 趋势下沿 +7.5% 止盈 / MA60 上方牛市追踪 + 超配被动漂移 >=34% 兑现 + 按实时占比 >30% 动态切换前置 `-12% -> 0%` L2）相对 `25%` 静态持有达成：
  - IS 均值年化超额 `+0.47pp`、IS 回撤改善 `+1.42pp`；
  - OOS 均值年化超额 `+3.90pp`、OOS 回撤改善 `+7.73pp`；
  - 最差单窗超额 `-2.66pp`、全周期 15 笔闭环战术回补 **15 胜 0 负（`100.0%` 胜率）**，且 `3×3` 参数高原全部为正超额；
  - 原生 `RQAlpha 6.3.0` 4 窗口独立回放（`0.0` 与 `5.0` 最低佣金）全部 `0` 拒单通过验证。
- 证伪对照：`C1_LEGACY_18_MONTHLY`（OOS `-2.75pp`）、`C2_NAIVE_GRID_6PCT`（IS `-8.05pp`, MDD `-8.23pp`）、`C3_MA20_CROSS_SWING`（胜率 `36.3%`, IS `-2.31pp`）、`C4_TIGHT_STOP_10PCT`（胜率 `63.2%`, IS `-0.30pp`）与 `C5_NO_MA60_SLOPE_SHIELD`（IS `-2.89pp`, 最差窗 `-7.52pp`）均在对照组中被统计证伪。
- 证据文件与版本包：
  - 实验报告与明细：[EXP_V3_04_BOTTOM_GRIND_COST_REDUCTION.md](../research/results/EXP_V3_04_BOTTOM_GRIND_COST_REDUCTION.md) / `.json` / `.csv`
  - 升级签发规格包（`production_admission = APPROVED_FOR_ACCOUNT`）：[v3_offensive_policy_release_v3.2.0.json](../research/ashare/releases/v3_offensive_policy_release_v3.2.0.json)（保留 `v3.1.0` 历史归档）。
- 结论边界：仅针对账户 `159558.SZ` 存量重仓从 `18%` 升级为 `BOTTOM_GRIND_25`（25% 战略底仓 + 单槽 +10% 四门槛降本），不得突破单槽持仓上限或删除四门槛与组合 L2 兜底，亦不改变 `S2_R1`/`S4C_R1` 非生产身份。

## RL-056 S4C_R2_CONCENTRATION_CAPPED_ERC：0.30/0.60 归档证据用途勘误

- 研究域：冻结前瞻候选 `S4C_R1` 之外的 `S4C_R2` 集中度 cap 实验归档；不修改 `S4C_R1` 身份、activation、冻结目标或生产账户规格。
- 状态：CLOSED（evidence-use erratum；**不重跑、不改写归档、不升级/降级 R1/R2**）。日期：2026-11-24。
- 事实：`research/results/experiment_ledger.jsonl` 第 1 行记录 `CONCENTRATION_CAP=0.30`、`cap binding 36.9% of risk months`、`evidence_hash b5c3b235a7db1282e9690277ba4381c887f2ae920cc525c5f9cc4372196ae31e`、`spec_hash c3ac73492fa1bad056136fb71f1263ee58982d6f271e625048c545ddbbdf89c1`。同 spec_hash 的归档 [JSON](../research/results/s4c_r2_concentration_capped_experiment_v1.json) 却声明 `concentration_cap=0.60`、`cap_binding_share=2.0134%`、`identity_hash f168718610f890f7b2fedac6215d8e7a2285575fae711e9c27d57be732be6029`；[comparison CSV](../research/results/s4c_r2_concentration_capped_comparison_v1.csv) 与 [diagnostics CSV](../research/results/s4c_r2_concentration_capped_diagnostics_v1.csv) 同为该 0.60 归档。
- 裁决：0.60 归档不能作为 0.30 账本条目的可核验证据；0.30 条目当前缺少同身份产物。该归档仅保留为 0.60 的历史产物，**不**据此推断 0.60 从未运行，也**不**把 0.60 结果认证为 0.30 结果。`S4C_R1` 的冻结身份、前瞻观察与 `v3.2.0` 账户准入均不受影响。
- 重开条件：只有获得可核验的精确运行输入、代码与产物身份，或新的独立预注册研究（不同输出路径）才重开；不得为同一 spec 静默重跑覆盖。

## RL-057 A 工作单：TDX 免费行情与 S2_R1/S4C_R1 等价性裁决

- 研究域：工作单 A（`TactiCore-wt/drop-tushare`，分支 `feat/drop-tushare`，基线 `6bc99b8` → `d3258a2` → `7c670a4` → `920c886` → `2708b60` → `34dcd3e` → `34ba4a8` → `cc509e3`）。
- 状态：CLOSED（`S2_R1 = EQUIVALENT`；`S4C_R1 = NOT_EQUIVALENT`；独立复核 `PASS`）。日期：2026-11-25。
- 实证与边界：单次正式试跑 `run_equivalence_v2.py`（主站 `180.153.18.170:7709`）获取 12 只 ETF 截至 `2026-11-25` 的 35,249 个 bar（V2 截断至 `2026-08-31`）：
  - `S2_R1`：103 行、10 列，`max|Δw| = 4.4444444236e-9 ≤ 1e-8` -> **`EQUIVALENT`**；据此建立独立分支身份 `S2_R1F`，同日仅封存 `vintage`（`observations = 0`，`decide = NOT_MONTH_END`，首个合格月末决策为 `2026-11-30`，严禁提前/补录）；
  - `S4C_R1`：161 行、12 列权重超差，首差 `2020-03-02` `518880.SS`、最大 `0.001155096731 > 1e-4` -> **`NOT_EQUIVALENT`**，**不建后继**；
  - 独立复核记录 `ATTEMPT.started_utc < result.started_utc` 严格不等式 FAIL（两者字段同源相等），实际“先占目录后连接”文件创建时间序成立（09:57:37.437 < 09:57:54+），不重跑、不改时间戳；公开 10 项字段边界表约束工单 C。
- 证据：`v3-work-reports/A_FREE_DATA.md`（SHA-256 `97e355a185b28619c3aaf8010ea5aad53a4a2d88ea126ef92477a337fe4cbabc`）、独立复核 `B_A_REVIEW.md`（SHA-256 `40c1f76f85bec643fdbbf35e55128cbc12ea566975342d67883949357bfa76ff`）。
- 结论边界：仅证明该 12 只 ETF 在历史等价窗内的目标一致度，不构成全市场完整性或生产准入；`S2_R1` 与 `S4C_R1` 冻结身份未变。
- 重开条件：仅在新增独立免费源或未来按规程产生真实月末 `DECISION` 时在对应前瞻记录中追加；严禁调整容差或重跑 V2 等价性。

## RL-058 B 工作单：v3.2.1 发布验收与 EXP-V3-04B 折价门消融

- 研究域：工作单 B（`TactiCore-wt/v3e-v321@acaf8be` & `AShareInvestor@77bc63d`；关联隔离复核 `EXP-V3-04B`）。
- 状态：CLOSED（分支制品与 04B 静态复核 `PASS`；主检出 `3.2.1` 正式入口 **`BLOCKED: signed_release_missing`**；`04B` **`NOT_APPROVED`**）。日期：2026-11-25。
- 事实与指纹：
  - 提交链：`TactiCore` `8756906` → `a831188` → `f33efe9` → `acaf8be`；`AShareInvestor` `77bc63d`。双仓 `v3_offensive_policy_release_v3.2.1.json` 均为同一 `9,573 B` Git blob（原始 SHA-256 `9b979fc69817103a84956bc06bf79deb2c500a2d8cfc482168cf8fbe6815a810`，canonical `content_hash` `9869bd0b0ef02336c09fbaab921f5545d069a60039957c6f58b3fa1736e7eb9a`）；隔离双仓 `build_v3_release --check` 3/3 (`v3.1.0`/`v3.2.0`/`v3.2.1`) rc=0，而原主检出布局因 `AShareInvestor@860992f` 尚未合入镜像文件返回 `rc=1`（可达性阻塞，非版本漂移）。
  - `EXP-V3-04B`（静态复核，`NOT_APPROVED`）：9 个窗口 54 候选日中有 36 次仅因门②折价门被唯一否决（近卖分支 15 + 60 日高点分支 21）；去门后 IS 超额 `+0.47 -> -4.19pp`、IS MDD 差 `+1.415 -> -3.365pp`、OOS 超额 `+3.904 -> +5.546pp`，未满足全部不劣条件，维持预注册裁决 **`GATE2_BINDING_RETAIN`**。
- 证据：`v3-work-reports/B_ACCEPTANCE.md`（SHA-256 `ffe554dbd36603e784aeb91396a5f6c767def478960d4eadf0af5ad598a37149`）。
- 重开条件：仅在所有者批准将 `v3.2.1` 合入主树并按运行配置清单部署时解除可达性阻塞；不得以去门 `04B` 覆盖 `v3.2.0`/`v3.2.1`。

## RL-059 C 工作单：FinanceMCP 免费源迁移与 Tushare 移除

- 研究域：工作单 C（`FinanceMCP-wt/drop-tushare`，分支 `feat/drop-tushare`，`2b01a39..dad12ed`）。
- 状态：CLOSED（盘点与二期实现及独立审计全部 **`PASS`**；Step 4b `bfb68e5` 部署与 Step 6 `AShareInvestor` 4 行 diff 待所有者批复；未部署、未合并）。日期：2026-11-25。
- 关键实施与校验：
  - 提交链按序执行：`32da24f`（Step 1 provenance + 反伪造：`vol/amount` 未知写 `null`、`fund_nav.ann_date=null`、`suspend=source_explicit_only`、`price_limit=upstream_explicit_only`）→ `5c623d0`（Step 2 `free` 唯一模式并拒绝 `'tushare'`、18 套件迁移）→ `3dd982e`（Step 3 `weightCaptureCli` 等退出、hotspot `CATALOG_UNAVAILABLE`）→ `61d59da`（Step 4 删除 8 个 Tushare 专用工具及 9 个多源工具的 Tushare 分支）→ `bfb68e5`（Step 4b Stage 2 hotspot 非阻塞化，标明部署前需所有者批准）→ `dad12ed`（Step 5 现行文档/配置同步与残留清理）。
  - 验证结果：最终单进程 `npm test`（`build + test`）通过，日志 `/tmp/c-freemcp-final-npm-test.log` SHA-256 `01e7dd5819c1c2a47ae414267e33ac5242bce054bcdf48884dcd99e9d96d7fdf`（`tests 1407 / pass 1402 / fail 0 / skipped 5`）；隔离 `cli.js research-export` 经本仓 `research.ashare.data.contract.load_snapshot_manifest(..., verify_content=True)` 验证通过（`14 datasets`, `DEGRADED` 如实披露）；`src/portfolio/actionEngine.ts:598-618` 确认零改动（仅 `:727` 注释更新）。
  - **跨仓语义风险披露**：生产库 `ashare.sqlite` 既有 `9,384` 行历史 `suspend_d` 仍保持旧启发式，与新写入的 `source_explicit_only` 混合并存；本仓 `research/ashare/data/adapter.py:319-341` 将读取新旧混合语义，禁止宣称已一致，消费端必须同步校验价格可用性。
- 证据：`C_FREEMCP.md`（`87f494d26442cfe5e77c2a5ef45f1e937f0492a13ef5fbe88d8f36dca95743a8`）、`B_C_INVENTORY_REVIEW.md`（`e06a2d7276089d0f2db671e9d31ea100492d912c3cce69938a7e0a914296b85f`）、`C_FREEMCP_IMPL.md`（`9c1732988111e7b904abdaec08c533e93ea006a59ba52169bc80dcc598fad1e5`）、`B_C_IMPL_REVIEW.md`（`c817f8b1513b7251b2ab047a46a9c1942f44ff6bdda961c40973703e4a04b671`）。

## RL-060 D 工作单：V3 前瞻台账基础设施

- 研究域：工作单 D（`TactiCore-wt/v3e-ledger`，分支 `feat/v3e-prospective-ledger`，冻结基线 → `1a02754` 补遗 2 → 修正链至 HEAD `551d489`）。
- 状态：CLOSED（最终 `551d489` 独立复核 **`PASS`**，裁决 **`V3_PROSPECTIVE_LEDGER_INFRASTRUCTURE_READY`**）。日期：2026-11-25。
- 关键事实：冻结文件 `PROTOCOL_V1.md`（`1e7206ee…`）、`AMENDMENT_1_PRE_IMPLEMENTATION.md`（`43062752…`）、`AMENDMENT_2_PRE_IMPLEMENTATION.md`（`0377789b…`）、`COMMIT_RECORD.md`（`c23b41d6…`）字节无改动；修正链闭合上海 15:00 收盘及跨午夜 `flock` 锁内校验、64 落盘键 / 256 次深层投影泄漏检查、30 个上游可空叶子消费（含无计划合法 `live_weight_pct=null`）、严格 `reversed_by IS NULL` 与源 SHA 绑定幂等。验收时账本专项测试 136 passed、全仓 896 passed；默认生产台账目录 `~/.local/share/tacticore-v3-prospective-ledger` **不存在**，真实前瞻观测 = **0**。
- 证据：`D_FIX.md`（`2e7d57cd84aa2a8accb361a3c2f5d23e570e45d8059ec33d8e951268fa93246b`）、独立终审 `B_D_AMENDMENT2_REVIEW.md`（`a6a8631940f089dba7bc7008d41c95d39182e285a7eb3c49982a1c2b570dc122`）。
- 结论边界：仅表示代码正确性就绪，不构成生产初始化或运行授权；真实入库须遵守首个合格日 `2026-11-26`、当日真实时钟（15:00–24:00 CST）、先在临时目录彩排、一次性写入及日历截止 `2026-12-25`（之后预计拒入）等 5 道门槛。

## RL-061 E 工作单：V3 同窗口复杂度门槛

- 研究域：工作单 E（`TactiCore-wt/v3e-hurdle`，分支 `feat/v3e-complexity-hurdle`，`c15a086` → `4a4764c` → `d24c126`）。
- 状态：CLOSED（唯一授权运行判 **`INVALID_RUN`**，不重跑；独立验收 **`PASS`（接受 `INVALID_RUN`） / §8 经济裁决 `BLOCKED`**）。日期：2026-11-25。
- 实证与裁决：9/9 原生 RQAlpha 6.3.0 回放全部完成（退出码 1）；§6 六项数据/复现/下单日/分层佣金检查 **6/6 PASS**。runner 追加的 `lots_and_capture` 整手 veto 被 **7 笔** `510500.XSHG`（因 2022-08-29 折算因子 `1.14539` 留存零股）一次性全仓卖出触发（无任何非整百买入）；按预注册规则接受 `INVALID_RUN`，不对 §8 经济门槛作裁决，不放宽 veto、不重跑。
- 证据：`E_HURDLE.md`（`f750a0610b92474a3b9037f03f28a70ad99724f4ad5a66ede9ebac9495de4fe1`）、`B_E_REVIEW.md`（`a8983e38abb953f9a8cb3e5f4fb5b504b8799bfb0d6c0906acd5791fab4d3d4e`）。

## RL-062 F 工作单：EXP-V3-02B 个股 BP1 稳健性预注册协议

- 研究域：工作单 F（`TactiCore-wt/v3e-02b`，分支 `feat/v3e-exp-v3-02b`，`578a792` → `69c136f`）。
- 状态：**STOPPED / `BLOCKED_DATA`**（仅预注册协议 `PROTOCOL_V1.md` 独立复核 5/5 `PASS`；**0 项新评估、未运行、未回填**）。日期：2026-11-25。
- 阻断证据：
  1. **OOS（70K / 100K 分臂）`BLOCKED_DATA`**：原 `exp_v3_02_stock_swing_rqalpha.py` 仅将 15 行汇总与整数 `closed_trades` 落盘，全工作区/归档未检出既有平仓逐笔记录；协议明确禁止擅自重跑或从汇总反推。
  2. **IS `BLOCKED_DATA`**：冻结快照 `v3_snapshot_20261113/financial_indicator.csv` 仅含 `20240120..20261113` 公告（2017–2023 为 0）；工单 C 核实东财虽有真实 `NOTICE_DATE` 但系最新修订值而非历史当次公告版（且 `ocf_to_profit` 口径不同），本轮明确不授权历史财务回填或报告期替代。
- 证据：`F_02B.md`（`52ac66ce688cdd5d97f0c84ef7f978c1f7f417f1de062c091baa42b92cd9f666`）、`B_F_PROTOCOL_REVIEW.md`（`8a3d1b78bf7ee2d2e041f42199142a290a95465ce7ec7ae73adcbb675b19ee57`）。

## RL-063 G 工作单：EXP-V3-05 单账户组合回放

- 研究域：工作单 G（`TactiCore-wt/v3e-05`，分支 `feat/v3e-account-replay`，`95de509` → `91a5a87` → `99f249a`）。
- 状态：CLOSED（独立验收 **`REDLINE_BREACHED / PARTIAL_DATA`**；未部署、未修改 `v3.2.0`/`v3.2.1`）。日期：2026-11-25。
- 实证与边界：单次唯一授权运行完成 12 格原生 RQAlpha 6.3.0 回放（2,480 笔成交、10,052 条日终记录逐笔核对通过）。因缺少 PIT 流通市值（非缺少本机 ST 文件：`bundle` 含 `st_stock_days.h5`），事前禁用个股新仓且历史 159558 战术槽零实际买入，故评价范围严格限定为 **ETF-only `PARTIAL_DATA`**（不得推广为完整 V3 结论）：
  - **OOS 重仓 70% LOCK（69K / 100K）**：期末 `¥71,005.23 / ¥103,044.29`，最大回撤 **`15.808%` / `15.743%`**，穿 `-15%` 红线 **`49` / `45` 日**，各触发（含再锁）`5` 次 / 锁定 `80` 个收盘日；同路径先于 **2024-09-24** 开盘清仓 159558（`51,200 / 74,200` 份），于 **2025-04-07** 持有其他资产时首次穿线；同路径 `NEVER_L2` 期末高 `¥59,558.21 / ¥85,895.13`（不可外推“应当关锁”）；
  - **IS 与 OOS 核心 25%**：两模式均未触发锁，锁定代价**不可识别**（非“零代价”）。
- 证据：`G_REPLAY.md`（`160657231f16bd914c2f3b622d9cdf29c6075b406b7cf8a96c25df4b5e913489`）、`B_G_REVIEW.md`（`dce72b4dd03897cdb60f1157a61b59548ffc626733f4a2c28f916e52b04ffd16`）。

## RL-064 V3 同窗口复杂度门槛 V2（`V3_COMPLEXITY_HURDLE_V2`）

- 研究域：`research/batches/v3_complexity_hurdle_v2/`（`PROTOCOL_V2.md`、`native.py`、`run.py`）；数据契约：`v3_snapshot_20261126` + `v3_aux_20261126` + `bundle_202611_root/bundle`（截至 `2026-10-30`，VBT 延展至 `2026-11-26`）。不改动已冻结 `V3_COMPLEXITY_HURDLE_V1` 与 `v3.2.1` release。
- 状态：CLOSED（§8 经济裁决 **`V3_REGIME_IS_RISK_OVERLAY_NOT_RETURN_SOURCE`**，6/6 完整性门槛 `PASS`，`illegal_non_lot_fills = 0`）。日期：2026-11-26。
- 实证与裁决：
  - 修复 V1 对 `510500.XSHG` 公司行动余股全清（`target == 0` 整手 veto）的口径混淆后，A/B/C 各仅 1 笔合法全清零股、`0` 笔非法零股、佣金/下单日/捕获全部 `PASS`。
  - **RQAlpha 6.3.0 原生全窗（`2018-01-02..2026-10-30`，真实分层费率）**：`A_69000` CAGR `3.22%` / MaxDD `-15.74%` / Sharpe `0.339` / Calmar `0.205` / 佣金 `¥3129.68`（`4.54%`，IS `0.02%` / OOS `10.32%`）；`A_100000` CAGR `3.75%` / MaxDD `-13.63%` / Sharpe `0.388` / Calmar `0.275` / 佣金 `¥3527.51`（`3.53%`，IS `0.73%` / OOS `10.42%`）；同期 `B_100000`（S30 静态四袖子）`5.49%` / `-18.26%` / `0.558` / `0.300`，`C_100000`（S4C skfolio ERC）`4.41%` / `-3.36%` / `1.586` / `1.315`。
  - **VectorBT `2026-07-01..2026-11-26` 深熊与黄金 `-38.9%` 冲击切片**：`A` 收益 **`-1.61%`（MaxDD `-3.48%`）**，显著优于 `B` `-17.42%`（MaxDD `-17.51%`）与 `D (60/40)` `-12.53%`，而 `C (ERC)` 仅 `-0.28%`（MaxDD `-0.69%`）。证实 V3 双锚状态机是有效的**尾部回撤护栏（Risk Overlay）**，但非独立长期收益源（受 `511010` 高佣金与横盘震荡换手侵蚀）。
- 证据：`research/results/V3_COMPLEXITY_HURDLE_V2.md` / `.json`。

## RL-065 `EXP-V3-05B`：解锁 PIT 流通市值个股先锋腿的完整 V3 单账户原生回放

- 研究域：`research/batches/v3_account_replay_v2/`（`PROTOCOL_V2.md`、`stock_signals.py`、`policy.py`、`native.py`、`run.py`）。解锁 `daily_basic_pit.csv` 精确当日 PIT `circ_mv >= 500,000 万元`（`= 50 亿元`）与 `v3_snapshot_20261126` PIT `QualityCore`，遵循 `v3.2.1` 语义（无行业前 30% 硬门控、收盘 `< MA20` 次日开盘离场）。
- 状态：CLOSED（裁决 **`FULL_V3_REPLAY_VERIFIED`**，12/12 格 `0` 违规；IS 因缺失 2017–2023 当次公告版 PIT 财务继续保持 `IS_STOCK_BLOCKED_DATA`）。日期：2026-11-26。
- 实证与裁决：
  - **信号漏斗（`2024-02-01..2026-10-30`）**：`bp1_tech_raw = 3,535` → ST 剔除 `20` → `QualityCore` 剔除 `2,145` → `circ_mv < 50 亿` 剔除 `104`（`circ_mv_missing = 0`）→ **`1,266`** 条严格因果合格 `BP1` 信号。
  - **清白现金对照 `OOS_CASH_2024`（`2024-02-01..2026-10-30`，含双边万 5 股票滑点与印花税）**：`100000_LOCK` CAGR **`19.81%`**、MaxDD **`-14.93%`**、Sharpe **`1.292`**、`0` 次 L2 锁、`0` 穿线，股票腿独立贡献 **`+¥24,606`**；而 `69000_LOCK` 骤降至 CAGR **`10.73%`**、MaxDD `-14.90%`、Sharpe `0.818`、股票 PnL **`-¥862`**（资金规模与 `≥¥8,000`/5 元低消摩擦门槛效应显著）。
  - **集中遗留场景（`2024-07-01..2026-10-30`）**：`CORE25_100000_ETF_ONLY_LOCK` 达 CAGR **`24.11%`**（MaxDD `-18.25%`，Sharpe `1.293`，1 次 L2）；叠加并发个股腿 `CORE25_100000_LOCK` 反降至 **`13.77%`**（`3` 次 L2、股票 `-¥6,260`），证明集中遗留仓磨底期与个股先锋存在显著资金/回撤锁抢占；`HEAVY70_69000_LOCK` 仅 `-6.51%` 且陷入 **`20` 次 L2 锁 / `274` 穿线日**循环。
- 证据：`research/results/EXP_V3_05B_ACCOUNT_REPLAY_FULL.md` / `.json`。

## RL-066 `EXP-V3-06`：防御蓄水池降摩擦与趋势过滤防御资产轮动

- 研究域：`research/batches/exp_v3_06_defensive_rotation/`（`PROTOCOL_V1.md`、`run.py`）。正交于已拒 `RL-053` 与 `S8A`。
- 状态：CLOSED（裁决 **`MARGINAL_OR_MIXED`**，3/3 RQAlpha 完整性门槛 `PASS`）。日期：2026-11-26。
- 实证与裁决：
  - 将 `DEFENSIVE` 蓄水池由 `511010.SH`（单手 `¥14,138.6`）切换为 `159649.SZ -> 511260.SH` 并放宽 `drift_band = 10%`（`D1_LOW_TICKET_RESERVE`），使 ¥69k 全窗 CAGR 从 `3.22%` 升至 **`3.97%`**（Sharpe `0.339 -> 0.401`，MaxDD `-15.74% -> -14.21%`），¥100k 从 `3.75%` 升至 **`4.14%`**（OOS `10.42% -> 11.05%`）。
  - **反证结论**：对 `DEFENSIVE` 内红利+10% 黄金加 `MA40/60/90` 趋势过滤（`D2`）在 ¥69k/¥100k 上全面跑输不过滤的固定 10% 黄金对照 `D3_UNFILTERED_GOLD_CTRL`（`5.07%` / `-13.55%` / Sharpe `0.492` @ 69k；`4.91%` / `-14.21%` / `0.475` @ 100k）；`2026-07..11-26` VBT 切片 `D3` 亦仅 `-3.29%`（MaxDD `-3.51%`），而 `MA60` 过滤因高频震荡打脸反增佣金至 `¥4,230.24` 且回撤更大（`-4.02%`）。故否定对黄金/红利加中短均线择时开关。
- 证据：`research/results/EXP_V3_06_DEFENSIVE_ROTATION.md` / `.json`。

## RL-067 `EXP-V3-07`：红利低波常驻底盘与 V3 底盘内风险预算定权

- 研究域：`research/batches/exp_v3_07_lowvol_risk_budget/`（`PROTOCOL_V1.md`、`run.py`）。正交于已拒 `S4A`，仅在 V3 `85/60/15` 权益额度内部检验 `LOW_VOL` 第三桶与逆波/`skfolio` ERC 定权。
- 状态：CLOSED（裁决 **`NO_HURDLE_EDGE_OVER_BASELINE`**，3/3 完整性门槛 `PASS`）。日期：2026-11-26。
- 实证与裁决：
  - `R3_V3_SKFOLIO_ERC_W60_100000` 虽提升全窗 CAGR（`4.06% vs 3.87%`）与 Sharpe（`0.495 vs 0.399`），但全窗 MaxDD 为 `-14.22%`（略深于 `R0` `-13.77%`），OOS CAGR 降至 `8.82% vs 10.62%`，未过预注册“同时优于 `R0` 回撤与 Calmar”门槛；`R2` 逆波亦在 `-14.12%..-16.01%` 略逊 `R0`。
  - **机制洞见**：静态三桶常驻纳入 30% 红利低波的 `R1_V3_WITH_LOWVOL_CORE` 在 ¥100k 将 CAGR 从 `3.87% -> 4.23%`、Sharpe `0.399 -> 0.485`、Calmar `0.281 -> 0.309`、MaxDD `-13.77% -> -13.70%`，且在 VBT `2026-07..11-26` 深熊录得正收益 **`+0.30%`**（`R0` 为 `-1.61%`），代价是桶间换手增加（`1,052` vs `902` 笔成交）。
- 证据：`research/results/EXP_V3_07_LOWVOL_RISK_BUDGET.md` / `.json`。

## RL-068 `EXP-V3-08`：8.1% 极端冰点后的非对称右侧复苏与仓位爬坡

- 研究域：`research/batches/exp_v3_08_icepoint_recovery/`（`PROTOCOL_V1.md`、`run.py`；新增 `BREADTH_THRUST_RECOVERY` 注册表条目）。正交于已拒 `S3B`。
- 状态：CLOSED（裁决 **`ASYMMETRIC_RECOVERY_NET_POSITIVE`**，3/3 完整性门槛 `PASS`）。日期：2026-11-26。
- 实证与裁决：
  - 在严守现行退场规则的前提下，**`M2_THRUST_ICE15_W40`**（近 10 日 `pct_above_ma60 < 15%` 且 `pct_above_ma20 < 15%` 冰点后，5 日内 `pct_above_ma20` 放量 `>=1.15x` 跃升至 `>=45%` 触发 `40%` `RECOVERY` 试探档）全期仅触发 **`7` 次、`0` 次假突破止损、`7` 次顺利升级**，在 `2026-09..11` 熊市高频死猫跳切片完全未误触发（仅 `-0.07%`），同时将 **¥69k** CAGR `3.22% -> 3.55%`、MaxDD `-15.74% -> -15.08%`、Calmar `0.205 -> 0.235`，**¥100k** CAGR `3.75% -> 3.93%`、MaxDD `-13.63% -> -13.05%`、Sharpe `0.388 -> 0.402`、Calmar `0.275 -> 0.301`。`M1_MA20` 触发 `16` 次含 `3` 次假突破，高原上稳健但显著弱于 `M2`。
- 证据：`research/results/EXP_V3_08_ICEPOINT_RECOVERY.md` / `.json`。

## RL-069 `EXP-V3-09`：回撤控制架构对比（V1 作废 → V2 实证裁决）

- 研究域：`research/batches/exp_v3_09_drawdown_control/`（`PROTOCOL_V1.md` 被 `PROTOCOL_V2.md` 取代；V1 产物 `EXP_V3_09_DRAWDOWN_CONTROL.*` 因首日 `DEFENSIVE` 误清仓缺陷保留为作废记录；唯一有效实证为 **`EXP_V3_09_DRAWDOWN_CONTROL_V2.*`**）。
- 状态：CLOSED（V2 裁决 **`REANCHOR_OR_CPPI_ELIMINATES_RELOCK_LOOP`**，V1 `SUPERSEDED`）。日期：2026-11-26。
- 实证与裁决：
  - **重仓集中账户（`2024-07-01..2026-10-30`）**：`C0_HARD_STEP_LOCK` 复现 `EXP-V3-05` 灾难——`HEAVY70` 69k/100k 各触发 `5` 次 L2（锁定 `80` 日、`56/54` 日穿 `-15%` 线，CAGR 跌至 `1.35%/0.76%`）；`C1` 解锁后重锚工作高水位+10日爬坡将锁定压降至 `1` 次/`16` 日（CAGR `2.25%/1.94%`），但解锁后真实 Peak MaxDD 扩至 `-17.33%/-17.78%`；**`C2_CPPI_F15_M5`** 实现 **`0` 次锁死、`0` 日穿 `-15%` 红线**，将全部 4 组集中场景真实 Peak MaxDD 严控在 **`-10.72% .. -11.29%`** 且 `HEAVY70` CAGR 跃升至 **`8.17%/8.19%`**（代价是 `CORE25` 正常反弹被压缩至 `11.03%/10.63%` vs `C0` `24.02%/24.07%`）；`C3_TWO_STAGE_GRADUAL` 将 `HEAVY70` CAGR 提至 `8.59%/9.18%`（仅 `1` 锁，MaxDD `-15.26%/-15.13%`）。
  - **全窗 V3 底盘（`2018..2026-10-30`）**：`C3_TWO_STAGE_GRADUAL_100000` 获最高全期 Sharpe (`0.427 vs C0 0.388`) 与 Calmar (`0.280 vs 0.275`，CAGR `3.97%`)；`C2_CPPI_F15_M5` 则是唯一具备“集中/普通双向零穿 `-15%` 数学保障”的结构（全期 MaxDD `-10.19%/-10.67%` vs `C0 -15.74%/-13.63%`）。
- 证据：`research/results/EXP_V3_09_DRAWDOWN_CONTROL_V2.md` / `.json`。

## RL-070 `EXP-V3-10`：23 只超级行业 ETF 动量先导（10A）与短窗高股息低波 Pre-Study（10B）

- 研究域：`research/batches/exp_v3_10_pioneer_alpha/`（`PROTOCOL_V1.md`、`run.py`）。严格区分 8.9 年 `10A` 与有界短窗 `10B` (`BOUNDED_SHORT_WINDOW_PRE_STUDY`)。
- 状态：CLOSED（预注册裁决 **`SECTOR_PIONEER_NO_EDGE_10B_PRE_STUDY`**，10A 3/3 完整性门槛 `PASS`）。日期：2026-11-26。
- 实证与裁决：
  - **Line 10A（23 只超级行业 ETF + 10 只上市前 PIT 老牌代理，20% 机动先导槽，`Close > MA60`）**：单看纯 60 日动量 `10A_TOP1_RET60_MA60` Calmar (`0.301/0.279`) 略低于无先导纯底盘 `10A_CHASSIS_NO_PIONEER` (`0.334/0.358`)，触发预注册否定标签；但同表 **`10A_TOP1_BLEND_MA60`**（`0.5*ret20 + 0.5*ret60`）在 **¥69k / ¥100k 双档均同时超越无先导底盘**（69k CAGR `5.39% vs 3.04%`、OOS `13.33% vs 7.15%`、Calmar `0.368 vs 0.334`；100k CAGR **`5.64% vs 3.52%`**、OOS **`12.29% vs 8.24%`**、Sharpe `0.487 vs 0.484`、Calmar **`0.379 vs 0.358`**，VBT 全窗 CAGR `6.59%` / Calmar `0.435`），值得纳入未来多因子/组合级前导备选再检。
  - **Line 10B（`BOUNDED_SHORT_WINDOW_PRE_STUDY`，`2024-02-01..2026-10-30`，`dv_ttm` 审计覆盖 `2024-01-02..2026-11-17`）**：高股息低波主板波段（`dv_ttm >= 3.5%` + `vol60 <= median` + `QualityCore`）回撤极浅（`-7.82%/-7.99%`）且胜率高（`33.3%/34.7%`），但在 5 元低消+印花税+5bp 滑点下 69k 净期望为负（`-0.024%`/笔，CAGR `1.39%`）、100k 仅 `+0.286%`/笔（CAGR `2.40%`），显著弱于同窗独立 `BP1_REF`（69k `+2.441%`/笔 CAGR `11.51%`，100k `+1.764%`/笔 CAGR `8.93%`），证实高股息低波在万 0.5 免五 ETF 桶实现远优于个股短波段。
- 证据：`research/results/EXP_V3_10_PIONEER_ALPHA.md` / `.json`。

## RL-071 `EXP-V3-11`：`v3.3.0` 五机制联合集成验证与胜率/盈亏比全口径审计

- 研究域：`research/batches/exp_v3_11_v330_integration/`（`PROTOCOL_V1.md`、`analytics.py`、`run.py`）。联合集成 `M2` 冰点宽度推力 `RECOVERY`（40%）、底盘常驻 `30%` 免五红利低波核心、`159649.SZ -> 511260.SH` 低门槛蓄水池 + `10%` 漂移带、`20` 只超级行业 ETF `20/60` 混合动量 `20%` 先导、`BP1` 个股 `>= ¥100,000` 且非降浓期门控，对比 `TWO_STAGE_GRADUAL` vs `CPPI_F15_M5` vs `V3_2_1_BASELINE`。
- 状态：CLOSED（裁决 **`V3_3_0_GRADUAL_APPROVED`**，正式签发 **`v3.3.0`** `e192ffc764f2bcf5ccd020e62254d1e1b518a6ab7a9074acd1d91c74a5462051`，4/4 完整性门槛 `PASS`，24 场原生 RQAlpha 回放 `0` 违规/`0` 拒单）。日期：2026-11-26。
- 实证与胜率裁决：
  - **全窗底盘 RQAlpha（`2018-01-02..2026-10-30`）**：`V3_3_0_GRADUAL` 将 **¥69k** CAGR 由 `2.15% -> 5.29%`（累计 `57.57%`、MaxDD `-12.30% vs -18.42%`、Sharpe `0.522 vs 0.256`、Sortino `0.741`、Calmar `0.430 vs 0.117`、月胜率 `54.7%` vs `48.1%`、FIFO `727` 笔胜率 `53.4%` / 盈亏比 `1.34` / 盈利因子 `1.20`），**¥100k** CAGR 由 `2.50% -> 5.48%`（累计 `60.18%`、MaxDD `-12.91% vs -14.72%`、Sharpe `0.520`、Sortino `0.738`、Calmar `0.425 vs 0.170`、月胜率 `52.8%`、年胜率 `66.7%`、FIFO `766` 笔胜率 `54.4%` / 盈亏比 `1.37` / 盈利因子 `1.21`）；VBT 全窗 `68.99%`（CAGR `6.07%`、MaxDD `-13.73%`、Calmar `0.442`，7 次 `M2` 复苏 `0` 假突破、`7` 次平滑升级）。
  - **统一账户重演（含 `159558` `BOTTOM_GRIND_25` + PIT `BP1` 个股 + 万 5 滑点，`2024-02/07..2026-10-30`）**：在重点保护当前 `¥69k` 小账户端上，`OOS_CASH_69000` 胜率升至月 `63.6%`/年 `100%`/FIFO `59.0%`（MaxDD `-11.87%`、摩擦降 65% 至 `¥726.37`），`CORE25_69000` CAGR `15.16%`（`0` 锁、MaxDD `-13.55%`、FIFO 胜率 `61.3%` / 盈亏比 `2.00`），**`HEAVY70_69000`** CAGR 由 `8.54% -> 11.20%`（`0` 锁、`0` 穿线、MaxDD `-12.98%`、年胜率 `100%` vs `33.3%`、FIFO 胜率 `57.2%` / 盈亏比 `2.22`）；`HEAVY70_100000` 解锁后达 `18.37%`（1 锁 / 28 穿线日 / `-17.09%` 真实峰回撤，亦比肩 `C2_CPPI` `66` 穿线日）。按预注册选型规则正式选定 `TWO_STAGE_GRADUAL` (`C3`)。
- 证据：`research/results/EXP_V3_11_V330_INTEGRATION.md` / `.json`、`AShareInvestor/docs/v3-offensive-system/POLICY_AMENDMENT_20261126_V330.md`（提交 `9c736c2f35a9be73971aacf81440343a491819ca`）、[v3_offensive_policy_release_v3.3.0.json](../research/ashare/releases/v3_offensive_policy_release_v3.3.0.json)。

## 实盘运行补充记录（Stage 0 前瞻台账日度入库）

- **2026-11-26（Stage 0 真实首日）**：已于 `~/.local/share/tacticore-v3-prospective-ledger` 初始化生产台账（经 `/tmp` 彩排 `PASS`），并按批 `BATCH-42ba86692d5298962d62abca` 写入 `20261126.json`（4 条事件：1 `SIGNAL`、2 `RECOMMENDATION`、1 `VALUATION`，基线 `v3.2.1` `9869bd0b0ef02336c09fbaab921f5545d069a60039957c6f58b3fa1736e7eb9a`），`verify` / `status` 返回 `rc=0`、`status=OK`、`pause.recommended=false`。后续若启用 `v3.3.0` 实盘日报，须新建独立台账根目录（例如 `~/.local/share/tacticore-v3-prospective-ledger-v330`），不混入并保持 `v3.2.1` 台账只读可核。

## RL-072 `EXP-V3-12` V1/R2：`v3.3.1` 执行架构 2.0 联合验证与条件签发

- 研究域：`research/batches/exp_v3_12_v331_architecture/`（`PROTOCOL_V1.md`、`run.py`、`PROTOCOL_V2.md`、`run_r2.py`、`decision_parity.py`）。验证 `v3.3.1` 执行架构 2.0：关闭行业先导并回免五底盘核心（`sector_pioneer_enabled=false`）、取消 `159558.SZ` `BOTTOM_GRIND_25` 降浓计划（`deconcentration_plan_enabled=false`）、无条件 `1+1+2` 底盘 + 只向高优先级粘性选标、双向目标对齐 + 无状态 35%/日两日收敛、`P0+P3-SELL` 共享 `max(P0, glide)` 额度、`P1` 仅限 `SECTOR_PIONEER`（`-8%` 硬止损仅限个股）、以及 `M2` 提前解锁开关检验（`l2_lock_allow_m2_early_release` 实证 `0` 触发后整键移除）。另按 `@coordinator` `#21` 裁决在 `decision_parity.py` 中明确：`buy_headroom` 采用 **P3-SELL 之后**的持仓（支持同日先卖后买轮动如 `STRUCTURAL_STYLE_ROTATION`、Day-2 清遗留后同日建 `LOW_VOL`，已落盘 `EXP-V3-12` R2 产物保持原样不动）。
- 状态：CLOSED（V1 机裁 `V3_3_1_CLEAN_APPROVED`；R2 严格单开关消融机裁 `V3_3_1_NEEDS_REVIEW` + `@coordinator` / `@architect-opus` 联合人工有条件批准签发 **`v3.3.1`** `29ad8fa8e2123df838f0c53630d77e9351dd60ee0ba8ac323e77480da2f9bb50`，仅适用于净值 `< ¥100,000`，当净值回升至 `>= ¥95,000` 时须在首笔主板个股委托前重检 `BP1`；4/4 完整性门槛全 `True`、`0` 违规）。日期：2026-11-27。
- 实证与裁决：
  - **V1 全窗 VBT 与底盘 RQAlpha（`2018-01-02..2026-11-26 / 10-30`）**：`V3_3_1_CLEAN_NO_PIONEER` VBT 全窗 CAGR `5.07%` / MaxDD `-12.88%` / Calmar `0.394`（OOS CAGR `9.58%` / MaxDD `-10.38%` / Calmar `0.923`、2026 H2 `+0.01%`），显著稳健于静态四桶 `SHADOW_B_STATIC_4SLEEVE`（MaxDD `-21.91%`、2026 H2 `-17.42%`）；`V3_3_1_M2_EARLY_RELEASE` 全口径与对照完全重合（`0` 触发），故不引入该分支；底盘 RQAlpha `¥69k` CAGR `4.70%` / MaxDD `-11.46%` / Sharpe `0.541`（1165 笔、`¥4,523.01`），`¥100k` CAGR `4.65%` / MaxDD `-12.51%` / Calmar `0.371`。
  - **R2 统一账户严格单开关消融（`2024-02/07..2026-10-30`，含 5bp 滑点）**：
    - `¥69k` 三组（实盘 6.3 万资金域、`BP1` 休眠）`V3_3_1_CLEAN_UPWARD_STICKY` **3/3 在 Calmar 与摩擦上全面胜出**：`OOS_CASH_69000` CAGR `9.54%` / MaxDD `-9.05%` / Calmar `1.053`（vs `v3.3.0` `0.932`、先导消融 `0.303` / 摩擦 `¥565.02 vs ¥726.37 / ¥1,002.56`）、`CORE25_69000` `10.15%` / `-9.00%` / Calmar `1.128`（vs `v3.3.0` `1.118`）、`LEGACY70_69000` `9.99%` / `-9.00%` / Calmar `1.109`（vs `v3.3.0` `0.863`）。
    - 全 6 组真实峰值回撤 `6/6` 优于 `v3.3.0`（`LEGACY70_100k` `-16.82% vs -17.09%`）；`LEGACY70_100000` 因 `BP1` 71 笔净亏 `-¥4,986.44` 触发 45 天穿 `-15%` 线致 R2 机器标记 `V3_3_1_NEEDS_REVIEW`（已如实保留），对应实施 `< ¥100k` 适用与 `>= ¥95k` 重检治理约束。
- 证据：`research/results/EXP_V3_12_V331_ARCHITECTURE.{md,json}`、`research/results/EXP_V3_12_V331_ARCHITECTURE_R2.{md,json}`、`AShareInvestor/docs/v3-offensive-system/POLICY_AMENDMENT_20261127_V331.md`（提交 `f91cfe1c622025cd7a846843d48232ddba04a740`）、`AShareInvestor/docs/v3-offensive-system/conformance/parity_fixtures_v331.json`、[v3_offensive_policy_release_v3.3.1.json](../research/ashare/releases/v3_offensive_policy_release_v3.3.1.json)。

## RL-073 `EXP-V3-13` & `EXP-V3-14`：`v3.4.0` Tri-Pillar（`CORE_40` + `B1` PIT `ERP/B/P` 包络 + `QualityCore v2` + 纯标量 `FVO`）有条件签发与 `B2` / `B1_G5_DIAG` 证伪

- 研究域：`research/ashare/pit_fundamental_builder.py`、`research/ashare/exp_v3_13_backtest.py`、`research/ashare/exp_v3_14_backtest.py`、`tacticore/v34_reference_engine.py`。数据源：东财 40 季 PIT 财报底座（`2016Q4..2026Q3` `203,604` 行 / `5,667` 只 A 股，严格 `ann_date<=T` + 纯送转 `split_factor`，与 `2024–2026` `daily_basic_pit.csv` 交叉核验 `E/P r=0.998433`、`B/P r=0.999025`、`DV_TTM_PIT r=0.997850`）+ `bundle_20261126_root`（`2018-01-02..2026-11-26`）。
- 状态：CLOSED（`Carbon High` 只读独立终审裁决 **`CONDITIONAL_APPROVAL_V3_4_0`**；签发 **`v3.4.0`** `de6879a2ea178453a7772bd51dbf0e4418380ff7d4f8f4bfd4d4904c9f128ebb`，保留 `< ¥100,000` `BP1` 休眠与 `>= ¥95,000` 解锁前复核门控，锁定 3 个月参数冻结期 `2026-11-30..2027-02-28`；`0` 违规、`integrity_ok=True`）。日期：2026-11-27。
- 实证与裁决：
  - **`EXP-V3-13` 正交阶梯**：`A3`（单用股息利差 `DV - y10Y`）因十年期国债利率单边下行触发 `1,070/2,159` 天（`49.6%`）导致过频高配而拉低 `69k` 统一账户；`B1`（756d `ERP+B/P` 双重确认 + `5%` 滞回）将极值触发健康收敛至低估 `531` 天（`24.6%`）/ 泡沫 `95` 天（`4.4%`）。
  - **`EXP-V3-14` 主臂表现（`B1_PIT_ERP_BP_ENVELOPE` + `B3_BP1_QUALITY_V2_100K`）**：
    - 全窗 VBT：`6.00% / -10.99% / Calmar 0.546`（IS `3.14%`、OOS `12.13% / -6.52% / Calmar 1.859`、`2026H2 -1.06% / -2.98%`）；
    - 全窗原生 RQAlpha `69k`：`5.58% / -8.66% / Calmar 0.645`（IS `3.05%`、OOS `10.97%`、`2026H2 -0.95% / -2.74%`、LOYO 去 2025 `0.521 vs 0.415`、6 窗 WF `4/6`、`18` 组 `±5%` 高原最小保留 `90.01%` / 中位 `100.75%`，佣金较 `A0` 降 `-29.3%` 至 `¥3,199.95`）；
    - 统一账户（`2024-02/07..2026-11-26`）：`69k` 3 组 CAGR `10.82% / 11.05% / 10.55%`（`TrueDD -5.92% / -6.10% / -6.12%`，Calmar `1.828 / 1.812 / 1.724`，`0` 笔 `BP1`）；`100k` 3 组经 `QualityCore v2`（`roe_dt>6%`, `eps>0`, `ocf_to_profit>=50%`, `bps>0`, `ann_date<=T`）后 `OOS_CASH_100k` `-9.72%`（Calmar `0.948`）、`CORE25_100k` `-8.65%`（Calmar `1.161`），均显著优于 `B1` 无质检版；
    - 累积多重检验（`N_cum=44`）：`DSR_prob_cum = 0.9516`；双口径 CSCV `PBO`（`S=16`）：`PBO_distinct = 0.1287`（`N=7`）、`PBO_with_perturb = 0.4543`（`N=25`）。
  - **奥卡姆剔除与证伪**：
    - **`B2_IMPLIED_EXPECTATION_TILT` 正式踢出**：`B1 -> B2` 令 `R69k` 全窗 `ΔCalmar = -0.0363`、IS/OOS CAGR 双降（`-0.196pp / -0.289pp`）、交易笔数暴增 `+32.9%`（`1,058 vs 796`）、佣金 `+31.5%`（`¥4,207.82 vs ¥3,199.95`），彻底移出自动交易链与 Schema（`strategy_release.py` 显式拒收 `b2_*` / `implied_expectation_tilt`），仅作飞书三栏只读观测；
    - **`B1_G5_DIAG`（5% 黄金）彻底证伪**：`R69k` `ΔCalmar = -0.2310`、IS CAGR 腰斩至 `1.23%`、`2026H2` 恶化至 `-2.64%`，永久锁定 `CORE_40`（`15%` 红利低波 + `10%` 黄金 `518880.SH` `±400bps` + `15%` 国债 `159649.SZ`）；
    - **`FVO` 去膨胀**：保留纯标量 `equity_delta_bps`（默认 `0`、`±1000bps`、`TTL<=20d`、`P0>=8%`/泡沫正向归零、60d 归因 `<=-150bps` 减半至 `±500bps`），砍掉 `style_tilt`。
  - **两处边界残差豁免披露**：① **残差 A**（`RQA 69k IS CAGR 3.05% vs A0 3.22%`，`-0.17pp`）系 `A0_69k` 旧底盘高单价国债整手向下截断在 2020 年形成的偶然红利（VBT `3.14% > 2.95%`、RQA `100k 2.91% > 2.54%`，且 `B1_69k` IS Calmar 提升 `+25.6%`），严禁回溯调参；② **残差 B**（`LEGACY70_100000` `True Peak DD = -12.80%`、净回撤 `-13.01%`）系期初强注 70% 单一半导体 ETF 的历史不可达极端初值冲击（已压降 `A0` `-16.82%` / 45 天穿 `-15%` 至 `0` 天穿线、`0` L2 锁），因该单元 `stock_bp1` 已实现盈亏 `-¥1,126.41`（`PF=0.958`，总归因 `+¥3,990.17`），强制保留 `NAV >= ¥95,000` 解锁前复核门控。
- 证据：`research/ashare/reports/exp_v3_13_report.{md,json}`、`research/ashare/reports/exp_v3_14_report.{md,json}`、`AShareInvestor/docs/v3-offensive-system/POLICY_AMENDMENT_20261128_V340.md`（提交 `8d177ec97305be932af4f13d8914b462a75972e2`）、`AShareInvestor/docs/v3-offensive-system/conformance/parity_fixtures_v340.json`、[v3_offensive_policy_release_v3.4.0.json](../research/ashare/releases/v3_offensive_policy_release_v3.4.0.json)。

## RL-074 `EXP-V3-15`：`v3.5.0` 正交架构（E1 相位空间 / E2 盾⊕凸性 / E3 保 β 规范化）阶梯消融的四层科学归因与 `NEGATIVE_NO_V350` 终局归档

- 研究域：`research/batches/exp_v3_15_v350_orthogonal/PROTOCOL_V1.md`（冻结于任何结果之前）、`research/ashare/exp_v3_15_backtest.py`、`tacticore/v35_reference_engine.py`（仅存在于实验分支 `feat/exp-v3-15-orthogonal`，未合入主干）。数据：`bundle_20261126_root`（`2018-01-02..2026-11-26`）、`v3_snapshot_20261126`；最终洁净运行 `runner_commit=05ca702`，snapshot `93cfb3e05e49d11e121b687930dc9e5040493e3dbaf23294325040ac468947ec`，`vectorbt 0.28.5` / `rqalpha 6.3.0`，VBT 2bp/边、RQAlpha 5bp/边。
- 状态：CLOSED（**`NEGATIVE_NO_V350`**；最终候选 `A0_V341_CASH`；未签发 `v3.5.0`，未生成 `parity_fixtures_v350.json`，未切换 `FinanceMCP`；`v3.4.1` 仍为唯一已签生产基线，参数冻结期 `2026-11-30..2027-02-28` 不变）。日期：2026-11-30。
- 实证与裁决（四层归因）：
  - **归因一（回测建模偏差修正与真实账户同口径复核）**：`EXP-V3-15` 将 `CASH_EQUIVALENT`（东财天天宝）错误按 `0%` 无息现金计价，而 `data/canonical/etf_adjusted_close.csv` 中货币 ETF 基准 `511880.SS` 2018–2026 复权日历口径年化为 **`+1.95%`**，叠加 `5bp` 单边冲击成本，人为压低了 `A0_V341_CASH` 全窗静态指标；该口径偏差已由 `tacticore/cash_yield.py` 纯函数底座修正（缺失序列显式报错，绝不静默退化为 `0%`），历史已冻结实验脚本输出不变。在真实 2024–2026 `69k` 三组统一账户回放中，即便未计天天宝利息，`v3.4.1` 净收益与摩擦成本仍全面优于 `v3.4.0`（`OOS_CASH_69000` **`11.61%` vs `10.82%`**，佣金 **`¥247.47` vs `¥529.74`**；`CORE25_69000` `11.34%`、`LEGACY70_69000` `11.17%`，均 `0` 次 L2 锁）。
  - **归因二（新原语真实证伪）**：`E2`（砍半红利低波底盘）在同口径下损失 **`-0.78% ~ -0.89%`** 年化并放大回撤 **`-1.12pp`**；`E1` 撤除 `M2` `<15%` 冰点前置门控导致 `2026H2` 阴跌段假突刺频发（**`-1.79% -> -5.32%`**）；`E3` 无门槛 `0.35*excess` 衰减触发芝诺碎单灾难（**`798 -> 3,106`** 笔，佣金 **`¥11,794.73`**）。
  - **归因三（多重检验纪律）**：累计独立检验 **`N_cum=65`**（44 历史 + E1/E2/E3 3 次 + 18 组高原扰动）、双口径 CSCV **`PBO_distinct=0.5265`**（`PBO_with_perturb=0.467`），四臂均未过 G6；**禁止在 `2026-11-30..2027-02-28` 冻结期内做任何事后参数挑拣**（含未预注册的 `v3.5.1` 拼装）。
  - **归因四（归档、复现与冻结边界）**：runner 按 `05ca702` 字节归档，不做 post-result lint 改写；`v3.5.0` 的 E1/E2/E3 原语全部归档为否定证据，`v3.4.1` 已签参数与哈希零改动，`FinanceMCP` 不切换策略指针。
- 证据：`research/batches/exp_v3_15_v350_orthogonal/PROTOCOL_V1.md`、`research/ashare/exp_v3_15_backtest.py`、`research/ashare/reports/exp_v3_15_report.{md,json}`、`research/results/EXP_V3_15_V350_ORTHOGONAL.{md,json}`；`AShareInvestor/docs/v3-offensive-system/POLICY_AMENDMENT_DRAFT_V350.md`（`REJECTED_BY_EXP_V3_15 / NOT_ADOPTED`）。
