import unittest

import test_awo_engine as fixtures
from awo import engine
from awo.execution import native


@unittest.skipUnless(native.supported(), "Linux supervision required")
class Recovery(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        verifier = self.fx.verifier
        verifier.write_text(verifier.read_text().replace("open('x'", "open('a'"))
        worker = self.fx.task("feature", "EMP-008")
        self.plan = self.fx.plan("repair", [worker], final_files=("feature.txt",))
        self.plan["quality_gate"] = dict(
            risks=["ordering"], review_seconds=15, cto_recovery={}
        )

    def execute(self, seat="EMP-008", reject=False, repeat=False, team=False):
        binary = self.fx.fixtures / "fake-codex"
        binary.write_text(binary.read_text().replace("assignment = next", f"""
if prompt.startswith('Read-only '):
    role = prompt.split()[1][:-1]
    assert 'read-only' in sys.argv
    result = dict(decision="approve")
    if role == 'reviewer' and ({repeat} or 'repaired' not in Path('feature.txt').read_text()):
        result = dict(decision='defect',owner='feature',expected='correct',actual='wrong',
                      reproduction='test',severity='high',specialist='engineer',regression='example')
    if role == 'investigator':
        result = dict(owner='feature',seat={seat!r},cause='missing branch',requirement='storage',
                      strategy='correct branch',regression='example')
        if {team}:
            result.update(partner_owner='second',partner_seat='EMP-009')
    if role == 'EMP-051':
        result = dict(seat='new',requirements='transaction tests')
    if role == 'EMP-052':
        result = dict(practice='snapshots',trial='interleaving')
    if role == 'EMP-053':
        result = dict(title='Storage',procedure='check order',trial_result='consistent')
    if role == 'staff-qa' and {reject}:
        result = dict(decision='reject')
    print(json.dumps(dict(type="thread.started",thread_id=codex_session)))
    print(json.dumps(dict(type="item.completed",item=dict(type="agent_message",text=json.dumps(result)))))
    print(json.dumps(dict(type="turn.completed",usage=dict(input_tokens=7))))
    sys.exit()
assignment = next""").replace("Path(f'{task}.txt').write_text", """if task.startswith('cto-fix'):
    assert 'missing branch' in prompt
    Path('second.txt' if task.endswith('-2') else 'feature.txt').write_text('repaired')
else:
    Path(f'{task}.txt').write_text"""))
        return engine.run(self.fx.repo, self.plan, self.fx.config)

    def test_existing(self):
        r = self.execute()
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["metrics"]["reported_usage"]["input_tokens"], 30)
        self.assertNotEqual(r["candidate_sha"], r["investigations"][0]["sha"])
        self.assertEqual(r["candidate_sha"], r["quality_evidence"]["sha"])
        self.assertNotIn("missing branch", str(r))

    def test_staffing(self):
        self.plan["quality_gate"]["cto_recovery"]["scope"] = "staff-trial"
        r = self.execute("HR")
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["tasks"]["cto-fix-1"]["seat"], "TEMP-001")
        self.assertEqual(len(r["consultations"]), 9)
        self.assertEqual(r["recovery_scope"]["staffing"], 1)
        self.assertEqual(r["recovery_scope"]["calls"], 9)
        self.assertNotIn("_specialist", r)

    def test_independent_veto(self):
        r = self.execute("HR", reject=True)
        self.assertEqual(r["status"], "failed")
        self.assertNotIn("cto-fix-1", r["tasks"])

    def test_repeated_strategy(self):
        r = self.execute(repeat=True)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["investigations"][-1]["reason"], "strategy_repeated")

    def test_limits(self):
        self.plan["quality_gate"]["cto_recovery"]["calls"] = 2
        r = self.execute("HR")
        self.assertEqual(r["status"], "failed")
        self.assertEqual(len(r["consultations"]), 1)

    def test_team(self):
        qa = self.fx.task("qa", "EMP-047", needs=("feature", "second"))
        qa["writes"] = []
        del qa["prompt"]
        self.plan = self.fx.plan("team", [self.fx.task("feature", "EMP-008"),
                                          self.fx.task("second", "EMP-009"), qa],
                                 final_files=("feature.txt", "second.txt"), parallel=True)
        self.plan["quality_gate"] = dict(risks=["ordering"], review_seconds=15, cto_recovery={})
        r = self.execute(team=True)
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["tasks"]["cto-fix-2"]["seat"], "EMP-009")

    def test_check_failure(self):
        self.plan["final_checks"] = [["python3", "-c",
            "from pathlib import Path; assert Path('feature.txt').read_text() == 'repaired'"]]
        r = self.execute()
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["investigations"][0]["review"], "check_failed")

    def test_invalid(self):
        for changes in (dict(calls=15), dict(repairs=3), dict(staffing=True), dict(other=0)):
            self.plan["quality_gate"]["cto_recovery"] = changes
            with self.assertRaises(ValueError):
                engine.validate_plan(self.fx.repo, self.plan, self.fx.config, runnable=True)
