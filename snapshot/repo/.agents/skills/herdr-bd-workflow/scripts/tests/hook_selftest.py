"""真實 hook payload 重播；fixture 來源見 fixtures/README.md。"""
import contextlib
import importlib
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
runs = importlib.import_module("agent-runs")
fixtures = Path(__file__).with_name("fixtures")


class Hooks(unittest.TestCase):
    def setUp(self):
        runs.root.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = dict(os.environ)
        os.environ["BACKGROUND_TASK_ROOT"] = self.tmp.name
        issues = Path(self.tmp.name) / "issues.jsonl"
        issues.write_text("")
        os.environ["FALLBACK_BEADS_JSONL"] = str(issues)
        os.environ.pop("CLAUDE_PID", None)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))

    def payloads(self, name):
        return json.loads((fixtures / (name + ".json")).read_text())

    def fire(self, payload, harness="claude-code"):
        p = subprocess.run([sys.executable, runs.__file__, "hook", "--harness", harness], input=json.dumps(payload), text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        if not (runs.root() / "sessions" / payload.get("session_id", "none") / "scope.conf").exists():
            self.assertEqual(p.stdout, "")
        if p.stdout:
            d = json.loads(p.stdout)
            self.assertEqual(set(d), {"hookSpecificOutput"})
            self.assertEqual(set(d["hookSpecificOutput"]), {"hookEventName", "additionalContext"})
        return p.stdout

    def replay(self, name, harness="claude-code"):
        payloads = self.payloads(name)
        for row in payloads:
            if harness == "codex" and row["hook_event_name"] == "SubagentStart":
                row["transcript_path"] = str(fixtures / (row["agent_id"] + ".meta.json"))
            self.fire(row, harness)
        return runs.list_runs(payloads[0]["session_id"])[0]

    def test_background_foreground_and_stop(self):
        rows = self.replay("cc-run1-background")
        self.assertEqual(rows[0]["task_ids"], ["acme-arch-zrbw"])
        self.assertEqual(rows[0]["end_status"], "completed")
        rows = self.replay("cc-run5-foreground-parallel")
        self.assertEqual({r["marker"] for r in rows}, {"lens-run", "absent"})
        self.assertTrue(any(len(r["task_ids"]) == 2 for r in rows))
        self.assertTrue(all(r["end_status"] == "completed" for r in rows))
        self.assertEqual(self.replay("cc-run3a-taskstop")[0]["end_status"], "stopped")
        self.assertEqual(self.replay("cc-run3b-sigint")[0]["end_status"], "session_ended")
        self.assertEqual(self.replay("cc-run4-invalid"), [])

    def test_codex_success_failed_interrupt_session_end(self):
        rows = self.replay("codex-run2-success", "codex")
        self.assertEqual(rows[0]["task_ids"], ["acme-arch-zrbw", "acme-arch-xhs3.3.2"])
        self.assertEqual(rows[0]["end_status"], "completed")
        self.assertEqual(self.replay("codex-run1c-child-failed", "codex")[0]["end_status"], "failed")
        self.assertEqual(self.replay("codex-run4-interrupt-agent", "codex")[0]["end_status"], "stopped")
        row = self.replay("codex-run3-sigint", "codex")[0]
        self.assertEqual(row["end_status"], "session_ended")
        self.assertEqual(row["marker"], "none")
        self.assertEqual(runs.codex_marker("/root/probe"), ([], "absent"))
        self.assertEqual(runs.codex_marker("/root/lr_none__probe"), ([], "none"))

    def test_marker_first_line_only(self):
        row = next(p for p in self.payloads("cc-run1-background") if p.get("tool_name") == "Agent" and p["hook_event_name"] == "PostToolUse")
        for prompt in ["Reply\nlens-run: acme-arch-zrbw", "Reply"]:
            row["tool_input"]["prompt"] = prompt
            row["tool_input"]["description"] = "lens-run: acme-arch-zrbw"
            self.fire(row)
            self.assertEqual(runs.events()[0][-1]["marker"], "absent")
        self.assertEqual(runs.claude_marker("lens-run: none\ncontent"), ([], "none"))

    def test_bad_inputs_and_unwritable(self):
        for raw in ["{", "null", "[]", "1", '"x"', '{}']:
            p = subprocess.run([sys.executable, runs.__file__, "hook", "--harness", "claude-code"], input=raw, text=True, capture_output=True)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        blocker = Path(self.tmp.name) / "file"
        blocker.touch()
        os.environ["BACKGROUND_TASK_ROOT"] = str(blocker)
        self.fire(self.payloads("cc-run1-background")[0])

    def test_opt_in_context_and_no_stop_rearm(self):
        inbox = importlib.import_module("inbox")
        p = self.payloads("cc-v2-rearm")[0]
        p["hook_event_name"] = "Stop"
        p["stop_hook_active"] = False
        p["background_tasks"] = []
        self.assertEqual(self.fire(p), "")
        runs.atomic(runs.root() / "sessions" / p["session_id"] / "scope.conf", "")
        runs.atomic(inbox.heartbeat(), runs.now())
        self.assertEqual(self.fire(p), "")
        p["stop_hook_active"] = True
        self.assertEqual(self.fire(p), "")
        p["stop_hook_active"] = False
        p["background_tasks"] = [{"command": "uv run python inbox-wait.py --session x"}]
        self.assertEqual(self.fire(p), "")
        inbox.write(p["session_id"], "fallback", "⚠ test")
        p["hook_event_name"] = "UserPromptSubmit"
        self.assertIn("seq=1", self.fire(p))

    def test_existing_inbox_does_not_opt_in_session(self):
        inbox = importlib.import_module("inbox")
        payload = self.payloads("cc-v2-rearm")[0]
        payload["hook_event_name"] = "UserPromptSubmit"
        inbox.write(payload["session_id"], "fallback", "⚠ retained without scope")
        self.assertEqual(self.fire(payload), "")
        self.assertEqual(inbox.state(inbox.folder(payload["session_id"]), "fallback")["seq_delivered"], 0)

    def test_hook_error_records_bounded_message_entry_session_and_cwd(self):
        runs.hook_error(ValueError("missing.json\n" + "x" * 400), "agent-runs:context", "hook-session-0001")
        lines = (runs.root() / "runs" / "hook-errors.log").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        _, kind, raw = lines[0].split(" ", 2)
        record = json.loads(raw)
        self.assertEqual(kind, "ValueError")
        self.assertEqual(record["message"], ("missing.json " + "x" * 400)[:300])
        self.assertEqual(record["entry"], "agent-runs:context")
        self.assertEqual(record["session"], "hook-ses")
        self.assertEqual(record["cwd"], os.getcwd())

    def test_hook_error_falls_back_to_script_repo_when_cwd_disappears(self):
        fake = Path(self.tmp.name) / "repo/.agents/skills/herdr-bd-workflow/scripts/agent-runs.py"
        fake.parent.mkdir(parents=True)
        with mock.patch.object(runs, "__file__", str(fake)), mock.patch.object(runs.Path, "cwd", side_effect=FileNotFoundError("cwd gone")), mock.patch.object(runs.os, "getcwd", side_effect=FileNotFoundError("cwd gone")), mock.patch.dict(os.environ):
            os.environ.pop("BACKGROUND_TASK_ROOT", None)
            runs.hook_error(FileNotFoundError("missing.json"), "agent-runs:hook", "hook-session-0001")
        path = Path(self.tmp.name) / "repo/.background-task/runs/hook-errors.log"
        record = json.loads(path.read_text().split(" ", 2)[2])
        self.assertEqual(record["cwd"], "<unavailable>")
        self.assertEqual(record["session"], "hook-ses")

    def test_beads_failure_offers_running_wake_unless_registered_wake_is_delayed(self):
        wake = importlib.import_module("claude-wake")
        os.environ["FALLBACK_BEADS_JSONL"] = str(Path(self.tmp.name) / "missing.jsonl")
        for entry in ("context", "claude-hook"):
            for expired in (False, True):
                with self.subTest(entry=entry, expired=expired):
                    sid = f"fallback-{entry}-{expired}"
                    runs.atomic(runs.root() / "sessions" / sid / "scope.conf", 'FALLBACK_LEAD_HARNESS="claude-code"\nFALLBACK_SCOPE_ROOTS="acme-arch-zrbw"\n')
                    at = dt.datetime.now().astimezone()
                    if expired:
                        old = (at - dt.timedelta(minutes=5)).isoformat()
                        plan = wake.parameters(sid, dict(at=old, nominal=old, timer_at=old, reason="running", retry_count=0))
                        wake.save(sid, dict(plan, job_id="1234abcd", status="armed"))
                    payload = dict(session_id=sid, hook_event_name="UserPromptSubmit" if entry == "context" else "PostToolUse", tool_name="Bash", tool_response={})
                    command = [sys.executable, runs.__file__, "hook", "--harness", "claude-code"] if entry == "context" else [sys.executable, str(Path(runs.__file__).with_name("inbox.py")), "claude-hook"]
                    result = subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                    message = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                    if expired:
                        self.assertIn("延後中", message)
                        self.assertNotIn('"recurring": false', message)
                        self.assertEqual(wake.load(sid)["job_id"], "1234abcd")
                        self.assertEqual(wake.load(sid)["status"], "armed")
                        continue
                    self.assertIn("CronCreate", message)
                    pending = wake.load(sid)["proposal"]
                    self.assertEqual(pending["reason"], "running")
                    self.assertIs(pending["params"]["recurring"], False)
                    delay = (runs.stamp(pending["nominal"]) - at).total_seconds()
                    self.assertGreater(delay, 29 * 60 - 1)
                    self.assertLessEqual(delay, 30 * 60)
                    record = json.loads((runs.root() / "runs/hook-errors.log").read_text().splitlines()[-1].split(" ", 2)[2])
                    self.assertEqual(record["entry"], "agent-runs:context" if entry == "context" else "inbox:claude-hook")
                    self.assertEqual(record["session"], sid[:8])

    def test_hook_error_uses_script_repo_outside_a_repo(self):
        fake = Path(self.tmp.name) / "repo/.agents/skills/herdr-bd-workflow/scripts/agent-runs.py"
        fake.parent.mkdir(parents=True)
        with mock.patch.object(runs, "__file__", str(fake)), contextlib.chdir(self.tmp.name), mock.patch.dict(os.environ):
            os.environ.pop("BACKGROUND_TASK_ROOT", None)
            runs.root.cache_clear()
            runs.hook_error(ValueError("no repo from cwd"), "agent-runs:hook", "hook-session-0001")
        self.assertTrue((Path(self.tmp.name) / "repo/.background-task/runs/hook-errors.log").is_file())


if __name__ == "__main__":
    unittest.main()
