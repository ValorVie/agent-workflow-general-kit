"""Conservatively split shell commands without executing or expanding them."""
import re
import shlex
from dataclasses import dataclass

ASSIGN = re.compile(r'^[A-Za-z_][A-Za-z_0-9]*=')

@dataclass
class Segment:
    words: list[str]
    certain: bool = True


def segments(text):
    # ponytail: expansions and shell grammar beyond simple commands are uncertain;
    # use a full shell parser if this scope needs to grow.
    text = text.replace('\\\n', '')
    tokens, word, quote, active = [], '', None, False
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            word += c
            if c == quote: quote = None
            elif c == '\\' and quote == '"' and i + 1 < len(text):
                i += 1; word += text[i]
        elif c in "'\"":
            quote = c; word += c; active = True
        elif c == '\\' and i + 1 < len(text):
            word += c + text[i + 1]; i += 1; active = True
        elif c == '#' and not active:
            end = text.find('\n', i)
            i = len(text) if end < 0 else end - 1
        elif c in ' \t\r\n;&|<>()':
            if active:
                tokens.append(('fd' if c in '<>' and word.isdigit() else 'word', word)); word = ''; active = False
            if c in '\n;&|<>()':
                j = i + 1
                while j < len(text) and text[j] in ';&|<>' and c != '\n': j += 1
                tokens.append(('op', text[i:j])); i = j - 1
        else:
            word += c; active = True
        i += 1
    if quote or (word.endswith('\\') and active): return [Segment([], False)]
    if active: tokens.append(('word', word))
    # Consume heredoc bodies from the original input before ordinary tokenization.
    # The lexer above cannot distinguish body text, so redo with body lines removed.
    if any(k == 'op' and v in ('<<', '<<-') for k, v in tokens):
        lines = text.splitlines(keepends=True); cleaned = []; pending = []; pos = 0
        pattern = re.compile(r"<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z_0-9]*)\2")
        while pos < len(lines):
            line = lines[pos]; cleaned.append(line); pos += 1
            # Require simple heredoc headers; ambiguous syntax is passed through.
            matches = list(pattern.finditer(line))
            if '<<' in line and not matches: return [Segment([], False)]
            if len(matches) != line.count('<<'): return [Segment([], False)]
            for m in matches: pending.append((m.group(3), bool(m.group(1))))
            for delimiter, tabs in pending:
                found = False
                while pos < len(lines):
                    body = lines[pos].rstrip('\n'); pos += 1
                    if (body.lstrip('\t') if tabs else body) == delimiter:
                        found = True; break
                if not found: return [Segment([], False)]
            pending.clear()
        # Replace heredoc operators by ordinary input redirection, retaining targets.
        text = pattern.sub(lambda m: '< ' + m.group(2) + m.group(3) + m.group(2), ''.join(cleaned))
        return segments(text)
    result, current, certain, skip = [], [], True, False
    def finish():
        nonlocal current, certain
        while current:
            if current[0] in ('env', 'command') or ASSIGN.match(current[0]): current.pop(0)
            elif current[0] == 'timeout' and len(current) > 1: del current[:2]
            else: break
        if current or not certain: result.append(Segment(current, certain))
        current, certain = [], True
    for idx, (kind, raw) in enumerate(tokens):
        if kind == 'fd':
            continue
        if kind == 'op':
            if raw in (';', '&&', '||', '|', '|&', '&', '\n'):
                if skip: certain = False; skip = False
                finish()
            elif raw in ('<', '>', '>>', '<>', '>&', '<&', '>|'):
                skip = True
            else: certain = False
        else:
            try: value = shlex.split(raw)[0]
            except (ValueError, IndexError): certain = False; continue
            if skip: skip = False; continue
            if '$' in raw or '`' in raw: certain = False
            current.append(value)
    if skip: certain = False
    finish()
    return result
