# V3 个股波段语义修订记录（2026-11-24）

## 决议

所有者于 2026-11-24 批准将 `EXP-V3-02` 的获批准 OOS 口径正式用于主板个股波段生产语义：

1. **行业板块前 30% 过滤**：由生产硬门控改为研究敏感性项；生产默认不启用。保留 `requireIndustryTop30` 显式开关供研究与复核使用。
2. **MA20 离场**：个股收盘价跌破 `MA20` 即次日离场，不再依赖是否曾浮盈 `+15%`。`+15%` 仍用于把止损上移至成本价（保本 armed）。
3. **ETF 移动止盈**：保持不变，仍以浮盈 `>= 15%` 武装后才启用跌破 `MA20` 离场。
4. **硬止损**：单笔 `-8%` 硬止损与结构支撑取高者不变。

## 依据

- `TactiCore/research/ashare/experiments/exp_v3_02_stock_swing_rqalpha.py:427`：脚本默认 `require_industry_top30=False`。
- 同文件 `:648-653`：硬止损优先；否则 `close < MA20` 无条件 `MA20_TREND_EXIT`；`+15%` 只上移保本线。
- `TactiCore/research/results/EXP_V3_02_MAINBOARD_STOCK_SWING.md`：
  - `OOS_100K_BP1_QC`（`ind30=False`）净期望 `+2.329%`；
  - `OOS_100K_QC_IND30_SENS`（`ind30=True`）净期望 `-0.131%`。

## 适用域与生效

- 适用账户：`real-main`（东方财富 10 万本金低频繁账户）。
- 适用策略：沪深主板 `BP1_PULLBACK` 个股波段先锋仓；不改变 `EXP-V3-01/03/04` 的 ETF、熔断与磨底规则。
- 生效范围：2026-11-24 之后生成的日报与决策；历史日报不重标、不追溯改写。
- 本修订不改变已签 `v3_offensive_policy_release_v3.2.0.json` 的字节内容与哈希；`production_admission = APPROVED_FOR_ACCOUNT` 保持有效。

## 已签制品指纹

- Release：`v3_offensive_policy_release_v3.2.0.json`
- `content_hash`：`05346a961e01f746055143e0bb5790caa9d6460aa579bb26c085cca20d77b55f`
- `strategy.implementation_sha256`：`4ceab1b42815c7863d1f7cdbfa3948b95d61ad772a7ab90da5fc51060db79629`
- 部署 revision：由发布记录补充；本修订不重签、不覆盖上述制品。

## 验收

- `FinanceMCP/test/v3-audit-20261123-a.test.mjs`：
  - 未达 `+15%` 的主板个股跌破 `MA20` 会产生 `P1_MA20_EXIT` 卖单；
  - 未武装 ETF 不因跌破 `MA20` 卖出，武装后仍按原语义卖出；
  - `requireIndustryTop30` 默认关闭且显式开启仍可复现行业过滤。
- 跨仓策略一致性测试 `test/v3-policy-release-consistency.test.mjs` 继续校验运行时参数与已签 release 一致。

## 后续

如未来需要让机器可读 release 本身区分这两种运行语义（而非依赖 release 哈希 + 部署 revision + 本修订记录），应发布新的 release 版本（例如 v3.2.1），不得就地重签 v3.2.0。
