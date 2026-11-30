import json
from pathlib import Path
import unittest

from scripts import studio_plan


ROSTER = json.loads(
    (Path(__file__).resolve().parents[1] / "assets" / "roster.json").read_text(
        encoding="utf-8"
    )
)


class StudioPlanTests(unittest.TestCase):
    def test_ready_task_is_reported_for_dispatch(self):
        plan = {
            "run": "release-004",
            "worktree_limit": 1,
            "parallel_implementation": False,
            "tasks": [
                {
                    "id": "api",
                    "product": "orchestrator",
                    "seat": "EMP-008",
                    "monitor": "EMP-007",
                    "mode": "worktree",
                    "status": "queued",
                    "needs": [],
                    "writes": ["src/api"],
                }
            ],
        }

        result = studio_plan.validate(plan, ROSTER)

        self.assertEqual(result["dispatchable"], ["api"])
        self.assertEqual(result["active_worktrees"], 0)
        self.assertEqual(result["worktree_limit"], 1)

    def test_parallel_plan_requires_a_qa_worktree(self):
        plan = {
            "run": "release-004",
            "worktree_limit": 4,
            "parallel_implementation": True,
            "tasks": [
                {
                    "id": "api",
                    "product": "orchestrator",
                    "seat": "EMP-008",
                    "monitor": "EMP-007",
                    "mode": "worktree",
                    "status": "queued",
                    "needs": [],
                    "writes": ["src/api"],
                }
            ],
        }

        with self.assertRaisesRegex(ValueError, "dedicated QA worktree"):
            studio_plan.validate(plan, ROSTER)


if __name__ == "__main__":
    unittest.main()
