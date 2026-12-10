"""登記核心的離線檢查。全部檔案放測試用登記簿，不碰現役資料。"""
import importlib.util
import fcntl
import time
import json
import os
import subprocess
import sys
import datetime as dt
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("runs", Path(__file__).resolve().parents[1] / "agent-runs.py")
runs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runs)
SID = "test-session-0001"


class Core(unittest.TestCase):
    def test_worktree_uses_main_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            main, work = Path(tmp) / 'main', Path(tmp) / 'work'
            main.mkdir()
            subprocess.run(['git', 'init', '-q', str(main)], check=True)
            subprocess.run(['git', '-C', str(main), '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'init'], check=True)
            subprocess.run(['git', '-C', str(main), 'worktree', 'add', '-qb', 'test', str(work)], check=True)
            (work / '.background-task').mkdir()
            env = dict(os.environ)
            env.pop('BACKGROUND_TASK_ROOT', None)
            script = 'import importlib.util,sys; s=importlib.util.spec_from_file_location("r",sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.append("test-session-0001","session_start"); assert len(m.events("test-session-0001")[0]) == 1'
            subprocess.run([sys.executable, '-c', script, runs.__file__], cwd=work, env=env, check=True)
            self.assertTrue((main / '.background-task/runs/test-session-0001.jsonl').is_file())
            self.assertFalse((work / '.background-task/runs').exists())

    def test_registry_location_without_subprocess(self):
        parent = Path(self.tmp.name)
        main, work = parent / "main", parent / "work"
        (main / ".git/worktrees/work").mkdir(parents=True)
        work.mkdir()
        (work / ".git").write_text(f"gitdir: {main / '.git/worktrees/work'}\n")
        (main / ".git/worktrees/work/commondir").write_text("../..\n")
        (work / ".background-task").mkdir()
        old_cwd = Path.cwd()
        self.addCleanup(os.chdir, old_cwd)
        os.environ.pop("BACKGROUND_TASK_ROOT", None)
        with patch.object(subprocess, "run", side_effect=AssertionError("subprocess called")):
            for cwd, expected in ((main, main), (work, main)):
                os.chdir(cwd)
                if hasattr(runs.root, "cache_clear"):
                    runs.root.cache_clear()
                self.assertEqual(runs.root(), expected / ".background-task")
            (work / ".git").write_text("broken\n")
            if hasattr(runs.root, "cache_clear"):
                runs.root.cache_clear()
            self.assertEqual(runs.root(), work / ".background-task")
            (work / ".git").write_text(f"gitdir: {main / '.git/worktrees/work'}\n")
            self.assertEqual(runs.root(), work / ".background-task")
            runs.root.cache_clear()
            (main / ".git/worktrees/work/commondir").write_text("missing\n")
            self.assertEqual(runs.root(), work / ".background-task")

    def test_hook_writes_within_two_seconds_without_git(self):
        parent = Path(self.tmp.name)
        (parent / ".git").mkdir()
        fakebin = parent / "bin"
        fakebin.mkdir()
        git = fakebin / "git"
        git.write_text("#!/bin/sh\nsleep 5\n")
        git.chmod(0o755)
        env = dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ["PATH"])
        env.pop("BACKGROUND_TASK_ROOT", None)
        payload = json.dumps(dict(session_id=SID, hook_event_name="SessionStart"))
        subprocess.run([sys.executable, runs.__file__, "hook", "--harness", "codex"],
                       input=payload, text=True, cwd=parent, env=env, timeout=2, check=True)
        rows = (parent / ".background-task/runs" / f"{SID}.jsonl").read_text().splitlines()
        self.assertEqual(json.loads(rows[0])["ev"], "session_start")

    def setUp(self):
        if hasattr(runs.root, "cache_clear"):
            runs.root.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.environ.get("BACKGROUND_TASK_ROOT")
        os.environ["BACKGROUND_TASK_ROOT"] = self.tmp.name
        self.addCleanup(self.restore)

    def restore(self):
        if self.old is None:
            os.environ.pop("BACKGROUND_TASK_ROOT", None)
        else:
            os.environ["BACKGROUND_TASK_ROOT"] = self.old

    def add(self, event, **fields):
        runs.append(SID, event, run_id="child", **fields)

    def row(self):
        return runs.list_runs(SID)[0][0]

    def test_link_first_and_reopen(self):
        self.add("run_link", task_ids=["acme-arch-zrbw"], marker="lens-run")
        self.add("run_start")
        self.assertEqual(self.row()["task_ids"], ["acme-arch-zrbw"])
        self.add("run_end", status="completed")
        self.assertEqual(self.row()["state"], "ended")
        self.add("run_start")
        self.assertEqual(self.row()["state"], "running")
        self.assertIsNotNone(self.row()["reopened_at"])

    def test_lost_and_session_end(self):
        self.add("run_start", harness_pid=999999999, harness_pid_start="1")
        self.assertEqual(self.row()["end_status"], "lost")
        self.add("session_end")
        self.assertEqual(self.row()["end_status"], "session_ended")
        self.add("run_start")
        self.assertEqual(self.row()["state"], "running")

    def test_orphan_bad_line_permissions_and_stale(self):
        self.add("run_end", status="completed")
        self.assertEqual(runs.list_runs(SID)[0], [])
        self.add("run_start", harness_pid=os.getpid(), harness_pid_start="wrong")
        self.assertEqual(self.row()["end_status"], "lost")
        self.add("run_start")
        self.assertTrue(runs.list_runs(SID, stale_hours=-1)[0][0]["stale"])
        path = runs.root() / "runs" / f"{SID}.jsonl"
        with path.open("a") as f:
            f.write('bad json\n[]\n{}\n')
        self.assertEqual(runs.list_runs(SID)[1], 3)
        self.assertEqual(path.stat().st_mode & 0o777, 0o664)
        self.assertEqual(path.parent.stat().st_mode & 0o7777, 0o2775)
        self.assertFalse(self.row()["opt_in"])
        folder = runs.root() / "sessions" / SID
        folder.mkdir(parents=True)
        (folder / "scope.conf").touch()
        (folder / "panes.tsv").write_text('w1:p1\tsave\tacme-arch-zrbw\tnow\tnote\n')
        self.assertEqual(len(runs.list_runs(SID)[0]), 2)
        self.assertTrue(self.row()["opt_in"])

    def test_fallback_opt_in_and_unknown_once(self):
        self.add("run_start", marker="absent")
        self.assertEqual(runs.fallback(SID)["running_count"], 0)
        folder = runs.root() / "sessions" / SID
        folder.mkdir(parents=True)
        (folder / "scope.conf").touch()
        report = runs.fallback(SID, stale_hours=-1)
        self.assertEqual(report["running_count"], 1)
        self.assertTrue(any("沒對應" in x for x in report["warnings"]))
        self.assertTrue(any("逾時" in x for x in report["warnings"]))
        self.add("run_link", marker="none", task_ids=[])
        self.assertEqual(runs.fallback(SID)["warnings"], [])
        self.add("session_end")
        self.assertTrue(any("狀態不明" in x for x in runs.fallback(SID)["warnings"]))
        self.assertTrue(any("狀態不明" in x for x in runs.fallback(SID)["warnings"]))
        sys.path.insert(0, str(Path(runs.__file__).parent))
        import importlib
        inbox = importlib.import_module("inbox")
        inbox.write(SID, "fallback", "\n".join(runs.fallback(SID)["warnings"]))
        inbox.ack(SID, "fallback", 1)
        self.assertEqual(runs.fallback(SID)["warnings"], [])

    def test_prune_archive_preview_and_retention(self):
        base = runs.root() / "runs"
        base.mkdir()
        def make(sid, days, events):
            ts = (dt.datetime.now(runs.UTC) - dt.timedelta(days=days)).isoformat()
            path = base / f"{sid}.jsonl"
            path.write_text("".join(json.dumps(dict(v=1, ev=e, ts=ts, session_id=sid, run_id="child")) + "\n" for e in events))
            return path
        ended = make("ended-0001", 2, ["session_start", "session_end"])
        open_run = make("openrun-01", 4, ["run_start", "run_end"])
        running = make("running-01", 4, ["run_start"])
        recent = make("recent-001", 2, ["session_start"])
        protected = make("protect-01", 4, ["session_start"])
        scope = runs.root() / "sessions" / "protect-01" / "scope.conf"
        scope.parent.mkdir(parents=True)
        scope.touch()
        bad = make("badline-01", 4, ["session_end"])
        with bad.open("a") as f:
            f.write("bad json\n")
        ended.with_suffix(".reported.json").write_text("[]")
        old = base / "archive" / (dt.date.today() - dt.timedelta(days=91)).strftime("%Y%m%d")
        old.mkdir(parents=True)
        (old / "oldsession.jsonl").write_text("old")
        foreign_date = base / "archive" / (dt.date.today() - dt.timedelta(days=92)).strftime("%Y%m%d")
        foreign_date.mkdir()
        (foreign_date / "keep.txt").touch()
        foreign = base / "archive" / "not-a-date"
        foreign.mkdir()
        (foreign / "keep").touch()
        def prune(*args):
            return subprocess.run([sys.executable, runs.__file__, "prune", *args], capture_output=True, text=True, check=True)
        preview = prune()
        self.assertIn("ended-0001", preview.stdout)
        self.assertNotIn("protect-01", preview.stdout)
        self.assertIn("壞行 1", preview.stderr)
        self.assertTrue(ended.exists() and old.exists())
        prune("--apply")
        dest = base / "archive" / dt.date.today().strftime("%Y%m%d")
        self.assertTrue((dest / ended.name).exists())
        self.assertTrue((dest / "ended-0001.reported.json").exists())
        self.assertTrue((dest / open_run.name).exists())
        self.assertTrue(all(p.exists() for p in (running, recent, protected, bad)))
        self.assertFalse(old.exists())
        self.assertTrue(foreign.exists() and foreign_date.exists())
        prune("--apply")
        self.assertFalse(ended.exists())
        self.assertEqual(len(runs.list_runs(panes=False)[0]), 1)

    def test_prune_skips_changed_file(self):
        from unittest import mock
        self.add("session_end")
        path = runs.root() / "runs" / f"{SID}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[-1]["ts"] = (dt.datetime.now(runs.UTC) - dt.timedelta(days=4)).isoformat()
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        original = runs.events
        calls = 0
        def changing(sid=None):
            nonlocal calls
            calls += 1
            if calls == 3:
                with path.open("a") as f:
                    f.write(json.dumps(dict(v=1, ev="session_activity", ts=runs.now(), session_id=SID)) + "\n")
            return original(sid)
        with mock.patch.object(runs, "events", side_effect=changing):
            runs.prune(1, 3, 90, True)
        self.assertTrue(path.exists())

    def test_prune_skips_locked_event_file(self):
        self.add("session_end")
        path = runs.root() / "runs" / f"{SID}.jsonl"
        row = json.loads(path.read_text())
        row["ts"] = (dt.datetime.now(runs.UTC) - dt.timedelta(days=4)).isoformat()
        path.write_text(json.dumps(row) + "\n")
        with path.open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            result = subprocess.run([sys.executable, runs.__file__, "prune", "--apply"], capture_output=True, text=True, timeout=5, check=True)
            self.assertIn("鎖", result.stderr)
            self.assertTrue(path.exists())

    def test_append_reopens_if_open_file_was_archived(self):
        self.add("session_start")
        path = runs.root() / "runs" / f"{SID}.jsonl"
        archived = path.parent / "old.jsonl"
        original = path.read_bytes()
        script = """import importlib.util, os, sys
spec = importlib.util.spec_from_file_location('runs', sys.argv[1])
runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runs)
open_real = runs.os.open
first = True
def paused_open(*args, **kwargs):
 global first
 fd = open_real(*args, **kwargs)
 if first:
  first = False
  print('opened', flush=True)
  sys.stdin.readline()
 return fd
runs.os.open = paused_open
runs.append(sys.argv[2], 'session_activity')
"""
        proc = subprocess.Popen([sys.executable, "-c", script, runs.__file__, SID], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(proc.stdout.readline().strip(), "opened")
            path.rename(archived)
            path.touch()  # 舊描述符仍存在，但原路徑已指向新 inode。
            out, err = proc.communicate("continue\n", timeout=5)
            self.assertEqual(proc.returncode, 0, err)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        self.assertEqual(archived.read_bytes(), original)
        self.assertEqual(json.loads(path.read_text())["ev"], "session_activity")

    def test_append_stops_after_three_reopens(self):
        from unittest import mock
        base = runs.root() / "runs"
        base.mkdir()
        path = base / f"{SID}.jsonl"
        original = fcntl.flock
        attempts = 0
        def replace_opened(fd, operation):
            nonlocal attempts
            original(fd, operation)
            attempts += 1
            path.rename(base / f"replaced-{attempts}.jsonl")
            path.touch()
        with mock.patch.object(runs.fcntl, "flock", side_effect=replace_opened):
            with self.assertRaises(OSError):
                runs.append(SID, "session_activity")
        self.assertEqual(attempts, 4)
        self.assertEqual(path.read_bytes(), b"")
        self.assertTrue(all((base / f"replaced-{n}.jsonl").read_bytes() == b"" for n in range(1, 5)))

    def test_prune_archives_old_orphan_reported_only(self):
        base = runs.root() / "runs"
        base.mkdir()
        orphan = base / "orphan-0001.reported.json"
        orphan.write_text("[]")
        old = time.time() - 4 * 86400
        os.utime(orphan, (old, old))
        recent = base / "recent-0001.reported.json"
        recent.write_text("[]")
        foreign_dir = base / "foreign-001.reported.json"
        foreign_dir.mkdir()
        os.utime(foreign_dir, (old, old))
        command = [sys.executable, runs.__file__, "prune"]
        preview = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertIn(orphan.name, preview.stdout)
        self.assertTrue(orphan.exists())
        subprocess.run(command + ["--apply"], capture_output=True, text=True, check=True)
        dest = base / "archive" / dt.date.today().strftime("%Y%m%d")
        self.assertTrue((dest / orphan.name).exists())
        self.assertFalse(orphan.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(foreign_dir.is_dir())

    def test_prune_rechecks_scope_before_rename(self):
        from unittest import mock
        self.add("session_end")
        path = runs.root() / "runs" / f"{SID}.jsonl"
        row = json.loads(path.read_text())
        row["ts"] = (dt.datetime.now(runs.UTC) - dt.timedelta(days=4)).isoformat()
        path.write_text(json.dumps(row) + "\n")
        original = runs.events
        calls = 0
        def add_scope(sid=None):
            nonlocal calls
            calls += 1
            if calls == 3:
                scope = runs.root() / "sessions" / SID / "scope.conf"
                scope.parent.mkdir(parents=True)
                scope.touch()
            return original(sid)
        with mock.patch.object(runs, "events", side_effect=add_scope):
            runs.prune(1, 3, 90, True)
        self.assertTrue(path.exists())

    def test_prune_rejects_real_archive_symlinks_without_mutation(self):
        for case in ("archive-root", "today-inside", "today-outside"):
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=self.tmp.name) as tmp:
                base = Path(tmp) / "runs"
                base.mkdir()
                old = (dt.datetime.now(runs.UTC) - dt.timedelta(days=4)).isoformat()
                event = base / "session-0001.jsonl"
                event.write_text(json.dumps(dict(v=1, ev="session_end", ts=old, session_id="session-0001")) + "\n")
                external = Path(tmp) / "outside"
                external.mkdir()
                archive = base / "archive"
                if case == "archive-root":
                    archive.symlink_to(external, target_is_directory=True)
                    target = external
                else:
                    archive.mkdir()
                    target = archive if case == "today-inside" else external
                    if case == "today-inside":
                        target = archive / "other"
                        target.mkdir()
                    (archive / dt.date.today().strftime("%Y%m%d")).symlink_to(target, target_is_directory=True)
                sentinel = target / "sentinel.txt"
                sentinel.write_text("preserve")
                olddir = target / (dt.date.today() - dt.timedelta(days=91)).strftime("%Y%m%d")
                olddir.mkdir()
                oldfile = olddir / "oldsession.jsonl"
                oldfile.write_text("preserve")
                env = dict(os.environ, BACKGROUND_TASK_ROOT=tmp)
                result = subprocess.run([sys.executable, runs.__file__, "prune", "--apply"], env=env, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(event.exists())
                self.assertEqual(sentinel.read_text(), "preserve")
                self.assertEqual(oldfile.read_text(), "preserve")

    def test_prune_rechecks_real_expired_directory_swap(self):
        from unittest import mock
        base = runs.root() / "runs"
        archive = base / "archive"
        old = archive / (dt.date.today() - dt.timedelta(days=91)).strftime("%Y%m%d")
        old.mkdir(parents=True)
        (old / "oldsession.jsonl").write_text("original")
        external = runs.root() / "outside"
        external.mkdir()
        victim = external / "oldsession.jsonl"
        victim.write_text("outside")
        original = Path.iterdir
        swapped = False
        def replace_after_scan(path):
            nonlocal swapped
            iterator = original(path)
            if path != old or swapped:
                return iterator
            def rows():
                nonlocal swapped
                yield from iterator
                old.rename(archive / "saved-old")
                old.symlink_to(external, target_is_directory=True)
                swapped = True
            return rows()
        with mock.patch.object(Path, "iterdir", replace_after_scan):
            with self.assertRaises(SystemExit):
                runs.prune(1, 3, 90, True)
        self.assertTrue(swapped)
        self.assertEqual(victim.read_text(), "outside")
        self.assertEqual((archive / "saved-old" / "oldsession.jsonl").read_text(), "original")

    def test_prune_resumed_session_uses_open_threshold(self):
        base = runs.root() / "runs"
        base.mkdir()
        for sid, days in (("resume-two", 2), ("resume-four", 4), ("resumed-end", 2)):
            ts = (dt.datetime.now(runs.UTC) - dt.timedelta(days=days)).isoformat()
            events = ["session_start", "session_end", "session_start", "session_activity"]
            if sid == "resumed-end":
                events.append("session_end")
            rows = [dict(v=1, ev=ev, ts=ts, session_id=sid) for ev in events]
            (base / f"{sid}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        subprocess.run([sys.executable, runs.__file__, "prune", "--apply"], capture_output=True, text=True, check=True)
        self.assertTrue((base / "resume-two.jsonl").exists())
        dest = base / "archive" / dt.date.today().strftime("%Y%m%d")
        self.assertTrue((dest / "resume-four.jsonl").exists())
        self.assertTrue((dest / "resumed-end.jsonl").exists())

    def test_oversize_and_path_rejected(self):
        with self.assertRaises(ValueError):
            self.add("run_start", agent_path="a" * 4000)
        with self.assertRaises(ValueError):
            runs.append("../../bad", "run_start")


if __name__ == "__main__":
    unittest.main()
