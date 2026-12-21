import json
from pathlib import Path
import re
import unittest

from awo import studio_plan


ROSTER = json.loads(
    (Path(__file__).resolve().parents[1] / "assets" / "roster.json").read_text(
        encoding="utf-8"
    )
)


ROLE_GROUPS = {"understanding", "challenge", "build", "verification"}
CARD_SECTIONS = [
    "Use it when", "Give it", "It produces", "How it works", "It stops and asks when", "Accept its work when",
]


def worktree_task(task_id, seat, **metadata):
    return {
        "id": task_id, "product": "orchestrator", "seat": seat, "monitor": "EMP-001",
        "mode": "worktree", "status": "queued", "needs": [], "writes": [f"src/{task_id}"],
        **metadata,
    }


class StudioPlanTests(unittest.TestCase):
    def test_every_roster_skill_is_bundled(self):
        team = Path(__file__).resolve().parents[1] / "assets" / "team-skills"
        departments = {}
        for seat, entry in ROSTER.items():
            with self.subTest(seat=seat):
                self.assertTrue((team / f"{entry['skill']}.md").is_file())
                if entry["department"] not in ROLE_GROUPS:
                    departments.setdefault(entry["department"], set()).add(entry["skill"])
        organization = [seat for seat, entry in ROSTER.items() if entry["department"] not in ROLE_GROUPS]
        self.assertEqual(len(organization), 53)
        self.assertEqual(len(departments), 8)
        self.assertTrue(all(len(skills) == 1 for skills in departments.values()))

    def test_every_role_has_one_card_with_its_way_of_working(self):
        team = Path(__file__).resolve().parents[1] / "assets" / "team-skills"
        roles = {}
        for seat, entry in ROSTER.items():
            if entry["department"] in ROLE_GROUPS:
                with self.subTest(seat=seat):
                    self.assertEqual(entry["reports_to"], "EMP-001")
                    self.assertTrue(entry["skill"].startswith("role-"))
                    roles.setdefault(entry["skill"], set()).add((entry["title"], entry["department"]))
        self.assertEqual(len(roles), 18)
        self.assertEqual({path.stem for path in team.glob("role-*.md")}, set(roles))
        for skill, seats in roles.items():
            with self.subTest(skill=skill):
                # Seats of one role differ only in their number.
                self.assertEqual(len(seats), 1)
                card = (team / f"{skill}.md").read_text(encoding="utf-8")
                self.assertIn(f"\nname: {skill}\n", card)
                self.assertEqual(re.findall(r"^## (.+)$", card, re.MULTILINE), CARD_SECTIONS)

    def test_seats_of_one_role_run_together_under_the_cto_or_tpm(self):
        plan = {
            "run": "readings-001",
            "worktree_limit": 3,
            "parallel_implementation": True,
            "worker_limit": 2,
            "tasks": [
                worktree_task("reading-a", "EMP-101", monitor="EMP-002"),
                worktree_task("reading-b", "EMP-102", monitor="EMP-002"),
                worktree_task("qa", "EMP-047", monitor="EMP-046", needs=["reading-a", "reading-b"], writes=[]),
            ],
        }

        self.assertEqual(studio_plan.validate(plan, ROSTER)["dispatchable"], ["reading-a", "reading-b"])

        plan["tasks"][1]["monitor"] = "EMP-101"
        with self.assertRaisesRegex(ValueError, "reporting chain"):
            studio_plan.validate(plan, ROSTER)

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

    def test_orders_ready_tasks_by_qa_critical_path_then_priority(self):
        items = [
            worktree_task("short", "EMP-008", estimated_minutes=2),
            worktree_task("contract", "EMP-009", estimated_minutes=3),
            worktree_task("consumer", "EMP-010", needs=["contract"], estimated_minutes=10),
            worktree_task("urgent", "EMP-011", estimated_minutes=2, priority=1),
            worktree_task("qa", "EMP-046", writes=[]),
        ]
        plan = {"run": "ordered", "worktree_limit": 5, "parallel_implementation": True, "tasks": items}

        estimates = studio_plan.critical_path_minutes({task["id"]: task for task in items})

        self.assertEqual(estimates, {"short": 2, "contract": 13, "consumer": 10, "urgent": 2, "qa": 1})
        self.assertEqual(studio_plan.validate(plan, ROSTER)["dispatchable"], ["qa", "contract", "urgent", "short"])

    def test_standalone_requires_accepted_upstream_even_for_explicit_early_gate(self):
        upstream = worktree_task("contract", "EMP-008")
        downstream = worktree_task(
            "consumer", "EMP-009", needs=["contract"], dependency_gates={"contract": "contract_verified"},
            acceptance=["Preserve the response shape"], reviewer="EMP-010",
        )
        plan = {"run": "gates", "worktree_limit": 2, "parallel_implementation": False, "tasks": [upstream, downstream]}

        self.assertEqual(studio_plan.dependency_gate(downstream, "contract"), "contract_verified")
        self.assertEqual(studio_plan.dependency_gate(upstream, "unmapped"), "accepted")
        self.assertEqual(studio_plan.validate(plan, ROSTER)["dispatchable"], ["contract"])
        upstream["status"] = "accepted"
        self.assertEqual(studio_plan.validate(plan, ROSTER)["dispatchable"], ["consumer"])

    def test_rejects_invalid_dependency_edges_and_assignment_metadata(self):
        cases = [
            ({"dependency_gates": ["integrated"]}, "dependency_gates"),
            ({"dependency_gates": {"contract": ["integrated"]}}, "dependency_gates"),
            ({"dependency_gates": {"contract": "ready"}}, "dependency_gates"),
            ({"dependency_gates": {"other": "integrated"}}, "dependency_gates"),
            ({"needs": ["contract", "contract"]}, "duplicate dependencies"),
            ({"needs": ["other"]}, "unknown dependencies"),
            ({"needs": ["consumer"]}, "cycle"),
            ({"estimated_minutes": True}, "estimated_minutes"),
            ({"estimated_minutes": 0}, "estimated_minutes"),
            ({"estimated_minutes": 10081}, "estimated_minutes"),
            ({"priority": 101}, "priority"),
            ({"acceptance": ["  "]}, "acceptance"),
            ({"reviewer": "EMP-009"}, "reviewer"),
            ({"reviewer": "EMP-999"}, "reviewer"),
        ]
        for metadata, error in cases:
            with self.subTest(metadata=metadata), self.assertRaisesRegex(ValueError, error):
                consumer = {**worktree_task("consumer", "EMP-009", needs=["contract"]), **metadata}
                studio_plan.validate({
                    "run": "invalid", "worktree_limit": 2, "parallel_implementation": False,
                    "tasks": [worktree_task("contract", "EMP-008"), consumer],
                }, ROSTER)


if __name__ == "__main__":
    unittest.main()
