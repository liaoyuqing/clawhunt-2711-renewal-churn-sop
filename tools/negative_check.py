#!/usr/bin/env python3
'''反向对照：把文档与运行时代码逐一改坏，机检必须按预期转红；未改坏的副本必须整体转绿。

每个用例都在临时目录的副本上动手，跑完再核对仓库内文档与 tools/pool_rules.py 的 sha256 未变。
文档类用例验证三条 AC 的解析器真的在读数；代码类用例（mov　/ drift）验证 CONSIST 能把
「文档写一套、代码跑一套」抓出来。
末行固定为 NEGATIVE: PASS (n/total) 或 NEGATIVE: FAIL (n/total)。
'''
from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import check_docs

DOCS = (
    'docs/writeback-checklist.md',
    'docs/lead-pool-rules.md',
    'docs/churn-review-template.md',
)
CODE = ('tools/pool_rules.py',)
WATCHED = DOCS + CODE


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def drop_rows(text, first_cells):
    kept = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('|'):
            cells = [c.strip() for c in stripped.strip('|').split('|')]
            if cells and cells[0] in first_cells:
                continue
        kept.append(line)
    return chr(10).join(kept) + chr(10)


def drop_heading(text, prefix):
    kept = [ln for ln in text.splitlines() if not ln.strip().startswith(prefix)]
    return chr(10).join(kept) + chr(10)


def move_reversible_code(text):
    '''把 RENT_UP 从可逆组挪到需证据组：文档仍写可逆，代码已改，CONSIST 必须转红。'''
    text = text.replace(
        "frozenset(('RENT_UP', 'LOC_EXPAND', 'BIZ_DOWN', 'RELATION'))",
        "frozenset(('LOC_EXPAND', 'BIZ_DOWN', 'RELATION'))",
    )
    return text.replace(
        "frozenset(('SVC_SLA', 'COMPETE', 'SPACE_FIT', 'OTHER'))",
        "frozenset(('SVC_SLA', 'COMPETE', 'SPACE_FIT', 'OTHER', 'RENT_UP'))",
    )


def drift_cooling_days(text):
    return text.replace('DEFAULT_COOLING_DAYS = 90', 'DEFAULT_COOLING_DAYS = 60')


def drift_pool_tag(text):
    return text.replace("POOL_TAG = 'return_lead'", "POOL_TAG = 'recycle_lead'")


def drift_review_days(text):
    return text.replace('REVIEW_DAYS = 7', 'REVIEW_DAYS = 10')


CASES = (
    ('drop_writeback_rows', ('AC1',), 'docs/writeback-checklist.md', lambda t: drop_rows(t, {'4', '5', '6'})),
    ('drop_pool_conditions', ('AC2',), 'docs/lead-pool-rules.md', lambda t: drop_rows(t, {'C4', 'C5'})),
    ('drop_matrix_rows', ('AC2',), 'docs/lead-pool-rules.md', lambda t: drop_rows(t, {'M4', 'M5', 'M6'})),
    ('drop_improvement_section', ('AC3',), 'docs/churn-review-template.md', lambda t: drop_heading(t, '## 3. 可改进点')),
    ('loosen_review_window', ('SLA', 'CONSIST'), 'docs/churn-review-template.md', lambda t: t.replace('7 个自然日', '15 个自然日')),
    ('drop_dict_codes', ('DICT', 'CONSIST'), 'docs/churn-review-template.md', lambda t: drop_rows(t, {'`RENT_UP`', '`COMPETE`', '`SPACE_FIT`'})),
    ('move_reversible_code', ('CONSIST',), 'tools/pool_rules.py', move_reversible_code),
    ('drift_cooling_days', ('CONSIST',), 'tools/pool_rules.py', drift_cooling_days),
    ('drift_pool_tag', ('CONSIST',), 'tools/pool_rules.py', drift_pool_tag),
    ('drift_review_days', ('SLA', 'CONSIST'), 'tools/pool_rules.py', drift_review_days),
)


def copy_tree(dest):
    for rel in WATCHED:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)


def main():
    before = {rel: sha256(ROOT / rel) for rel in WATCHED}
    tmp = Path(tempfile.mkdtemp(prefix='neg2711-'))
    total = len(CASES)
    passed = 0
    restored_green = False
    try:
        for index, (name, expects, rel, mutate) in enumerate(CASES, start=1):
            work = tmp / ('case%d' % index)
            copy_tree(work)
            victim = work / rel
            original = victim.read_text(encoding='utf-8')
            mutated = mutate(original)
            changed = mutated != original
            victim.write_text(mutated, encoding='utf-8')
            results = check_docs.check_root(work)
            by_code = {item.code: item for item in results}
            red = all(not by_code[code].ok for code in expects)
            others_green = all(item.ok for item in results if item.code not in expects)
            ok = red and others_green and changed
            passed += 1 if ok else 0
            print(
                'case %d %s -> %s ok=false red=%s others_green=%s changed=%s'
                % (index, name, '+'.join(expects), str(red).lower(), str(others_green).lower(), str(changed).lower())
            )

        pristine = tmp / 'pristine'
        copy_tree(pristine)
        restored = check_docs.check_root(pristine)
        restored_green = all(item.ok for item in restored)
        print('restore -> all_ok=%s' % str(restored_green).lower())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    after = {rel: sha256(ROOT / rel) for rel in WATCHED}
    untouched = before == after
    print('cases: %d/%d expected' % (passed, total))
    print('repo_files_untouched=%s' % str(untouched).lower())
    ok = passed == total and untouched and restored_green
    print(('NEGATIVE: PASS (%d/%d)' if ok else 'NEGATIVE: FAIL (%d/%d)') % (passed, total))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
