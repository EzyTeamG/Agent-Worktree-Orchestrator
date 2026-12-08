import unittest

from awo.store import public_report


def task(seat, status, *, qa=False, attempts=(), **evidence):
    return {
        "seat": seat,
        "status": status,
        "mode": "worktree",
        "qa": qa,
        "attempts": list(attempts),
        **evidence,
    }


def task_event(second, task_id, status):
    return {
        "event": "task",
        "time": f"2026-01-01T00:00:{second:02}+00:00",
        "task": task_id,
        "status": status,
    }


class RunReportingTests(unittest.TestCase):
    def test_marks_legacy_herdr_permissions_unverified(self):
        state = {
            "backend": "herdr",
            "worker_access": "scoped",
            "status": "running",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:01+00:00",
            "tasks": {"edit": task("EMP-008", "running")},
            "history": [],
        }

        report = public_report(state)

        self.assertEqual(report["worker_access"], "legacy-unverified")
        self.assertIn("Manually stop", report["worker_access_warning"])
        self.assertEqual(state["worker_access"], "scoped")

    def test_reports_integration_and_evidence_separately_from_acceptance(self):
        state = {
            "status": "failed",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:14+00:00",
            "config": {"private": "exclude"},
            "plan": {"tasks": [{"needs": [], "prompt": "exclude"}, {"needs": ["supplier"]}, {"needs": ["consumer"]}]},
            "scheduler": {"critical_path_minutes": {"supplier": 8, "consumer": 5, "qa": 2}},
            "tasks": {
                "supplier": task(
                    "EMP-008", "integrated",
                    attempts=[{"receipt": {"reported_cost_usd": 0, "usage": {"output_tokens": 5}}}],
                    gates={"handoff_verified": {"status": "passed", "sha": "fixture-sha", "check": "handoff"}},
                ),
                "consumer": task(
                    "EMP-017", "integrated",
                    attempts=[{}, {"receipt": {"usage": {"output_tokens": 6}}}],
                    dependency_evidence={"supplier": {"gate": "handoff_verified", "sha": "fixture-sha"}},
                ),
                "qa": task("EMP-046", "failed", qa=True),
            },
            "history": [
                task_event(1, "supplier", "running"),
                task_event(2, "consumer", "starting"),
                task_event(3, "consumer", "running"),
                task_event(4, "supplier", "settling"),
                task_event(5, "supplier", "settling"),
                task_event(6, "consumer", "settling"),
                task_event(7, "consumer", "cancelled"),
                task_event(8, "consumer", "running"),
                task_event(9, "supplier", "integrated"),
                task_event(10, "consumer", "settling"),
                task_event(11, "consumer", "integrated"),
                task_event(14, "qa", "failed"),
            ],
        }
        report = public_report(state)
        self.assertNotIn("config", report)
        self.assertNotIn("plan", report)
        self.assertEqual(report["metrics"], {
            "elapsed_seconds": 14.0,
            "run_accepted": False,
            "integrated_worker_tasks": 2,
            "failed_tasks": 1,
            "planned_seats": 3,
            "worker_attempt_seats": 2,
            "worker_attempts": 3,
            "observed_worker_attempts": 2,
            "qa_evaluation_seats": 1,
            "planned_dependency_edges": 2,
            "dependency_edges_with_evidence": 1,
            "gate_outcomes": {"passed": 1, "failed": 0},
            "estimated_critical_path_minutes": 8,
            "peak_recorded_running_workers": 2,
            "settle_to_integrate_samples": 2,
            "median_settle_to_integrate_seconds": 3.0,
            "reported_usage": {"output_tokens": 11},
            "reported_cost_usd": None,
        })

    def test_reports_legacy_state_without_dependency_or_scheduler_records(self):
        state = {
            "status": "accepted",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:01+00:00",
            "plan": {"tasks": [{"needs": []}]},
            "tasks": {"edit": task("EMP-008", "integrated", attempts=[{"receipt": {"reported_cost_usd": 0}}])},
            "history": [task_event(1, "edit", "integrated")],
        }
        metrics = public_report(state)["metrics"]
        self.assertTrue(metrics["run_accepted"])
        self.assertEqual(metrics["reported_cost_usd"], 0)
        self.assertEqual(metrics["dependency_edges_with_evidence"], 0)
        self.assertIsNone(metrics["estimated_critical_path_minutes"])
        self.assertIsNone(metrics["median_settle_to_integrate_seconds"])
