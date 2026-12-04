# 会员空间平台 · 续约预警 SOP：流失复盘与数据回写（S1-SOP-015 / 工单 2711）

会员流失后的**复盘模板**、**数据回写检查清单**与**线索池回流规则**，附可重跑的文档机检脚本。
纯文档 + 纯函数交付：不连数据库、不调外部接口、无第三方运行时依赖（用例需要 pytest）。

## 交付物

| 交付物 | 路径 | 内容 |
| --- | --- | --- |
| 流失复盘模板 | `docs/churn-review-template.md` | 三段式（原因 / 过程 / 可改进点）+ 原因字典 8 码值 + 7 日时限 |
| 数据回写检查清单 | `docs/writeback-checklist.md` | 回写字段 6 项、事务边界、失败重试、幂等自证、执行前勾选、回写后 QC |
| 线索池回流规则 | `docs/lead-pool-rules.md` | 入池条件 C1 ～ C5、判定矩阵 M1 ～ M6（C1/C2/C3/C5 四格逐行写清）、90 天禁重复、判定接口 |
| 复盘结论同步口径 | `docs/supervisor-sync.md` | 同步时点、四块内容、规则回流触发条件、签字场景 |
| 可逆原因样例 | `samples/sample-reversible.md` | 迁址流失，四项条件全满足，自动入池 |
| 不可逆原因样例 | `samples/sample-irreversible.md` | 竞品挖角，人工复核；含一次回写失败与断点续跑 |

## 代码

| 文件 | 作用 |
| --- | --- |
| `tools/check_docs.py` | 机检三条 AC（回写字段数、入池条件与矩阵、模板三段）+ 文档/代码一致性 `CONSIST`，末行 `RESULT: PASS` / `RESULT: FAIL` |
| `tools/negative_check.py` | 反向对照：10 处故意改坏（文档 6 + `pool_rules.py` 4）→ 机检按预期转红；未改坏的副本仍全绿；末行 `NEGATIVE: PASS (10/10)` |
| `tools/pool_rules.py` | 入池判定纯函数 `decide()`，四选一结果 + 阻塞条件编号 |
| `tools/run_checks.py` | 依次跑三项检查，把真实输出写进 `docs/checks/*.log` |
| `tests/test_pool_rules.py` | 27 条用例，覆盖 M1 ～ M6、重复入池、非法码值、冷却参数 1 ～ 365 校验（0 / -1 / abc / 366 均抛 `ConfigError`），以及 CONSIST 的一致性/漂移用例 |
| `docs/checks/*.log` | 真实运行日志（命令 / cwd / python / exit_code / 原始输出） |

## 怎么跑

```bash
python tools/check_docs.py          # 三条 AC 机检
python tools/negative_check.py      # 改坏 -> 转红 -> 还原 -> 转绿
python -m pytest tests/test_pool_rules.py -q
python tools/run_checks.py          # 一次跑齐并刷新 docs/checks/*.log
```

环境：Python 3.11.9、pytest 8.x。脚本只用标准库（`re` / `pathlib` / `hashlib` / `tempfile` / `subprocess`），不写网络。唯一读取的环境变量是 `CHURN_COOLING_DAYS`（只被 `pool_rules.cooling_days_from_env()` 读），值必须是 1 ～ 365 的整数，非整数或越界抛 `ConfigError`，不回落到默认 90 天。

## 三条验收标准怎么被机检覆盖

| AC | 判据 | 机检输出行 | 数据来源 |
| --- | --- | --- | --- |
| AC1 回写字段不少于 4 项 | 字段表行数 ≥ 4，且需求点名的四个字段都在 | `AC1 writeback_fields=6 required_hit=4/4 ok=true` | `docs/writeback-checklist.md` 第 1 节 |
| AC2 写明重新入池条件 | 条件表 ≥ 5 行、判定矩阵 ≥ 6 行且 ≥ 8 列（C1/C2/C3/C5 逐格写清） | `AC2 pool_conditions=5 matrix_rows=6 matrix_cols=8 ok=true` | `docs/lead-pool-rules.md` 第 1、2 节 |
| AC3 模板含原因/过程/可改进点 | 三段标题按 1→2→3 顺序出现，改进项 ≥ 3 条 | `AC3 template_sections=reason,process,improvement items=4 ok=true` | `docs/churn-review-template.md` 第 1 ～ 3 节 |

另有三项一致性检查（不属 AC，但缺了就会让上文失真）：

| 检查 | 输出行 | 含义 |
| --- | --- | --- |
| 原因字典 | `DICT reason_codes=8 ok=true` | 码值表不少于 8 个码值，够支撑归因 |
| 复盘时限 | `SLA review_days=7 ok=true` | 模板写明「流失确认后 7 个自然日内完成」 |
| 文档 vs 代码 | `CONSIST doc_codes=8 code_codes=8 reversible_match=true cooling_days=90 tag_match=true review_days=7 ok=true` | 模板「可逆性」列与 `pool_rules.REVERSIBLE` / `CONDITIONAL` 双向比对，并核对冷却天数 90、入池标签 `return_lead`、复盘时限 7 天；文档与代码任何一侧改了另一侧没跟上即转红 |

## 关键设计取舍

- **原因只能选码值**：主因 1 个、次因 ≤ 2 个，`OTHER` 必须补 ≥ 40 字说明；码值带证据来源要求，杜绝「服务不好」这类无法归因的写法。
- **回写 6 项而不是 4 项**：需求点名的四项（会籍状态、租约退租日、联系人状态、健康分归档）之外，补了主因码与时间线，让「原因」和「过程」也能落到库里，而不是只活在文档。
- **四个独立事务**：会籍状态与主因码同事务；租约与联系人同事务；健康分归档单独事务（读只读快照，避免长事务锁窗口）；时间线批量插入单独事务。失败只回滚当前事务，靠幂等键断点续跑。
- **幂等靠唯一键**：归档表 `uq_health_archive_case`、时间线 `uq_timeline_case_node`，重复执行返回 `noop`；`status_before_churn` 只在首次写入，供事后复核。
- **入池判定顺序写死**：先应收（C2，欠款一律拒绝）→ 冷却期（C1，未满等待）→ 原因类别（`CONDITIONAL` 一律人工复核）→ 关系（C3）→ 审批（C5）。顺序固定，避免不同执行人得出不同结论。
- **可逆与需证据分组**：`RENT_UP` / `LOC_EXPAND` / `BIZ_DOWN` / `RELATION` 可逆；`SVC_SLA` / `COMPETE` / `SPACE_FIT` / `OTHER` 需先有改进证据并人工复核。
- **90 天双约束**：冷却期从退租生效日 `churned_on` 起算；入池后再流失的，`re_entered_at` 之后 90 天内不得重复入池（`DUP_WINDOW`）。
- **签字用字段不用流程引擎**：`approval_by` / `approval_at` 两个字段记录，超期复盘、回写转人工、入池三条路径才需要签字。

## 边界与未覆盖

- 不实现真实回写接口：字段名与幂等键是**契约**，落库需要后端工单配合；本仓库不连任何数据库。
- 不接真实字典服务：原因字典以 Markdown 表为准，机检直接读文档；改字典必须同步改 `tools/pool_rules.py` 的 `REVERSIBLE` / `CONDITIONAL`，否则 `CONSIST` 会转红（这条正是第 2 轮返修补上的：只读文档的机检会让文档与代码各说各话）。
- 不接工作流引擎：审批用字段记录，没有待办、没有提醒；提醒依赖外部调度。
- 账号级指标（会员名称、真实联系人）一律不出现：样例为编造数据，只用 `member_id` / `churn_case_id` 引用。

## 数据与保密

本仓库全部为虚构演示数据，不含任何真实企业或个人信息，不出现客户名称。金额以「分」为整数口径，业务表统一含 `id` / `org_id` / `site_id` / `created_at` / `created_by` / `updated_at` / `deleted_at`（软删除）。配置与密钥若后续接入，只从环境变量读取、缺失即失败，不设默认值。
