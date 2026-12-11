import pytest

from always_on_agents.release_radar_agent import radar


def brief_for_release(tmp_path, monkeypatch, *, version="2.31.0", title="", notes=""):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("requests==2.31.0\n", encoding="utf-8")
    release = {
        "tag_name": f"v{version}",
        "name": title or f"Requests {version}",
        "body": notes,
        "html_url": f"https://github.com/psf/requests/releases/tag/v{version}",
        "published_at": "2026-12-06T12:00:00Z",
        "draft": False,
        "prerelease": False,
    }
    fetched = []

    def fetch(repository):
        fetched.append(repository)
        return [release]

    monkeypatch.setattr(radar, "fetch_github_releases", fetch)
    result = radar.run_release_radar(manifest_path=manifest, live=True)
    assert fetched == ["psf/requests"]
    return result


@pytest.mark.parametrize(
    ("title", "notes"),
    [
        ("Requests 2.31.0", "This release was yanked after a packaging failure."),
        ("Requests 2.31.0", "This release has been yanked after a packaging failure."),
        ("Withdrawn release", "Use a replacement release."),
        ("Requests 2.31.0 — withdrawn", "Use a replacement release."),
        ("Requests 2.31.0 — yanked", "Use a replacement release."),
        ("Requests 2.31.0", "Do not use this release."),
    ],
)
def test_current_version_withdrawal_reaches_the_complete_brief(
    tmp_path, monkeypatch, title, notes
):
    result = brief_for_release(tmp_path, monkeypatch, title=title, notes=notes)

    assert len(result["releases"]) == 1
    release = result["releases"][0]
    assert release["current_version"] == release["release_version"] == "2.31.0"
    assert release["version_delta"] == "same"
    assert "yanked release" in release["reasons"]
    assert "Avoid the affected requests release" in result["text"]
    assert "Avoid the affected requests release" in result["html"]


@pytest.mark.parametrize(
    "notes", ["Security fix.", "Breaking change.", "Deprecated the old client."]
)
def test_current_version_without_withdrawal_stays_filtered(tmp_path, monkeypatch, notes):
    assert brief_for_release(tmp_path, monkeypatch, notes=notes)["releases"] == []


def test_older_withdrawn_version_stays_filtered(tmp_path, monkeypatch):
    result = brief_for_release(
        tmp_path, monkeypatch, version="2.30.0", notes="This release was yanked."
    )
    assert result["releases"] == []


def test_security_guidance_keeps_its_existing_precedence(tmp_path, monkeypatch):
    result = brief_for_release(
        tmp_path,
        monkeypatch,
        version="2.32.0",
        notes="Security fix. Breaking change. This release was yanked.",
    )

    release = result["releases"][0]
    assert {"yanked release", "security fix", "breaking change"} <= set(release["reasons"])
    assert release["why_you_care"].startswith("requests fixes a security risk")
    assert "patch promptly" in result["text"]


def test_security_replacement_is_not_reported_as_a_release_to_avoid(tmp_path, monkeypatch):
    result = brief_for_release(
        tmp_path,
        monkeypatch,
        version="2.32.0",
        notes=(
            "Security fix for CVE-2024-35195. Replaces 2.31.0.post1, "
            "which was yanked after a packaging error."
        ),
    )

    assert len(result["releases"]) == 1
    assert result["releases"][0]["why_you_care"].startswith("requests fixes a security risk")
    assert "patch promptly" in result["text"]
    assert "Avoid the affected requests release" not in result["html"]


def test_current_version_reference_to_an_earlier_yank_stays_filtered(tmp_path, monkeypatch):
    result = brief_for_release(
        tmp_path,
        monkeypatch,
        notes="Fixes the import regression in 2.30.1, which was yanked.",
    )

    assert result["releases"] == []
    assert "Avoid the affected requests release" not in result["text"]
    assert "Avoid the affected requests release" not in result["html"]
