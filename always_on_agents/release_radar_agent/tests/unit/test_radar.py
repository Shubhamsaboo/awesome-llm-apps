import json

import pytest

from always_on_agents.release_radar_agent.radar import (
    Dependency,
    KNOWN_NPM_GITHUB_REPOS,
    build_release_candidates,
    parse_manifest,
    run_release_radar,
    sample_dependencies,
    sample_release_data,
    version_delta,
)


@pytest.mark.parametrize(
    ("filename", "content", "name", "version", "repo"),
    [
        ("requirements.txt", "requests==2.31.0\n", "requests", "2.31.0", "psf/requests"),
        ("package.json", '{"dependencies": {"react": "^18.2.0"}}', "react", "18.2.0", "facebook/react"),
    ],
)
def test_parse_manifest_with_utf8_bom(tmp_path, filename, content, name, version, repo):
    manifest = tmp_path / filename
    manifest.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    assert parse_manifest(manifest) == [Dependency(name, version, repo, filename)]


def test_parse_requirements_manifest(tmp_path):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(
        "# production dependencies\n"
        "pydantic==1.10.14\n"
        'requests[security]>=2.31.0; python_version >= "3.10"\n'
        "internal-tool @ git+https://github.com/acme/internal-tool.git@v3.2.1\n",
        encoding="utf-8",
    )

    dependencies = parse_manifest(manifest)

    assert [dependency.name for dependency in dependencies] == [
        "pydantic",
        "requests",
        "internal-tool",
    ]
    assert dependencies[0].current_version == "1.10.14"
    assert dependencies[0].github_repo == "pydantic/pydantic"
    assert dependencies[1].current_version == "2.31.0"
    assert dependencies[2].github_repo == "acme/internal-tool"
    assert dependencies[2].current_version == "3.2.1"


@pytest.mark.parametrize("bounds", [">=2.31.0,<3.0", "<3.0, >=2.31.0"])
def test_requirements_bound_order_keeps_newer_release(tmp_path, bounds):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(
        f'requests [security]{bounds}; python_version >= "3.10"\n', encoding="utf-8"
    )

    candidates, errors = build_release_candidates(
        parse_manifest(manifest),
        {"psf/requests": [{"tag_name": "v2.32.0"}, {"tag_name": "v2.30.0"}]},
    )

    assert errors == []
    assert [(c.current_version, c.release_version, c.version_delta) for c in candidates] == [
        ("2.31.0", "2.32.0", "minor")
    ]


@pytest.mark.parametrize("bounds", [">=2,<3", ">=2.0.0,<3", ">=1.10,>=2", "==2.*"])
def test_python_major_bounds_do_not_announce_the_current_release(tmp_path, bounds):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(f"pydantic{bounds}\n", encoding="utf-8")

    brief = run_release_radar(manifest_path=manifest, live=False)

    assert brief["releases"] == []


@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        (">=2.9.0,==2.31.0", "2.31.0"),
        ("==2.31.*,>=2.31.1", "2.31.1"),
        ("!=2.32.0,~=2.31.0", "2.31.0"),
        ("(>=2.9.0,>2.31.0)", "2.31.0"),
        (">=2.31,>=2.31.0", "2.31.0"),
        ("==2", "2.0.0"),
        (">2, <3", "2.0.0"),
        ("==2.*,>=2.31.1", "2.31.1"),
        ("<3,!=2", None),
        ("<3.0", None),
        ("!=2.31.0", None),
    ],
)
def test_requirements_use_pin_or_strongest_lower_bound(tmp_path, specifier, expected):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(f"requests{specifier}\n", encoding="utf-8")

    assert parse_manifest(manifest)[0].current_version == expected


def test_parse_package_json_includes_runtime_and_dev_dependencies(tmp_path):
    manifest = tmp_path / "package.json"
    manifest.write_text(
        json.dumps(
            {
                "dependencies": {"react": "^18.2.0", "zod": "3.23.8"},
                "devDependencies": {"vite": "~5.4.0"},
            }
        ),
        encoding="utf-8",
    )

    dependencies = parse_manifest(manifest)

    assert [dependency.name for dependency in dependencies] == ["react", "zod", "vite"]
    assert [dependency.current_version for dependency in dependencies] == [
        "18.2.0",
        "3.23.8",
        "5.4.0",
    ]
    assert dependencies[0].github_repo == "facebook/react"


@pytest.mark.parametrize(
    ("bounds", "current"),
    [
        (">=18.2.0 <20.0.0", "18.2.0"),
        ("<20.0.0 >=18.2.0", "18.2.0"),
        ("< 20.0.0 >= 18.2.0", "18.2.0"),
        ("^18", "18.0.0"),
    ],
)
def test_npm_bound_order_keeps_react_major_alert(tmp_path, bounds, current):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {"react": bounds}}), encoding="utf-8")

    brief = run_release_radar(manifest_path=manifest, live=False)

    assert [
        (r["current_version"], r["release_version"], r["version_delta"])
        for r in brief["releases"]
    ] == [(current, "19.0.0", "major")]


@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        (">=18.9.0 >=18.12.0 <20.0.0", "18.12.0"),
        ("<20.0.0 >=18", "18.0.0"),
        ("18 - 20.0.0", "18.0.0"),
        ("<20.0.0 >18", "19.0.0"),
        (">18.2.0 <20", "18.2.1"),
        (">18.2.0-rc.1 <20", "18.2.0"),
        ("<20.0.0", None),
        (">=20.0.0 || <19.0.0 >=18.2.0", "18.2.0"),
        (">=20.0.0 || 18.2.0 - 18.9.0", "18.2.0"),
        ("<19.0.0 || >=20.0.0", None),
        ("github:example/react#v18.2.0", "18.2.0"),
        # Order-independent multi-comparator sets without <, >, || or hyphen.
        ("^18.0.0 ~18.2.0", "18.2.0"),
        ("~18.2.0 ^18.0.0", "18.2.0"),
        ("^18.0.0 =18.2.0", "18.2.0"),
        ("=18.2.0 ^18.0.0", "18.2.0"),
        ("^18.2.0 18.3.1", "18.3.1"),
        ("18.3.1 ^18.2.0", "18.3.1"),
        ("~18.2.0 18.2.5", "18.2.5"),
        ("18.2.5 ~18.2.0", "18.2.5"),
        # Partial versions and wildcards.
        ("^18", "18.0.0"),
        ("~18", "18.0.0"),
        ("18", "18.0.0"),
        ("=18", "18.0.0"),
        ("18.x", "18.0.0"),
        ("18.*", "18.0.0"),
        ("18.X <20", "18.0.0"),
        ("18.2.x", "18.2.0"),
        (">18.x", "19.0.0"),
        (">18.2.x", "18.3.0"),
        (">=18.2.0 *", "18.2.0"),
        ("*", None),
        ("", None),
        ("latest", None),
        (">=18.2.0 || *", None),
        # Prereleases, build metadata and hyphen ranges.
        (">=18.2.0-rc.1", "18.2.0"),
        ("18.2.0+build.1", "18.2.0"),
        ("18.2.0-alpha.1 - 19.0.0", "18.2.0"),
        ("18.x - 19.x", "18.0.0"),
        ("18\t-\t20", "18.0.0"),
        ("* - 20", None),
        ("- 20.0.0", None),
        ("18.2.0 - ", None),
        (">18 - 20", None),
        ("18 - 19 - 20", None),
        # Malformed comparators.
        (">=18.2.0BAD <20.0.0", None),
        (">=18.2.0.1 <20.0.0", None),
        (">=18.2.0<20.0.0", None),
        ("<20.0.0>=18.2.0", None),
        (">=18.2.0 || bad", None),
        # workspace:, npm: and #semver: protocols.
        ("workspace:<20.0.0 >=18.2.0", "18.2.0"),
        ("workspace:^18.2.0", "18.2.0"),
        ("workspace:react@^18", "18.0.0"),
        ("workspace:<20.0.0", None),
        ("workspace:*", None),
        ("workspace:^", None),
        ("workspace:~", None),
        ("npm:react@<20.0.0 >=18.2.0", "18.2.0"),
        ("npm:pkg1.2@^18.2.0", "18.2.0"),
        ("npm:@scope/pkg-1.2@<20.0.0 >=18.2.0", "18.2.0"),
        ("npm:^18.2.0", "18.2.0"),
        ("npm:react@<20.0.0", None),
        ("npm:@scope/pkg-1.2", None),
        # Git, URL and path specifiers.
        ("github:example/react#semver:<20.0.0 >=18.2.0", "18.2.0"),
        ("github:example/react#semver:<20.0.0", None),
        ("example/react#v18.2.0", "18.2.0"),
        ("https://example.com/react-18.2.0.tgz", "18.2.0"),
        ("file:../react-18.2.0.tgz", "18.2.0"),
    ],
)
def test_npm_comparison_baseline(tmp_path, specifier, expected):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"devDependencies": {"react": specifier}}), encoding="utf-8")

    assert parse_manifest(manifest)[0].current_version == expected


def test_version_delta_distinguishes_release_sizes():
    assert version_delta("1.4.2", "v2.0.0") == "major"
    assert version_delta("1.4.2", "1.5.0") == "minor"
    assert version_delta("1.4.2", "1.4.3") == "patch"
    assert version_delta("1.4.2", "1.4.2") == "same"
    assert version_delta(None, "1.4.3") == "unknown"


def test_package_ecosystem_selects_the_correct_sdk_repository(tmp_path):
    npm_manifest = tmp_path / "package.json"
    npm_manifest.write_text(json.dumps({"dependencies": {
        "openai": "^4.0.0", "@anthropic-ai/sdk": "^0.20.0", "langchain": "^0.3.0",
    }}))
    python_manifest = tmp_path / "requirements.txt"
    python_manifest.write_text("openai==1.0.0\nanthropic==0.20.0\nlangchain==0.3.0\n")

    assert [item.github_repo for item in parse_manifest(npm_manifest)] == [
        "openai/openai-node", "anthropics/anthropic-sdk-typescript", "langchain-ai/langchainjs",
    ]
    assert [item.github_repo for item in parse_manifest(python_manifest)] == [
        "openai/openai-python", "anthropics/anthropic-sdk-python", "langchain-ai/langchain",
    ]


def test_npm_aliases_watch_the_target_package_and_keep_the_alias_label(tmp_path):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {
        "vite-legacy": "npm:vite@^8.0.0",
        "claude-sdk": "npm:@anthropic-ai/sdk",
        "react": "npm:unmapped-package@^1.0.0",
    }}), encoding="utf-8")

    dependencies = parse_manifest(manifest)
    assert [item.github_repo for item in dependencies] == [
        "vitejs/vite", "anthropics/anthropic-sdk-typescript", None,
    ]
    assert [item.current_version for item in dependencies] == ["8.0.0", None, "1.0.0"]

    candidates, errors = build_release_candidates(dependencies, {
        "vitejs/vite": [
            {"tag_name": "create-vite@9.4.0"},
            {"tag_name": "vite@9.0.0"},
        ],
        "anthropics/anthropic-sdk-typescript": [
            {"tag_name": "@anthropic-ai/other@2.0.0"},
            {"tag_name": "@anthropic-ai/sdk@1.0.0"},
        ],
    })

    assert errors == ["No GitHub repository mapping for react."]
    assert [(item.dependency, item.release_version) for item in candidates] == [
        ("vite-legacy", "9.0.0"),
        ("claude-sdk", "1.0.0"),
    ]


def test_npm_protocol_only_version_specs_keep_the_dependency_key_repo(tmp_path):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({
        "dependencies": {
            "react": "npm:18.2.0",
            "vite": "npm:~8.0.0",
            "zod": "npm:v3.22.0",
        },
        "devDependencies": {
            "@anthropic-ai/sdk": "npm:0.50.x",
            "openai": "npm:19.0.0-rc.1",
        },
    }), encoding="utf-8")

    dependencies = parse_manifest(manifest)
    assert [(item.name, item.github_repo, item.current_version, item.target_package) for item in dependencies] == [
        ("react", "facebook/react", "18.2.0", None),
        ("vite", "vitejs/vite", "8.0.0", None),
        ("zod", "colinhacks/zod", "3.22.0", None),
        ("@anthropic-ai/sdk", "anthropics/anthropic-sdk-typescript", "0.50.0", None),
        ("openai", "openai/openai-node", "19.0.0", None),
    ]

    candidates, errors = build_release_candidates(dependencies[:1], {
        "facebook/react": [{"tag_name": "v19.0.0"}],
    })
    assert errors == []
    assert [(item.dependency, item.release_version, item.version_delta) for item in candidates] == [
        ("react", "19.0.0", "major"),
    ]


@pytest.mark.parametrize("specifier", [
    "github:example/sdk#v1.2.3",
    "example/sdk#v1.2.3",
    "example/sdk.git#semver:^1.2.3",
])
def test_explicit_repository_overrides_ecosystem_defaults(tmp_path, specifier):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {"openai": specifier}}))
    dependency = parse_manifest(manifest)[0]
    assert dependency.github_repo == "example/sdk"
    assert dependency.current_version == "1.2.3"


def test_npm_shorthand_does_not_map_local_paths_to_github(tmp_path):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {
        "local": "./sdk",
        "sibling": "../sdk",
        "nested": "src/libs/sdk",
        "custom": "example/sdk",
    }}))
    assert [dep.github_repo for dep in parse_manifest(manifest)] == [
        None, None, None, "example/sdk",
    ]


def test_dotted_npm_names_match_package_tags_and_keep_registry_lookup(tmp_path, monkeypatch):
    monkeypatch.setitem(KNOWN_NPM_GITHUB_REPOS, "lodash.merge", "lodash/lodash")
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {"lodash.merge": "^4.6.1"}}))
    dependencies = parse_manifest(manifest)
    assert dependencies[0].github_repo == "lodash/lodash"

    candidates, errors = build_release_candidates(dependencies, {
        "lodash/lodash": [
            {"tag_name": "lodash.merge@4.6.2"},
            {"tag_name": "lodash.pick@4.8.0"},
        ],
    })

    assert errors == []
    assert [(item.dependency, item.release_version) for item in candidates] == [
        ("lodash-merge", "4.6.2"),
    ]


def test_sample_candidates_include_version_context_and_skip_prereleases():
    candidates, errors = build_release_candidates(
        sample_dependencies(), sample_release_data()
    )

    assert errors == []
    assert candidates
    assert all(candidate.current_version for candidate in candidates)
    assert all(candidate.release_url.startswith("https://github.com/") for candidate in candidates)
    assert not any(candidate.prerelease for candidate in candidates)


def test_sample_run_renders_text_and_html_without_patch_noise():
    payload = run_release_radar(live=False, top_n=10)

    assert payload["watch_mode"] == "sample"
    assert payload["releases"]
    assert "Release Radar Dependency Brief" in payload["text"]
    assert "<h2>Release Radar Dependency Brief</h2>" in payload["html"]
    assert "routine patch" not in payload["text"].lower()
    reasons = {
        reason
        for release in payload["releases"]
        for reason in release["reasons"]
    }
    assert {"breaking change", "deprecation", "security fix", "major version"} <= reasons


def test_monorepo_releases_of_other_packages_are_not_attributed():
    dependencies = [
        Dependency("langchain", "0.3.27", "langchain-ai/langchain", "requirements.txt"),
        Dependency("vite", "8.0.0", "vitejs/vite", "package.json"),
    ]
    release_data = {
        "langchain-ai/langchain": [
            {"tag_name": "langchain-core==1.8.5", "name": "langchain-core==1.8.5"},
            {"tag_name": "langchain==1.1.0", "name": "langchain==1.1.0"},
        ],
        "vitejs/vite": [
            {"tag_name": "create-vite@9.4.0", "name": "create-vite@9.4.0"},
            {"tag_name": "v8.4.0", "name": "v8.4.0"},
        ],
    }

    candidates, errors = build_release_candidates(dependencies, release_data)

    assert errors == []
    assert [(c.dependency, c.title) for c in candidates] == [
        ("langchain", "langchain==1.1.0"),
        ("vite", "v8.4.0"),
    ]
