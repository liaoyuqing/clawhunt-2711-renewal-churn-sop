#!/usr/bin/env python3
'''机检 2711 三条验收标准（AC1 / AC2 / AC3）与文档-代码一致性（CONSIST）。

AC1 回写字段不少于 4 项：解析 docs/writeback-checklist.md 的字段表行数，并校验需求点名的
    四个字段（会籍状态 / 租约退租日 / 联系人状态 / 健康分归档）都在表里。
AC2 写明线索池回流条件：解析 docs/lead-pool-rules.md 的 C1-C5 条件表与 M1-M6 判定矩阵。
AC3 复盘模板含原因 / 过程 / 可改进点三段：按序号解析模板标题顺序，并统计可改进项条数。
CONSIST 文档与运行时常量双向比对：原因字典的可逆分组 vs pool_rules.REVERSIBLE / CONDITIONAL、
    冷却天数 vs DEFAULT_COOLING_DAYS、入池标签 vs POOL_TAG、复盘时限 vs REVIEW_DAYS。
    文档与代码任何一侧不一致都判红，避免「文档写一套、代码跑一套」而机检照样通过。

用法：python tools/check_docs.py [仓库根目录]
退出码：0 = RESULT: PASS，1 = RESULT: FAIL。
'''
from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REQUIRED_FIELDS = (
    'membership.status',
    'lease.terminated_on',
    'contact.status',
    'health_score.archive',
)
MIN_FIELDS = 4
MIN_CONDITIONS = 5
MIN_MATRIX_ROWS = 6
MIN_MATRIX_COLS = 8
MIN_DICT_CODES = 8
MIN_IMPROVEMENTS = 3
REVIEW_DAYS = 7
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


@dataclass
class Check:
    code: str
    line: str
    ok: bool
    detail: str


def read_lines(path):
    text = Path(path).read_text(encoding='utf-8')
    return text, text.splitlines()


def load_rules(root):
    '''从被测仓库自己的 tools/pool_rules.py 取运行时常量，保证比的是该仓库代码。'''
    path = Path(root) / 'tools' / 'pool_rules.py'
    spec = importlib.util.spec_from_file_location('pool_rules_checked', str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def table_rows(lines, first_cell):
    '''取出首列匹配 first_cell 的表格行，返回单元格列表。'''
    rows = []
    for raw in lines:
        line = raw.strip()
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) < 2:
            continue
        if first_cell.match(cells[0]):
            rows.append(cells)
    return rows


def ordered_sections(lines):
    '''按序号收集模板标题里的三段名称。'''
    found = {}
    for raw in lines:
        m = HEADING.match(raw.strip())
        if not m:
            continue
        label = m.group(2)
        if label in SECTION_LABELS:
            found.setdefault(int(m.group(1)), SECTION_LABELS[label])
    return [found[k] for k in sorted(found)]


def doc_reason_groups(tp_lines):
    '''从模板原因字典表的「可逆性」列读出文档侧的两个分组。'''
    reversible, conditional = set(), set()
    for cells in table_rows(tp_lines, CELL_CODE):
        if len(cells) < 6:
            continue
        code = cells[0].strip('`').strip()
        level = cells[5].strip()
        if level == '可逆':
            reversible.add(code)
        elif '需证据' in level:
            conditional.add(code)
    return reversible, conditional


def check_root(root):
    root = Path(root)
    rules = load_rules(root)
    wb_text, wb_lines = read_lines(root / 'docs' / 'writeback-checklist.md')
    lp_text, lp_lines = read_lines(root / 'docs' / 'lead-pool-rules.md')
    tp_text, tp_lines = read_lines(root / 'docs' / 'churn-review-template.md')

    field_rows = table_rows(wb_lines, CELL_INDEX)
    fields = [r[1].strip().strip('`') for r in field_rows if len(r) > 1]
    hit = [f for f in REQUIRED_FIELDS if f in fields]
    ac1_ok = len(fields) >= MIN_FIELDS and len(hit) == len(REQUIRED_FIELDS)
    ac1 = Check(
        'AC1',
        'AC1 writeback_fields=%d required_hit=%d/%d ok=%s'
        % (len(fields), len(hit), len(REQUIRED_FIELDS), str(ac1_ok).lower()),
        ac1_ok,
        'need >=%d field rows and all of %s; missing %s'
        % (MIN_FIELDS, ', '.join(REQUIRED_FIELDS), ', '.join(f for f in REQUIRED_FIELDS if f not in fields)),
    )

    cond_rows = [r for r in table_rows(lp_lines, CELL_COND) if len(r) >= 4 and r[2]]
    matrix_rows = [r for r in table_rows(lp_lines, CELL_MATRIX) if len(r) >= MIN_MATRIX_COLS and r[6]]
    ac2_ok = len(cond_rows) >= MIN_CONDITIONS and len(matrix_rows) >= MIN_MATRIX_ROWS
    ac2 = Check(
        'AC2',
        'AC2 pool_conditions=%d matrix_rows=%d matrix_cols=%d ok=%s'
        % (len(cond_rows), len(matrix_rows), MIN_MATRIX_COLS, str(ac2_ok).lower()),
        ac2_ok,
        'need >=%d conditions and >=%d matrix rows with >=%d columns; got %d/%d'
        % (MIN_CONDITIONS, MIN_MATRIX_ROWS, MIN_MATRIX_COLS, len(cond_rows), len(matrix_rows)),
    )

    sections = ordered_sections(tp_lines)
    items = [r for r in table_rows(tp_lines, CELL_ITEM) if len(r) >= 6]
    ac3_ok = tuple(sections) == EXPECTED_SECTIONS and len(items) >= MIN_IMPROVEMENTS
    ac3 = Check(
        'AC3',
        'AC3 template_sections=%s items=%d ok=%s' % (','.join(sections) or '-', len(items), str(ac3_ok).lower()),
        ac3_ok,
        'need sections %s in order and >=%d items; got %s items=%d'
        % (','.join(EXPECTED_SECTIONS), MIN_IMPROVEMENTS, ','.join(sections) or '-', len(items)),
    )

    codes = [r[0].strip().strip('`') for r in table_rows(tp_lines, CELL_CODE)]
    dict_ok = len(codes) >= MIN_DICT_CODES
    dic = Check(
        'DICT',
        'DICT reason_codes=%d ok=%s' % (len(codes), str(dict_ok).lower()),
        dict_ok,
        'need >=%d reason dictionary codes; got %d' % (MIN_DICT_CODES, len(codes)),
    )

    m = SLA_PATTERN.search(tp_text)
    days = int(m.group(1)) if m else 0
    rule_days = int(getattr(rules, 'REVIEW_DAYS', REVIEW_DAYS))
    sla_ok = days == rule_days
    sla = Check(
        'SLA',
        'SLA review_days=%d ok=%s' % (days, str(sla_ok).lower()),
        sla_ok,
        'need a review window of %d natural days; got %d' % (rule_days, days),
    )

    doc_rev, doc_cond = doc_reason_groups(tp_lines)
    code_rev = set(rules.REVERSIBLE)
    code_cond = set(rules.CONDITIONAL)
    code_all = set(getattr(rules, 'ALL_CODES', set())) or (code_rev | code_cond)
    reversible_match = doc_rev == code_rev and doc_cond == code_cond
    cold = COOLING_PATTERN.search(lp_text)
    doc_cooling = int(cold.group(1)) if cold else 0
    tag_hit = TAG_PATTERN.search(lp_text)
    doc_tag = tag_hit.group(1) if tag_hit else ''
    tag_match = doc_tag == rules.POOL_TAG
    doc_codes = len(doc_rev) + len(doc_cond)
    consist_ok = (
        reversible_match
        and doc_cooling == int(rules.DEFAULT_COOLING_DAYS)
        and tag_match
        and days == rule_days
        and doc_codes == len(code_all)
    )
    cons = Check(
        'CONSIST',
        'CONSIST doc_codes=%d code_codes=%d reversible_match=%s cooling_days=%d tag_match=%s review_days=%d ok=%s'
        % (doc_codes, len(code_all), str(reversible_match).lower(), doc_cooling, str(tag_match).lower(), days, str(consist_ok).lower()),
        consist_ok,
        'doc reversible=%s conditional=%s tag=%s cooling=%d days=%d vs code %s/%s/%s/%d/%d'
        % (sorted(doc_rev), sorted(doc_cond), doc_tag, doc_cooling, days,
           sorted(code_rev), sorted(code_cond), rules.POOL_TAG, int(rules.DEFAULT_COOLING_DAYS), rule_days),
    )

    return [ac1, ac2, ac3, dic, sla, cons]


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    results = check_root(root)
    for item in results:
        print(item.line)
        if not item.ok:
            print('  ! ' + item.detail)
    ok = all(item.ok for item in results)
    print('RESULT: PASS' if ok else 'RESULT: FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
