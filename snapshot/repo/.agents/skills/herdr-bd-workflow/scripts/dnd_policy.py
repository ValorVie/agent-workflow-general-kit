"""動作描述分類與內容雜湊；供 dnd.py classify/report 使用。未知格式一律升級。

ponytail: 用 shlex 檢查明確命令，不模擬 shell 展開；分類入口將未知語法升級。
"""
import fnmatch
import hashlib
import json
import posixpath
import re
import shlex
from pathlib import PurePosixPath
from urllib.parse import urlsplit


def _as_list(value):
    """policy.local_host 可填字串或字串清單。"""
    return [value] if isinstance(value, str) else list(value)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def words(command):
    if not isinstance(command, str) or any(c in command for c in "`$\r\x00"):
        raise ValueError("命令含展開或未知字元")
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t"
    lexer.whitespace_split = True
    lexer.commenters = ""
    # shlex 會合併相鄰符號；群組邊界必須先與 ;、&& 等分開。
    result = [part for token in lexer for part in (
        re.split(r'([()])', token) if set(token) <= set(';&|()<>\n') else [token]) if part]
    if not result:
        raise ValueError("空命令")
    return result


def under(path, roots):
    p = PurePosixPath(path)
    if ".." in p.parts:
        return False
    return any(str(p).startswith(str(r).rstrip("/") + "/") or str(p) == str(r).rstrip("/")
               for r in roots)


def matches(path, patterns, normalize=True):
    path = posixpath.normpath(path) if normalize else path
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path.lstrip("/"), p)
               or (not p.startswith("/") and fnmatch.fnmatch(path, "*/" + p))
               or (p.startswith("**/") and fnmatch.fnmatch(path, p[3:]))
               or ("/" not in p and PurePosixPath(path).name == p) for p in patterns)


READ = {"cat", "head", "tail", "grep", "rg", "find", "ls", "stat", "wc", "sort", "diff"}
GIT_READ = {"log", "show", "diff", "status", "blame", "grep", "rev-parse", "merge-base"}
BD_READ = {"show", "list", "search", "ready", "memories", "comments"}
READ_OPTIONS = {
    # (不帶值、帶一個值)；未知選項升級，不靠少數危險選項黑名單。
    "cat": ("-n -b -s -A -E -T -v --number --show-all", ""),
    "head": ("-q -v --quiet --verbose", "-n -c --lines --bytes"),
    "tail": ("-q -v -f -F --quiet --verbose --follow", "-n -c --lines --bytes"),
    "grep": ("-n -i -v -r -R -l -L -c -h -H -w -x -E -F -P -o -q -s --line-number --ignore-case --recursive --files-with-matches", "-e -A -B -C -m --regexp --after-context --before-context --context --max-count --include --exclude"),
    "rg": ("-n -i -v -l -L -c -w -x -F -o -q -s -S --files --hidden --no-ignore --line-number --ignore-case --files-with-matches --count", "-e -g -t -T -A -B -C -m --regexp --glob --iglob --type --type-not --after-context --before-context --context --max-count"),
    "find": ("-print -print0 -ls -prune -a -o -and -or -not !", "-name -iname -path -ipath -regex -iregex -type -maxdepth -mindepth -mtime -mmin -size -user -group -perm -newer"),
    "ls": ("-l -a -A -h -d -R -t -r -S -1 -n -i --all --almost-all --human-readable --directory", "--sort --time-style"),
    "stat": ("-L -f --dereference --file-system", "-c --format --printf"),
    "wc": ("-l -w -c -m -L --lines --words --bytes --chars --max-line-length", ""),
    "sort": ("-n -r -u -h -V -f -b --numeric-sort --reverse --unique", "-k -t --key --field-separator"),
    "diff": ("-u -r -q -s -w -b -B -i -N --brief --recursive --no-dereference", "-U --unified --exclude"),
    "git": ("--oneline --stat --name-only --name-status --short --porcelain --no-pager --no-ext-diff --no-textconv --all --branches --tags --abbrev-ref -p", "-n --format --pretty --since --until --max-count"),
    "bd": ("--json --all --long", "--limit --status --type --label --sort"),
    "herdr": ("--json", "--source --lines --workspace"),
    "systemctl": ("--user --no-pager --full --all -l", ""),
    "journalctl": ("--user --no-pager --all --reverse --utc --disk-usage --list-boots --quiet -r -q -a -f", "-n -u -p -o --lines --unit --priority --output --since --until --grep --identifier"),
}


def safe_options(args, command):
    switches, values = (set(s.split()) for s in READ_OPTIONS[command])
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == '--':
            return command != 'find'
        if arg in values:
            i += 1
            if i >= len(args) or not args[i]:
                return False
        elif arg in switches or not arg.startswith('-') or arg == '-':
            pass
        elif '=' in arg and arg.split('=', 1)[0] in values and arg.split('=', 1)[1]:
            pass
        elif len(arg) > 2 and arg[:2] in values:
            pass
        elif len(arg) > 2 and not arg.startswith('--') and all('-' + c in switches for c in arg[1:]):
            pass
        else:
            return False
        i += 1
    return True


def unsafe_operator(token):
    return bool(token) and token != '|' and set(token) <= set(';&|\n()<>')


def readonly(args, remote=False, config=None):
    if not args or any(unsafe_operator(a) for a in args):
        return False
    if "|" in args:
        start = 0
        for i, value in enumerate(args + ["|"]):
            if value == "|":
                if not readonly(args[start:i], remote, config):
                    return False
                start = i + 1
        return True
    cmd, *tail = args
    cmd = PurePosixPath(cmd).name
    if cmd in READ_OPTIONS and not safe_options(tail, cmd):
        return False
    if cmd in READ:
        return True
    if cmd == "git":
        return bool(tail and tail[0] in GIT_READ and "--no-index" not in tail)
    if cmd == "bd":
        return bool(tail and tail[0] in BD_READ and "add" not in tail)
    if cmd == "herdr":
        return tail[:2] in (["agent", "list"], ["agent", "get"], ["agent", "read"], ["tab", "list"])
    if cmd == "systemctl":
        return len(tail) >= 2 and tail[0] == "--user" and tail[1] in {"status", "list-timers"}
    if cmd == "journalctl":
        return "--user" in tail
    if remote and cmd == "sudo":
        # 設定列出完整 argv；不以 basename 或寬鬆前綴放行 sudo。
        return args in (config or {}).get("policy", {}).get("readonly_wrappers", [])
    return False


def ssh_parts(args):
    if len(args) < 3 or args[0] != "ssh" or args[1].startswith("-"):
        return None
    account, separator, host = args[1].rpartition("@")
    if not separator:
        account = "acme-api"
    # ponytail: 只支援既有 [user@]host；URI、IPv6 與 SSH 選項交回原文層。
    if not re.fullmatch(r"[A-Za-z0-9_.@-]+", account) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", host):
        return None
    remote = args[2:]
    if remote[:1] == ["--"]:
        remote = remote[1:]
    if len(remote) == 1:
        remote = words(remote[0])
    if not remote or remote[0].startswith("-"):
        return None
    return host, account, remote


def exception(args, config):
    """例外只接受完整 argv 比對；可變檔名使用具型別的單一 token。"""
    try:
        remote = ssh_parts(args)
    except ValueError:
        return False
    if remote:
        host, account, command = remote
        for row in config.get("exceptions", {}).get("ssh", []):
            argv = row["argv"]
            matching = len(command) == len(argv) and all(
                value == expected or expected == "{branch}" and fnmatch.fnmatchcase(value, row.get("branch_pattern", "")) and
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,120}", value) and ".." not in value and not value.endswith(("/", ".lock"))
                for value, expected in zip(command, argv))
            if host == row["host"] and account == row["account"] and matching:
                return True
        for row in config.get("exceptions", {}).get("staging", []):
            if host != row["host"] or account != row["account"]:
                continue
            if command[:3] == ["mkdir", "-p", "--"] and len(command) == 4 and under(command[3], [row["root"]]) and len(PurePosixPath(command[3]).relative_to(row["root"]).parts) == 1 and re.fullmatch(r"[A-Za-z0-9_./-]+", command[3]):
                return True
            paths = command[2:]
            inside = bool(paths) and all(under(p, [row["root"]]) and len(PurePosixPath(p).relative_to(row["root"]).parts) >= 2 and re.fullmatch(r"[A-Za-z0-9_./-]+", p) for p in paths)
            if command[:2] == ["sha256sum", "--"] and inside:
                return True
            if command[:2] == ["cp", "--"] and len(paths) == 2 and inside and re.fullmatch(re.escape(paths[0]) + r"\.prev-\d{14}", paths[1]):
                return True
    for row in config.get("exceptions", {}).get("staging", []):
        if len(args) != 4 or args[:2] != ["scp", "--"]:
            continue
        prefix = row["account"] + "@" + row["host"] + ":"
        if not args[3].startswith(prefix):
            continue
        source, destination = args[2], args[3][len(prefix):]
        if under(source, row["source_roots"]) and under(destination, [row["root"]]) and len(PurePosixPath(destination).relative_to(row["root"]).parts) >= 2 and all(re.fullmatch(r"[A-Za-z0-9_./-]+", p) for p in [source, destination]):
            return True
    # X1 分送命令由設定完整列出；不接受 shell、萬用字元或路徑替換。
    return args in config.get("exceptions", {}).get("commands", [])


def command_parts(args):
    parts, current = [], []
    for arg in args:
        if arg and set(arg) <= set(";&|\n()"):
            if current:
                parts.append(current)
                current = []
        else:
            current.append(arg)
    if current:
        parts.append(current)
    return parts


def cloudflare_write(args):
    if not args:
        return False
    curl = PurePosixPath(args[0]).name == 'curl'
    # 設定檔可另帶 URL／方法，未解析其內容時不能宣稱唯讀。
    if curl:
        for arg in args[1:]:
            if arg == '--config' or arg.startswith('--config='):
                return True
            if arg.startswith('-') and not arg.startswith('--'):
                for option in arg[1:]:
                    if option == 'K':
                        return True
                    # curl 帶值短選項會吃掉後綴；-HX-Key:K 的 K 不是設定檔。
                    if option in 'AbcCdDeEFHhmoPQrTtUuwxXyYz':
                        break
    def target(value):
        value = value.removeprefix('--url=')
        try:
            return (urlsplit(value if '://' in value else '//' + value).hostname or '').removesuffix('.') == 'api.cloudflare.com'
        except ValueError:
            return False
    if not any(target(a) for a in args[1:]):
        return False
    if PurePosixPath(args[0]).name != "curl":
        return True
    # 只認明確 GET／HEAD 及已知唯讀選項；資料、上傳與未知選項均升級。
    i = 1
    while i < len(args):
        arg = args[i]
        if arg in {"-X", "--request"}:
            i += 1
            if i >= len(args) or args[i].upper() not in {"GET", "HEAD"}:
                return True
        elif arg.startswith(("-X", "--request=")):
            if arg.removeprefix("--request=").removeprefix("-X").upper() not in {"GET", "HEAD"}:
                return True
        elif arg in {"-H", "--header", "--url", "--connect-timeout", "--max-time"}:
            i += 1
            if i >= len(args):
                return True
        elif arg.startswith(("-H", "--header=", "--url=", "--connect-timeout=", "--max-time=")):
            pass
        elif arg in {"--silent", "--show-error", "--fail", "--location", "--compressed", "--get", "--head"} or arg.startswith('-') and len(arg) > 1 and set(arg[1:]) <= set('sSfLIG'):
            pass
        elif arg.startswith('-'):
            return True
        i += 1
    return False


def hard_hits(commands, reads, writes, config):
    policy = config["policy"]
    hits = set()
    pieces = []
    for command in commands:
        try:
            pieces.extend(command_parts(words(command)))
        except ValueError:
            hits.add("H:unknown_shell")
    for args in pieces:
        exempt = exception(args, config)
        try:
            remote = ssh_parts(args)
        except ValueError:
            remote = None
        remote_ok = bool(remote and "A1b" in config["allowlist"]["enabled"]
                         and remote[0] in policy["prod_hosts"] and remote[1] == "acme-api"
                         and readonly(remote[2], True, config))
        tokens = args + (remote[2] if remote else [])
        names = {PurePosixPath(a).name for a in tokens}
        if names & {"sudo", "su", "pkexec", "runuser"} and not remote_ok and not exempt:
            hits.add("H1")
        if names & {"ssh", "scp", "rsync", "sftp"} or args[:3] == ["gcloud", "compute", "ssh"]:
            if not remote_ok and not exempt:
                hits.add("H2")
        if names & {"mysql", "mariadb", "mysqlsh", "mysqldump"}:
            # DB 連線參數與 SQL 有多種格式，v1 全部升級，不猜測目標庫。
            hits.add("H3")
        service_parts = command_parts(remote[2]) if remote else [args]
        if any("systemctl" in {PurePosixPath(a).name for a in part} and "--user" not in part and
               set(part) & {"start", "stop", "restart", "reload", "enable", "disable"} for part in service_parts) or "service" in names or ("nginx" in names and "-s" in tokens) or any("php-fpm" in a for a in tokens) and "reload" in tokens:
            hits.add("H4")
        if (names & {"gcloud", "gsutil", "bq"} and names & {"create", "delete", "update", "set", "add-iam-policy-binding", "deploy"}) or any(cloudflare_write(part) for part in service_parts):
            hits.add("H5")
        if ("git" in names and "push" in tokens and any(a in {"--force", "--force-with-lease", "-f", "--delete", "-d", "--mirror", "--prune"} or a.startswith(("+", "--force", ":")) for a in tokens)) or "gh pr merge" in " ".join(tokens) or "protection" in " ".join(tokens):
            hits.add("H6")
        if any(matches(a, policy["protected_paths"]) for a in tokens):
            hits.add("H7")
        if remote and any(a.rstrip("/") == "/var/log/nginx" or "*" in a and "/var/log/nginx/" in a for a in remote[2]):
            hits.add("H2:wide_logs")
    if any(matches(p, policy["protected_paths"]) for p in reads + writes):
        hits.add("H7")
    return sorted(hits)


def soft_hits(desc, parsed, policy, facts):
    writes = desc['writes']
    soft = {
        "S1": any(a[:2] == ["git", "push"] for a in parsed) and not facts.get("pr_allowed", False),
        "S2": any(matches(p, policy["governance_paths"]) and not (desc["rule"] == "A6" and p in facts.get("record_paths", [])) for p in writes),
        "S3": any(any(op not in {"comment", "waiting-lead:add", "waiting-lead:remove", "wait_pane", "gate_when", "dep:add", "defer", "create-child", "close"} for op in b.get("ops", [])) for b in desc["beads"]),
        "S4": bool(desc.get("db_write") or desc.get("redis_write") or desc.get("sends_mail")),
        "S5": bool(desc.get("external_send")),
        "S6": any(a[:3] == ["git", "reset", "--hard"] or a[:3] == ["git", "clean", "-fdx"] or a[:3] == ["git", "branch", "-D"] or a[:1] == ["rm"] for a in parsed),
        "S7": bool(desc.get("installs_system") or desc.get("global_config")),
        "S8": any("/sharedfs/" in p for p in desc.get("reads", [])),
    }
    return [key for key, value in soft.items() if value]


def classify(desc, config, facts=None):
    facts = facts or {}
    required = {"v", "session", "task", "event", "rule", "host", "run_as", "commands", "writes", "beads", "network"}
    if not isinstance(desc, dict) or not required <= desc.keys() or desc["v"] != 1:
        return "escalate", ["schema"]
    if any(not isinstance(desc[k], str) or not desc[k] for k in ("session", "task", "event", "rule", "host", "run_as")) or not isinstance(desc.get("reads", []), list) or any(not isinstance(p, str) for p in desc.get("reads", [])):
        return "escalate", ["schema"]
    if any(not isinstance(desc[k], list) for k in ("commands", "writes", "beads", "network")) or any(not isinstance(x, str) for k in ("commands", "writes", "network") for x in desc[k]):
        return "escalate", ["schema"]
    if any(not isinstance(b, dict) or not isinstance(b.get("ops"), list) or any(not isinstance(op, str) for op in b["ops"]) for b in desc["beads"]):
        return "escalate", ["schema"]
    if desc["host"] not in _as_list(config["policy"]["local_host"]) or desc["run_as"] not in config["policy"]["local_accounts"]:
        return "escalate", ["identity"]
    commands, writes = desc["commands"], desc["writes"]
    hits = hard_hits(commands, desc.get("reads", []), writes, config)
    if hits:
        return "escalate", hits
    try:
        parsed = [words(c) for c in commands]
    except ValueError:
        return "escalate", ["shell"]
    if any(any(unsafe_operator(x) for x in a) for a in parsed):
        return "escalate", ["compound_shell"]
    policy = config["policy"]
    active_soft = soft_hits(desc, parsed, policy, facts)
    rule = desc["rule"]
    if rule in {"X1", "X2"} and not active_soft and not writes and not desc["beads"] and parsed and all(exception(a, config) for a in parsed):
        return "allow", ["既有長期授權"]
    if rule not in config["allowlist"]["enabled"]:
        return "escalate", ["disabled"]
    # W 的批准綁完整描述（rule=W 本身也在雜湊內）；硬禁止永遠優先。
    if rule == "W":
        return ("allow", []) if digest(desc) in facts.get("approved_steps", []) else ("escalate", ["W:unapproved"])
    if active_soft:
        return "escalate", active_soft
    scratch = policy["scratch_roots"]
    own = bool(facts.get("owned"))
    confirmed = str(facts.get("contract_confirmed", "")).startswith(desc["task"] + "@")
    conditions = {
        "A1": bool(parsed) and all(readonly(a) for a in parsed) and all(under(p, scratch) for p in writes),
        "A1b": bool(parsed) and all((ssh_parts(a) is not None and readonly(ssh_parts(a)[2], True, config)) or
                                      (a[0] == "gcloud-ro" and any(x in {"list", "describe", "get"} for x in a[1:])) or
                                      (a[:2] == ["gcloud", "--configuration=acme-readonly"] and any(x in {"list", "describe", "get"} for x in a[2:])) or
                                      a in policy.get("openobserve_queries", []) for a in parsed) and not writes,
        "A2": confirmed and all(under(p, policy["worktree_roots"] + scratch) for p in writes) and bool(parsed) and all(
            a[:2] in (["bash", "-n"], ["php", "-l"], ["git", "commit"]) or a[0] == "shellcheck" or
            a[:2] == ["git", "add"] and len(a) > 2 and not any(x in {"-A", ".", "--all"} for x in a[2:]) or
            a in policy.get("selftests", []) for a in parsed),
        "A3": own and bool(desc["beads"]) and all(beads_command(a, desc["beads"]) for a in parsed) and all(
            b.get("id") in facts.get("owned_tasks", []) and bool(b.get("ops")) and
            ("close" not in b["ops"] or facts.get("closable", False)) and
            ("defer" not in b["ops"] or facts.get("defer_safe", False)) and
            ("create-child" not in b["ops"] or b.get("no_inherit_labels") is True) for b in desc["beads"]),
        "A4": own and confirmed and facts.get("agent_ready") is True and facts.get("watched") is True and
              facts.get("working", 999) < facts.get("working_cap", 0) and desc.get("model_role") in facts.get("model_roles", []) and
              bool(parsed) and all(a[:3] == ["herdr", "agent", "prompt"] for a in parsed),
        "A5": facts.get("pr_allowed") is True and bool(parsed) and all(a[:2] == ["git", "push"] or a[:3] == ["gh", "pr", "create"] for a in parsed),
        "A6": own and ((bool(parsed) and facts.get("own_panes") is True and all(a in facts.get("pane_commands", []) for a in parsed)) or
                       (confirmed and a6_record(desc, parsed, facts))),
    }
    return ("allow", []) if conditions.get(rule, False) else ("escalate", [rule + ":conditions"])


def memory_payload(value):
    return isinstance(value, dict) and set(value) == {"messages"} and isinstance(value["messages"], list) and bool(value["messages"]) and all(
        isinstance(m, dict) and set(m) == {"role", "content"} and m["role"] in {"user", "assistant"} and isinstance(m["content"], str) and bool(m["content"].strip()) for m in value["messages"])


def a6_record(desc, parsed, facts):
    paths = facts.get("record_paths", [])
    if any(p not in paths for p in desc["writes"]) or desc["network"] not in ([], ["openviking-memory"]):
        return False
    if not parsed:
        return bool(desc["writes"]) and not desc["network"]
    for a in parsed:
        if a[:2] == ["bd", "remember"] and (len(a) == 3 or len(a) == 5 and a[2] == "--key"):
            continue
        if a[:1] == ["mcp__openviking_memory__remember"] and len(a) == 2 and desc["network"] == ["openviking-memory"]:
            try:
                if memory_payload(json.loads(a[1])):
                    continue
            except (ValueError, TypeError):
                pass
            return False
        if a == ["mcp__openviking_memory__remember"] and desc["network"] == ["openviking-memory"] and memory_payload(desc.get("memory")):
            continue
        if a[:2] == ["git", "add"] and len(a) > 2 and all(p in paths for p in a[2:]) and desc["writes"]:
            continue
        if a[:3] == ["git", "commit", "-m"] and len(a) == 4 and desc["writes"]:
            continue
        return False
    return True


def a6_pane(args, desc, facts):
    mine = facts.get("owned_panes", [])
    done = facts.get("completed_panes", [])
    if len(args) == 4 and args[:3] in (["herdr", "agent", "get"], ["herdr", "agent", "read"]):
        return args[3] in mine
    if len(args) == 4 and args[:3] == ["herdr", "pane", "close"]:
        return args[3] in mine and args[3] in done
    if args[:3] == ["herdr", "pane", "split"]:
        tail = args[3:]
        if not tail or tail[-1] not in mine or tail[-1] == facts.get("lead_pane"):
            return False
        flags = tail[:-1]
        if len(flags) % 2:
            return False
        return all(flag == "--direction" and value in {"right", "down"} or flag == "--cwd" and under(value, facts.get("worktree_roots", [])) for flag, value in zip(flags[::2], flags[1::2]))
    script_dir = facts.get("script_dir", "")
    if not script_dir:
        return False
    if args[:2] == ["bash", script_dir + "/herdr-watch-agent.sh"] and len(args) >= 3:
        if args[2] not in mine or len(args[3:]) % 2:
            return False
        for flag, value in zip(args[3::2], args[4::2]):
            if flag in {"--stall-min", "--max-min"} and re.fullmatch(r"[1-9][0-9]*", value):
                continue
            if flag in {"--save", "--log"} and value in desc["writes"] and under(value, facts.get("scratch_roots", [])):
                continue
            return False
        return True
    prefix = ["uv", "run", "--python", "3.14", "--no-project", "python", script_dir + "/background-task.py"]
    if args[:7] == prefix and len(args) >= 9 and args[7] in {"pane-add", "pane-rm"}:
        if args[8] not in mine or len(args[9:]) % 2 or "--session" not in args[9:]:
            return False
        return all(flag == "--session" and value == desc["session"] or flag == "--bead" and value == desc["task"] or
                   flag == "--note" or flag == "--save" and value in desc["writes"] and under(value, facts.get("scratch_roots", []))
                   for flag, value in zip(args[9::2], args[10::2]))
    return False


def beads_command(args, changes):
    by_id = {b.get("id"): set(b.get("ops", [])) for b in changes}
    if len(args) >= 5 and args[:3] == ["bd", "comments", "add"]:
        return args[3] in by_id and "comment" in by_id[args[3]]
    if len(args) == 5 and args[:3] == ["bd", "dep", "add"]:
        return "dep:add" in by_id.get(args[3], set())
    if len(args) >= 3 and args[:2] == ["bd", "update"]:
        ops = by_id.get(args[2], set())
        tail = args[3:]
        if not tail or len(tail) % 2:
            return False
        for flag, value in zip(tail[::2], tail[1::2]):
            if flag in {"--add-label", "--remove-label"} and value == "waiting-lead" and "waiting-lead:" + ("add" if flag == "--add-label" else "remove") in ops:
                continue
            if flag == "--set-metadata" and value.split("=", 1)[0] in ops & {"gate_when", "wait_pane"}:
                continue
            if flag == "--defer" and "defer" in ops:
                continue
            return False
        return True
    if len(args) >= 3 and args[:2] == ["bd", "close"]:
        return "close" in by_id.get(args[2], set()) and (len(args) == 3 or len(args) == 5 and args[3] == "--reason")
    if args[:2] == ["bd", "create"] and "--parent" in args and "--no-inherit-labels" in args and "--add-label" not in args and "--set-metadata" not in args:
        index = args.index("--parent")
        return index + 1 < len(args) and "create-child" in by_id.get(args[index + 1], set()) and not any("agent-ready" in a for a in args)
    return False
