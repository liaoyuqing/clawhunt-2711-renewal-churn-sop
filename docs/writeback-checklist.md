# 数据回写检查清单 · 会员流失复盘后置回写

> 适用场景：会员流失确认（复盘结论为 `churn`）后，由运营执行岗在同一次复盘作业中完成的一次性回写。
> 数据口径：金额一律以「分」存整数；业务表统一含 `id`(UUID) / `org_id` / `site_id` / `created_at` / `created_by` / `updated_at` / `deleted_at`（软删除）。
> 边界：本文与样例均为虚构数据，不含任何真实企业或个人信息，不出现客户名称。

## 1. 回写字段（6 项，AC1 要求 ≥ 4 项）

| # | 字段 | 取值来源 | 写入时机 | 幂等键 | 失败处理 | 校验方式 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `membership.status` | 复盘结论（`churn` 决策）+ 退租协议 | 复盘通过后 T+0 第一步 | `churn_case_id` | 重试 3 次（1s/4s/16s）；仍失败整事务回滚并置 `blocked` | 断言取值 `churned`，且 `status_before_churn` 非空并属于原状态枚举 |
| 2 | `lease.terminated_on` | 退租协议生效日（date） | 第 1 项事务提交后 | `churn_case_id` | 同第 1 项 | `terminated_on <= 回写当日` 且 `>= lease.starts_on`，否则拦截为脏数据 |
| 3 | `contact.status` | 复盘结论 + 联系人渠道核实记录 | 第 2 项事务提交后 | `contact_id` + `churn_case_id` | 同第 1 项 | 取值 `inactive_churned`，且 `phone_masked` / `email_masked` 至少保留 1 个非空 |
| 4 | `health_score.archive` | 归档日前最后一条健康分快照 | 第 3 项事务提交后 | `churn_case_id`（唯一索引） | 同第 1 项；唯一键冲突视为已归档，返回 `noop` | 归档表该 `churn_case_id` 恰好 1 行，`score` 与快照一致，`locked = true` |
| 5 | `membership.churn_reason_code` | 复盘模板第 1 段「原因」的主因码 | 与第 1 项同事务 | `churn_case_id` | 同第 1 项 | 码值 ∈ 原因字典 8 个码值；次因另存 `churn_reason_sub_codes`（≤ 2 个） |
| 6 | `timeline.entry` | 复盘模板第 2 段「过程」的 5 个节点 | 第 4 项事务提交后批量写入 | `churn_case_id` + `node_code`（唯一索引） | 同第 1 项 | 5 条节点齐全、`occurred_at` 单调不减、写入后不允许改 |

字段落地约定：

- 第 1、5 项在同一事务内更新 `membership`。`status_before_churn` 只在首次回写时写入，重复执行不覆盖，用于事后复核「改前状态」。
- 第 2 项 `lease.terminated_on` 取退租协议生效日，必须早于或等于回写当日；早于 `lease.starts_on` 的视为脏数据直接拦截，不允许先写后修。
- 第 3 项不得清空可触达渠道。归档不是脱敏，渠道字段保留是为了回流触达与后续对账。
- 第 4 项归档表 `membership_health_archive` 对 `churn_case_id` 建唯一索引，`locked = true` 后任何健康分改算任务都必须跳过该会员，禁止后续改算覆盖最后得分。
- 第 6 项按「首次预警 → 触达 → 谈判 → 决策 → 退租」5 个节点各写 1 行，唯一索引 `(churn_case_id, node_code)` 保证重跑不产生重复时间线。

## 2. 回写顺序与事务边界

顺序固定为 S1 → S6，不允许并发乱序，也不允许跳步。四个独立事务：

| 事务 | 覆盖步骤 | 边界说明 |
| --- | --- | --- |
| T1 | S1 + S5 | 同表 `membership` 同行更新（状态 + 主因码），必须同成同败 |
| T2 | S2 + S3 | 租约与联系人两张表；S2 的日期校验先于 S3 的状态改写 |
| T3 | S4 | 健康分归档：读快照（只读）→ 写归档表 → 置锁定标记，三步在一个事务内完成 |
| T4 | S6 | 时间线 5 行批量插入，插入后不可改 |

不把四段合并成一个大事务，原因有二：健康分快照来自只读副本，长事务会拉长锁窗口；归档表需要在锁定后立刻校验，发现不一致时只回滚 T3，不牵连已提交的会籍状态。

## 3. 部分失败与重试

事务内部要么全提交要么全回滚；已提交的事务不回滚，靠幂等键断点续跑。

- 重试：单步最多 3 次，退避 1s / 4s / 16s；仍失败则把案例置 `writeback_state = blocked` 并转人工，禁止跳过继续下一步。
- 断点续跑：从 `writeback_state` 记录的最小未完成步骤开始，已完成的步骤因幂等键命中返回 `noop`。
- 复核：`blocked` 案例必须由运营主管确认后才能重跑；重跑同样走 S1 → S6 顺序。

`writeback_state` 取值与含义：

| 取值 | 含义 | 是否可续跑 |
| --- | --- | --- |
| `pending` | 复盘已通过，回写尚未开始 | 是 |
| `in_progress` | 有事务在执行 | 是（先等租约超时） |
| `partial` | 部分事务已提交、后段失败 | 是 |
| `blocked` | 重试耗尽，转人工 | 否，需主管确认 |
| `completed` | 四段全部提交 | 是（直接返回 `noop`） |

## 4. 幂等自证

- 幂等键：`churn_case_id`（UUID，由复盘单生成，一单一值，不允许复用）。
- 唯一约束：归档表 `uq_health_archive_case (churn_case_id)`；时间线表 `uq_timeline_case_node (churn_case_id, node_code)`。
- 重复执行预期：同一 `churn_case_id` 连跑 2 次，归档表行数恒为 1、时间线恒为 5、`status_before_churn` 保持第一次的值；`updated_at` 可以变，`updated_by` 记录实际操作人。
- 进入即短路：若读到 `writeback_state = completed`，直接返回 `noop` 且不产生任何写入。
- 可观测：每次执行打印 `churn_case_id`、命中步骤、`noop` / `applied` 计数，落到操作日志供复核。

## 5. 执行前勾选（人工确认，缺一项不得开跑）

- [ ] 复盘模板三段（原因 / 过程 / 可改进点）已填全，主因码 1 个、次因 ≤ 2 个
- [ ] 选择 `OTHER` 时补充说明 ≥ 40 字，且含「具体事件 + 发生时间 + 可核验来源」三要素
- [ ] 复盘在流失确认后 7 个自然日内完成；超期已在清单标红且运营主管已签字
- [ ] 退租协议生效日已与合同核对，且不晚于回写当日
- [ ] 可触达渠道至少保留 1 个（手机脱敏号或邮箱脱敏号）
- [ ] 健康分最后得分有可追溯的快照来源（日期 + 数据源）
- [ ] `churn_case_id` 已在复盘单中生成，未被其它案例复用

## 6. 回写后校验（QC）

| 校验项 | 预期 | 不通过时 |
| --- | --- | --- |
| 会籍状态 | `membership.status = churned` | 回滚 T1 并置 `blocked` |
| 改前状态 | `status_before_churn` 非空 | 回滚 T1，视为未正确留痕 |
| 退租日期 | `terminated_on <= 回写当日` | 拦截并退回运营核对协议 |
| 联系人状态 | `inactive_churned` 且渠道 ≥ 1 | 回滚 T2 |
| 健康分归档 | 1 行、`locked = true` | 回滚 T3，不置锁定 |
| 时间线 | 5 行、时间单调不减 | 回滚 T4 后重写 |

QC 全部通过后，案例置 `writeback_state = completed`，并把复盘结论同步给运营主管（见 `docs/churn-review-template.md` 第 4 段），作为续约预警规则调整的依据。
