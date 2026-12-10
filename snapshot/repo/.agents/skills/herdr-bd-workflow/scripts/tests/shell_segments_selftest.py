import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shell_segments import segments

class ShellSegments(unittest.TestCase):
    def test_bash_combined_pipe(self):
        parts = segments('printf x |& herdr agent prompt w1:p2 hi')
        self.assertEqual([p.words for p in parts], [['printf', 'x'], ['herdr', 'agent', 'prompt', 'w1:p2', 'hi']])
    def test_redirect_and_wrappers(self):
        self.assertEqual(segments('env X=y git merge x 2>&1 | tail -3')[0].words[:3], ['git', 'merge', 'x'])
    def test_heredoc_and_quotes(self):
        text = "cat <<'END'\ngit merge x\nEND\necho 'git pull'"
        self.assertFalse(any(s.words[:2] == ['git', 'merge'] for s in segments(text)))
        self.assertEqual(segments('ssh host "git pull"')[0].words, ['ssh', 'host', 'git pull'])
    def test_literals_heredocs_and_fds(self):
        for literal in ("';'", "'&&'"):
            parts = segments('printf %s ' + literal + ' git pull')
            self.assertEqual(len(parts), 1)
            self.assertEqual(parts[0].words[-2:], ['git', 'pull'])
        for op, ending in [('<<', 'END'), ('<<-', '\tEND')]:
            parts = segments('cat ' + op + "'END'\n END\ngit pull\n" + ending + '\ngit status')
            self.assertEqual([p.words for p in parts], [['cat'], ['git', 'status']])
        self.assertEqual(segments('echo 2 >file')[0].words, ['echo', '2'])
        self.assertFalse(segments('echo $(cmd)')[0].certain)

    def test_invalid(self):
        self.assertFalse(segments("echo '")[0].certain)

if __name__ == '__main__':
    unittest.main()
