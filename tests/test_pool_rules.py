'''pool_rules.decide 的用例：覆盖判定矩阵 M1-M6 与三条边界规则。'''
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

import pytest

import pool_rules as pr

CHURNED = date(2026, 3, 31)
AFTER_COOLING = date(2026, 7, 1)
WITHIN_COOLING = date(2026, 5, 1)
APPROVAL_AT = datetime(2026, 7, 1, 10, 0)


def base(**kwargs):
    params = dict(
        reason_code='LOC_EXPAND',
        churned_on=CHURNED,
        today=AFTER_COOLING,
        balance_cents=0,
        deposit_refund_state='refunded',
        recontact_ok=True,
        approval_by='ops-supervisor-01',
        approval_at=APPROVAL_AT,
    )
    params.update(kwargs)
    return params


def test_m1_reversible_settled_cooled_auto_enter():
    d = pr.decide(**base())
    assert d.decision == pr.AUTO
    assert d.blocking == ()
    assert d.tag == pr.POOL_TAG
    assert d.cooling_until == date(2026, 6, 29)


def test_m2_reversible_open_balance_rejected():
    d = pr.decide(**base(balance_cents=120000))
    assert d.decision == pr.REJECT
    assert d.blocking == ('C2',)


def test_m2b_unsettled_deposit_rejected():
    d = pr.decide(**base(deposit_refund_state='held'))
    assert d.decision == pr.REJECT
    assert 'C2' in d.blocking


def test_m3_cooling_not_met_waits():
    d = pr.decide(**base(today=WITHIN_COOLING))
    assert d.decision == pr.WAIT
    assert d.blocking == ('C1',)
    assert d.cooling_until == date(2026, 6, 29)


def test_m4_conditional_with_evidence_and_approval_still_manual_review():
    d = pr.decide(**base(reason_code='COMPETE', improvement_evidence_id='IMP-2026-07'))
    assert d.decision == pr.REVIEW
    assert d.blocking == ()


def test_m4b_conditional_without_evidence_reports_c4_and_c5():
    d = pr.decide(**base(reason_code='COMPETE', approval_by=None, approval_at=None))
    assert d.decision == pr.REVIEW
    assert d.blocking == ('C4', 'C5')


def test_m5_conditional_with_open_balance_rejected():
    d = pr.decide(**base(reason_code='COMPETE', balance_cents=5000))
    assert d.decision == pr.REJECT
    assert d.blocking == ('C2',)


def test_m6_both_unmet_rejected_not_waiting():
    d = pr.decide(**base(today=WITHIN_COOLING, balance_cents=1))
    assert d.decision == pr.REJECT
    assert d.blocking == ('C2',)


def test_c3_relation_broken_rejected():
    d = pr.decide(**base(recontact_ok=False))
    assert d.decision == pr.REJECT
    assert d.blocking == ('C3',)


def test_c3_new_contact_also_satisfies_relation():
    d = pr.decide(**base(recontact_ok=False, new_contact_id='contact-0007'))
    assert d.decision == pr.AUTO


def test_c5_missing_approval_waits():
    d = pr.decide(**base(approval_by=None, approval_at=None))
    assert d.decision == pr.WAIT
    assert d.blocking == ('C5',)


def test_duplicate_window_rejected():
    d = pr.decide(**base(re_entered_at=date(2026, 6, 10)))
    assert d.decision == pr.REJECT
    assert d.blocking == ('DUP_WINDOW',)


def test_duplicate_window_expired_is_allowed():
    d = pr.decide(**base(re_entered_at=date(2026, 1, 1)))
    assert d.decision == pr.AUTO


def test_unknown_reason_code_raises():
    with pytest.raises(ValueError):
        pr.decide(**base(reason_code='PRICE_TOO_HIGH'))


def test_cooling_days_override_shortens_window():
    d = pr.decide(**base(today=date(2026, 5, 1), cooling_days=30))
    assert d.decision == pr.AUTO


def test_env_override_is_honoured(monkeypatch):
    monkeypatch.setenv(pr.COOLING_ENV, '120')
    assert pr.cooling_days_from_env() == 120


def test_env_override_rejects_garbage(monkeypatch):
    monkeypatch.setenv(pr.COOLING_ENV, 'ninety')
    with pytest.raises(ValueError):
        pr.cooling_days_from_env()


def test_env_override_rejects_zero(monkeypatch):
    monkeypatch.setenv(pr.COOLING_ENV, '0')
    with pytest.raises(ValueError):
        pr.cooling_days_from_env()
