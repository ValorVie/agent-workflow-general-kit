"""規則以固定正反例驗證，不執行任何描述命令。"""
import copy
import shlex
import sys
import tomllib
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dnd_policy as p

CONFIG = {
    "policy": {"local_host": "lab", "local_accounts": ["tester"], "prod_hosts": ["host-a"],
               "protected_paths": ["/sharedfs/**", "**/secret-store/**", "**/.env", "**/*.cred"],
               "governance_paths": ["AGENTS.md", "docs/agents/**"], "scratch_roots": [".cache/"],
               "worktree_roots": ["/repo"], "selftests": [["uv", "run", "selftest.py"]]},
    "allowlist": {"enabled": ["A1", "A1b", "A2", "A3", "A4", "A5", "A6", "W"]},
    "exceptions": {"ssh": [{"host": "host-a", "account": "acme-api", "argv":
                              ["sudo", "/bin/bash", "/opt/example-deploy.sh", "status"]}]},
}


def descriptor(rule="A1", **fields):
    return dict(v=1, session="session-test", task="task-1", event="test", rule=rule,
                host="lab", run_as="tester", commands=fields.pop("commands", ["git status"]),
                writes=fields.pop("writes", []), beads=fields.pop("beads", []), network=[], **fields)


class Policy(unittest.TestCase):
    def result(self, d, facts=None, config=None):
        return p.classify(d, config or CONFIG, facts)[0]

    def test_allow_rules_and_missing_conditions(self):
        cases = [
            (descriptor(), {}, "host", "wrong"),
            (descriptor("A1b", commands=["ssh host-a -- 'git status'"]), {}, "commands", ["ssh host-a -- 'touch /tmp/x'"]),
            (descriptor("A2", commands=["git add one.py"], writes=["/repo/one.py"]),
             {"contract_confirmed": "task-1@today"}, "writes", ["/outside/file"]),
            (descriptor("A3", commands=[], beads=[{"id": "task-1", "ops": ["comment"]}]),
             {"owned": True, "owned_tasks": ["task-1"]}, "beads", [{"id": "task-other", "ops": ["comment"]}]),
            (descriptor("A4", commands=["herdr agent prompt w1:p2 brief"], model_role="EXEC"),
             {"owned": True, "contract_confirmed": "task-1@today", "agent_ready": True, "watched": True,
              "working": 1, "working_cap": 2, "model_roles": ["EXEC"]}, "model_role", "unknown"),
            (descriptor("A5", commands=["gh pr create"]), {"pr_allowed": True}, "commands", ["gh pr merge"]),
            (descriptor("A6", commands=["herdr agent get w1:p2"]),
             {"owned": True, "own_panes": True, "pane_commands": [["herdr", "agent", "get", "w1:p2"]]}, "commands", ["herdr agent close w2:p2"]),
        ]
        for good, facts, key, value in cases:
            with self.subTest(rule=good["rule"]):
                self.assertEqual(self.result(good, facts), "allow")
                bad = dict(good, **{key: value})
                self.assertEqual(self.result(bad, facts), "escalate")
                disabled = copy.deepcopy(CONFIG)
                disabled["allowlist"]["enabled"].remove(good["rule"])
                self.assertEqual(self.result(good, facts, disabled), "escalate")
        w = descriptor("W", db_write=True)
        self.assertEqual(self.result(w), "escalate")
        self.assertEqual(self.result(w, {"approved_steps": [p.digest(w)]}), "allow")
        w["commands"] = ["sudo true"]
        self.assertEqual(self.result(w, {"approved_steps": [p.digest(w)]}), "escalate")

    def test_local_host_string_or_list(self):
        for local_host, host, want in (("lab", "lab", "allow"), ("lab", "other", "escalate"),
                                       (["new", "lab"], "lab", "allow"), (["new", "lab"], "new", "allow"),
                                       (["new", "lab"], "other", "escalate")):
            config = copy.deepcopy(CONFIG)
            config["policy"]["local_host"] = local_host
            self.assertEqual(self.result(dict(descriptor(), host=host), config=config), want)

    def test_hard_rules(self):
        for rule, cmd in [("H1", "sudo true"), ("H2", "ssh host-a touch /tmp/x"),
                          ("H3", "mysql -e 'DELETE FROM table1'"), ("H4", "systemctl restart nginx"),
                          ("H5", "gcloud compute instances delete x"), ("H6", "git push -f origin master"),
                          ("H7", "cat /sharedfs/secret")]:
            with self.subTest(rule=rule):
                self.assertIn(rule, p.hard_hits([cmd], [], [], CONFIG))
        self.assertEqual(p.hard_hits(["ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh status'"], [], [], CONFIG), [])
        self.assertIn("H7", p.hard_hits([], ["/sharedfs/secret"], [], CONFIG))
        for suffix in [" reset", " ; touch /tmp/x", " extra"]:
            self.assertTrue(p.hard_hits(["ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh status" + suffix + "'"], [], [], CONFIG))

    def test_soft_rules(self):
        variants = {
            "S1": {"commands": ["git push origin branch"]}, "S2": {"writes": ["AGENTS.md"]},
            "S3": {"beads": [{"ops": ["agent-ready:add"]}]}, "S4": {"db_write": True},
            "S5": {"external_send": True}, "S6": {"commands": ["rm -r outside"]},
            "S7": {"global_config": True}, "S8": {"reads": ["/home/user/sharedfs/file"]},
        }
        for key, value in variants.items():
            with self.subTest(rule=key):
                self.assertIn(key, p.classify(descriptor(**value), CONFIG)[1])

    def test_obsolete_state_ack_is_not_an_allowed_beads_operation(self):
        changes = [{"id": "task-1", "ops": ["state_ack"]}]
        command = ["bd", "update", "task-1", "--set-metadata", "state_ack=old"]
        self.assertFalse(p.beads_command(command, changes))
        self.assertIn("S3", p.classify(descriptor("A3", commands=[shlex.join(command)], beads=changes), CONFIG)[1])

    def test_f2_command_scoped_options_and_cloudflare_forms(self):
        for separator in ('\n\n', ';\n', '&&\n'):
            command = 'git status' + separator + 'rm /tmp/synthetic-only'
            self.assertEqual(self.result(descriptor(commands=[command])), 'escalate')
            self.assertFalse(p.readonly(p.words(command)))
        for separator in (';', '&&', '||', '|', '\n', ';\n', '&&\n'):
            command = 'systemctl restart nginx' + separator + 'systemctl --user status test.service'
            self.assertIn('H4', p.hard_hits([command], [], [], CONFIG), command)
        for option in ['-XPOST', '-X POST', '--request=POST', '--request POST', "--data-raw '{}'",
                       "--data-binary=@file", "--data '{}'", '-d{}', '-d {}', '-F x=y', '-Fx=y',
                       '--json {}', '-T file', '-Tfile', '--upload-file=file', '--config file']:
            command = 'curl ' + option + ' https://api.cloudflare.com/client/v4/zones/example'
            self.assertIn('H5', p.hard_hits([command], [], [], CONFIG), option)
        for option in ['', '-sS', '-X GET', '-XGET', '--request=HEAD', '--head', '-H Accept:application/json']:
            self.assertEqual(p.hard_hits(['curl ' + option + ' https://api.cloudflare.com/client/v4/zones/example'], [], [], CONFIG), [], option)

    def test_f3_readonly_options_are_explicit(self):
        bad = ['find /tmp -maxdepth 0 ' + option for option in
               ['-fprint /tmp/out', '-fprintf /tmp/out %p', '-fls /tmp/out', '-delete', '-exec touch x ;',
                '-execdir touch x ;', '-ok touch x ;', '-okdir touch x ;', '--future-write']]
        bad += ['journalctl --user ' + option for option in
                ['--vacuum-time=1s', '--vacuum-size=1M', '--vacuum-files=1', '--rotate', '--flush', '--sync', '--setup-keys', '--future-write']]
        bad += ['sort -o /tmp/out input', 'rg --pre=sh pattern file', 'git diff --output=/tmp/out', 'cat --future-write file']
        for command in bad:
            with self.subTest(command=command):
                self.assertFalse(p.readonly(p.words(command), True, CONFIG))
                remote = 'ssh host-a -- ' + shlex.quote(command)
                self.assertIn('H2', p.hard_hits([remote], [], [], CONFIG))
                self.assertEqual(self.result(descriptor('A1b', commands=[remote])), 'escalate')
        for command in ['find /tmp -maxdepth 1 -type f -name "*.log" -print',
                        'journalctl --user -n 20 --no-pager --since today', 'git log -n 3 --oneline',
                        'rg -n --glob "*.py" pattern .', 'ls -lah /tmp', 'tail -n20 file']:
            self.assertTrue(p.readonly(p.words(command), True, CONFIG), command)

    def test_n1_redirects_and_adjacent_group_boundaries(self):
        self.assertEqual(p.words('(cat source); cat other'), ['(', 'cat', 'source', ')', ';', 'cat', 'other'])
        for operator in ['>', '>|', '>&', '&>', '2>|', '2>&', '<>', '>>', '3>>', '<&', '&>>', '><|']:
            command = 'cat /tmp/source ' + operator + ' /tmp/synthetic-only'
            with self.subTest(operator=operator):
                self.assertFalse(p.readonly(p.words(command), True, CONFIG))
                remote = 'ssh host-a -- ' + shlex.quote(command)
                self.assertIn('H2', p.hard_hits([remote], [], [], CONFIG))
                self.assertEqual(self.result(descriptor('A1b', commands=[remote])), 'escalate')
        for command in ['(systemctl restart nginx); systemctl --user status test.service',
                        '(systemctl restart nginx)&& systemctl --user status test.service',
                        '((systemctl restart nginx)); systemctl --user status test.service']:
            self.assertIn('H4', p.hard_hits([command], [], [], CONFIG), command)
        self.assertTrue(p.readonly(p.words('cat /tmp/source | head -n1'), True, CONFIG))

    def test_n2_cloudflare_hostname_and_config_sources(self):
        for url in ['https://API.CLOUDFLARE.COM/client/v4/zones/example',
                    'https://Api.Cloudflare.Com:443/client/v4/zones/example',
                    'https://API.CLOUDFLARE.COM./client/v4/zones/example',
                    'api.cloudflare.com/client/v4/zones/example']:
            for source in [url, '--url ' + url, '--url=' + url]:
                self.assertIn('H5', p.hard_hits(['curl -XPOST ' + source], [], [], CONFIG), source)
                self.assertEqual(p.hard_hits(['curl -XGET ' + source], [], [], CONFIG), [], source)
        for option in ['-K file', '-Kfile', '-sK file', '-sSKfile', '-vkKfile', '-fsSLKfile', '--config file', '--config=file']:
            self.assertIn('H5', p.hard_hits(['curl ' + option], [], [], CONFIG), option)
        for url in ['https://api.cloudflare.com.example/path',
                    'https://example/path/api.cloudflare.com',
                    'https://api.cloudflare.com@example/path']:
            self.assertEqual(p.hard_hits(['curl -XPOST ' + url], [], [], CONFIG), [], url)

        for command in ['curl -HX-Key:K https://example/path', 'curl -XKUSTOM https://example/path']:
            self.assertEqual(p.hard_hits([command], [], [], CONFIG), [], command)

    def test_unsafe_syntax_and_unknown(self):
        for cmd in ["cat $(touch x)", "find . -exec touch x ;", "git status > outside", "git commit ; rm /tmp/x",
                    "rg --pre=sh pattern file", "ssh host-a -- 'cat /var/log/nginx/*'", "bash -c 'sudo true'"]:
            self.assertEqual(self.result(descriptor(commands=[cmd])), "escalate", cmd)
        for d in [{}, descriptor("unknown"), descriptor(commands="cat file")]:
            self.assertEqual(self.result(d), "escalate")
        self.assertFalse(p.under("/repo/../else", ["/repo"]))
        self.assertEqual(p.digest({"b": 1, "a": 2}), p.digest({"a": 2, "b": 1}))

    def test_x1_and_x2_exact_exception(self):
        c = copy.deepcopy(CONFIG)
        c["exceptions"]["staging"] = [dict(host="host-a", account="acme-api", root="/home/acme-api/staging", source_roots=["/repo"])]
        good = ["scp -- /repo/tools/file.sh acme-api@host-a:/home/acme-api/staging/tool/file.sh",
                "ssh host-a -- 'cp -- /home/acme-api/staging/tool/file.sh /home/acme-api/staging/tool/file.sh.prev-20261023010000'",
                "ssh host-a -- 'sha256sum -- /home/acme-api/staging/tool/file.sh'",
                "ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh status'"]
        for command in good:
            self.assertTrue(p.exception(p.words(command), c), command)
            self.assertEqual(self.result(descriptor("X1", commands=[command]), config=c), "allow")
        for command in [good[0].replace("/repo/", "/outside/"), good[0].replace("acme-api@", "root@"),
                        good[0].replace("/tool/file", "/tool/../file"), good[1] + " ; touch /tmp/x",
                        good[3] + " extra", good[2].replace("sha256sum", "bash")]:
            self.assertFalse(p.exception(p.words(command), c), command)
        template = tomllib.loads((Path(__file__).resolve().parents[2] / "templates/dnd.toml").read_text())
        self.assertEqual(template["exceptions"]["ssh"], [])  # 範本不列任何例外；下面用測試自己的設定
        self.assertNotIn("staging", template["exceptions"])
        self.assertEqual((template["allowlist"]["pr_allow"], template["policy"]["readonly_wrappers"]), ([], []))
        deploy = ["sudo", "/bin/bash", "/opt/example-deploy.sh"]
        c = copy.deepcopy(CONFIG)
        c["exceptions"] = {
            "ssh": [dict(host="host-a", account="acme-api", argv=deploy + ["status"])]
                   + [dict(host="host-a", account="acme-api", argv=deploy + [action, "{branch}"], branch_pattern="hotfix-*")
                      for action in ("check", "deploy")],
            "staging": [dict(host="host-a", account="acme-api", root="/home/acme-api/staging", source_roots=["/repo"])]}
        for command in ["ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh check hotfix-example'",
                        "ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh deploy hotfix-example'",
                        "ssh host-a -- 'mkdir -p -- /home/acme-api/staging/example'"]:
            self.assertTrue(p.exception(p.words(command), c))
        for branch in ["master", "hotfix-../bad", "hotfix-x extra", "hotfix-x.lock"]:
            self.assertFalse(p.exception(p.words("ssh host-a -- 'sudo /bin/bash /opt/example-deploy.sh deploy " + branch + "'"), c))
        self.assertFalse(p.exception(p.words("ssh root@host-a -- 'sudo /bin/bash /opt/example-deploy.sh status'"), c))
        self.assertFalse(p.exception(p.words("ssh host-b -- 'sudo /bin/bash /opt/example-deploy.sh status'"), c))


if __name__ == "__main__":
    unittest.main()
