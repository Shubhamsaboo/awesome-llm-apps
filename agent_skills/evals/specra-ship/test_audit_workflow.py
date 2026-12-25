#!/usr/bin/env python3
"""Offline deterministic eval tests for specra-ship (Python 3.11+ stdlib + git only)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "specra-ship"
    / "scripts"
    / "audit_workflow.py"
)


def run_audit(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def init_git_repo(repo: Path, commit: bool = True) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "specra-eval@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Specra Eval"], cwd=repo, check=True, capture_output=True)
    if commit:
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src" / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        (repo / "src" / "billing.py").write_text("def charge():\n    return 10\n", encoding="utf-8")
        (repo / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "chore: baseline repo"], cwd=repo, check=True, capture_output=True)


class TestPlanValidation(unittest.TestCase):
    def test_valid_plan_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "# Plan\n\n"
                "## Objective\nAdd user token validation.\n\n"
                "## Target Files\n- `src/auth.py`\n- `tests/test_auth.py`\n\n"
                "## Tasks\n- [ ] Add token expiry check\n\n"
                "## Verification\nRun `python -m unittest`\n\n"
                "## Acceptance Criteria\nAll auth tests pass.\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_missing_plan_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_audit("--plan", str(Path(tmp) / "NONEXISTENT.md"))
            self.assertEqual(res.returncode, 1)

    def test_missing_required_section_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "## Objective\nFix bug.\n\n"
                "## Target Files\n- `app.py`\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 1)
            self.assertIn("Tasks", res.stdout + res.stderr)

    def test_placeholder_rejected_with_line_number(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "## Objective\nFix parser.\n\n"
                "## Target Files\n- `parser.py`\n\n"
                "## Tasks\n- [ ] TBD\n\n"
                "## Verification\nRun tests\n\n"
                "## Acceptance Criteria\nTests pass\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 1)
            output = res.stdout + res.stderr
            self.assertIn("Line 8", output)
            self.assertIn("TBD", output)


class TestScopeCheck(unittest.TestCase):
    def _write_plan(self, directory: Path) -> Path:
        plan = directory / "PLAN.md"
        plan.write_text(
            "## Objective\nUpdate module.\n\n"
            "## Target Files\n- `src/app.py` — main logic\n\n"
            "## Tasks\n- [ ] Update app\n\n"
            "## Verification\nRun tests\n\n"
            "## Acceptance Criteria\nClean diff\n",
            encoding="utf-8",
        )
        return plan

    def test_clean_scope_passes_and_allows_plan_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,PLAN.md",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_scope_drift_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,src/unrelated.py",
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("src/unrelated.py", res.stdout + res.stderr)

    def test_allow_tests_permits_test_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,tests/test_app.py",
                "--allow-tests",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_scope_check_supports_globs_directory_prefixes_and_windows_slashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "## Objective\nUpdate auth.\n\n"
                "## Target Files\n- `src/auth/*.py`\n- `tests/`\n\n"
                "## Tasks\n- [ ] Update\n\n"
                "## Verification\nTest\n\n"
                "## Acceptance Criteria\nPass\n",
                encoding="utf-8",
            )
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                r"src\auth\jwt.py,tests\unit\test_jwt.py",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_scope_check_detects_untracked_files_in_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "PLAN.md").write_text(
                "## Objective\nUpdate app.\n\n"
                "## Target Files\n- `src/app.py`\n\n"
                "## Tasks\n- [ ] Edit\n\n"
                "## Verification\nTest\n\n"
                "## Acceptance Criteria\nDone\n",
                encoding="utf-8",
            )
            (repo / "sneaky_new.py").write_text("z = 9\n", encoding="utf-8")
            res = run_audit("--scope-check", "--plan", "PLAN.md", cwd=repo)
            self.assertEqual(res.returncode, 1)
            self.assertIn("sneaky_new.py", res.stdout + res.stderr)


class TestPreShip(unittest.TestCase):
    def test_secret_detected_in_test_file_fails(self) -> None:
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        diff = (
            "diff --git a/tests/test_auth.py b/tests/test_auth.py\n"
            "+++ b/tests/test_auth.py\n"
            f'+API_KEY = "{fake_aws}"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            diff_file = Path(tmp) / "changes.diff"
            diff_file.write_text(diff, encoding="utf-8")
            res = run_audit("--pre-ship", "--diff-file", str(diff_file))
            self.assertEqual(res.returncode, 1)
            self.assertIn("Secret", res.stdout + res.stderr)

    def test_allow_secret_pragma_skips_false_positive(self) -> None:
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        diff = (
            "diff --git a/tests/test_auth.py b/tests/test_auth.py\n"
            "+++ b/tests/test_auth.py\n"
            f'+API_KEY = "{fake_aws}"  # audit: allow-secret\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            diff_file = Path(tmp) / "changes.diff"
            diff_file.write_text(diff, encoding="utf-8")
            res = run_audit("--pre-ship", "--diff-file", str(diff_file))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_print_skipped_in_tests_but_flagged_in_prod_strict(self) -> None:
        diff_test = (
            "diff --git a/tests/test_app.py b/tests/test_app.py\n"
            "+++ b/tests/test_app.py\n"
            '+print("debug output")\n'
        )
        diff_prod = (
            "diff --git a/src/app.py b/src/app.py\n"
            "+++ b/src/app.py\n"
            '+print("debug output")\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            test_diff = Path(tmp) / "test.diff"
            test_diff.write_text(diff_test, encoding="utf-8")
            res_test = run_audit("--pre-ship", "--diff-file", str(test_diff), "--strict")
            self.assertEqual(res_test.returncode, 0, res_test.stdout + res_test.stderr)

            prod_diff = Path(tmp) / "prod.diff"
            prod_diff.write_text(diff_prod, encoding="utf-8")
            res_warn = run_audit("--pre-ship", "--diff-file", str(prod_diff))
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout + res_warn.stderr)
            self.assertIn("print(", res_warn.stdout + res_warn.stderr)

            res_strict = run_audit("--pre-ship", "--diff-file", str(prod_diff), "--strict")
            self.assertEqual(res_strict.returncode, 1)

    def test_pre_ship_outside_git_repo_fails_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_audit("--pre-ship", cwd=Path(tmp))
            self.assertEqual(res.returncode, 1)
            self.assertIn("git", (res.stdout + res.stderr).lower())

    def test_pre_ship_shannon_entropy_detects_high_entropy_secret_and_respects_allowlist(self) -> None:
        # Assemble at runtime so static secret scanners do not flag a literal fixture.
        high_ent = "".join(chr(65 + i) for i in range(26))
        diff = (
            "diff --git a/src/config.py b/src/config.py\n"
            "+++ b/src/config.py\n"
            f'+service_secret = "{high_ent}"\n'
        )
        diff_allowed = (
            "diff --git a/src/config.py b/src/config.py\n"
            "+++ b/src/config.py\n"
            f'+service_secret = "{high_ent}"  # audit: allow-secret\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "s.diff"
            f1.write_text(diff, encoding="utf-8")
            res1 = run_audit("--pre-ship", "--diff-file", str(f1))
            self.assertEqual(res1.returncode, 1)
            self.assertIn("High-entropy", res1.stdout + res1.stderr)

            f2 = Path(tmp) / "ok.diff"
            f2.write_text(diff_allowed, encoding="utf-8")
            res2 = run_audit("--pre-ship", "--diff-file", str(f2))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_pre_ship_blocks_env_file_but_allows_env_example(self) -> None:
        diff_env = (
            "diff --git a/.env b/.env\n"
            "+++ b/.env\n"
            "+PORT=8080\n"
        )
        diff_example = (
            "diff --git a/.env.example b/.env.example\n"
            "+++ b/.env.example\n"
            "+PORT=8080\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "env.diff"
            f1.write_text(diff_env, encoding="utf-8")
            res1 = run_audit("--pre-ship", "--diff-file", str(f1))
            self.assertEqual(res1.returncode, 1)
            self.assertIn(".env", res1.stdout + res1.stderr)

            f2 = Path(tmp) / "ex.diff"
            f2.write_text(diff_example, encoding="utf-8")
            res2 = run_audit("--pre-ship", "--diff-file", str(f2))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_pre_ship_ignores_hashes_uuids_placeholders_and_opt_out(self) -> None:
        opt_out_val = "".join(chr(65 + i) for i in range(26))
        diff = (
            "diff --git a/src/lock.py b/src/lock.py\n"
            "+++ b/src/lock.py\n"
            '+integrity = "sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU="\n'
            '+checksum = "sha512:cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce"\n'
            '+commit_sha = "aefb9e2dd0939e92a4585ddd2a2793f9962d0883"\n'
            '+request_id = "550e8400-e29b-41d4-a716-446655440000"\n'
            '+api_key = "your_api_key_here_changeme_placeholder"\n'
            '+token = "00000000000000000000000000000000"\n'
            f'+client_secret = "{opt_out_val}"  # specra:ignore-secret\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            df = Path(tmp) / "fp.diff"
            df.write_text(diff, encoding="utf-8")
            res = run_audit("--pre-ship", "--diff-file", str(df))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class TestHooksCleanupAndConfig(unittest.TestCase):
    def test_install_and_uninstall_git_hook_preserves_existing_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            hook_path = repo / ".git" / "hooks" / "pre-commit"
            hook_path.parent.mkdir(parents=True, exist_ok=True)
            hook_path.write_text("#!/usr/bin/env sh\necho 'user hook'\n", encoding="utf-8")

            r_inst = run_audit("--install-git-hook", cwd=repo)
            self.assertEqual(r_inst.returncode, 0, r_inst.stdout + r_inst.stderr)
            content = hook_path.read_text(encoding="utf-8")
            self.assertIn("echo 'user hook'", content)
            self.assertIn("# >>> SPECRA-PRE-COMMIT-START >>>", content)
            self.assertIn("# <<< SPECRA-PRE-COMMIT-END <<<", content)
            self.assertIn("--pre-ship", content)

            r_reinst = run_audit("--install-git-hook", cwd=repo)
            self.assertEqual(r_reinst.returncode, 0, r_reinst.stdout + r_reinst.stderr)
            self.assertEqual(
                hook_path.read_text(encoding="utf-8").count("# >>> SPECRA-PRE-COMMIT-START >>>"),
                1,
            )

            r_uninst = run_audit("--uninstall-git-hook", cwd=repo)
            self.assertEqual(r_uninst.returncode, 0, r_uninst.stdout + r_uninst.stderr)
            self.assertTrue(hook_path.is_file())
            after = hook_path.read_text(encoding="utf-8")
            self.assertIn("echo 'user hook'", after)
            self.assertNotIn("SPECRA-PRE-COMMIT-START", after)

    def test_scope_ignores_dot_specra_and_cleanup_removes_only_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / ".specra" / "debug").mkdir(parents=True)
            (repo / ".specra" / "PLAN.md").write_text(
                "## Objective\nUpdate app.\n\n## Target Files\n- `src/app.py`\n\n## Tasks\n- [ ] Edit\n\n## Verification\nTest\n\n## Acceptance Criteria\nDone\n",
                encoding="utf-8",
            )
            (repo / ".specra" / "HANDOFF.md").write_text("# Handoff\n", encoding="utf-8")
            (repo / ".specra" / "debug" / "active-bug.md").write_text("# Debug\n", encoding="utf-8")
            (repo / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")

            r_scope = run_audit("--scope-check", cwd=repo)
            self.assertEqual(r_scope.returncode, 0, r_scope.stdout + r_scope.stderr)

            r_dry = run_audit("--cleanup", "--dry-run", cwd=repo)
            self.assertEqual(r_dry.returncode, 0, r_dry.stdout + r_dry.stderr)
            self.assertTrue((repo / ".specra" / "PLAN.md").is_file())

            r_clean = run_audit("--cleanup", cwd=repo)
            self.assertEqual(r_clean.returncode, 0, r_clean.stdout + r_clean.stderr)
            self.assertFalse((repo / ".specra" / "PLAN.md").exists())
            self.assertFalse((repo / ".specra" / "HANDOFF.md").exists())
            self.assertTrue((repo / "src" / "app.py").is_file())

    def test_init_creates_config_auto_detects_python_updates_gitignore_and_respects_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            (repo / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

            r_init = run_audit("--init", "--install-git-hook", cwd=repo)
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            cfg_path = repo / ".specra" / "config.json"
            self.assertTrue(cfg_path.is_file())
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(cfg["max_deleted_lines"], 300)
            self.assertEqual(cfg["verify_cmd"], "pytest")
            self.assertIn(".github/workflows/**", cfg["protected_paths"])
            self.assertIn("secret_allowlist_paths", cfg)
            self.assertIn("secret_allowlist_patterns", cfg)
            self.assertIn(".specra/", (repo / ".gitignore").read_text(encoding="utf-8"))
            self.assertTrue((repo / ".git" / "hooks" / "pre-commit").is_file())

            cfg["verify_cmd"] = "custom-cmd"
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
            r_no_force = run_audit("--init", cwd=repo)
            self.assertEqual(r_no_force.returncode, 0, r_no_force.stdout + r_no_force.stderr)
            self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8"))["verify_cmd"], "custom-cmd")
            self.assertEqual((repo / ".gitignore").read_text(encoding="utf-8").count(".specra/"), 1)

            r_force = run_audit("--init", "--force", cwd=repo)
            self.assertEqual(r_force.returncode, 0, r_force.stdout + r_force.stderr)
            self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8"))["verify_cmd"], "pytest")

            bad_cfg = repo / "bad.json"
            bad_cfg.write_text("{not valid json", encoding="utf-8")
            r_bad = run_audit("--pre-ship", "--config", str(bad_cfg), cwd=repo)
            self.assertEqual(r_bad.returncode, 1)

    def test_protected_paths_and_blast_radius_block_and_allow_bypasses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "big.py").write_text("\n".join(f"line_{i} = {i}" for i in range(12)) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "big.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "add big.py"], cwd=repo, check=True, capture_output=True)

            (repo / ".specra").mkdir()
            (repo / ".specra" / "config.json").write_text(
                json.dumps({"protected_paths": ["Dockerfile*"], "max_deleted_lines": 5, "verify_cmd": "", "verify_timeout": 60}),
                encoding="utf-8",
            )

            (repo / "Dockerfile").write_text("FROM python:3.13\n", encoding="utf-8")
            r_prot = run_audit("--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_prot.returncode, 1)
            self.assertIn("[FAIL] Protected Path Modified:", r_prot.stdout)

            r_prot_ok = run_audit("--pre-ship", "--allow-protected", cwd=repo)
            self.assertEqual(r_prot_ok.returncode, 0, r_prot_ok.stdout + r_prot_ok.stderr)

            (repo / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
            (repo / "big.py").write_text("line_0 = 0\n", encoding="utf-8")
            r_blast = run_audit("--pre-ship", cwd=repo)
            self.assertEqual(r_blast.returncode, 1)
            self.assertIn("[FAIL] Blast-Radius Exceeded:", r_blast.stdout + r_blast.stderr)

            r_blast_ok = run_audit("--pre-ship", "--allow-blast-radius", cwd=repo)
            self.assertEqual(r_blast_ok.returncode, 0, r_blast_ok.stdout + r_blast_ok.stderr)

    def test_verify_cmd_passes_blocks_on_failure_and_supports_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)

            ok_cmd = f'"{sys.executable}" -c "print(\'tests ok\')"'
            fail_cmd = f'"{sys.executable}" -c "import sys; print(\'boom\'); sys.exit(1)"'

            r_ok = run_audit("--pre-ship", "--verify-cmd", ok_cmd, cwd=repo)
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)
            self.assertIn("[PASS] Verification command succeeded", r_ok.stdout)

            r_fail = run_audit("--pre-ship", "--verify-cmd", fail_cmd, cwd=repo)
            self.assertEqual(r_fail.returncode, 1)
            self.assertIn("boom", r_fail.stdout + r_fail.stderr)

            r_skip = run_audit("--pre-ship", "--verify-cmd", fail_cmd, "--skip-verify-cmd", cwd=repo)
            self.assertEqual(r_skip.returncode, 0, r_skip.stdout + r_skip.stderr)


class TestV18IntegrationAndEdgeCases(unittest.TestCase):
    def test_all_mode_json_contract_and_next_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "PLAN.md").write_text(
                "## Objective\nUpdate app.\n\n"
                "## Target Files\n- `src/app.py`\n\n"
                "## Tasks\n- [ ] Edit\n\n"
                "## Verification\nTest\n\n"
                "## Acceptance Criteria\nDone\n",
                encoding="utf-8",
            )
            (repo / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
            res = run_audit("--all", "--plan", "PLAN.md", "--format", "json", cwd=repo)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            payload = json.loads(res.stdout)
            self.assertEqual(payload["skill"], "specra-ship")
            self.assertEqual(payload["status"], "pass")
            self.assertEqual(payload["exit_code"], 0)
            self.assertIn("plan", payload["checks"])
            self.assertIn("scope_check", payload["checks"])
            self.assertIn("pre_ship", payload["checks"])
            self.assertEqual(payload["errors"], [])

            bad_plan = repo / "BAD.md"
            bad_plan.write_text("## Objective\nFix.\n", encoding="utf-8")
            r_text = run_audit("--plan", str(bad_plan), cwd=repo)
            self.assertEqual(r_text.returncode, 1)
            self.assertIn("Next Action:", r_text.stdout + r_text.stderr)

            r_json = run_audit("--plan", str(bad_plan), "--json", cwd=repo)
            self.assertEqual(r_json.returncode, 1)
            bad_payload = json.loads(r_json.stdout)
            self.assertEqual(bad_payload["skill"], "specra-ship")
            self.assertEqual(bad_payload["status"], "fail")
            self.assertEqual(bad_payload["exit_code"], 1)
            self.assertTrue(bad_payload["next_action"])

    def test_secret_allowlist_auditability_and_protected_path_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "pyproject.toml").write_text("[project]\nname='e2e'\n", encoding="utf-8")
            self.assertEqual(run_audit("--init", cwd=repo).returncode, 0)
            subprocess.run(["git", "add", "pyproject.toml", ".gitignore"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: baseline config files"], cwd=repo, check=True, capture_output=True)

            cfg_path = repo / ".specra" / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["verify_cmd"] = f'"{sys.executable}" -c "import sys; sys.exit(0)"'
            cfg["secret_allowlist_paths"] = ["fixtures/**"]
            cfg["secret_allowlist_patterns"] = ["ALLOWLISTED_DEMO_TOKEN_[0-9]{16}"]
            cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            (repo / "PLAN.md").write_text(
                "# Plan\n\n"
                "## Objective\nUpdate app return value.\n\n"
                "## Target Files\n- `src/app.py`\n- `fixtures/sample.py`\n\n"
                "## Tasks\n- [ ] Update run()\n\n"
                "## Verification\nRun verify_cmd\n\n"
                "## Acceptance Criteria\nClean pass\n",
                encoding="utf-8",
            )

            # Scope drift fails
            (repo / "src" / "billing.py").write_text("def charge():\n    return 99\n", encoding="utf-8")
            r_drift = run_audit("--scope-check", "--json", cwd=repo)
            self.assertEqual(r_drift.returncode, 1)
            self.assertIn("src/billing.py", "\n".join(json.loads(r_drift.stdout)["errors"]))
            subprocess.run(["git", "checkout", "--", "src/billing.py"], cwd=repo, check=True)

            # Secret suppression across inline pragma, path allowlist, and pattern allowlist
            fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
            (repo / "fixtures").mkdir()
            (repo / "fixtures" / "sample.py").write_text(f'FIXTURE = "{fake_aws}"\n', encoding="utf-8")
            (repo / "src" / "app.py").write_text(
                f'INLINE = "{fake_aws}"  # specra:ignore-secret\n'
                'DEMO_TOKEN = "ALLOWLISTED_DEMO_TOKEN_1234567890123456"\n'
                "def run():\n    return 2\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "fixtures/sample.py"], cwd=repo, check=True)
            r_sup = run_audit("--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_sup.returncode, 0, r_sup.stdout + r_sup.stderr)
            p_sup = json.loads(r_sup.stdout)
            self.assertEqual(p_sup["suppressed_secrets"], 3)
            self.assertEqual(p_sup["checks"]["pre_ship"]["suppressed_secrets"], 3)

            # secret_allowlist_paths does NOT weaken protected_paths
            (repo / "Dockerfile").write_text("FROM python:3.13\n", encoding="utf-8")
            r_prot = run_audit("--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_prot.returncode, 1)
            self.assertIn("Protected Path Modified", "\n".join(json.loads(r_prot.stdout)["errors"]))
            subprocess.run(["git", "checkout", "--", "Dockerfile"], cwd=repo, check=True)

            # Full --all pass
            r_all = run_audit("--all", "--json", cwd=repo)
            self.assertEqual(r_all.returncode, 0, r_all.stdout + r_all.stderr)
            self.assertEqual(json.loads(r_all.stdout)["status"], "pass")

    def test_unborn_repo_nested_subdir_and_unicode_spaced_filenames(self) -> None:
        # Unborn repository (0 commits)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo, commit=False)
            (repo / "hello.py").write_text("x = 1\n", encoding="utf-8")
            r_ship = run_audit("--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_ship.returncode, 0, r_ship.stdout + r_ship.stderr)

        # Nested subdirectory + spaces, parentheses, and Unicode in filename
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            weird_dir = repo / "src" / "auth (v2)"
            weird_dir.mkdir(parents=True)
            weird_file = weird_dir / "tökën file.py"
            weird_file.write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "add spaced unicode file"], cwd=repo, check=True, capture_output=True)

            self.assertEqual(run_audit("--init", cwd=repo).returncode, 0)
            subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: track gitignore"], cwd=repo, check=True, capture_output=True)
            (repo / ".specra" / "PLAN.md").write_text(
                "## Objective\nUpdate unicode file.\n\n"
                "## Target Files\n- `src/auth (v2)/tökën file.py`\n\n"
                "## Tasks\n- [ ] Update VALUE\n\n"
                "## Verification\nRun diff\n\n"
                "## Acceptance Criteria\nPass\n",
                encoding="utf-8",
            )
            weird_file.write_text("VALUE = 2\n", encoding="utf-8")

            r_sub = run_audit("--all", "--json", cwd=weird_dir)
            self.assertEqual(r_sub.returncode, 0, r_sub.stdout + r_sub.stderr)
            self.assertEqual(json.loads(r_sub.stdout)["status"], "pass")


if __name__ == "__main__":
    unittest.main()
