import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from awo import council, recovery_scope as scope
from awo.execution.native import _Observation
from awo.project_memory import ProjectMemory


class Shared(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        memory = ProjectMemory.__new__(ProjectMemory)
        memory.primary = None
        memory.folder = Path(tmp.name).resolve()
        memory.path = memory.folder / "test.sqlite3"
        self.store = SimpleNamespace(memory=memory)
        self.policy = dict(scope="trial")
        self.state = dict(run="batch1", plan=dict(quality_gate=dict(cto_recovery=self.policy)))

    def test_atomic(self):
        scope.snapshot(self.store, self.state)
        def launch(i):
            try:
                scope.snapshot(self.store, dict(self.state, run=str(i)), claim="staffing")
                return 1
            except ValueError as err:
                self.assertEqual(str(err), "shared_staffing_budget")
                return 0
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(launch, range(4))), 1)
        self.policy["scope"] = "other"
        self.assertEqual(launch(5), 1)

    def test_renamed_task_and_budget(self):
        def attempt(i, strategy):
            key = str(i)
            self.state["run"] = "batch" + key
            scope.reserve(self.store, self.state, dict(seat="EMP-008", owner=key, task="fix",
                          review="defect", strategy=scope.fingerprint(strategy)), {key: dict(writes=["x.py"])})
        attempt(1, "Fix index")
        with self.assertRaisesRegex(ValueError, "strategy_repeated"):
            attempt(2, " Fix   INDEX!")
        attempt(2, "Handle overflow")
        with self.assertRaisesRegex(ValueError, "shared_repair_budget"):
            attempt(3, "Third idea")
        self.assertEqual(len(scope.snapshot(self.store, self.state)["repairs"]), 2)

    def test_cap_and_pinning(self):
        self.policy.update(calls=2)
        for _ in range(2):
            scope.snapshot(self.store, self.state, claim="calls")
        with self.assertRaisesRegex(ValueError, "shared_calls_budget"):
            scope.snapshot(self.store, dict(self.state, run="batch2"), claim="calls")
        self.policy.update(calls=10)
        with self.assertRaisesRegex(ValueError, "scope_limits_changed"):
            scope.snapshot(self.store, self.state)

    def test_seats(self):
        seats = {"A": "Engineer", "B": "Engineer", "C": "Engineer"}
        self.assertEqual(list(scope.rank(seats, [dict(seat="A")], [dict(seat="C")])), ["C", "B", "A"])
        with self.assertRaises(ValueError):
            council.recruit(lambda *args: dict(seat="A", requirements="old"), self.store,
                            self.state, dict(sha="s"), dict(owner="t"), seats, self.policy, ["A"])

    def test_telemetry(self):
        observer = _Observation("codex")
        observer.feed(b'{"type":"turn.started","turn":{"model":"luna","reasoning":{"effort":"medium"}}}', "stdout")
        self.assertEqual((observer.reported_model, observer.reported_effort), ("luna","medium"))
        observer.feed(b'{"type":"turn.completed","model":"other","reasoning_effort":"high"}', "stdout")
        self.assertEqual((observer.reported_model, observer.reported_effort), ("multiple_models","mixed"))
