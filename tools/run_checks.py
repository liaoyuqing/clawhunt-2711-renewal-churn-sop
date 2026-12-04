#!/usr/bin/env python3
'''跑齐三项检查并把真实输出写进 docs/checks/*.log。

日志头固定包含 cmd / cwd / python / exit_code，正文是子进程原始 stdout 与 stderr。
'''
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / 'docs' / 'checks'

COMMANDS = (
    ('check_docs.log', ['tools/check_docs.py']),
    ('negative_check.log', ['tools/negative_check.py']),
    ('pytest_pool_rules.log', ['-m', 'pytest', 'tests/test_pool_rules.py', '-q']),
)


def render(name, args, proc):
    head = [
        '# cmd: python ' + ' '.join(args),
        '# cwd: ' + str(ROOT),
        '# python: ' + sys.version.split()[0],
        '# exit_code: ' + str(proc.returncode),
        '# ---- stdout ----',
    ]
    body = proc.stdout.rstrip(chr(10))
    tail = ['# ---- stderr ----', (proc.stderr or '').rstrip(chr(10))]
    return chr(10).join(head + [body] + tail) + chr(10)


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    failures = 0
    for log_name, args in COMMANDS:
        proc = subprocess.run(
            [sys.executable] + args,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding='utf-8',
        )
        text = render(log_name, args, proc)
        (LOG_DIR / log_name).write_text(text, encoding='utf-8')
        last = [ln for ln in (proc.stdout or '').strip().splitlines() if ln.strip()]
        print('%-24s exit=%d %s' % (log_name, proc.returncode, last[-1] if last else '(no output)'))
        if proc.returncode != 0:
            failures += 1
            if proc.stderr:
                print(proc.stderr.rstrip())
    print('logs=%d failures=%d' % (len(COMMANDS), failures))
    print('RESULT: PASS' if failures == 0 else 'RESULT: FAIL')
    return 0 if failures == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
