---
name: capture-pr-offer
description: >-
  Assesses whether a newly opened or updated pull request contains user-visible
  UI changes and consults the local auto-capture preference to decide whether
  to automatically capture a demo, offer to capture one, or stay silent. Use
  this skill after opening a PR/MR or when checking or updating open-capture
  auto-capture preferences.
---

# Offer a Post-PR Visual Demo

Use `open-capture`'s local PR heuristics and preference store to decide whether
a pull request merits a visual demo or screenshot — offline and with zero
telemetry.

## 1. Assess the PR & Local Preference

Call `capture_assess_pr` in a single step — it evaluates the PR's changed files,
title, body, and optional diff **and** reads the user's saved `auto_capture`
preference (`~/.config/open-capture/preferences.json` or
`$OPEN_CAPTURE_CONFIG_DIR/preferences.json`) to return `recommended_action`.

- **MCP (`capture_assess_pr`)**:
  Pass `{ title, body, changed_files, diff_text? }`. Extract `changed_files` as
  plain path strings (for example, `git diff --name-only origin/main...HEAD` or
  `gh pr view --json files --jq '[.files[].path]'` — never pass raw `{ path }`
  objects).
- **CLI (`open-capture assess-pr`)**:
  ```bash
  FILES_CSV="$(gh pr view --json files --jq '[.files[].path] | join(",")')"
  open-capture assess-pr \
    --title "$(gh pr view --json title -q .title)" \
    --body "$(gh pr view --json body -q .body)" \
    --files "$FILES_CSV" \
    --json
  ```
  CLI flags also accept repeatable `--file <PATH>` (preferred over comma-joined
  `--files` when filenames might contain commas) and optional
  `--diff-file <PATCH_PATH>` or `--diff <TEXT>`.
- **Standalone preference lookup**: When checking preferences without a PR, call
  MCP `capture_get_auto_capture` (`{}`) or CLI `open-capture prefs get --json`.

## 2. Review the Assessment Fields

`capture_assess_pr` returns:

- `auto_capture`: `"ask" | "always" | "never" | null`
- `eligibility`: `"visual"` or `"non_visual"`
- `has_existing_media`: `true` when the PR body already embeds an image, video,
  or user-attachment link
- `suggested_format`: `"video"`, `"screenshot"`, or `"none"`
- `confidence` (`0..1`), `reasons` (`string[]`), and `matched_files` (`string[]`)
- `recommended_action`: `"none" | "offer" | "auto_draft"`

## 3. Act on the Decision Matrix

Follow `recommended_action` across all combinations of `auto_capture`,
`eligibility`, and `has_existing_media`:

| `auto_capture` | `eligibility` | `has_existing_media` | Signal Strength | `recommended_action` & Agent Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `"never"` | Any | Any | Any | **`"none"`**: Do nothing. Stay silent unless the user explicitly asks for a capture. |
| `"ask"` / `null` | `"non_visual"` | Any | Any | **`"none"`**: Do nothing. |
| `"ask"` / `null` | `"visual"` | `true` | Any | **`"none"`**: Do nothing (PR already contains visual media). |
| `"ask"` / `null` | `"visual"` | `false` | Any visual match | **`"offer"`**: Offer a one-line prompt to capture a `suggested_format` local draft and mention that the preference can be changed. |
| `"always"` | `"non_visual"` | Any | Any | **`"none"`**: Do nothing. |
| `"always"` | `"visual"` | `true` | Any | **`"none"`**: Do nothing (PR already contains visual media). |
| `"always"` | `"visual"` | `false` | `matched_files.length > 0` or `confidence >= 0.75` | **`"auto_draft"`**: Without waiting for separate plan confirmation, run [`capture-plan`](../capture-plan/SKILL.md) -> [`capture-video`](../capture-video/SKILL.md) -> [`capture-edit`](../capture-edit/SKILL.md) for video demos (or [`capture-screenshot`](../capture-screenshot/SKILL.md) for stills) to build a **local draft** (pausing first before native screen capture if live secrets or PII are visible on screen). Present the local draft and wait for explicit approval before [`capture-share`](../capture-share/SKILL.md). |
| `"always"` | `"visual"` | `false` | Keyword-only (`matched_files.length === 0` and `confidence < 0.75`) | **`"offer"`**: Offer concisely instead of auto-recording ambiguous keyword-only matches. |

## 4. Update the Preference

When the user asks to change future behavior (e.g., *"always record PR demos"*,
*"stop asking about PR videos"*, *"ask me each time"*, or *"reset my capture
preference"*):

- **MCP**: Call `capture_set_auto_capture` with
  `{ mode: "always" | "never" | "ask" | null }`.
- **CLI**: Run
  `open-capture prefs set <ask|always|never|null|reset|unset> --json`
  (`null`, `reset`, and `unset` clear the stored preference back to `null`).

Confirm the updated `auto_capture` mode and local `config_path` to the user.
