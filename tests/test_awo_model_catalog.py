import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest
from unittest.mock import patch

from awo import model_catalog


class CodexModelCatalogTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.binary = self.workspace / "codex-test"

    def write_fixture(self, script):
        self.binary.write_text(f"#!{sys.executable}\n" + dedent(script), encoding="utf-8")
        self.binary.chmod(0o700)

    def test_selects_highest_visible_release_across_pages(self):
        self.write_fixture('''
            import json
            from pathlib import Path
            import sys

            assert sys.argv[1:] == ["app-server", "--listen", "stdio://"]
            assert Path.cwd() != Path(sys.argv[0]).parent
            initialize = json.loads(input())
            assert initialize["method"] == "initialize"
            assert initialize["params"]["clientInfo"]["name"] == "awo"
            print(json.dumps({"method": "catalog/notice", "params": {}}), flush=True)
            print(json.dumps({"id": initialize["id"], "result": {}}), flush=True)
            assert json.loads(input())["method"] == "initialized"

            request = json.loads(input())
            assert request["method"] == "model/list"
            assert request["params"]["includeHidden"] is False
            page = {"data": [{"model": "gpt-6.2-luna"}, {"model": "gpt-6-luna"}], "nextCursor": "page-two"}
            print(json.dumps({"id": request["id"], "result": page}), flush=True)

            request = json.loads(input())
            assert request["method"] == "model/list"
            assert request["params"]["cursor"] == "page-two"
            page = {"data": [{"model": "gpt-6.10-luna"}, {"model": "gpt-7-luna", "hidden": True},
                {"model": "gpt-8-luna-2026-11-30"}, {"model": "gpt-9-sol"}], "nextCursor": None}
            print(json.dumps({"id": request["id"], "result": page}), flush=True)
        ''')
        self.assertEqual(model_catalog.latest_codex_luna(str(self.binary)), "gpt-6.10-luna")

    def test_missing_luna_does_not_fall_back_to_default(self):
        self.write_fixture('''
            import json
            init = json.loads(input())
            print(json.dumps({"id": init["id"], "result": {}}), flush=True)
            input()
            request = json.loads(input())
            models = [{"model": "gpt-6-sol", "isDefault": True}, {"model": "gpt-6-luna", "hidden": True}]
            print(json.dumps({"id": request["id"], "result": {"data": models}}), flush=True)
        ''')
        with self.assertRaisesRegex(ValueError, "No visible GPT Luna"):
            model_catalog.latest_codex_luna(str(self.binary))

    def test_repeated_cursor_rejects_an_incomplete_catalog(self):
        self.write_fixture('''
            import json
            init = json.loads(input())
            print(json.dumps({"id": init["id"], "result": {}}), flush=True)
            input()
            for _ in range(2):
                request = json.loads(input())
                page = {"data": [{"model": "gpt-6-luna"}], "nextCursor": "repeated"}
                print(json.dumps({"id": request["id"], "result": page}), flush=True)
        ''')
        with self.assertRaisesRegex(ValueError, "invalid model catalog response"):
            model_catalog.latest_codex_luna(str(self.binary))

    def test_provider_errors_do_not_expose_raw_diagnostics(self):
        self.write_fixture('''
            import json
            import sys
            init = json.loads(input())
            print("fixture-private-stderr", file=sys.stderr, flush=True)
            error = {"code": -32603, "message": "fixture-private-provider-response"}
            print(json.dumps({"id": init["id"], "error": error}), flush=True)
        ''')
        with self.assertRaisesRegex(ValueError, "Check its authentication") as failure:
            model_catalog.latest_codex_luna(str(self.binary))
        self.assertNotIn("fixture-private", str(failure.exception))

    def test_read_timeout_reaps_the_process(self):
        witness = self.workspace / "pid"
        self.write_fixture(f'''
            import os
            from pathlib import Path
            import time
            input()
            Path({str(witness)!r}).write_text(str(os.getpid()), encoding="utf-8")
            time.sleep(10)
        ''')
        with patch.object(model_catalog, "CATALOG_TIMEOUT", 0.5):
            with self.assertRaisesRegex(ValueError, "timed out"):
                model_catalog.latest_codex_luna(str(self.binary))
        with self.assertRaises(ProcessLookupError):
            os.kill(int(witness.read_text(encoding="utf-8")), 0)

    @unittest.skipUnless(sys.platform == "linux", "The fixture sets a Linux pipe buffer size")
    def test_write_timeout_covers_a_server_that_keeps_paging_without_reading(self):
        self.write_fixture('''
            import fcntl
            import json
            import signal
            import sys
            import time

            signal.alarm(4)
            fcntl.fcntl(sys.stdin.fileno(), fcntl.F_SETPIPE_SZ, 4096)
            init = json.loads(input())
            print(json.dumps({"id": init["id"], "result": {}}), flush=True)
            for request_id in range(2, 65):
                page = {"data": [{"model": "gpt-6-luna"}], "nextCursor": "x" * 1800 + str(request_id)}
                print(json.dumps({"id": request_id, "result": page}), flush=True)
            time.sleep(10)
        ''')
        with patch.object(model_catalog, "CATALOG_TIMEOUT", 0.5):
            with self.assertRaisesRegex(ValueError, "timed out"):
                model_catalog.latest_codex_luna(str(self.binary))

    def test_missing_executable_has_a_bounded_actionable_error(self):
        with self.assertRaisesRegex(ValueError, "configured Codex CLI"):
            model_catalog.latest_codex_luna(str(self.binary))
