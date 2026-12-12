import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "eval_cto_planning.py"


class CtoPlanningEvaluationTests(unittest.TestCase):
    def test_dry_run_records_both_arms_and_summarizes_audited_pair(self):
        worktrees = ["git", "-C", str(ROOT), "worktree", "list", "--porcelain", "-z"]
        before = subprocess.check_output(worktrees)
        commit = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binaries = root / "bin"
            binaries.mkdir()
            calls = root / "calls.jsonl"
            codex = binaries / "codex"
            codex.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "prompt = sys.stdin.read()\n"
                "with open(os.environ['FAKE_CODEX_CALLS'], 'a', encoding='utf-8') as stream:\n"
                "    stream.write(json.dumps({'prompt': prompt}) + '\\n')\n"
                "model = sys.argv[sys.argv.index('--model') + 1]\n"
                "print(json.dumps({'type': 'thread.started', 'model': model}))\n"
                "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Fixture response with repository evidence.'}}))\n"
                "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 12, 'output_tokens': 8}}))\n",
                encoding="utf-8",
            )
            codex.chmod(0o700)
            output = root / "runs.jsonl"
            env = {
                **os.environ,
                "PATH": f"{binaries}{os.pathsep}{os.environ.get('PATH', '')}",
                "FAKE_CODEX_CALLS": str(calls),
            }
            run = subprocess.run(
                [
                    sys.executable, str(SCRIPT), "run", "--provider", "codex",
                    "--model", "fixture-codex", "--ref", commit, "--case", "dry-run",
                    "--repeat", "1", "--timeout", "10", "--output", str(output),
                ],
                cwd=ROOT, env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("dry-run 1 current: completed", run.stdout)
            self.assertIn("dry-run 1 two-stage: completed", run.stdout)

            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            by_arm = {row["arm"]: row for row in rows}
            self.assertEqual(set(by_arm), {"current", "two-stage"})
            self.assertEqual(by_arm["current"]["commit"], commit)
            self.assertEqual(len(by_arm["current"]["stages"]), 1)
            self.assertEqual(len(by_arm["two-stage"]["stages"]), 2)
            for row in rows:
                for stage in row["stages"]:
                    self.assertIsNone(stage["error"])
                    self.assertEqual(stage["reported_model"], "fixture-codex")
                    self.assertEqual(stage["usage"], {"input_tokens": 12, "output_tokens": 8})
                    self.assertIn("seconds", stage)

            prompts = [json.loads(line)["prompt"] for line in calls.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(prompts), 3)
            self.assertTrue(any("Stage 1:" in prompt for prompt in prompts))
            self.assertTrue(any("Stage 2:" in prompt and "Stage 1 findings:" in prompt for prompt in prompts))

            audit = root / "audit.jsonl"
            audit.write_text("".join(
                json.dumps({
                    "case": row["case"], "repeat": row["repeat"], "arm": row["arm"],
                    "missed_constraints": [], "unsupported_decisions": [],
                }) + "\n"
                for row in rows
            ), encoding="utf-8")
            summary = subprocess.run(
                [sys.executable, str(SCRIPT), "summarize", "--runs", str(output), "--audit", str(audit)],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(summary.returncode, 0, summary.stderr)
            result = json.loads(summary.stdout)
            self.assertEqual(result["completed_pairs"], 1)
            self.assertEqual(result["current"]["attempts"], 1)
            self.assertEqual(result["two-stage"]["attempts"], 1)
            self.assertEqual(result["current"]["missed_constraints"], 0)
            self.assertEqual(result["two-stage"]["unsupported_decisions"], 0)
            self.assertIsNone(result["current"]["reported_cost_usd"])
            self.assertEqual(subprocess.check_output(worktrees), before)


if __name__ == "__main__":
    unittest.main()
