from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import json
import sqlite3
from threading import Barrier
import unittest
from unittest.mock import patch

from awo import cli, engine, git, project_memory, worker_input
from awo.execution import native
from awo.store import RunStore
import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class ProjectMemoryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo
        self.memory = project_memory.ProjectMemory(self.repo)
        self.handoff = {"completed": "Inspected policy", "checks": "Checked the hook", "remaining": "Run QA",
                        "reference": ".githooks/pre-commit"}
        self.decision = {"key": "git/policy", "value": "Use approved branches", "source": "AGENTS.md",
                         "expected_revision": 0}

    def configure_worker_handoff(self):
        binary = self.fixture.fixtures / "fake-codex"
        response = json.dumps({"status": "completed", "handoff": self.handoff})
        default = repr(json.dumps({"status": "completed"}, separators=(",", ":")))
        binary.write_text(binary.read_text().replace(default, repr(response)))

    def invoke(self, *args, repo=None):
        output = io.StringIO()
        with redirect_stdout(output):
            result = cli.main(["memory", *args, "--repo", str(repo or self.repo)])
        self.assertEqual(result, 0)
        return json.loads(output.getvalue())

    def test_cross_provider_handoff_uses_only_selected_project_context(self):
        linked = self.fixture.root / "linked"
        self.fixture.git("worktree", "add", "--detach", str(linked), self.fixture.base)
        self.assertEqual(self.invoke("show", repo=linked), {"decisions": []})
        self.assertFalse(self.memory.folder.exists())
        proposal = self.fixture.root / "decision.json"
        proposal.write_text(json.dumps(self.decision), encoding="utf-8")
        self.assertEqual(self.invoke("decide", "--file", str(proposal), repo=linked)["revision"], 1)
        self.memory.decide({**self.decision, "key": "other", "value": "unrelated private context"})
        self.memory.decide({**self.decision, "expected_revision": 1, "value": "Review current hook"})

        self.configure_worker_handoff()
        producer = self.fixture.task("producer", "EMP-008")
        first = self.fixture.plan("source", [producer], final_files=("producer.txt",))
        result = engine.run(linked, first, self.fixture.config)
        self.assertEqual(result["status"], "accepted", result)
        self.assertNotIn(self.handoff["completed"], json.dumps(result))
        journal = RunStore(self.memory.common, "source").path / "memory/producer/1"
        records = self.invoke("show", "--run", "source", "--task", "producer")["records"]
        self.assertEqual(records, [json.loads((journal / name).read_text()) for name in ("task.json", "update.json")])

        consumer = self.fixture.task("reader", "EMP-009", provider="claude")
        consumer.update(memory_from=[{"run": "source", "task": "producer"}], memory_keys=["git/policy"])
        second = self.fixture.plan("target", [consumer], final_files=("reader.txt",))
        second["final_checks"] = [self.fixture.check("reader-final", "reader.txt")]
        claude = self.fixture.fixtures / "fake-claude"
        claude.write_text(claude.read_text().replace('assignment = next(',
            "(fixtures / 'worker.prompt').write_text(prompt)\nassignment = next("))
        result = engine.run(self.repo, second, self.fixture.config, lead_provider="claude")
        self.assertEqual(result["status"], "accepted", result)
        prompt = (self.fixture.fixtures / "worker.prompt").read_text()
        for expected in ("Review current hook", self.handoff["completed"], ".githooks/pre-commit"):
            self.assertIn(expected, prompt)
        self.assertNotIn("unrelated private context", prompt)
        self.assertNotIn("Use approved branches", prompt)
        self.assertEqual(self.fixture.git("status", "--porcelain"), "")
        self.assertFalse((linked / project_memory.DIRECTORY).exists())

    def test_interrupted_import_resumes_from_the_same_attempt_without_redispatch(self):
        producer = self.fixture.task("first", "EMP-008")
        plan = self.fixture.plan("retry", [producer], final_files=("first.txt",))
        self.configure_worker_handoff()
        save = project_memory.ProjectMemory.save_handoff

        def interrupted(memory, *args):
            save(memory, *args)
            raise OSError("interrupted after database commit")

        journal = RunStore(self.memory.common, "retry").path / "memory/first/1/update.json"
        connect = project_memory.ProjectMemory.connect

        @contextmanager
        def interrupt_import(memory, *, write=False):
            if write and journal.exists():
                raise OSError("interrupted before database commit")
            with connect(memory, write=write) as db:
                yield db

        with patch.object(project_memory.ProjectMemory, "connect", interrupt_import):
            result = engine.run(self.repo, plan, self.fixture.config)
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(json.loads(journal.read_text())["handoff"], self.handoff)
        self.assertEqual(len(self.memory.show("retry", "first")["records"]), 1)
        with patch.object(project_memory.ProjectMemory, "save_handoff", interrupted):
            result = engine.resume(self.repo, "retry")
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("interrupted after database commit", result["reason"])
        final = engine.resume(self.repo, "retry")
        self.assertEqual(final["status"], "accepted", final)
        self.assertEqual(len(self.fixture.starts("first")), 1)
        self.assertEqual(len(self.memory.show("retry", "first")["records"]), 2)

    def test_concurrent_imports_and_stale_decisions(self):
        barrier = Barrier(4)
        def import_update(index):
            record = {"run": str(index), "task": "same", "attempt": 1, "handoff": self.handoff}
            folder = self.fixture.root / str(index)
            barrier.wait(timeout=5)
            self.memory.import_record(folder, "update", record)
            self.memory.import_record(folder, "update", record)
            return self.memory.show(str(index), "same")["records"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            for i, records in enumerate(pool.map(import_update, range(4))):
                self.assertEqual([r["run"] for r in records], [str(i)])
        record = {**records[0], "handoff": "different payload"}
        with self.assertRaisesRegex(ValueError, "Conflicting memory"):
            self.memory.import_record(self.fixture.root / "3", "update", record)
        first = self.memory.decide(self.decision)
        self.assertEqual(self.memory.decide(self.decision), first)
        with self.assertRaisesRegex(ValueError, "revision 1"):
            self.memory.decide({**self.decision, "source": "stale edit"})
        self.assertEqual(self.memory.show()["decisions"], [first])

    def test_cli_decision_write_is_blocked_while_project_supervisor_is_active(self):
        proposal = self.fixture.root / "decision.json"
        proposal.write_text(json.dumps(self.decision), encoding="utf-8")
        store = RunStore(self.memory.common, "active-worker")
        error = io.StringIO()

        # A worker invoking the public CLI shares the project's active-run lock.
        with store.supervisor(create=True):
            with redirect_stderr(error):
                result = cli.main(["memory", "decide", "--file", str(proposal), "--repo", str(self.repo)])
            self.assertEqual(result, 1)
            self.assertIn("while an AWO run is active", error.getvalue())
            self.assertEqual(self.memory.show(), {"decisions": []})
            self.assertFalse(self.memory.path.exists())

        self.assertEqual(self.invoke("decide", "--file", str(proposal))["revision"], 1)
        self.assertEqual(self.memory.show()["decisions"][0]["key"], self.decision["key"])

    def test_preview_preserves_disk_and_foreign_database(self):
        task = self.fixture.task("preview", "EMP-008")
        plan = self.fixture.plan("preview", [task], final_files=("preview.txt",))
        exclude = self.repo / ".git/info/exclude"
        before = exclude.read_bytes()
        engine.validate_plan(self.repo, plan, self.fixture.config, runnable=True)
        self.assertEqual(exclude.read_bytes(), before)
        self.assertFalse(self.memory.folder.exists())
        task["memory_from"] = [{"run": "../outside", "task": "other"}]
        with self.assertRaisesRegex(ValueError, "run or task ID"):
            engine.validate_plan(self.repo, plan, self.fixture.config)
        self.memory.folder.mkdir(parents=True)
        with sqlite3.connect(self.memory.path) as other:
            other.execute("CREATE TABLE private_data (value)")
        before = self.memory.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            self.memory.decide(self.decision)
        self.assertEqual(self.memory.path.read_bytes(), before)

    def test_memory_rejects_linked_or_tracked_storage_and_invalid_worker_data(self):
        folder = self.memory.folder
        folder.parent.mkdir()
        folder.symlink_to(self.fixture.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            self.memory.verify()
        folder.unlink()
        folder.mkdir()
        (folder / "tracked").touch()
        self.fixture.git("add", "--", ".awo/memory/tracked")
        with self.assertRaisesRegex(ValueError, "index tracks files"):
            self.memory.verify()
        filename = worker_input.new_outcome()
        path = self.repo / filename
        path.write_text(json.dumps({"status": "completed", "handoff": {**self.handoff, "decision": "promote"}}))
        request, _, _, handoff = worker_input.read_outcome(self.repo, filename, memory=True)
        self.assertEqual(request["kind"], "unclassified")
        self.assertIsNone(handoff)
        self.assertFalse(self.memory.path.exists())
