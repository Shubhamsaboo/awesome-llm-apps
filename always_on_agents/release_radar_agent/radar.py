"""Dependency manifest and GitHub release pipeline for Release Radar."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from itertools import takewhile
from pathlib import Path
from typing import Any


KNOWN_GITHUB_REPOS = {
    "anthropic": "anthropics/anthropic-sdk-python",
    "fastapi": "fastapi/fastapi",
    "google-adk": "google/adk-python",
    "langchain": "langchain-ai/langchain",
    "openai": "openai/openai-python",
    "pydantic": "pydantic/pydantic",
    "react": "facebook/react",
    "requests": "psf/requests",
    "urllib3": "urllib3/urllib3",
    "vite": "vitejs/vite",
    "zod": "colinhacks/zod",
}

KNOWN_NPM_GITHUB_REPOS = {
    "@anthropic-ai/sdk": "anthropics/anthropic-sdk-typescript",
    "langchain": "langchain-ai/langchainjs",
    "openai": "openai/openai-node",
    "react": "facebook/react",
    "vite": "vitejs/vite",
    "zod": "colinhacks/zod",
}

VERSION_PATTERN = re.compile(r"(?<!\d)((?:\d+!)?\d+(?:\.\d+)+)")
# Preserve the suffix on extended prerelease pins so we can recognize a
# withdrawal of exactly that ref without offering another prerelease.
EXTENDED_PRERELEASE = re.compile(
    r"^(?:[-_.]?(?:post|rev|r)[-_.]?\d*|-\d+)?"
    r"[-_.]?(?:alpha|beta|preview|pre|rc|dev|a|b|c)(?=[0-9_.+\-]|$)[\w.+-]*",
    re.IGNORECASE,
)
_NPM_PART = r"(0|[1-9][0-9]*|[xX*])"
# One whole npm comparator: operator, up to three components, optional prerelease.
NPM_COMPARATOR_PATTERN = re.compile(
    rf"(?<!\S)([<>]=?|~>?|[=^])?\s*v?{_NPM_PART}(?:\.{_NPM_PART}(?:\.{_NPM_PART}"
    r"(-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)?)?(?!\S)"
)
# Monorepos tag each package's release with its name, e.g. "langchain-core==1.8.5"
# in langchain-ai/langchain or "create-vite@9.4.0" in vitejs/vite.
PACKAGE_TAG_PATTERN = re.compile(r"^(@?[A-Za-z0-9_./-]+?)(?:==|@)v?\d")
NPM_ALIAS_PATTERN = re.compile(r"^npm:((?:@[a-z0-9._~-]+/)?[a-z0-9._~-]+)(@|$)", re.IGNORECASE)
GITHUB_PATTERN = re.compile(
    r"(?:github\.com/|github:)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.IGNORECASE
)


@dataclass(frozen=True)
class Dependency:
    name: str
    current_version: str | None
    github_repo: str | None
    manifest: str
    target_package: str | None = None


@dataclass(frozen=True)
class ReleaseCandidate:
    dependency: str
    github_repo: str
    current_version: str | None
    release_version: str
    version_delta: str
    title: str
    notes: str
    release_url: str
    published_at: str
    prerelease: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _extract_version(specifier: str) -> str | None:
    match = VERSION_PATTERN.search(specifier)
    if not match:
        return None
    version = match.group(1)
    if version.count(".") > 2:
        suffix = EXTENDED_PRERELEASE.match(specifier[match.end():])
        if suffix:
            return version + suffix.group()
    return version


def _release_version(
    tag_name: str, *, is_npm: bool, current_version: str | None
) -> str | None:
    version = _extract_version(tag_name)
    if not version or version == current_version:
        return version
    # Git/URL refs may select non-registry tags. Only the exact selected
    # ref above can report its own withdrawal.
    if version.count(".") > 2 and (is_npm or not VERSION_PATTERN.fullmatch(version)):
        return None
    return version


def _requirement_version(specifier: str) -> str | None:
    """Use a pin or the strongest lower bound as a comparison baseline."""
    lower_bounds = []
    for clause in specifier.strip(" ()").split(","):
        clause = clause.strip()
        if not clause.startswith(("==", ">", "~=")):
            continue
        version = _extract_version(clause)
        if not version:
            # PEP 440 compares a bare major like 2 as 2.0.0.
            major = re.fullmatch(r"(==|>=?)\s*[vV]?([0-9]+)(\.\*)?", clause)
            if not major or (major[3] and major[1] != "=="):
                continue
            version = f"{major[2]}.0.0"
        if clause.startswith("==") and not clause.endswith(".*"):
            return version
        lower_bounds.append(version)
    # Keep the most explicit spelling when two lower bounds compare equal.
    return max(lower_bounds, key=lambda v: (_version_tuple(v), len(v)), default=None)


def _npm_lower_bound(comparator_set: str) -> list[int] | None:
    """Return the strongest lower bound, or None if the set is unbounded or invalid."""
    text = " ".join(comparator_set.split())
    lower, hyphen, upper = text.partition(" - ")
    if hyphen:
        ends = [NPM_COMPARATOR_PATTERN.fullmatch(end) for end in (lower, upper)]
        # Each end of a hyphen range is one bare version, without an operator.
        if any(end is None or end[1] for end in ends):
            return None
        comparators = ends[:1]
    elif NPM_COMPARATOR_PATTERN.sub("", text).strip():
        return None  # npm rejects the whole range if any token is malformed.
    else:
        comparators = NPM_COMPARATOR_PATTERN.finditer(text)

    bounds = []
    for comparator in comparators:
        operator, *components, prerelease = comparator.groups()
        parts = [int(c) for c in takewhile(lambda c: c and c.isdigit(), components)]
        if not parts or operator in ("<", "<="):
            continue
        # >18 starts at 19.0.0, but >18.2.0-rc.1 already allows 18.2.0.
        if operator == ">" and not prerelease:
            parts[-1] += 1
        bounds.append(parts + [0] * (3 - len(parts)))
    return max(bounds, default=None)


def _npm_version(specifier: str) -> str | None:
    """Use the strongest lower bound per comparator set, then the lowest alternative."""
    specifier = specifier.strip()
    _, is_git_range, git_range = specifier.partition("#semver:")
    if is_git_range:
        specifier = git_range
    elif specifier.startswith(("npm:", "workspace:")):
        # Drop the protocol and any alias: npm:@scope/pkg-1.2@^18.2.0 -> ^18.2.0
        specifier = specifier.partition(":")[2].rpartition("@")[2]
    elif ":" in specifier or "/" in specifier:
        return _extract_version(specifier)  # URL, path or git ref

    bounds = [_npm_lower_bound(group) for group in specifier.split("||")]
    return None if None in bounds else ".".join(map(str, min(bounds)))


def _github_repo_from_spec(specifier: str, *, is_npm: bool) -> str | None:
    match = GITHUB_PATTERN.search(specifier)
    if not match and is_npm:
        # npm also accepts owner/repo without the github: prefix. Match the
        # entire source before the Git ref so local paths stay unmapped.
        source = specifier.strip().partition("#")[0]
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9_.-]+)", source)
    if not match:
        return None
    owner, repo = match.groups()
    return f"{owner}/{repo.removesuffix('.git')}"


def _tag_package(tag_name: str) -> str | None:
    match = PACKAGE_TAG_PATTERN.match(tag_name.strip())
    return _normalize_name(match.group(1)) if match else None


def _npm_alias_target(specifier: str) -> str | None:
    match = NPM_ALIAS_PATTERN.match(specifier.strip())
    if not match:
        return None
    target, separator = match.groups()
    # Protocol-only version specs such as "npm:18.2.0" or "npm:~18.2.0"
    # target the dependency key itself rather than an aliased package.
    if not separator and NPM_COMPARATOR_PATTERN.fullmatch(target):
        return None
    return target.lower()


def _dependency(name: str, specifier: str, manifest: str) -> Dependency:
    is_npm = Path(manifest).name == "package.json"
    normalized_name = _normalize_name(name)
    lookup_name = name.strip().lower() if is_npm else normalized_name
    version_specifier = specifier.split(";", 1)[0]
    alias_target = _npm_alias_target(version_specifier) if is_npm else None
    if alias_target:
        lookup_name = alias_target
    known_repos = KNOWN_NPM_GITHUB_REPOS if is_npm else KNOWN_GITHUB_REPOS
    github_repo = _github_repo_from_spec(specifier, is_npm=is_npm) or known_repos.get(lookup_name)
    if is_npm:
        current_version = _npm_version(version_specifier)
    elif version_specifier.startswith("@") or "://" in version_specifier:
        current_version = _extract_version(version_specifier)
    else:
        current_version = _requirement_version(version_specifier)
    return Dependency(
        name=normalized_name,
        current_version=current_version,
        github_repo=github_repo,
        manifest=manifest,
        target_package=_normalize_name(lookup_name) if alias_target else None,
    )


def _parse_requirements(path: Path) -> list[Dependency]:
    dependencies: list[Dependency] = []
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.split(" #", 1)[0].strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+)(?:\s*\[[^]]+\])?\s*(.*)$", line)
        if not match:
            continue
        name, specifier = match.groups()
        dependencies.append(_dependency(name, specifier, path.name))
    return dependencies


def _parse_package_json(path: Path) -> list[Dependency]:
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse {path}: {exc}") from exc

    declared: dict[str, str] = {}
    for group in ("dependencies", "devDependencies"):
        entries = document.get(group, {})
        if not isinstance(entries, dict):
            continue
        for name, specifier in entries.items():
            if isinstance(name, str) and isinstance(specifier, str):
                declared.setdefault(name, specifier)
    return [
        _dependency(name, specifier, path.name)
        for name, specifier in declared.items()
    ]


def parse_manifest(path: str | Path) -> list[Dependency]:
    """Parse requirements.txt or package.json into dependency records."""

    manifest_path = Path(path).expanduser()
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Dependency manifest not found: {manifest_path}")
    if manifest_path.name == "package.json":
        return _parse_package_json(manifest_path)
    if manifest_path.name.startswith("requirements") and manifest_path.suffix == ".txt":
        return _parse_requirements(manifest_path)
    raise ValueError("Release Radar supports requirements*.txt and package.json manifests.")


def _version_tuple(version: str | None, *, is_npm: bool = False) -> tuple[int, ...] | None:
    match = VERSION_PATTERN.search(version or "")
    if not match:
        return None
    epoch, _, release = match.group(1).rpartition("!")
    parts = [int(part) for part in release.split(".")]
    if is_npm:
        parts = parts[:3]
    # Missing release components compare as zeros, regardless of length.
    while len(parts) > 2 and not parts[-1]:
        parts.pop()
    return (int(epoch or 0), *parts)


def version_delta(current: str | None, released: str | None, *, is_npm: bool = False) -> str:
    """Return the numeric size of a dependency version change."""

    current_tuple = _version_tuple(current, is_npm=is_npm)
    released_tuple = _version_tuple(released, is_npm=is_npm)
    if current_tuple is None or released_tuple is None:
        return "unknown"
    if released_tuple == current_tuple:
        return "same"
    if released_tuple < current_tuple:
        return "older"
    if released_tuple[:2] != current_tuple[:2]:
        return "major"
    if released_tuple[2] != current_tuple[2]:
        return "minor"
    return "patch"


def sample_dependencies() -> list[Dependency]:
    """Return deterministic dependencies for demos and tests."""

    return [
        _dependency("pydantic", "==1.10.14", "sample/requirements.txt"),
        _dependency("requests", "==2.31.0", "sample/requirements.txt"),
        _dependency("fastapi", "==0.114.0", "sample/requirements.txt"),
        _dependency("react", "^18.2.0", "sample/package.json"),
        _dependency("urllib3", "==2.2.1", "sample/requirements.txt"),
    ]


def sample_release_data() -> dict[str, list[dict[str, Any]]]:
    """Return GitHub-shaped release fixtures with signal and routine noise."""

    return {
        "pydantic/pydantic": [
            {
                "tag_name": "v3.0.0-beta.1",
                "name": "Pydantic 3 beta",
                "body": "Preview release for early testing.",
                "html_url": "https://github.com/pydantic/pydantic/releases/tag/v3.0.0-beta.1",
                "published_at": "2026-07-15T08:00:00Z",
                "draft": False,
                "prerelease": True,
            },
            {
                "tag_name": "v2.0.0",
                "name": "Pydantic 2.0",
                "body": "Breaking change with a migration guide. Deprecated V1 validators.",
                "html_url": "https://github.com/pydantic/pydantic/releases/tag/v2.0.0",
                "published_at": "2026-07-14T08:00:00Z",
                "draft": False,
                "prerelease": False,
            },
        ],
        "psf/requests": [
            {
                "tag_name": "v2.32.3",
                "name": "Requests 2.32.3",
                "body": "Security fix for a proxy credential vulnerability.",
                "html_url": "https://github.com/psf/requests/releases/tag/v2.32.3",
                "published_at": "2026-07-16T07:00:00Z",
                "draft": False,
                "prerelease": False,
            }
        ],
        "fastapi/fastapi": [
            {
                "tag_name": "0.115.0",
                "name": "FastAPI 0.115.0",
                "body": "Breaking change: removed support for the legacy dependency hook.",
                "html_url": "https://github.com/fastapi/fastapi/releases/tag/0.115.0",
                "published_at": "2026-07-13T07:00:00Z",
                "draft": False,
                "prerelease": False,
            }
        ],
        "facebook/react": [
            {
                "tag_name": "v19.0.0",
                "name": "React 19",
                "body": "New stable release with compiler and action APIs.",
                "html_url": "https://github.com/facebook/react/releases/tag/v19.0.0",
                "published_at": "2026-07-12T07:00:00Z",
                "draft": False,
                "prerelease": False,
            }
        ],
        "urllib3/urllib3": [
            {
                "tag_name": "2.2.2",
                "name": "urllib3 2.2.2 routine patch",
                "body": "Documentation corrections and small test cleanup.",
                "html_url": "https://github.com/urllib3/urllib3/releases/tag/2.2.2",
                "published_at": "2026-07-11T07:00:00Z",
                "draft": False,
                "prerelease": False,
            }
        ],
    }


def fetch_github_releases(
    github_repo: str, *, timeout_seconds: int = 15, per_page: int = 5
) -> list[dict[str, Any]]:
    """Fetch recent releases for one owner/repository pair."""

    request = urllib.request.Request(
        f"https://api.github.com/repos/{github_repo}/releases?per_page={per_page}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "release-radar-agent",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    token = os.environ.get("RELEASE_RADAR_GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not fetch releases for {github_repo}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub returned invalid JSON for {github_repo}.") from exc
    if not isinstance(payload, list):
        raise RuntimeError(f"GitHub returned an unexpected response for {github_repo}.")
    return [release for release in payload if isinstance(release, dict)]


def build_release_candidates(
    dependencies: list[Dependency],
    release_data_by_repo: dict[str, list[dict[str, Any]]],
) -> tuple[list[ReleaseCandidate], list[str]]:
    """Join dependencies to GitHub releases and compute version deltas."""

    candidates: list[ReleaseCandidate] = []
    errors: list[str] = []
    for dependency in dependencies:
        if not dependency.github_repo:
            errors.append(f"No GitHub repository mapping for {dependency.name}.")
            continue
        package_name = dependency.target_package or dependency.name
        is_npm = Path(dependency.manifest).name == "package.json"
        for release in release_data_by_repo.get(dependency.github_repo, []):
            if release.get("draft"):
                continue
            tag_name = str(release.get("tag_name") or release.get("name") or "")
            tag_package = _tag_package(tag_name)
            if tag_package and tag_package != package_name:
                continue
            release_version = _release_version(
                tag_name, is_npm=is_npm, current_version=dependency.current_version
            )
            if not release_version:
                continue
            current = dependency.current_version
            current_numeric = VERSION_PATTERN.match(current or "")
            extended_baseline = (
                current_numeric is not None and current_numeric.group(1).count(".") > 2
            )
            exact_extended = extended_baseline and release_version == current
            if release.get("prerelease") and not (
                exact_extended and not VERSION_PATTERN.fullmatch(current)
            ):
                continue
            delta = version_delta(current, release_version, is_npm=is_npm)
            # Projecting an extended npm source baseline onto three numeric
            # components must not attribute a different tag's withdrawal to
            # the selected ref.
            if is_npm and extended_baseline and delta == "same" and not exact_extended:
                continue
            if delta == "older":
                continue
            candidates.append(
                ReleaseCandidate(
                    dependency=dependency.name,
                    github_repo=dependency.github_repo,
                    current_version=dependency.current_version,
                    release_version=release_version,
                    version_delta=delta,
                    title=str(release.get("name") or tag_name),
                    notes=str(release.get("body") or ""),
                    release_url=str(
                        release.get("html_url")
                        or f"https://github.com/{dependency.github_repo}/releases"
                    ),
                    published_at=str(release.get("published_at") or ""),
                    prerelease=bool(release.get("prerelease")),
                )
            )
    return candidates, errors


def _live_release_data(
    dependencies: list[Dependency],
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    release_data: dict[str, list[dict[str, Any]]] = {}
    errors: list[str] = []
    repositories = sorted(
        {dependency.github_repo for dependency in dependencies if dependency.github_repo}
    )
    if not repositories:
        return release_data, errors

    with ThreadPoolExecutor(max_workers=min(8, len(repositories))) as executor:
        requests = {
            executor.submit(fetch_github_releases, repository): repository
            for repository in repositories
        }
        for request in as_completed(requests):
            repository = requests[request]
            try:
                release_data[repository] = request.result()
            except RuntimeError as exc:
                errors.append(str(exc))
    return release_data, sorted(errors)


def _live_mode_enabled() -> bool:
    return os.environ.get("RELEASE_RADAR_LIVE_GITHUB", "").lower() in {
        "1",
        "true",
        "yes",
    }


def run_release_radar(
    *,
    manifest_path: str | Path | None = None,
    live: bool | None = None,
    top_n: int = 10,
) -> dict[str, Any]:
    """Run manifest parsing, GitHub release scanning, ranking, and rendering."""

    configured_manifest = manifest_path or os.environ.get("RELEASE_RADAR_MANIFEST")
    dependencies = (
        parse_manifest(configured_manifest)
        if configured_manifest
        else sample_dependencies()
    )
    live = _live_mode_enabled() if live is None else live
    release_data, fetch_errors = (
        _live_release_data(dependencies) if live else (sample_release_data(), [])
    )
    candidates, mapping_errors = build_release_candidates(dependencies, release_data)

    try:
        from .delivery import render_brief
        from .ranker import rank_releases
    except ImportError:
        from delivery import render_brief
        from ranker import rank_releases

    ranked = rank_releases(candidates)[: max(1, min(int(top_n), 25))]
    errors = [*fetch_errors, *mapping_errors]
    brief = render_brief(
        ranked,
        watch_mode="live_github" if live else "sample",
        manifest_path=str(configured_manifest or "deterministic sample data"),
        dependencies_checked=len(dependencies),
        errors=errors,
    ).to_dict()
    brief["delivery_note"] = (
        "The brief is rendered only. Scheduled delivery stays off until dry_run=false "
        "and Gmail or webhook settings are present."
    )
    return brief
