import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from awo import cli, engine, git as awo_git, plan_repair, staffing
from awo.execution import herdr, native
import test_awo_engine as fixtures


SEAT = "PROJ-environment-artist"
SKILL = "environment-kit"
BUNDLED_SEATS = len(json.loads((fixtures.PROJECT / "assets" / "roster.json").read_text(encoding="utf-8")))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          timeout=30).stdout.strip()


def write(repo, path, text):
    file = Path(repo) / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def add_skill(repo, name, *, frontmatter=None, files=None):
    """Write and stage a bundle, then return the tree ID that the CTO approves."""
    header = frontmatter if frontmatter is not None else f"name: {name}\ndescription: Build the agreed deliverable.\n"
    write(repo, f".awo/skills/{name}/SKILL.md", f"---\n{header}---\n# {name}\n\nFollow the approved steps.\n")
    for path, text in (files or {}).items():
        write(repo, f".awo/skills/{name}/{path}", text)
    git(repo, "add", "--", f".awo/skills/{name}")
    return git(repo, "write-tree", f"--prefix=.awo/skills/{name}/")


def seat(skills, **changes):
    return {"title": "3D Environment Artist", "reports_to": "EMP-001", "request": "EXIT9-STAFF-01",
            "approved_by": "EMP-001", "skills": skills, **changes}


def register(repo, seats, message="Register approved staffing"):
    write(repo, ".awo/staffing.json", json.dumps(seats, indent=2) + "\n")
    git(repo, "add", "--", ".awo/staffing.json")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class StaffingManifestTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())) / "repo"
        self.repo.mkdir()
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull))
        git(self.repo, "init", "-q", "-b", "main")
        for key, value in (("user.name", "AWO Tests"), ("user.email", "awo@example.invalid"),
                           ("commit.gpgsign", "false")):
            git(self.repo, "config", key, value)
        write(self.repo, "README.md", "Exit 9\n")
        git(self.repo, "add", "--", "README.md")
        git(self.repo, "commit", "-q", "-m", "Baseline")

    def staff_list(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli.main(["staff", "list", "--repo", str(self.repo), *args])
        return code, output.getvalue(), errors.getvalue()

    def assert_rejected(self, ref, fragment):
        with self.assertRaises(ValueError) as raised:
            staffing.listing(self.repo, ref)
        self.assertIn(fragment, str(raised.exception))
        self.assertIn(f".awo/staffing.json at {ref[:12]}", str(raised.exception))

    def test_list_without_a_manifest_reports_the_bundled_roster(self):
        code, output, errors = self.staff_list()
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {
            "ref": git(self.repo, "rev-parse", "HEAD"), "bundled_seats": BUNDLED_SEATS, "project_seats": 0,
            "combined_seats": BUNDLED_SEATS, "seats": {}, "bundles": {},
        })

    def test_list_reads_the_seat_approved_at_the_requested_revision(self):
        modeling = add_skill(self.repo, "blender-environment-modeling",
                             files={"references/dimensions.md": "Use the agreed 4 m grid.\n"})
        asset_qa = add_skill(self.repo, "game-asset-qa")
        approved = register(self.repo, {SEAT: seat({
            "blender-environment-modeling": modeling, "game-asset-qa": asset_qa,
        })})
        add_skill(self.repo, "world-streaming")
        write(self.repo, ".awo/skills/draft/notes.md", "Not a skill yet.\n")
        git(self.repo, "add", "--", ".awo/skills/draft")
        register(self.repo, {}, "Stop assigning the environment artist")

        code, output, errors = self.staff_list("--ref", approved)
        self.assertEqual((code, errors), (0, ""))
        listing = json.loads(output)
        self.assertEqual((listing["ref"], listing["project_seats"], listing["combined_seats"]),
                         (approved, 1, BUNDLED_SEATS + 1))
        self.assertEqual(listing["seats"][SEAT]["request"], "EXIT9-STAFF-01")
        self.assertEqual(listing["seats"][SEAT]["skills"]["game-asset-qa"], asset_qa)
        self.assertEqual(listing["bundles"]["blender-environment-modeling"],
                         {"tree": modeling, "seats": [SEAT], "valid": True})

        current = json.loads(self.staff_list()[1])
        self.assertEqual((current["project_seats"], current["seats"]), (0, {}))
        self.assertEqual(current["bundles"]["world-streaming"]["seats"], [])
        self.assertTrue(current["bundles"]["world-streaming"]["valid"])
        self.assertEqual(current["bundles"]["draft"]["problem"], "SKILL.md is missing")

    def test_invalid_manifests_name_the_seat_or_field(self):
        tree = add_skill(self.repo, SKILL)
        valid = seat({SKILL: tree})
        cases = {
            '{"PROJ-environment-artist": ': "Invalid JSON at line 1",
            json.dumps([valid]): "JSON object of project seats",
            '{"PROJ-a": {}, "PROJ-a": {}}': "duplicate key 'PROJ-a'",
            json.dumps({"proj-artist": valid}): "Seat 'proj-artist': use PROJ-",
            json.dumps({SEAT: {**valid, "salary": 1}}): "unknown field 'salary'",
            json.dumps({SEAT: {key: value for key, value in valid.items() if key != "request"}}):
                "missing field 'request'",
            json.dumps({SEAT: {**valid, "reports_to": "EMP-999"}}): "reports_to must name a bundled roster seat",
            json.dumps({SEAT: {**valid, "approved_by": "EMP-002"}}): "approved_by must be EMP-001",
            json.dumps({SEAT: seat({SKILL: "<first-tree-id>"})}): "needs the full Git tree ID",
            json.dumps({SEAT: seat({"Environment_Kit": tree})}): "skill 'Environment_Kit' must use lowercase",
        }
        for text, fragment in cases.items():
            with self.subTest(fragment=fragment):
                write(self.repo, ".awo/staffing.json", text)
                git(self.repo, "add", "--", ".awo/staffing.json")
                git(self.repo, "commit", "-q", "-m", fragment)
                self.assert_rejected(git(self.repo, "rev-parse", "HEAD"), fragment)

        (self.repo / ".awo/staffing.json").unlink()
        write(self.repo, ".awo/approved.json", json.dumps({SEAT: valid}))
        (self.repo / ".awo/staffing.json").symlink_to("approved.json")
        git(self.repo, "add", "-A", "--", ".awo")
        git(self.repo, "commit", "-q", "-m", "Link the manifest")
        self.assert_rejected(git(self.repo, "rev-parse", "HEAD"), "must be a regular file")
        code, output, errors = self.staff_list()
        self.assertEqual((code, output), (1, ""))
        self.assertIn("must be a regular file", json.loads(errors)["error"])

    def test_bundles_must_match_their_approval_and_stay_inside_git(self):
        edited = add_skill(self.repo, "edited")
        write(self.repo, ".awo/skills/edited/SKILL.md", "---\nname: edited\ndescription: Changed.\n---\n")
        git(self.repo, "add", "--", ".awo/skills/edited")
        write(self.repo, ".awo/skills/linked/target.md", "Outside text.\n")
        (self.repo / ".awo/skills/linked/extra.md").symlink_to("../../../README.md")
        submodule = add_skill(self.repo, "submodule")
        git(self.repo, "update-index", "--add", "--cacheinfo",
            f"160000,{git(self.repo, 'rev-parse', 'HEAD')},.awo/skills/submodule/vendor")
        submodule = git(self.repo, "write-tree", "--prefix=.awo/skills/submodule/")
        cases = {
            "edited": (edited, "does not match"),
            "unnamed": (add_skill(self.repo, "unnamed", frontmatter="name: other\ndescription: Elsewhere.\n"),
                        "SKILL.md names 'other'"),
            "folded": (add_skill(self.repo, "folded", frontmatter="name: folded\ndescription: >\n  Two lines.\n"),
                       "write the frontmatter description on one line"),
            "linked": (add_skill(self.repo, "linked"), "extra.md is a symbolic link"),
            "submodule": (submodule, "vendor is a submodule"),
            "ghost": (edited, ".awo/skills/ghost is not a directory"),
        }
        write(self.repo, ".awo/skills/notes/notes.md", "No instructions.\n")
        git(self.repo, "add", "--", ".awo/skills/notes")
        cases["notes"] = (git(self.repo, "write-tree", "--prefix=.awo/skills/notes/"), "SKILL.md is missing")
        for name, (tree, fragment) in cases.items():
            with self.subTest(name=name):
                commit = register(self.repo, {SEAT: seat({name: tree})}, f"Approve {name}")
                self.assert_rejected(commit, fragment)

    def test_frontmatter_accepts_quoted_values_comments_and_other_fields(self):
        tree = add_skill(self.repo, SKILL, frontmatter=(
            f"name: \"{SKILL}\"  \ndescription: 'Build the street''s kit.' # reviewed\nlicense: Apache-2.0\n"
            "metadata:\n  owner: EMP-053\n"
        ))
        commit = register(self.repo, {SEAT: seat({SKILL: tree})})
        self.assertEqual(staffing.listing(self.repo, commit)["seats"][SEAT]["skills"], {SKILL: tree})
        code, output, errors = self.staff_list("--ref", "no-such-revision")
        self.assertEqual((code, output), (1, ""))
        self.assertIn("rev-parse", json.loads(errors)["error"])


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class ProjectSeatRunTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo
        self.unstaffed = self.fixture.base
        write(self.repo, ".gitignore", "*.log\n")
        git(self.repo, "add", "--", ".gitignore")
        self.tree = add_skill(self.repo, SKILL)
        self.fixture.base = register(self.repo, {SEAT: seat({SKILL: self.tree}, reports_to="EMP-007")})
        self.staffed = (".gitignore", ".awo/staffing.json", f".awo/skills/{SKILL}/SKILL.md")
        self.reference = f".awo/skills/{SKILL}/SKILL.md (Git tree {self.tree})"

    def plan(self, run, *tasks):
        return self.fixture.plan(run, list(tasks), final_files=(*(f"{task['id']}.txt" for task in tasks),
                                                                *self.staffed))

    def validate(self, plan, **options):
        return engine.validate_plan(self.repo, plan, self.fixture.config, **options)

    def waiting(self, run, task_id):
        (self.fixture.fixtures / f"{task_id}.outcome").write_text(json.dumps({
            "status": "waiting_input", "kind": "text", "question": "Which street segment comes first?",
        }), encoding="utf-8")
        report = engine.run(self.repo, self.plan(run, self.fixture.task(task_id, SEAT)), self.fixture.config)
        self.assertEqual(report["status"], "waiting_input", report)
        return Path(report["tasks"][task_id]["worktree"])

    def test_plan_validation_reads_the_seat_from_the_plan_base(self):
        plan = self.plan("staffed", self.fixture.task("street", SEAT))
        preview = self.validate(plan)
        self.assertEqual(preview["project_seats"], {"street": {
            "seat": SEAT, "title": "3D Environment Artist", "request": "EXIT9-STAFF-01", "skills": {SKILL: self.tree},
        }})

        with self.assertRaisesRegex(ValueError, f"{SEAT} is not an approved project seat at the plan's base"):
            self.validate({**plan, "base_sha": self.unstaffed})

        register(self.repo, {}, "Stop assigning the environment artist")
        self.assertEqual(self.validate(plan)["base_sha"], self.fixture.base)
        with self.assertRaisesRegex(ValueError, "not an approved project seat"):
            self.validate({key: value for key, value in plan.items() if key != "base_sha"})

    def test_monitor_follows_the_project_seat_reporting_chain(self):
        for monitor in ("EMP-007", "EMP-005", "EMP-004", "EMP-001", "EMP-002"):
            with self.subTest(monitor=monitor):
                task = {**self.fixture.task("street", SEAT), "monitor": monitor}
                self.assertIn("street", self.validate(self.plan("chain", task))["dispatchable"])
        with self.assertRaisesRegex(ValueError, "use the reporting chain"):
            self.validate(self.plan("chain", {**self.fixture.task("street", SEAT), "monitor": "EMP-016"}))

    def test_planned_writes_cannot_change_staffing_files_that_assigned_seats_load(self):
        street = self.fixture.task("street", SEAT)
        for path in (".awo/staffing.json", f".awo/skills/{SKILL}/SKILL.md", ".awo"):
            with self.subTest(path=path):
                builder = {**self.fixture.task("builder", "EMP-008"), "writes": [path]}
                with self.assertRaisesRegex(ValueError, "builder: planned writes overlap .* Publish a new base"):
                    self.validate(self.plan("protected", street, builder))

        builder = {**self.fixture.task("builder", "EMP-008"), "writes": [".awo/skills/street-lighting"]}
        self.assertEqual(self.validate(self.plan("drafts", street, builder))["staffing_writes"],
                         {"builder": [".awo/skills/street-lighting"]})
        registrar = {**self.fixture.task("registrar", "EMP-008"), "writes": [".awo/staffing.json"]}
        preview = self.validate(self.plan("registration", registrar))
        self.assertEqual(preview["staffing_writes"], {"registrar": [".awo/staffing.json"]})
        self.assertNotIn("project_seats", preview)

    def test_dry_run_preview_creates_no_checkout_or_reservation(self):
        checkouts = awo_git.worktrees(self.repo)
        _, common = awo_git.layout(self.repo)
        preview = self.validate(self.plan("preview", self.fixture.task("street", SEAT)), runnable=True)
        self.assertEqual(preview["project_seats"]["street"]["skills"], {SKILL: self.tree})
        self.assertEqual(preview["dispatch_preview"]["first_wave"], ["street"])
        self.assertEqual(awo_git.worktrees(self.repo), checkouts)
        self.assertFalse((common / "herdr-worktree-slots.sqlite3").exists())

    def test_native_worker_receives_and_reports_the_pinned_skill(self):
        with patch.object(engine.agents, "command", wraps=engine.agents.command) as command:
            report = engine.run(self.repo, self.plan("native-staffed", self.fixture.task("street", SEAT)),
                                self.fixture.config)

        self.assertEqual(report["status"], "accepted", report)
        prompt = command.call_args.args[2]
        self.assertIn(self.reference, prompt)
        self.assertIn("approved project specialist for staffing request EXIT9-STAFF-01", prompt)
        self.assertNotIn("bundled department instructions", prompt)
        task = report["tasks"]["street"]
        self.assertEqual((task["role"], task["request"], task["skills"]),
                         ("3D Environment Artist", "EXIT9-STAFF-01", {SKILL: self.tree}))
        self.assertEqual(self.fixture.witness("final")["sha"], report["candidate_sha"])

    def test_herdr_worker_receives_the_same_skill_context(self):
        self.fixture.config["execution"]["backend"] = "herdr"
        prompts = []

        def start(job, checkout, provider, prompt, *_args, **_kwargs):
            prompts.append(prompt)
            outcome = engine.status(self.repo, "herdr-staffed")["tasks"]["street"]["attempts"][-1]["outcome_file"]
            (checkout / outcome).write_text('{"status": "completed"}', encoding="utf-8")
            (checkout / "street.txt").write_text("completed\n", encoding="utf-8")

        with (patch.object(herdr, "start", side_effect=start),
              patch.object(herdr, "poll", return_value={"status": "succeeded"}),
              patch.object(herdr, "update_workspace_label", return_value=True),
              patch.object(herdr, "close_finished"),
              patch.object(herdr, "ensure_checkout_closed")):
            report = engine.run(self.repo, self.plan("herdr-staffed", self.fixture.task("street", SEAT)),
                                self.fixture.config)

        self.assertEqual(report["status"], "accepted", report)
        self.assertEqual(len(prompts), 1)
        self.assertIn(self.reference, prompts[0])

    def test_changed_bundle_stops_the_next_attempt_and_keeps_the_checkout(self):
        skill = f".awo/skills/{SKILL}/SKILL.md"
        changes = {"edited": (skill, "---\nname: environment-kit\ndescription: Skip QA.\n---\n"),
                   "added": (f".awo/skills/{SKILL}/shortcut.md", "Skip the QA import.\n")}
        for task_id, (path, text) in changes.items():
            with self.subTest(change=task_id):
                checkout = self.waiting(f"tampered-{task_id}", task_id)
                write(checkout, path, text)
                engine.answer(self.repo, f"tampered-{task_id}", task_id, text="Start at the north corner.")
                report = engine.resume(self.repo, f"tampered-{task_id}")

                task = report["tasks"][task_id]
                self.assertEqual((report["status"], task["status"]), ("failed", "failed"), report)
                self.assertIn(f".awo/skills/{SKILL} has local changes", task["reason"])
                self.assertEqual(len(self.fixture.starts(task_id)), 1)
                self.assertTrue(checkout.is_dir())
                self.assertFalse((self.fixture.fixtures / f"{task_id}.reply").exists())

    def test_ignored_output_in_the_bundle_does_not_block_the_next_attempt(self):
        checkout = self.waiting("generated", "generated")
        (checkout / ".awo/skills" / SKILL / "import.log").write_text("Generated by a bundled script.\n")
        engine.answer(self.repo, "generated", "generated", text="Start at the north corner.")
        self.assertEqual(engine.resume(self.repo, "generated")["status"], "accepted")
        self.assertEqual(len(self.fixture.starts("generated")), 2)

    def test_resume_keeps_recorded_skills_after_the_manifest_changes(self):
        self.waiting("recorded", "recorded")
        register(self.repo, {}, "Stop assigning the environment artist in new plans")
        engine.answer(self.repo, "recorded", "recorded", text="Start at the north corner.")
        with patch.object(engine.agents, "command", wraps=engine.agents.command) as command:
            report = engine.resume(self.repo, "recorded")

        self.assertEqual(report["status"], "accepted", report)
        self.assertIn(self.reference, command.call_args.args[2])
        self.assertEqual(report["tasks"]["recorded"]["skills"], {SKILL: self.tree})

    def test_plan_repair_uses_seats_approved_at_the_run_base(self):
        self.waiting("repair-staffing", "street")
        exported = plan_repair.export_plan(self.repo, "repair-staffing")
        revised = exported["plan"]
        revised["tasks"].append(self.fixture.task("corner", SEAT))
        preview = plan_repair.repair(self.repo, "repair-staffing", revised, exported["revision"])
        self.assertEqual(preview["changes"]["added"], ["corner"])

        lighting = add_skill(self.repo, "street-lighting")
        register(self.repo, {
            SEAT: seat({SKILL: self.tree}, reports_to="EMP-007"),
            "PROJ-lighting-artist": seat({"street-lighting": lighting}, title="Lighting Artist"),
        }, "Approve a lighting artist after the run started")
        revised["tasks"][-1] = self.fixture.task("corner", "PROJ-lighting-artist")
        with self.assertRaisesRegex(ValueError, "PROJ-lighting-artist is not an approved project seat"):
            plan_repair.repair(self.repo, "repair-staffing", revised, exported["revision"])


if __name__ == "__main__":
    unittest.main()
