# 样例 1 · 可逆原因流失复盘（虚构数据）

> 本样例为虚构演示：会员、场地、单号、人名角色均为编造，不对应任何真实企业或个人信息。

## 复盘单头

| 项目 | 取值 |
| --- | --- |
| `churn_case_id` | CASE-2026-0001 |
| `member_id` / `site_id` | M-0107 / S-03 |
| `churn_confirmed_on` | 2026-03-31 |
| `reviewed_by` / `reviewed_at` | 运营执行岗-01 / 2026-04-02 16:20 |
| `review_state` | approved |

## 1. 原因（reason）

| 项目 | 取值 |
| --- | --- |
| 主因码值 | `LOC_EXPAND` 选址迁移 |
| 次因码值 | `BIZ_DOWN` 客户经营收缩 |
| 证据来源 | 会议纪要 CASE-2026-0001-03、工单 WO-2026-0188 |
| 补充说明 | 会员整体迁往同城另一园区，在册人数由 60 人降至 38 人，工位需求随之下降 |

选码理由：迁址是主因（有会议纪要与新址合同），人数下降是次因（有在册人数台账）。两个码值都在原因字典内，不接受自由文本。

## 2. 过程（process）

| 节点 | 时间 | 责任人角色 | 动作 | 结果 |
| --- | --- | --- | --- | --- |
| N1 首次预警 | 2026-02-01 | 客户成功 | 健康分降至 58，触发预警 | raised |
| N2 触达 | 2026-02-06 | 客户成功 | 电话 2 次 + 上门 1 次，确认迁址意向 | reached |
| N3 谈判 | 2026-02-20 | 商务 | 提出缩面积 + 降价 8% 的保留方案 | stalled |
| N4 决策 | 2026-03-10 | 运营主管 | 会员确认迁址，同意 3 月底退租 | churn |
| N5 退租 | 2026-03-31 | 场地 | 场地交接完成，押金退还 | closed |

复盘完成时间 2026-04-02，距流失确认 2 个自然日，未超 7 个自然日时限，`review_state` 直接置 approved。

## 3. 可改进点（improvement）

| 编号 | 现象 | 根因码值 | 改法 | 责任角色 | 复查日期 |
| --- | --- | --- | --- | --- | --- |
| I1 | 会员迁址消息由会员侧主动告知，我方无感知 | `LOC_EXPAND` | 每季度做一次园区搬迁信息巡检 | 客户成功 | 2026-07-15 |
| I2 | 缩面积方案报价周期 9 个工作日，错过窗口 | `BIZ_DOWN` | 缩面积报价模板化，3 个工作日内出价 | 商务 | 2026-06-30 |
| I3 | 健康分下降未与在册人数联动，预警晚 2 周 | `BIZ_DOWN` | 在册人数月度同比降 15% 即触发预警 | 运营 | 2026-07-31 |

## 4. 回写执行结果（6 项）

| # | 字段 | 写入值 | 结果 |
| --- | --- | --- | --- |
| 1 | `membership.status` | `churned`，`status_before_churn = active` | applied |
| 2 | `lease.terminated_on` | 2026-03-31 | applied |
| 3 | `contact.status` | `inactive_churned`，保留手机脱敏号 | applied |
| 4 | `health_score.archive` | score=58，locked=true | applied |
| 5 | `membership.churn_reason_code` | `LOC_EXPAND`，次因 `BIZ_DOWN` | applied |
| 6 | `timeline.entry` | 5 行（N1 ～ N5） | applied |

`writeback_state = completed`。同一 `churn_case_id` 再跑一次，6 步全部返回 `noop`，归档表仍 1 行、时间线仍 5 行。

## 5. 线索池判定（90 天后）

```text
decide(reason_code='LOC_EXPAND', churned_on=2026-03-31, today=2026-07-01,
       balance_cents=0, deposit_refund_state='refunded',
       recontact_ok=True, approval_by='ops-supervisor-01',
       approval_at=2026-07-01 10:00)
-> decision=auto_enter, blocking=(), cooling_until=2026-06-29, tag=return_lead
```

结论：可逆原因 + 冷却期满（2026-06-29 之后）+ 应收押金结清 + 关系可重启 + 主管审批，四项全满足，自动入池并打「回流线索」标签；90 天内不得再次入池。
