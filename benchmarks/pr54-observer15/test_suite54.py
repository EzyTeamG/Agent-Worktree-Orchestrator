import json
from pathlib import Path
import tempfile
import unittest

import suite54


class SuiteTest(unittest.TestCase):
    def test_reference_panel(self):
        self.assertEqual(len(suite54.TASKS), 15)
        self.assertNotIn("mp-checkpoint-consolidation", suite54.TASKS)
        self.assertEqual(sum(t["passes"] > 0 for t in suite54.TASKS.values()), 8)
        self.assertEqual(sum(t["passes"] for t in suite54.TASKS.values()), 20)
        for row in suite54.TASKS.values():
            self.assertEqual(len(row["regrade_trial_ids"]), 5)
            self.assertEqual(len(row["original_trial_ids"]), 5)

    def test_report_retains_infrastructure_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            study = Path(temp)
            positive, negative = tuple(suite54.TASKS)[:2]
            trial = study / "trials" / positive / "case"
            trial.mkdir(parents=True)
            entry = dict(
                task_name="terminal-bench/" + positive,
                verifier_result=dict(rewards=dict(reward=1)),
                agent_result=dict(
                    metadata=dict(
                        awo_commit=suite54.PIN,
                        agent_seconds=60,
                        sessions=[
                            dict(
                                lead=True,
                                settings=[["gpt-6-luna", "medium"]],
                                usage={"input_tokens": 1000, "output_tokens": 100},
                            )
                        ],
                    )
                ),
                started_at="2026-12-18T12:00:00+00:00",
                finished_at="2026-12-18T12:02:00+00:00",
            )
            (trial / "result.json").write_text(json.dumps(entry))
            failed = study / "checks" / negative
            failed.mkdir(parents=True)
            (failed / "failure.txt").write_text("setup failed")
            suite54.report(study)
            result = json.loads((study / "comparison.json").read_text())
            self.assertEqual(
                (result["planned"], result["evaluated"], result["passes"]), (15, 1, 1)
            )
            self.assertEqual(result["official_pass_rate_on_evaluated_tasks"], 1.0)
            self.assertEqual(result["rows"][0]["observed_session_tokens"], 1100)
            self.assertEqual(result["rows"][0]["trial_seconds"], 120)
            self.assertEqual(result["rows"][1]["status"], "setup_failed")
            self.assertIsNone(result["rows"][1]["award"])


if __name__ == "__main__":
    unittest.main()
