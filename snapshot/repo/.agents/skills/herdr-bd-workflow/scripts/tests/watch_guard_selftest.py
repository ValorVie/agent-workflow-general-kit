"""監看守門離線自測：假的 herdr／ps，不送 prompt、不讀真的 Herdr pane。
執行：uv run --python 3.14 --no-project python scripts/tests/watch_guard_selftest.py。
"""
import json
import contextlib
import io
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

GUARD = Path(__file__).resolve().parents[1] / "herdr-watch-guard.py"
sys.path.insert(0, str(GUARD.parent))
WATCH = "bash /repo/tools/agents/herdr-watch-agent.sh w4:p6G --stall-min 15"


class WatchGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="herdr-watch-guard-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        root.chmod(0o2775)
        project = patch.dict(os.environ, {'CLAUDE_PROJECT_DIR': str(root)})
        project.start()
        self.addCleanup(project.stop)
        self.env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                        FAKE_WATCHERS="", FAKE_HERDR_ERROR="", FAKE_PS_ERROR="", CLAUDE_PROJECT_DIR=str(root))
        for name, body in {
            "herdr": '''import json, os, sys, time
assert sys.argv[1:3] == ["agent", "get"], sys.argv
error = os.environ["FAKE_HERDR_ERROR"]
if error == "timeout": time.sleep(3)
if error == "exit": sys.exit(9)
if error == "json": print("{"); sys.exit(0)
target = sys.argv[3]
pane = "w4:p6G" if target == "jm0f6-exec" else target
print(json.dumps({"result": {"agent": {"pane_id": pane}}}))
''',
            "ps": '''import os, sys
if os.environ["FAKE_PS_ERROR"]: sys.exit(9)
print(os.environ["FAKE_WATCHERS"])
''',
        }.items():
            path = root / name
            path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
            path.chmod(0o775)

    def fire(self, command="herdr agent prompt w4:p6G '讀簡報並照做'", *, raw=None, tool="Bash"):
        payload = {"tool_name": tool, "tool_input": {"command": command}}
        result = subprocess.run([sys.executable, str(GUARD)],
                                input=json.dumps(payload) if raw is None else raw,
                                text=True, capture_output=True, env=self.env, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def denied(self, result, pane="w4:p6G"):
        self.assertEqual(result.stderr, "")
        decision = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        reason = decision["permissionDecisionReason"]
        for word in ("背景", f"herdr-watch-agent.sh {pane}", "--stall-min 15",
                     "--max-min", "--save .cache/watch-screens/", "再送 prompt"):
            self.assertIn(word, reason)

    def test_split_lead_pane_and_tab(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("watch_guard", GUARD)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        tabs = {"w8:pD": "w8:t1", "w8:pE": "w8:t1", "w8:pF": "w8:t2"}
        check = lambda command, pane="w8:pD": guard.split_target(command, pane, None, tabs.get)
        for command in ("herdr pane split w8:pD --direction down --cwd /tmp 2>&1", "herdr pane split w8:pE", "herdr pane split --direction right", "herdr pane split --current"):
            self.assertTrue(check(command), command)
        for command in ("herdr pane split --pane w8:pF --cwd /tmp", "herdr pane split --help", "herdr pane split --tab w8:t1", "herdr tab create"):
            self.assertFalse(check(command), command)
        self.assertFalse(check("herdr pane split", ""))

    def test_r2_split_regressions(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("watch_guard_r2", GUARD)
        guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
        tabs = {"own": "a", "other": "b"}
        check = lambda cmd: guard.split_target(cmd, "own", None, tabs.get)
        self.assertIsNone(check("herdr pane split 2>&1 --pane other"))
        self.assertEqual(check("herdr pane split --help && herdr pane split own"), "own")

    def test_pane_probe_error_redacts_details(self):
        ns = runpy.run_path(str(GUARD), run_name="guard_test")
        ns['pane_tab'].__globals__['output'] = lambda *args: (_ for _ in ()).throw(ValueError('sensitive'))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(ns['pane_tab']('own'))
        self.assertIn('ValueError', err.getvalue())
        self.assertNotIn('sensitive', err.getvalue())

    def test_missing_watcher_denied(self):
        self.denied(self.fire())

    def test_redirected_dispatch_and_log(self):
        commands = ("herdr agent prompt w4:p6G '私人內容' 2>&1",
                    "herdr agent prompt w4:p6G '私人內容' > /tmp/x 2>&1 &",
                    "timeout 30 herdr agent prompt w4:p6G '私人內容' 2>&1")
        for command in commands:
            with self.subTest(command=command):
                self.denied(self.fire(command))
        log = Path(self.tmp.name) / '.background-task/watch-guard-blocks.jsonl'
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all({'at', 'session', 'check', 'target'} <= row.keys() for row in rows))
        self.assertNotIn('私人內容', log.read_text())
        self.env['FAKE_WATCHERS'] = WATCH
        self.assertEqual(self.fire(commands[0]).stdout, '')

    def test_redirected_non_command_and_bad_quote_allow(self):
        for command in ("echo 'herdr agent prompt w4:p6G' 2>&1", "ssh host 'herdr agent prompt w4:p6G x'", "herdr agent prompt 'unterminated"):
            self.assertEqual(self.fire(command).stdout, '')

    def test_combined_pipe_dispatch_is_checked(self):
        self.denied(self.fire("printf x |& herdr agent prompt w4:p6G hi"))

    def test_start_kind_before_redirection_is_checked(self):
        project = Path(self.tmp.name) / 'model-project'
        (project / 'docs/agents').mkdir(parents=True)
        (project / 'docs/agents/models.conf').write_text('MODEL_SENSITIVE_REPORT="allowed-model"\n')
        self.env['CLAUDE_PROJECT_DIR'] = str(project)
        for command in ('herdr agent start name --kind claude>/tmp/output',
                        'herdr agent start name --kind claude --model wrong; echo allowed-model'):
            with self.subTest(command=command):
                self.assertIn('SENSITIVE_REPORT', self.fire(command).stdout)

    def test_log_failure_does_not_allow_dispatch(self):
        blocked = Path(self.tmp.name) / 'not-a-directory'
        blocked.write_text('fixture')
        self.env['CLAUDE_PROJECT_DIR'] = str(blocked)
        result = self.fire("herdr agent prompt w4:p6G hi 2>&1")
        self.assertEqual(json.loads(result.stdout)['hookSpecificOutput']['permissionDecision'], 'deny')
        self.assertIn('紀錄失敗', result.stderr)

    def test_redirected_start_record_and_delivered_checks(self):
        ns = runpy.run_path(str(GUARD), run_name='guard_test')
        payload = {'tool_name': 'Bash', 'session_id': 'session-1234',
                   'tool_input': {'command': 'herdr agent prompt w4:p6G "docs/records/acme-arch-abc/brief.md" 2>&1'}}
        with patch.object(ns['start_guard'], 'safe_check', return_value=False), \
             patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as out:
            ns['main']()
        self.assertIn('沒有開工紀錄', out.getvalue())
        payload['tool_input']['command'] = 'herdr agent start exec --kind codex 2>&1 | tail -3'
        fake = SimpleNamespace(stdout='PANE_READY pane=w4:p6G bead=acme-arch-abc\n')
        with patch.object(ns['subprocess'], 'run', return_value=fake), \
             patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as out:
            ns['main']()
        self.assertIn('已交件', out.getvalue())
        log = Path(self.tmp.name) / '.background-task/watch-guard-blocks.jsonl'
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual([row['check'] for row in rows], ['start-record', 'delivered'])
        self.assertEqual(rows[0]['target'], 'w4:p6G')
        self.assertEqual(rows[-1]['target'], 'w4:p6G')

    def test_log_target_is_pane(self):
        ns = runpy.run_path(str(GUARD), run_name='guard_test')
        locate = ns['dispatch_pane']
        self.assertEqual(locate(['herdr', 'agent', 'start', 'name', '--pane=w4:p6G']), 'w4:p6G')
        self.assertIsNone(locate(['herdr', 'agent', 'start', '--help']))
        probe = Mock(side_effect=OSError())
        with patch.dict(locate.__globals__, {'output': probe}):
            self.assertIsNone(locate(['herdr', 'agent', 'prompt', 'missing']))
        probe.assert_not_called()

    def test_same_pane_or_original_name_allowed(self):
        for watcher, target in ((WATCH, "w4:p6G"), (WATCH, "jm0f6-exec"),
                                (WATCH.replace("w4:p6G", "jm0f6-exec"), "jm0f6-exec"),
                                (WATCH.removeprefix("bash "), "w4:p6G")):
            with self.subTest(watcher=watcher, target=target):
                self.env["FAKE_WATCHERS"] = watcher
                result = self.fire(f"herdr agent prompt '{target}' '讀簡報'")
                self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_other_pane_and_prefix_do_not_count(self):
        for pane in ("w4:p6J", "w4:p6G0"):
            with self.subTest(pane=pane):
                self.env["FAKE_WATCHERS"] = WATCH.replace("w4:p6G", pane)
                self.denied(self.fire())

    def test_shell_text_is_not_a_running_watcher(self):
        self.env["FAKE_WATCHERS"] = f"bash -c '{WATCH}; sleep 30'"
        self.denied(self.fire())

    def test_every_prompt_in_command_checked(self):
        for separator in (" && ", ";", "\n"):
            with self.subTest(separator=separator):
                command = "herdr agent prompt w4:p6G '一'" + separator + "herdr agent prompt w4:p6J '二'"
                self.env["FAKE_WATCHERS"] = WATCH
                self.denied(self.fire(command), "w4:p6J")
                self.env["FAKE_WATCHERS"] = WATCH + "\n" + WATCH.replace("w4:p6G", "w4:p6J")
                result = self.fire(command)
                self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_unrelated_commands_and_tools_silent(self):
        self.env["FAKE_HERDR_ERROR"] = "exit"
        self.env["FAKE_PS_ERROR"] = "exit"
        for command in ("git status --short", "herdr agent get w4:p6G",
                        "herdr pane send-text w4:p6G hello", "echo 'herdr agent prompt w4:p6G'"):
            with self.subTest(command=command):
                result = self.fire(command)
                self.assertEqual((result.stdout, result.stderr), ("", ""))
        result = self.fire(tool="Write")
        self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_claude_agent_start_limited_to_sensitive_report(self):
        project = Path(self.tmp.name) / "project"
        (project / "docs/agents").mkdir(parents=True)
        (project / "docs/agents/models.conf").write_text(
            'MODEL_INVESTIGATE="claude-opus-5-5"\nMODEL_SENSITIVE_REPORT="claude-opus-4-8"  # 報告\n', encoding="utf-8")
        self.env["CLAUDE_PROJECT_DIR"] = str(project)
        start = "herdr agent start d9-inv --kind claude --pane w4:pMN -- --model {} --effort xhigh"
        for command in (start.format("claude-opus-5-5"), start.format("claude-sonnet-5-5"),
                        "herdr agent start x --kind=claude --pane w4:p1 -- --model=claude-opus-5-5",
                        "herdr agent start x --kind claude --pane w4:p1",
                        "cd /repo && herdr agent start x --kind claude --pane w4:p1 -- --model claude-opus-5-5"):
            with self.subTest(command=command):
                result = self.fire(command)
                self.assertEqual(result.stderr, "")
                decision = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(decision["permissionDecision"], "deny")
                for word in ("Agent 工具子代理", "claude-opus-4-8", "# herdr-claude: lead"):
                    self.assertIn(word, decision["permissionDecisionReason"])
        for command in (start.format("claude-opus-4-8"),
                        start.format("claude-opus-5-5") + "  # herdr-claude: lead",
                        "herdr agent start x --kind codex --pane w4:p1 -- -m gpt-6.1-terra",
                        "herdr agent start x --kind claude --pane w4:p1 -- --model claude-opus-4-8; herdr agent get x"):
            with self.subTest(command=command):
                result = self.fire(command)
                self.assertEqual((result.stdout, result.stderr), ("", ""))
        self.env["CLAUDE_PROJECT_DIR"] = self.tmp.name  # 沒有 models.conf 的專案不檢查
        result = self.fire(start.format("claude-opus-5-5"))
        self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_internal_errors_warn_once_and_allow(self):
        for error in ("exit", "json", "timeout"):
            with self.subTest(error=error):
                self.env["FAKE_HERDR_ERROR"] = error
                result = self.fire()
                self.assertEqual(result.stdout, "")
                self.assertEqual(len(result.stderr.splitlines()), 1)
                self.assertIn("⚠", result.stderr)
                self.assertIn("放行", result.stderr)
        self.env["FAKE_HERDR_ERROR"] = ""
        self.env["FAKE_PS_ERROR"] = "exit"
        for raw in (None, "{"):
            result = self.fire(raw=raw)
            self.assertEqual(result.stdout, "")
            self.assertEqual(len(result.stderr.splitlines()), 1)
            self.assertIn("放行", result.stderr)
        self.env["PATH"] = self.tmp.name
        self.env["FAKE_PS_ERROR"] = ""
        (Path(self.tmp.name) / "herdr").unlink()
        result = self.fire()
        self.assertEqual(result.stdout, "")
        self.assertIn("FileNotFoundError", result.stderr)

    def test_claude_start_coarse_check(self):
        project = Path(self.tmp.name) / "project"
        (project / "docs/agents").mkdir(parents=True)
        (project / "docs/agents/models.conf").write_text(
            'MODEL_INVESTIGATE="claude-opus-5-5"\nMODEL_SENSITIVE_REPORT="claude-opus-4-8"\n')
        self.env["CLAUDE_PROJECT_DIR"] = str(project)
        cases = (
            ('herdr agent start i --kind claude --model claude-opus-5-5', True),
            ('herdr agent start i --kind \\\n claude --pane w4:p6G -- --model claude-opus-5-5', True),
            ('herdr agent start i --kind=\\\nclaude --pane w4:p6G -- --model claude-opus-5-5', True),
            ('herdr agent start r --kind "claude" --model claude-opus-4-8', False),
            ("herdr\tagent start i --kind='claude' --model claude-opus-5-5", True),
            ('herdr agent \\\n start i --kind claude --model claude-opus-5-5', True),
            ('# 調查派工\nherdr agent start i --kind claude -- --model claude-opus-5-5', True),
            ('source docs/agents/models.conf; herdr agent start r --kind claude --model "$MODEL_SENSITIVE_REPORT"', False),
            ('herdr agent start i --kind "$unknown" --model claude-opus-5-5', False),
            ('herdr agent start i --kind claude --model claude-opus-5-5; echo claude-opus-4-8', True),
            ('herdr agent start i --kind codex --model claude-opus-5-5', False),
            ('herdr agent start i --kind claude --model claude-opus-5-5 # herdr-claude: lead', False),
            ("cat <<'EOF'\nherdr agent start\nEOF\nherdr agent start e --kind codex --pane w4:p6G -- -m gpt-6.1-terra -c model_reasoning_effort=\"xhigh\"", False),
            ("cat <<'EOF'\nherdr agent start i --kind claude\nEOF", False),
        )
        for command, denied in cases:
            with self.subTest(command=command):
                result = self.fire(command)
                self.assertEqual(result.stderr, "")
                self.assertEqual(bool(result.stdout), denied)
    def test_comments_do_not_skip_watch(self):
        for command in ("# 送出簡報\nherdr agent prompt w4:p6G hi",
                        "printf ok # 說明\nherdr agent prompt w4:p6G hi",
                        "herdr agent start i --kind claude --model claude-opus-5-5 # herdr-claude: lead\nherdr agent prompt w4:p6G hi",
                        "herdr agent prompt w4:p6G '第一行\n第二行'"):
            with self.subTest(command=command):
                self.denied(self.fire(command))

    def test_config_read_failure_does_not_skip_watcher(self):
        project = Path(self.tmp.name) / "project"
        (project / "docs/agents").mkdir(parents=True)
        (project / "docs/agents/models.conf").write_text('MODEL_SENSITIVE_REPORT="claude-opus-4-8"\n')
        ns = runpy.run_path(str(GUARD), run_name="guard_test")
        calls = []
        def fake_output(argv, timeout=2):
            calls.append(argv[0])
            return "" if argv[0] == "ps" else json.dumps({"result": {"agent": {"pane_id": "w4:p6G"}}})
        ns["main"].__globals__["output"] = fake_output
        for kind, failing_method in (("codex", "read_text"), ("claude", "read_text"), ("claude", "is_file")):
            command = f'herdr agent start e --kind {kind} --model gpt-6.1-terra; herdr agent prompt w4:p6G hi'
            payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
            out, err = io.StringIO(), io.StringIO()
            calls.clear()
            with patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(project)}), \
                 patch("sys.stdin", io.StringIO(json.dumps(payload))), \
                 patch(f"pathlib.Path.{failing_method}", side_effect=PermissionError), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                ns["main"]()
            reason = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecisionReason"]
            if kind == "codex":
                self.assertIn("herdr-watch-agent.sh", reason)
                self.assertEqual(calls, ["ps", "herdr"])
            else:
                self.assertIn("讀不到", reason)

    def test_model_check_exception_does_not_skip_watcher(self):
        ns = runpy.run_path(str(GUARD), run_name="guard_test")
        calls = []
        def fake_output(argv, timeout=2):
            calls.append(argv[0])
            return "" if argv[0] == "ps" else json.dumps({"result": {"agent": {"pane_id": "w4:p6G"}}})
        env = ns["main"].__globals__
        env["output"] = fake_output
        env["claude_start_reason"] = lambda *args: (_ for _ in ()).throw(RuntimeError())
        payload = {"tool_name": "Bash", "tool_input": {"command": "herdr agent prompt w4:p6G hi"}}
        out, err = io.StringIO(), io.StringIO()
        with patch("sys.stdin", io.StringIO(json.dumps(payload))), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            ns["main"]()
        reason = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("herdr-watch-agent.sh", reason)
        self.assertIn("Claude 模型檢查失敗", err.getvalue())
        self.assertEqual(calls, ["ps", "herdr"])


if __name__ == "__main__":
    unittest.main()
