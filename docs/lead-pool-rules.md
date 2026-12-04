# 线索池回流规则 · 流失会员何时可以重新入池

> 结论口径：入池是布尔判定，5 个条件全部满足才允许；任一不满足给出确定的三种非入池结果（`wait` / `manual_review` / `reject`），不存在「看情况」。
> 判定函数实现见 `tools/pool_rules.py`，用例见 `tests/test_pool_rules.py`。

## 1. 入池条件（C1 ～ C5，全部满足）

| 编号 | 条件 | 判定式（可直接实现） | 参数 / 字段来源 |
| --- | --- | --- | --- |
| C1 | 冷却期已满 | `today >= churned_on + COOLING_DAYS` | `COOLING_DAYS = 90`，可用环境变量 `CHURN_COOLING_DAYS` 覆盖；必须是 1 ～ 365 的整数，非整数或越界抛 `ConfigError`（消息带变量名与允许区间），不静默回落 |
| C2 | 应收与押金已结清 | `balance_cents == 0` 且 `deposit_refund_state ∈ {refunded, waived}` | `billing.balance_cents`、`lease.deposit_refund_state` |
| C3 | 关系可重启 | `new_contact_id is not null` 或 `recontact_ok is true` | 联系人表 + 触达记录（原对接人已变更，或原对接人明确表示可再接触） |
| C4 | 原因可逆，或已有改进证据 | `reason_code ∈ REVERSIBLE`，或 `improvement_evidence_id is not null` | 原因字典码值 + 可改进点证据编号 |
| C5 | 运营主管已审批 | `approval_by is not null` 且 `approval_at is not null` | 审批人与审批时间两个字段（不接工作流引擎） |

原因字典按可逆性分两组：

- `REVERSIBLE`（可逆，冷却期满且结清即可自动入池）：`RENT_UP` 租金上涨、`LOC_EXPAND` 选址迁移、`BIZ_DOWN` 客户经营收缩、`RELATION` 对接人变动。
- `CONDITIONAL`（需先有改进证据并人工复核）：`SVC_SLA` 服务响应不达标、`COMPETE` 竞品挖角、`SPACE_FIT` 空间不匹配、`OTHER` 其他。

补充硬规则：

- 冷却期起算点是 `churned_on`（退租生效日），不是复盘通过日；两者都不等于「最后一次触达日」。
- `OTHER` 作为主因时，必须先补齐 ≥ 40 字补充说明，否则不允许进入判定流程。
- 停业注销、被收购合并等 `BIZ_DOWN` 的极端情形，仍按 C1 ～ C5 判定，不设特批通道。

## 2. 判定矩阵（6 行；C1 / C2 / C3 / C5 四格逐行写清）

`auto_enter` 当且仅当 C1 ～ C5 五个条件全部满足；下表把判定涉及的四个条件逐行写出——只满足冷却期与应收并不足以入池，缺 C3 或 C5 一律不进 `auto_enter`。

| 场景 | 主因类别 | C1 冷却期已满 | C2 应收已结清 | C3 关系可重启 | C5 主管已审批 | 判定 | 后续动作 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M1 | 可逆 | 是 | 是 | 是 | 是 | 入池（`auto_enter`） | 打「回流线索」标签，分配跟进人 |
| M2 | 可逆 | 是 | 否 | 是 | 是 | 拒绝（`reject`） | 缺 C2：先结清应收与押金，结清后重新判定 |
| M3 | 可逆 | 否 | 是 | 是 | 是 | 等待（`wait`） | 缺 C1：记录 `cooling_until`，到期日自动重判 |
| M4 | 需证据 | 是 | 是 | 是 | 否 | 人工复核（`manual_review`） | 缺 C5（C4 亦需证据）：补齐改进证据 + 运营主管审批后才可入池 |
| M5 | 需证据 | 是 | 否 | 是 | 否 | 拒绝（`reject`） | 缺 C2 与 C4/C5：先结清，再补证据与审批 |
| M6 | 任意 | 否 | 否 | 是 | 是 | 拒绝（`reject`） | 缺 C1 与 C2：双不满足，不得入池，也不进复核队列 |

矩阵读法：先看应收（C2），欠款一律 `reject`；再看冷却期（C1），未满一律 `wait`；再看原因类别，`CONDITIONAL` 一律 `manual_review`；最后看关系与审批，缺 C3 为 `reject`，缺 C5 为 `wait`。判定顺序写死，避免不同执行人得出不同结论；`tools/pool_rules.py` 的 `decide()` 按同一顺序实现，文档与代码是否一致由 `tools/check_docs.py` 的 `CONSIST` 条目双向校验。

## 3. 入池标签与 90 天禁重复

- 入池即打标签 `return_lead`（回流线索），并写入 `lead_source = 'churn_return'`、`re_entered_at`、`approval_by`。
- 同一 `member_id` 在 `re_entered_at` 之后 90 个自然日内不得再次入池；再次申请命中该窗口时直接 `reject`，原因码 `DUP_WINDOW`，不得人工覆盖。
- 标签只增不改：若该线索二次流失，保留历史标签 `return_lead`，另加 `churn_twice`，供续约预警规则复盘。
- 入池不恢复原会籍：入池线索走新签约流程，原 `membership` 记录保持 `churned` 且 `deleted_at` 不变。

## 4. 与续约预警的联动

- 每条 `manual_review` 与 `reject` 都要写拒绝原因码（`C2` / `C3` / `C4` / `C5` / `DUP_WINDOW`），按月汇总给运营主管。
- 若某主因码连续两个月出现「可逆但复核未通过」，视为续约预警规则的漏判样本，需回到 `docs/churn-review-template.md` 第 4 段做规则调整。
- 冷却期参数调整（`CHURN_COOLING_DAYS`）属于规则变更，取值范围锁定 1 ～ 365 天，越界或非整数一律拒绝启动（`ConfigError`），不做兜底；变更必须与原因字典版本号一起记录，旧案例不回溯重算。

## 5. 可直接调用的判定接口（纯函数）

```python
from pool_rules import decide

d = decide(
    reason_code="LOC_EXPAND",
    churned_on=date(2026, 3, 31),
    today=date(2026, 7, 1),
    balance_cents=0,
    deposit_refund_state="refunded",
    recontact_ok=True,
    approval_by="ops-supervisor-01",
    approval_at=datetime(2026, 7, 1, 10, 0),
)
print(d.decision)      # auto_enter
print(d.cooling_until) # 2026-06-29
```

返回值固定为四选一：`auto_enter` / `wait` / `manual_review` / `reject`，并带回 `blocking`（未满足的条件编号）与 `cooling_until`（冷却期到期日）。
