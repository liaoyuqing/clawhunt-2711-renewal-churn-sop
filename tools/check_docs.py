#!/usr/bin/env python3
'''机检 2711 三条 AC（AC1/AC2/AC3）与文档-代码一致性（CONSIST）。

用法：python tools/check_docs.py [仓库根目录]；退出码 0 = RESULT: PASS，1 = RESULT: FAIL。
'''
import importlib.util
import re
import sys
from collections import namedtuple
from pathlib import Path

REQUIRED_FIELDS = ('membership.status', 'lease.terminated_on', 'contact.status', 'health_score.archive')
MIN_FIELDS, MIN_CONDITIONS, MIN_MATRIX_ROWS, MIN_MATRIX_COLS = 4, 5, 6, 8
MIN_DICT_CODES, MIN_IMPROVEMENTS, REVIEW_DAYS = 8, 3, 7
EXPECTED_SECTIONS = ('reason', 'process', 'improvement')
SECTION_LABELS = {'原因': 'reason', '过程': 'process', '可改进点': 'improvement'}
SLA_PATTERN = re.compile(r'复盘必须在.{0,60}?(\d+)\s*个自然日内完成')
COOLING_PATTERN = re.compile(r'(?<![A-Z_])COOLING_DAYS\s*=\s*(\d+)')
TAG_PATTERN = re.compile(r'标签\s*`([a-z_]+)`')
HEADING = re.compile(r'^##\s+(\d+)\.\s*([^\s（(]+)')
CELL_INDEX = re.compile(r'^\d+$')
CELL_COND = re.compile(r'^C[1-9]$')
CELL_MATRIX = re.compile(r'^M[1-9]$')
CELL_ITEM = re.compile(r'^I[1-9]$')
CELL_CODE = re.compile(r'^.[A-Z][A-Z_]{2,}.$')


Check = namedtuple('Check', 'code line ok')


def load_rules(root):
    path = Path(root) / 'tools' / 'pool_rules.py'
    spec = importlib.util.spec_from_file_location('pool_rules_checked', str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def table_rows(lines, first_cell):
    rows = []
    for raw in lines:
        line = raw.strip()
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) >= 2 and first_cell.match(cells[0]):
            rows.append(cells)
    return rows


def ordered_sections(lines):
    found = {}
    for raw in lines:
        m = HEADING.match(raw.strip())
        if m and m.group(2) in SECTION_LABELS:
            found.setdefault(int(m.group(1)), SECTION_LABELS[m.group(2)])
    return [found[k] for k in sorted(found)]


def doc_reason_groups(tp_lines):
    reversible, conditional = set(), set()
    for cells in table_rows(tp_lines, CELL_CODE):
        if len(cells) < 6:
            continue
        code, level = cells[0].strip('`').strip(), cells[5].strip()
        if level == '可逆':
            reversible.add(code)
        elif '需证据' in level:
            conditional.add(code)
    return reversible, conditional


def check_root(root):
    root = Path(root)
    rules = load_rules(root)
    wb_lines = (root / 'docs' / 'writeback-checklist.md').read_text(encoding='utf-8').splitlines()
    lp_text = (root / 'docs' / 'lead-pool-rules.md').read_text(encoding='utf-8')
    tp_text = (root / 'docs' / 'churn-review-template.md').read_text(encoding='utf-8')
    lp_lines, tp_lines = lp_text.splitlines(), tp_text.splitlines()
    fields = [r[1].strip().strip('`') for r in table_rows(wb_lines, CELL_INDEX) if len(r) > 1]
    hit = [f for f in REQUIRED_FIELDS if f in fields]
    ok1 = len(fields) >= MIN_FIELDS and len(hit) == len(REQUIRED_FIELDS)
    conds = [r for r in table_rows(lp_lines, CELL_COND) if len(r) >= 4 and r[2]]
    matrix = [r for r in table_rows(lp_lines, CELL_MATRIX) if len(r) >= MIN_MATRIX_COLS and r[6]]
    ok2 = len(conds) >= MIN_CONDITIONS and len(matrix) >= MIN_MATRIX_ROWS
    sections = ordered_sections(tp_lines)
    items = [r for r in table_rows(tp_lines, CELL_ITEM) if len(r) >= 6]
    ok3 = tuple(sections) == EXPECTED_SECTIONS and len(items) >= MIN_IMPROVEMENTS
    codes = [r[0].strip().strip('`') for r in table_rows(tp_lines, CELL_CODE)]
    okd = len(codes) >= MIN_DICT_CODES
    m = SLA_PATTERN.search(tp_text)
    days = int(m.group(1)) if m else 0
    rule_days = int(getattr(rules, 'REVIEW_DAYS', REVIEW_DAYS))
    oks = days == rule_days
    doc_rev, doc_cond = doc_reason_groups(tp_lines)
    code_rev, code_cond = set(rules.REVERSIBLE), set(rules.CONDITIONAL)
    code_all = set(getattr(rules, 'ALL_CODES', set())) or (code_rev | code_cond)
    rev_match = doc_rev == code_rev and doc_cond == code_cond
    cold = COOLING_PATTERN.search(lp_text)
    doc_cooling = int(cold.group(1)) if cold else 0
    tag_hit = TAG_PATTERN.search(lp_text)
    doc_tag = tag_hit.group(1) if tag_hit else ''
    tag_match = doc_tag == rules.POOL_TAG
    doc_codes = len(doc_rev) + len(doc_cond)
    okc = ((rev_match and doc_cooling == int(rules.DEFAULT_COOLING_DAYS) and tag_match
            and days == rule_days and doc_codes == len(code_all)))
    low = lambda flag: str(flag).lower()
    return [
        Check('AC1', 'AC1 writeback_fields=%d required_hit=%d/%d ok=%s' % (len(fields), len(hit), len(REQUIRED_FIELDS), low(ok1)), ok1),
        Check('AC2', 'AC2 pool_conditions=%d matrix_rows=%d matrix_cols=%d ok=%s' % (len(conds), len(matrix), MIN_MATRIX_COLS, low(ok2)), ok2),
        Check('AC3', 'AC3 template_sections=%s items=%d ok=%s' % (','.join(sections) or '-', len(items), low(ok3)), ok3),
        Check('DICT', 'DICT reason_codes=%d ok=%s' % (len(codes), low(okd)), okd),
        Check('SLA', 'SLA review_days=%d ok=%s' % (days, low(oks)), oks),
        Check('CONSIST', 'CONSIST doc_codes=%d code_codes=%d reversible_match=%s cooling_days=%d tag_match=%s review_days=%d ok=%s'
              % (doc_codes, len(code_all), low(rev_match), doc_cooling, low(tag_match), days, low(okc)), okc),
    ]


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    results = check_root(root)
    for item in results:
        print(item.line + ('' if item.ok else '  ! ' + item.code))
    ok = all(item.ok for item in results)
    print('RESULT: PASS' if ok else 'RESULT: FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))