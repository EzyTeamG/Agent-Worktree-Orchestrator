from pathlib import Path
import unittest
from unittest.mock import patch

from awo.provider_policy import detect_lead_provider, resolve_worker_clis, validate_providers


ROSTER = {
    "engineer": {"department": "software-engineering"},
    "qa": {"department": "quality-assurance"},
}


def worker(task_id, provider=None, *, seat="engineer", mode="worktree"):
    task = {"id": task_id, "seat": seat, "mode": mode}
    if provider is not None:
        task["provider"] = provider
    return task


class ProviderPolicyTests(unittest.TestCase):
    def test_detects_only_client_session_markers(self):
        for environ, expected in (
            ({}, None), ({"CODEX_HOME": "/config", "CLAUDECODE": "0"}, None),
            ({"CODEX_SESSION_ID": "session"}, "codex"), ({"CODEX_THREAD_ID": "thread"}, "codex"),
            ({"CLAUDECODE": "1"}, "claude"),
        ):
            with self.subTest(environ=environ):
                self.assertEqual(detect_lead_provider(environ=environ), expected)

    def test_ambiguous_markers_require_an_explicit_lead(self):
        environ = {"CODEX_SESSION_ID": "session", "CLAUDECODE": "1"}
        with self.assertRaisesRegex(ValueError, "--lead-provider"):
            detect_lead_provider(environ=environ)
        self.assertEqual(detect_lead_provider("claude", environ=environ), "claude")

    def test_explicit_lead_cannot_override_an_unambiguous_client(self):
        for environ, detected, other in (
            ({"CODEX_SESSION_ID": "session"}, "codex", "claude"),
            ({"CLAUDECODE": "1"}, "claude", "codex"),
        ):
            with self.subTest(detected=detected):
                self.assertEqual(detect_lead_provider(detected, environ=environ), detected)
                with self.assertRaisesRegex(ValueError, f"conflicts with the detected {detected} session"):
                    detect_lead_provider(other, environ=environ)
        self.assertEqual(detect_lead_provider("claude", environ={}), "claude")

    def test_unassigned_workers_follow_the_lead_or_the_terminal_default(self):
        plan = {"tasks": [worker("first"), worker("second")]}
        self.assertEqual(validate_providers(plan, ROSTER, "codex", lead_provider="claude"),
                         {"first": "claude", "second": "claude"})
        self.assertEqual(validate_providers(plan, ROSTER, "codex"), {"first": "codex", "second": "codex"})

    def test_a_known_lead_cannot_dispatch_the_other_provider_without_authorization(self):
        plan = {"tasks": [worker("other", "claude")], "allow_mixed_providers": True}
        with self.assertRaisesRegex(ValueError, "--allow-mixed-providers"):
            validate_providers(plan, ROSTER, "codex", lead_provider="codex")
        self.assertEqual(validate_providers(plan, ROSTER, "codex", lead_provider="codex", allow_mixed_providers=True),
                         {"other": "claude"})

    def test_a_terminal_accepts_one_explicit_provider_and_requires_opt_in_to_mix(self):
        tasks = [worker("first", "claude"), worker("second", "claude")]
        self.assertEqual(validate_providers({"tasks": tasks}, ROSTER, "codex"), {"first": "claude", "second": "claude"})

        tasks[1]["provider"] = "codex"
        with self.assertRaisesRegex(ValueError, "--allow-mixed-providers"):
            validate_providers({"tasks": tasks}, ROSTER, "codex")
        self.assertEqual(validate_providers({"tasks": tasks}, ROSTER, "codex", allow_mixed_providers=True),
                         {"first": "claude", "second": "codex"})

    def test_deterministic_qa_and_pane_records_do_not_make_a_run_mixed(self):
        plan = {"tasks": [worker("implementation"), worker("qa", "claude", seat="qa"),
                          worker("coordinate", "claude", mode="pane")]}
        self.assertEqual(validate_providers(plan, ROSTER, "claude", lead_provider="codex"),
                         {"implementation": "codex", "qa": "claude", "coordinate": "claude"})

    def test_herdr_fallback_uses_canonical_clis_and_leaves_qa_to_the_runner(self):
        plan = {"tasks": [worker("first"), worker("second"), worker("qa", seat="qa")]}
        providers = {"first": "codex", "second": "codex", "qa": "codex"}
        config = {"execution": {"backend": "herdr"},
                  "agents": {"fallback_provider": "claude", "codex_bin": "/native/override"}}
        for installed, chosen in (({"codex", "claude"}, "codex"), ({"claude"}, "claude"), (set(), None)):
            with self.subTest(installed=installed), patch("awo.provider_policy.shutil.which",
                    side_effect=lambda name: f"/opt/{name}" if name in installed else None) as lookup:
                if chosen is None:
                    with self.assertRaisesRegex(ValueError, "unavailable coding CLI"):
                        resolve_worker_clis(plan, ROSTER, providers, config, Path("/project"))
                    continue
                selected, executables, fallbacks = resolve_worker_clis(plan, ROSTER, providers, config, Path("/project"))
                self.assertEqual(selected, {"first": chosen, "second": chosen, "qa": "codex"})
                self.assertEqual(executables, {})
                self.assertEqual(fallbacks, {} if chosen == "codex" else {"codex": "claude"})
                self.assertEqual([call.args[0] for call in lookup.call_args_list],
                                 ["codex"] if chosen == "codex" else ["codex", "claude"])

    def test_invalid_provider_and_nonstrict_authorization_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid: select Codex or Claude Code"):
            validate_providers({"tasks": [worker("invalid", [])]}, ROSTER, "codex")
        with self.assertRaisesRegex(ValueError, "explicit boolean"):
            validate_providers({"tasks": [worker("work")]}, ROSTER, "codex", allow_mixed_providers="yes")
