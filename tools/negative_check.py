#!/usr/bin/env python3
'''反向对照：把三份文档逐一改坏，机检必须转红；未改坏的副本必须整体转绿。

每个用例都在临时目录的副本上动手，跑完再核对仓库内三份文档的 sha256 未变。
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


CASES = (
    ('drop_writeback_rows', 'AC1', 'docs/writeback-checklist.md', lambda t: drop_rows(t, {'4', '5', '6'})),
    ('drop_pool_conditions', 'AC2', 'docs/lead-pool-rules.md', lambda t: drop_rows(t, {'C4', 'C5'})),
    ('drop_matrix_rows', 'AC2', 'docs/lead-pool-rules.md', lambda t: drop_rows(t, {'M4', 'M5', 'M6'})),
    ('drop_improvement_section', 'AC3', 'docs/churn-review-template.md', lambda t: drop_heading(t, '## 3. 可改进点')),
    ('loosen_review_window', 'SLA', 'docs/churn-review-template.md', lambda t: t.replace('7 个自然日', '15 个自然日')),
    ('drop_dict_codes', 'DICT', 'docs/churn-review-template.md', lambda t: drop_rows(t, {'`RENT_UP`', '`COMPETE`', '`SPACE_FIT`'})),
)


def copy_docs(dest):
    for rel in DOCS:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)


def main():
    before = {rel: sha256(ROOT / rel) for rel in DOCS}
    tmp = Path(tempfile.mkdtemp(prefix='neg2711-'))
    total = len(CASES)
    passed = 0
    try:
        for index, (name, target_code, rel, mutate) in enumerate(CASES, start=1):
            work = tmp / ('case%d' % index)
            copy_docs(work)
            victim = work / rel
            victim.write_text(mutate(victim.read_text(encoding='utf-8')), encoding='utf-8')
            results = check_docs.check_root(work)
            by_code = {item.code: item for item in results}
            red = not by_code[target_code].ok
            others_green = all(item.ok for item in results if item.code != target_code)
            ok = red and others_green
            passed += 1 if ok else 0
            print(
                'case %d %s -> %s ok=false red=%s others_green=%s'
                % (index, name, target_code, str(red).lower(), str(others_green).lower())
            )

        pristine = tmp / 'pristine'
        copy_docs(pristine)
        restored = check_docs.check_root(pristine)
        restored_green = all(item.ok for item in restored)
        print('restore -> all_ok=%s' % str(restored_green).lower())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    after = {rel: sha256(ROOT / rel) for rel in DOCS}
    untouched = before == after
    print('cases: %d/%d expected' % (passed, total))
    print('repo_files_untouched=%s' % str(untouched).lower())
    ok = passed == total and untouched and restored_green
    print(('NEGATIVE: PASS (%d/%d)' if ok else 'NEGATIVE: FAIL (%d/%d)') % (passed, total))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
