"""Regression coverage for ecosystem-specific four-component release comparison."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from always_on_agents.release_radar_agent import radar


def release(tag, title=None, notes="Security fix.", **extra):
    return {
        "tag_name": tag,
        "name": title or tag,
        "body": notes,
        "prerelease": False,
        **extra,
    }


class FourComponentVersionTests(unittest.TestCase):
    def brief(self, filename, content, repository, releases):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / filename
            manifest.write_text(content, encoding="utf-8")
            with patch.object(radar, "fetch_github_releases", return_value=releases) as fetch:
                result = radar.run_release_radar(manifest_path=manifest, live=True)
            fetch.assert_called_once_with(repository)
            self.assertEqual(result["errors"], [])
            return result

    def python_brief(self, specifier, releases):
        return self.brief("requirements.txt", f"requests{specifier}\n",
                          "psf/requests", releases)

    def npm_brief(self, specifier, releases):
        return self.brief("package.json", json.dumps({"dependencies": {"react": specifier}}),
                          "facebook/react", releases)

    def test_numeric_python_comparison_preserves_fourth_component(self):
        for current, released, expected in (
            ("1.2.3", "1.2.3.1", "patch"),
            ("1.2.3.1", "1.2.3", "older"),
            ("1.2.3.2", "1.2.3.10", "patch"),
            ("1.2.3.10", "1.2.3.2", "older"),
            ("1.2.3", "1.2.3.0", "same"),
            ("1.2", "1.2.0.0", "same"),
            ("1.2.3.9", "1.2.4", "patch"),
            ("1.2.3.9", "1.3", "minor"),
            ("1.2.3.9", "2.0.0", "major"),
        ):
            with self.subTest(current=current, released=released):
                self.assertEqual(radar.version_delta(current, released), expected)

    def test_python_manifest_alerts_only_on_relevant_four_component_updates(self):
        brief = self.python_brief("==2.31.0.2", [
            release("v2.31.0.1"),
            release("v2.31.0.10"),
            release("v2.31.0.11", notes="Documentation corrections."),
            release("v2.31.0.2"),
        ])
        self.assertEqual(
            [(r["current_version"], r["release_version"], r["version_delta"])
             for r in brief["releases"]],
            [("2.31.0.2", "2.31.0.10", "patch")],
        )
        self.assertIn("2.31.0.10", brief["text"])
        self.assertIn("2.31.0.10", brief["html"])

    def test_python_unflagged_extended_prereleases_stay_filtered(self):
        suffixes = ("-rc.1", "rc1", "a1", ".beta2", "-preview1", ".dev0", ".post1.dev0",
                    "RC2", "-c1", "-1.dev1")
        entries = [release(f"v2.31.0.1{suffix}") for suffix in suffixes]
        entries.extend([
            release("v2.31.0.2-rc.1", prerelease=True),
            release("v2.31.0.3+build.1"),
            release("v2.31.0.4.post1"),
            release("v2.31.0.5", draft=True),
        ])
        brief = self.python_brief("==2.31.0", entries)
        self.assertCountEqual([r["release_version"] for r in brief["releases"]],
                              ["2.31.0.3", "2.31.0.4"])

    def test_npm_registry_release_tags_are_still_three_component(self):
        brief = self.npm_brief("1.2.3", [
            release("v1.2.3.4"), release("v1.2.3.4-rc.1"),
            release("v2.0.0.1"), release("react@1.2.3.4"),
            release("v1.2.4"),
        ])
        self.assertEqual([(r["current_version"], r["release_version"])
                          for r in brief["releases"]], [("1.2.3", "1.2.4")])

    def test_npm_source_ref_keeps_baseline_and_major_alert(self):
        for specifier in (
            "github:facebook/react#v18.2.0.1",
            "facebook/react#v18.2.0.1",
            "https://example.invalid/react-18.2.0.1.tgz",
            "file:../react-18.2.0.1.tgz",
        ):
            with self.subTest(specifier=specifier):
                brief = self.npm_brief(specifier, [
                    release("v18.1.0"),
                    release("v18.2.0"),
                    release("v19.0.0", notes="Routine release."),
                ])
                self.assertEqual(
                    [(r["current_version"], r["release_version"], r["version_delta"])
                     for r in brief["releases"]],
                    [("18.2.0.1", "19.0.0", "major")],
                )

    def test_npm_four_component_source_ref_retains_exact_withdrawal_only(self):
        brief = self.npm_brief("github:facebook/react#v18.2.0.1", [
            release("v18.2.0.1", title="v18.2.0.1 (withdrawn)", notes="Use a replacement."),
            release("v18.2.0.2", title="v18.2.0.2 (withdrawn)", notes="Use a replacement."),
        ])
        self.assertEqual(
            [(r["release_version"], r["version_delta"], r["reasons"])
             for r in brief["releases"]],
            [("18.2.0.1", "same", ("yanked release",))],
        )

    def test_fourth_component_withdrawals_reach_the_rendered_brief(self):
        for title, notes in (
            ("v1.2.3.1 (withdrawn)", "Use a replacement."),
            ("v1.2.3.1", "This release was withdrawn."),
            ("v1.2.3.1", "This release has been withdrawn."),
            ("v1.2.3.1", "Do not use this release."),
        ):
            with self.subTest(title=title, notes=notes):
                brief = self.python_brief("==1.2.3", [release("v1.2.3.1", title, notes)])
                self.assertEqual(len(brief["releases"]), 1)
                item = brief["releases"][0]
                self.assertEqual(item["version_delta"], "patch")
                self.assertIn("yanked release", item["reasons"])
                self.assertIn("Avoid the affected requests release", brief["text"])
                self.assertIn("Avoid the affected requests release", brief["html"])

    def test_extended_source_withdrawal_is_not_conflated_with_shorter_tag(self):
        for suffix in ("-rc.1", "-beta.2", "-alpha.1", ".dev0", "-preview.1"):
            for flagged in (False, True):
                with self.subTest(suffix=suffix, flagged=flagged):
                    selected = f"v18.2.0.1{suffix}"
                    brief = self.npm_brief(f"github:facebook/react#{selected}", [
                        release(selected, notes="This release was withdrawn.", prerelease=flagged),
                        release("v18.2.0", notes="This release was withdrawn."),
                        release("v18.2.0.2-rc.1", notes="This release was withdrawn."),
                    ])
                    self.assertEqual(
                        [(r["release_version"], r["version_delta"], r["reasons"])
                         for r in brief["releases"]],
                        [(selected[1:], "same", ("yanked release",))],
                    )

    def test_selected_flagged_python_prerelease_can_report_own_withdrawal(self):
        for suffix in ("rc1", "-rc.1", "-beta.2", ".dev0"):
            with self.subTest(suffix=suffix):
                selected = f"1.2.3.4{suffix}"
                brief = self.python_brief(f"=={selected}", [
                    release(f"v{selected}", notes="This release was withdrawn.", prerelease=True),
                    release("v1.2.3.5rc1", notes="This release was withdrawn.", prerelease=True),
                ])
                self.assertEqual(
                    [(r["release_version"], r["version_delta"], r["reasons"])
                     for r in brief["releases"]],
                    [(selected, "same", ("yanked release",))],
                )

    def test_possessive_release_reference_is_not_withdrawal(self):
        brief = self.python_brief("==1.2.3", [
            release("v1.2.3.1", notes="Do not use this release's optional helper."),
        ])
        self.assertEqual(brief["releases"], [])

    def test_exact_current_withdrawal_and_old_withdrawal(self):
        brief = self.python_brief("==1.2.3.1", [
            release("v1.2.3", notes="This release was withdrawn."),
            release("v1.2.3.1", notes="This release was withdrawn."),
            release("v1.2.3.2", notes="Documentation updates."),
        ])
        self.assertEqual(
            [(r["release_version"], r["version_delta"], r["reasons"])
             for r in brief["releases"]],
            [("1.2.3.1", "same", ("yanked release",))],
        )

    def test_replacements_and_negations_are_not_withdrawals(self):
        for title, notes in (
            ("v1.2.4 replaces withdrawn v1.2.3", "Routine release."),
            ("v1.2.4 replaces v1.2.3 which was yanked", "Routine release."),
            ("v1.2.4 is not withdrawn", "Routine release."),
            ("v1.2.3.1", "Replaces 1.2.2, which was yanked after a packaging error."),
            ("v1.2.3.1 replaces a yanked release", "Routine release."),
        ):
            with self.subTest(title=title, notes=notes):
                tag = title.split()[0]
                brief = self.python_brief("==1.2.3", [release(tag, title, notes)])
                self.assertEqual(brief["releases"], [])
                fixed = self.python_brief("==1.2.3", [release(tag, title, "Security fix. " + notes)])
                self.assertEqual(fixed["releases"][0]["reasons"], ("security fix",))

    def test_only_selected_extended_prerelease_reports_withdrawal(self):
        for suffix in ("-rc.1", "-beta.2", "-alpha.1", ".dev0", "-preview.1"):
            with self.subTest(suffix=suffix):
                tag = "v18.2.0.1" + suffix
                entries = [release(tag, notes="This release was withdrawn."),
                           release(tag + "2", notes="This release was withdrawn.")]
                brief = self.npm_brief("github:facebook/react#" + tag, entries)
                self.assertEqual([r["title"] for r in brief["releases"]], [tag])
                self.assertEqual(brief["releases"][0]["reasons"], ("yanked release",))
                self.assertEqual(self.npm_brief("github:facebook/react#v18.2.0.1", entries)["releases"], [])
        brief = self.python_brief("==1.2.3.4rc1", [
            release("v1.2.3.4rc1", notes="This release was yanked."),
            release("v1.2.3.4rc2", notes="This release was yanked."),
        ])
        self.assertEqual([r["title"] for r in brief["releases"]], ["v1.2.3.4rc1"])

    def test_epoch_and_long_numeric_releases_are_not_truncated(self):
        brief = self.python_brief("==1!1.2.3", [
            release("v1.2.3.5"), release("v1!1.2.3.1"),
        ])
        self.assertEqual([r["release_version"] for r in brief["releases"]], ["1!1.2.3.1"])
        brief = self.python_brief("==1.2.3", [
            release("v1.2.3.4.5rc1"), release("v1.2.3.4.5.dev0"), release("v1.2.3.4.5"),
        ])
        self.assertEqual([r["release_version"] for r in brief["releases"]], ["1.2.3.4.5"])

    def test_fourth_component_lower_bound_uses_numeric_order(self):
        brief = self.python_brief(">=1.2.3.2,>=1.2.3.10", [
            release("v1.2.3.9"),
            release("v1.2.3.11"),
        ])
        self.assertEqual(
            [(r["current_version"], r["release_version"], r["version_delta"])
             for r in brief["releases"]],
            [("1.2.3.10", "1.2.3.11", "patch")],
        )


if __name__ == "__main__":
    unittest.main()
