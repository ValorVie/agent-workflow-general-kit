"""對暫存或指定提交範圍的守門程式執行對應自測。"""
import argparse
import fnmatch
import shlex
import subprocess
import sys
from pathlib import Path


def read_table(path):
    if not path.exists():
        return None
    rows = []
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip() or line.startswith('#'):
            continue
        fields = line.split('\t')
        if len(fields) != 3:
            raise ValueError(f'對照表第 {number} 行欄位數錯誤')
        pattern, command, limit = fields
        words = tuple(shlex.split(command))
        if not pattern or not words or not limit.isdecimal() or int(limit) <= 0:
            raise ValueError(f'對照表第 {number} 行格式錯誤')
        rows.append((pattern, words, int(limit)))
    if not rows:
        raise ValueError('對照表沒有測試項目')
    return rows


def old_branch_without_table(revision_range):
    path = 'tools/git-hooks/guard-tests.tsv'
    def has_table(revision):
        subprocess.run(['git', 'cat-file', '-e', revision + '^{commit}'], check=True, capture_output=True)
        return subprocess.run(['git', 'cat-file', '-e', revision + ':' + path], capture_output=True).returncode == 0
    if revision_range:
        if revision_range.count('..') != 1 or '...' in revision_range:
            raise ValueError('範圍必須是基準..候選')
        base, candidate = revision_range.split('..')
        if not base or not candidate:
            raise ValueError('範圍缺基準或候選')
        return not has_table(base) and not has_table(candidate)
    head = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'HEAD'], capture_output=True)
    if head.returncode not in (0, 1):
        raise subprocess.CalledProcessError(head.returncode, head.args)
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', path])
    return not tracked and (head.returncode == 1 or not has_table('HEAD'))


def select(rows, paths):
    chosen = {}
    for pattern, command, timeout in rows:
        matched = [path for path in paths if fnmatch.fnmatchcase(path, pattern)]
        if matched:
            prior_timeout, files = chosen.get(command, (timeout, []))
            files.extend(path for path in matched if path not in files)
            chosen[command] = (min(timeout, prior_timeout), files)
    merged, suites = {}, {}
    for command, (timeout, files) in chosen.items():
        if len(command) >= 3 and command[-2] == '--suite' and command[-3].endswith('/selftest-all.py'):
            prefix = command[:-2]
            group = suites.setdefault(prefix, {'names': [], 'timeout': 0, 'files': []})
            group['names'].append(command[-1])
            group['timeout'] += timeout
            group['files'].extend(path for path in files if path not in group['files'])
        else:
            merged[(command, timeout)] = files
    for prefix, group in suites.items():
        args = tuple(item for name in group['names'] for item in ('--suite', name))
        merged[(prefix + args, group['timeout'])] = group['files']
    return merged


def execute(root, chosen):
    sys.path.insert(0, str(root / '.agents/skills/herdr-bd-workflow/scripts'))
    from selftest_env import test_environment
    bad = 0
    for (command, timeout), files in chosen.items():
        try:
            result = subprocess.run(command, cwd=root, env=test_environment(), capture_output=True, text=True, timeout=timeout)
            problem = '' if result.returncode == 0 else f'結束碼 {result.returncode}'
            output = result.stdout + result.stderr
        except subprocess.TimeoutExpired as error:
            problem, output = f'逾時 {timeout} 秒', str(error)
        except OSError as error:
            problem, output = f'無法執行：{error}', ''
        if problem:
            bad += 1
            print(f"改到 {', '.join(files)}，它的測試沒過：{shlex.join(command)}\n{problem}", file=sys.stderr)
            print('\n'.join(output.splitlines()[-20:]), file=sys.stderr)
            print(f'自己跑：cd {shlex.quote(str(root))} && {shlex.join(command)}', file=sys.stderr)
        else:
            print(f'已執行：{shlex.join(command)}')
            if result.stdout:
                print(result.stdout, end='' if result.stdout.endswith('\n') else '\n')
    return int(bool(bad))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--range', dest='revision_range')
    args = parser.parse_args()
    try:
        root = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip())
        deleted = ['git', 'diff', '--name-only', '-z', '--no-renames', '--diff-filter=D']
        deleted += [args.revision_range] if args.revision_range else ['--cached']
        deleted += ['--', 'tools/git-hooks/guard-tests.tsv']
        if subprocess.check_output(deleted):
            raise ValueError('對照表已刪除')
        rows = read_table(root / 'tools/git-hooks/guard-tests.tsv')
        if rows is None:
            if old_branch_without_table(args.revision_range):
                print('這個分支比提交前測試舊，合併主線後才會跑')
                return 0
            raise ValueError('對照表遺失或已刪除')
        diff = ['git', 'diff', '--name-only', '-z', '--no-renames']
        if args.revision_range:
            diff += [args.revision_range, '--']
        else:
            diff += ['--cached', '--']
        paths = subprocess.check_output(diff).decode('utf-8', 'surrogateescape').split('\0')
        return execute(root, select(rows, paths))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'提交前自測無法執行：{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
