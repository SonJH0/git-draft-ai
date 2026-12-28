import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from draft.__main__ import main, render
from draft.changes import collect

RESULT = dict(summary="요약", commit="수정\n내용", pr="제목", why="이유", what="변경", test="확인")


class TestDraft(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.git("init", "-q")
        self.file = Path("검색 파일.txt")
        self.file.write_text("before")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base")

    def git(self, *args):
        subprocess.run(["git", *args], check=True)

    def cli(self, *args, error=None, response=None, auth=True):
        stream = io.StringIO()
        with patch("sys.argv", ["draft", *args]), patch.dict(os.environ, {"CODYSSEY_API_KEY": "mock" if auth else ""}), \
                patch("urllib.request.urlopen", side_effect=error) as send, \
                redirect_stdout(stream), redirect_stderr(stream):
            send.return_value.__enter__.return_value = io.BytesIO(response or json.dumps({
                "choices": [{"message": {"content": json.dumps(RESULT)}}]}).encode())
            rc = main()
        return rc, stream.getvalue(), send

    def test_clean(self):
        rc, out, send = self.cli()
        self.assertIn("변경 사항이 없습니다", out)
        send.assert_not_called()

    def test_root(self):
        Path("sub").mkdir()
        os.chdir("sub")
        with self.assertRaises(ValueError):
            collect()

    def test_stages(self):
        self.file.write_text("stage")
        self.git("add", ".")
        self.file.write_text("working")
        diff = collect()["diff"]
        for part in ("+stage", "+working", "-before"):
            self.assertIn(part, diff)

    def test_limit(self):
        for n in range(14):
            Path(str(n)).touch()
        self.file.write_text("text\n"*400)
        self.assertEqual(len(collect()["status"].splitlines()), 10)
        self.assertEqual(len(collect(False)["status"].splitlines()), 15)
        self.git("add", ".")
        Path("0").write_text("line\n"*400)
        self.assertEqual(len(collect()["diff"].splitlines()), 200)

    def test_mask(self):
        self.file.write_text("api_key = 'hidden'\nme@example.org\nsk-abcdefghijk")
        Path(".env").write_text("hidden")
        self.git("add", ".")
        _, _, send = self.cli("--why", "010-1234-5678")
        data = json.loads(send.call_args.args[0].data)["messages"][1]["content"]
        for secret in ("hidden", "me@", "sk-abc", ".env", "010-"):
            self.assertNotIn(secret, data)

    def test_modes(self):
        self.file.write_text("after")
        for cmd in ("commit", "pr", "all"):
            rc, out, send = self.cli(cmd, "-temperature", "0.4", "-max-tokens", "600", "-model", "x")
            self.assertEqual(rc, 0)
            send.assert_called_once()
            body = json.loads(send.call_args.args[0].data)
            self.assertEqual((body["model"], body["temperature"], body["max_completion_tokens"]), ("x", .4, 600))
            self.assertEqual("수정 내용" in out, cmd != "pr")
            for section in ("Why", "What", "How to Test"):
                self.assertEqual("## " + section + "\n- " in out, cmd != "commit")

    def test_no_request(self):
        Path("new").touch()
        for args in ([], ["--preview"], ["--demo"]):
            rc, out, send = self.cli(*args, auth=False)
            send.assert_not_called()
            self.assertEqual(rc, int(not args))

    def test_errors(self):
        self.file.write_text("after")
        for error, clue in [(HTTPError("", 401, "", {}, None), "인증"), (URLError("offline"), "네트워크"), (None, "응답 형식")]:
            rc, out, send = self.cli(error=error, response=b"{}")
            self.assertEqual(rc, 1)
            self.assertIn(clue, out)
            send.assert_called_once()

    def test_validation(self):
        lines = render(dict(RESULT, commit="가"*90, pr="나"*90), "all").splitlines()
        self.assertEqual((len(lines[3]), len(lines[5])), (72, 80))
        with self.assertRaises(ValueError):
            render(dict(RESULT, why=" "), "pr")

    def test_codyssey_request(self):
        self.file.write_text("changed")
        rc, output, send = self.cli()
        self.assertEqual(rc, 0)
        send.assert_called_once()
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://copa.codyssey.kr/v1/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer mock")
        self.assertNotIn("mock", output)
        body = json.loads(request.data)
        self.assertEqual(body["model"], "gpt-5.4-mini")
        self.assertEqual(set(body), {"model", "messages"})
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])

    def test_personal_key_is_ignored(self):
        self.file.write_text("changed")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "personal"}):
            rc, output, send = self.cli(auth=False)
        self.assertEqual(rc, 1)
        self.assertIn("CODYSSEY_API_KEY", output)
        send.assert_not_called()

    def test_bad_request_hint(self):
        self.file.write_text("changed")
        response = io.BytesIO(b'{"error":{"param":"temperature","message":"sensitive text"}}')
        rc, out, send = self.cli(error=HTTPError("", 400, "", {}, response))
        self.assertEqual(rc, 1)
        self.assertIn("temperature", out)
        self.assertNotIn("sensitive text", out)
        send.assert_called_once()

    def test_independent_options(self):
        self.file.write_text("changed")
        for args, expected in [(("--temperature", "0"), {"temperature": 0}),
                               (("--max-tokens", "800"), {"max_completion_tokens": 800})]:
            rc, _, send = self.cli(*args)
            self.assertEqual(rc, 0)
            body = json.loads(send.call_args.args[0].data)
            self.assertEqual({k: v for k, v in body.items()
                              if k not in ("model", "messages")}, expected)
