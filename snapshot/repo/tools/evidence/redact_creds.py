"""Redact credential-like query parameter values in log/TSV evidence (keeps attack payloads).
ponytail: heuristic — value must look like an opaque token (no quote/space/SQL words); attacker payloads stay readable."""
import gzip, re, sys, os
NAME = r'[A-Za-z0-9_\-]*(?:token|secret|password|passwd|api_?key|apikey|sessid|session_id|signature)[A-Za-z0-9_\-]*'
PAT = re.compile(r'(?i)(' + NAME + r'(?:=(?=[^&\s"\t])|%(?:25)*3d))((?<==)[^&\s"\t#]+|(?<!=)(?:(?!%(?:25)*2[36])[^&\s"#\t])+)')
BAD = re.compile(r"(?i)'|%(?:25)*2[27]|%(?:25)*20|\bsleep|select|union|/\*|\.\./|<")
OPAQUE = re.compile(r'^[A-Za-z0-9%._:~@$\-+/=()!*]{12,}$')
def sub(m):
    v = m.group(2)
    if OPAQUE.match(v) and not BAD.search(v):
        return m.group(1) + '<redacted>'
    return m.group(0)
def process(path):
    gz = path.endswith('.gz')
    op = gzip.open if gz else open
    with op(path, 'rt', errors='surrogateescape') as f: lines = f.readlines()
    out, n = [], 0
    for l in lines:
        new, k = PAT.subn(sub, l); n += (new != l); out.append(new)
    if n:
        tmp = path + '.tmp'
        if gz:
            with gzip.GzipFile(tmp, 'wb', mtime=0) as g: g.write(''.join(out).encode('utf-8', 'surrogateescape'))
        else:
            with open(tmp, 'w', errors='surrogateescape') as f: f.write(''.join(out))
        os.replace(tmp, path)
    return n
if __name__ == '__main__':
    for p in sys.argv[1:]:
        print(p, process(p))
