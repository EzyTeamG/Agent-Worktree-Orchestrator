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

    def execute(self, seat="EMP-008", reject=False, repeat=False, team=False, successive=False, stop=False):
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
    if {successive} and role == 'investigator':
        count = len(json.loads(prompt.split('Evidence: ', 1)[1])['previous'])
        result.update(strategy='new approach '+str(count), seat='EMP-%03d' % (8+count))
    if {successive} and role == 'reviewer' and Path('feature.txt').read_text() == 'cto-fix-7':
        result = dict(decision="approve")
    if {stop} and role == 'investigator':
        result = dict(decision='stop', reason='needs_input')
    if role == 'EMP-051':
        result = dict(seat='new',requirements='transaction tests')
    if role == 'EMP-052':
        result = dict(practice='snapshots',trial='interleaving')
    if role == 'EMP-053':
        result = dict(title='Storage',procedure='check order',trial_result='consistent')
    if role == 'staff-qa' and {reject!r}:
        result = dict(decision='reject')
        if {reject!r} == 'trial':
            result.update(reason='trial', gap='weak_result')
    if role == 'investigator' and 'proposed specialist was vetoed' in prompt:
        result = dict(seat='EMP-009',strategy='trace alternative',regression='second test')
    print(json.dumps(dict(type="thread.started",thread_id=codex_session)))
    print(json.dumps(dict(type="item.completed",item=dict(type="agent_message",text=json.dumps(result)))))
    print(json.dumps(dict(type="turn.completed",usage=dict(input_tokens=7))))
    sys.exit()
assignment = next""").replace("Path(f'{task}.txt').write_text", """if task.startswith('cto-fix'):
    assert 'missing branch' in prompt
    Path('second.txt' if task.endswith('-2') else 'feature.txt').write_text('repaired')
else:
    Path(f'{task}.txt').write_text"""))
        if successive:
            binary.write_text(binary.read_text().replace(
                "Path('second.txt' if task.endswith('-2') else 'feature.txt').write_text('repaired')",
                "Path('feature.txt').write_text(task)"))
        return engine.run(self.fx.repo, self.plan, self.fx.config)

    def test_unlimited(self):
        self.plan["quality_gate"]["cto_recovery"] = dict(mode="unlimited")
        r = self.execute(repeat=True, successive=True)
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["investigations"][-2]["task"], "cto-fix-7")
        self.assertGreater(len(r["consultations"]), 14)
        self.assertTrue(r["investigations"][1]["repeated_cause"])
        self.assertFalse(r["investigations"][1]["repeated_tree"])

    def test_cto_stop(self):
        r = self.execute(stop=True)
        self.assertEqual(r["investigations"][0]["stop_reason"], "needs_input")
        self.assertEqual(r["status"], "failed")

    def test_modes(self):
        from awo.council import mode
        self.assertEqual(mode({}), "adaptive")
        self.assertEqual(mode(dict(scope="original")), "bounded")
        for policy in (dict(mode="unknown"), dict(mode="unlimited",scope="paid"),
                       dict(mode="adaptive",calls=4)):
            self.plan["quality_gate"]["cto_recovery"] = policy
            with self.assertRaises(ValueError):
                engine.validate_plan(self.fx.repo, self.plan, self.fx.config, runnable=True)

    def test_existing(self):
        r = self.execute()
        self.assertEqual(r["status"], "accepted", r.get("investigations"))
        self.assertEqual(r["metrics"]["reported_usage"]["input_tokens"], 30)
        self.assertNotEqual(r["candidate_sha"], r["investigations"][0]["sha"])
        self.assertEqual(r["candidate_sha"], r["quality_evidence"]["sha"])
        self.assertNotIn("missing branch", str(r))
        from awo import git
        from awo.project_memory import ProjectMemory
        import json
        case = r["investigations"][0]
        tree = git.output(self.fx.repo, "rev-parse", case["sha"] + "^{tree}")
        self.assertEqual(case["candidate_tree"], tree)
        with ProjectMemory(self.fx.repo).connect() as db:
            row = db.execute("SELECT body FROM records WHERE kind='cto-assigned'").fetchone()
            self.assertEqual(json.loads(row[0])["candidate_tree"], tree)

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
        self.assertEqual(r["staff_request"]["rejected_by"], "staff-qa")

        self.assertEqual(r["staff_request"]["reason"], "invalid_verdict")

    def test_reassign_after_trial_veto(self):
        r = self.execute("HR", reject="trial")
        self.assertEqual(r["staff_request"]["gap"], "weak_result")
        self.assertEqual(r["tasks"]["cto-fix-1"]["seat"], "EMP-009")
        self.assertEqual(r["status"], "accepted")

    def test_repeated_strategy(self):
        r = self.execute(repeat=True)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["investigations"][-1]["reason"], "strategy_repeated")

    def test_final_review_failure_preserves_unaccepted_candidate(self):
        from awo import git
        from unittest.mock import patch
        from awo import council
        original = council.consult

        def consult(*args):
            result = original(*args)
            return {"decision": "approve", "comment": "private"} if args[4] == "final-cto" else result

        with patch.object(council, "consult", consult):
            r = self.execute()
        case = r["investigations"][-1]
        self.assertEqual(r["status"], "failed")
        self.assertEqual(case["qa_review"], "approve")
        self.assertEqual(case["final_cto_review"], "invalid")
        self.assertEqual(len(case["review_events"]), 3)
        self.assertEqual(len(r["consultations"]), 5)
        self.assertEqual(case["snapshot"], "saved")
        self.assertEqual(git.output(self.fx.repo, "rev-parse", case["candidate_ref"]), r["candidate_sha"])
        files = list((self.fx.repo / ".awo/recovery/repair").glob("*.json"))
        self.assertEqual(len(files), 4)
        self.assertNotIn("private", "".join(f.read_text() for f in files))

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
        for changes in (dict(calls=15), dict(repairs=5), dict(rounds=4), dict(staffing=True), dict(other=0)):
            self.plan["quality_gate"]["cto_recovery"] = changes
            with self.assertRaises(ValueError):
                engine.validate_plan(self.fx.repo, self.plan, self.fx.config, runnable=True)
