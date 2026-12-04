#!/usr/bin/env python3
'''线索池入池判定纯函数：与 docs/lead-pool-rules.md 的 C1-C5、M1-M6 一一对应。

调用方只拿四种结果之一：auto_enter / wait / manual_review / reject。
判定顺序写死为 C2（应收）→ C1（冷却期）→ 原因类别 → C3（关系）→ C5（审批），
顺序见文档「矩阵读法」一节。
'''
from __future__ import annotations

import os
from collections import namedtuple
from datetime import date, timedelta

REVERSIBLE = frozenset(('RENT_UP', 'LOC_EXPAND', 'BIZ_DOWN', 'RELATION'))
CONDITIONAL = frozenset(('SVC_SLA', 'COMPETE', 'SPACE_FIT', 'OTHER'))
ALL_CODES = REVERSIBLE | CONDITIONAL
SETTLED_DEPOSIT = frozenset(('refunded', 'waived'))

AUTO, WAIT, REVIEW, REJECT = 'auto_enter', 'wait', 'manual_review', 'reject'

DEFAULT_COOLING_DAYS = 90
COOLING_ENV = 'CHURN_COOLING_DAYS'
COOLING_MIN_DAYS = 1
COOLING_MAX_DAYS = 365
POOL_TAG = 'return_lead'
REVIEW_DAYS = 7


class ConfigError(ValueError):
    '''配置值不可解析或越界：消息必须带来源名与允许区间，不做兜底。'''
    pass


Decision = namedtuple('Decision', 'decision blocking cooling_until tag')


def _parse_cooling_days(raw, source):
    '''校验冷却天数：必须是 [1, 365] 的整数，否则抛 ConfigError。'''
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        value = None
    if value is None or not COOLING_MIN_DAYS <= value <= COOLING_MAX_DAYS:
        raise ConfigError('%s must be an integer in [%d, %d], got %r'
                          % (source, COOLING_MIN_DAYS, COOLING_MAX_DAYS, raw))
    return value


def cooling_days_from_env():
    '''冷却期参数：默认 90 天，可用环境变量覆盖；非整数或越界直接抛 ConfigError。'''
    raw = os.environ.get(COOLING_ENV)
    if raw is None or raw.strip() == '':
        return DEFAULT_COOLING_DAYS
    return _parse_cooling_days(raw, COOLING_ENV)


def decide(*, reason_code, churned_on, today, balance_cents, deposit_refund_state,
           recontact_ok=False, new_contact_id=None, improvement_evidence_id=None,
           approval_by=None, approval_at=None, re_entered_at=None, cooling_days=None):
    '''返回 Decision；非法原因码抛 ValueError，不做兜底。'''
    if reason_code not in ALL_CODES:
        raise ValueError('reason_code not in dictionary: ' + str(reason_code))
    for name, value in (('churned_on', churned_on), ('today', today)):
        if not isinstance(value, date):
            raise TypeError(name + ' must be a date')

    cooling = (cooling_days_from_env() if cooling_days is None
               else _parse_cooling_days(cooling_days, 'cooling_days'))
    cooling_until = churned_on + timedelta(days=cooling)

    # C2 应收与押金：欠款一律拒绝，且先于冷却期判断
    if balance_cents != 0 or deposit_refund_state not in SETTLED_DEPOSIT:
        return Decision(REJECT, ('C2',), cooling_until, None)

    # 90 天禁重复入池
    if re_entered_at is not None and (today - re_entered_at).days < cooling:
        return Decision(REJECT, ('DUP_WINDOW',), cooling_until, None)

    # C1 冷却期
    if today < cooling_until:
        return Decision(WAIT, ('C1',), cooling_until, None)

    # 原因类别：需证据类一律人工复核（含证据也要人判）
    if reason_code in CONDITIONAL:
        blocking = []
        if improvement_evidence_id is None:
            blocking.append('C4')
        if not (approval_by and approval_at):
            blocking.append('C5')
        return Decision(REVIEW, tuple(blocking), cooling_until, None)

    # C3 关系可重启
    if not (new_contact_id or recontact_ok):
        return Decision(REJECT, ('C3',), cooling_until, None)

    # C5 审批
    if not (approval_by and approval_at):
        return Decision(WAIT, ('C5',), cooling_until, None)

    return Decision(AUTO, (), cooling_until, POOL_TAG)