---
name: capture-plan
description: >-
  Creates a concise, text-only 3-step demo shot list before any recording or
  screenshot begins. Use this skill when the user wants to plan a PR demo,
  choose between a video and a screenshot, check for sensitive data on screen,
  or outline what a visual demo should prove.
---

# Plan a Visual Demo

Before starting a screen capture or launching a browser session, write a
text-only plan so the resulting clip or image proves the change without leaking
sensitive data.

## 1. Choose the Right Format

Recommend the lightest medium that proves the behavior:

- **Static screenshot ([`capture-screenshot`](../capture-screenshot/SKILL.md))**:
  Use when the change is purely visual and stationary — layout adjustments,
  typography, spacing, theme colors, badges, empty states, or static
  Before/After diffs.
- **Short demo video ([`capture-video`](../capture-video/SKILL.md) -> [`capture-edit`](../capture-edit/SKILL.md))**:
  Use when motion, state transitions, multi-step interaction, animations,
  validation feedback, loading progress, or audio/timing matter. Target
  **6–20 seconds** for the final edited story.
- **Before/After pair**: Recommend when fixing a visual bug, improving
  performance/responsiveness, or redesigning an existing surface. Keep window
  size, zoom level, scroll offset, and sample data identical across both takes.

## 2. Draft the 3-Step Shot List

Keep the plan text-only and structured around exactly three steps:

1. **Opening state & sample data**: What screen, route, or window is visible at
   `t = 0`, what synthetic/fixture data is loaded, and what viewport dimensions
   will be used (e.g., `1280x720` or `1440x900`).
2. **Exact user action**: The minimal sequence of clicks, keyboard shortcuts,
   or drags that triggers the change. List only the actions needed to prove the
   behavior; skip unrelated login screens or setup boilerplate.
3. **Result to hold**: The concrete visible outcome to pause on for **1.5–2.5
   seconds** at the end so reviewers can inspect the final state (and serve as
   a clear `edit.cover.at_ms` thumbnail candidate; see
   [screenplay-contract.md](../capture-edit/references/screenplay-contract.md)).

## 3. Run a Pre-Capture Privacy & Cleanliness Check

Flag anything that must be hidden, swapped for mock data, or scheduled for
redaction in `screenplay.json` ([screenplay-contract.md](../capture-edit/references/screenplay-contract.md))
or [`annotations.json`](../capture-screenshot/SKILL.md):

- API keys, tokens, bearer headers, `.env` values, or session cookies
- Real customer names, email addresses, account IDs, or personal file paths
- Browser bookmarks bar, personal notifications, unrelated desktop windows, or
  OS status bar clutter
- Passwords or secret text inputs (must **always** use `{"mode": "protected"}` —
  never `mode: "count"` or raw text, since `count` exposes secret length)

## 4. Pick Semantic Visual Styling

Note the intended accent color for highlights and annotations:

- `#4a8fff` (Blue) — feature showcase or general walkthrough (default)
- `#ef6b73` (Red) — bug reproduction or broken "Before" state
- `#58c98a` (Green) — verified fix or "After" state

## 5. Confirm Before Recording

Present the 3-step shot list, format recommendation, and any privacy notes to
the user.

- **Mandatory pause on live secrets/PII**: If the pre-capture privacy check
  detects live secrets, credentials, or personal data on a native display or
  window that cannot be hidden or replaced with mock data beforehand, you
  **must** pause and obtain explicit user confirmation before recording — even
  when the user requested an end-to-end demo run.
- Otherwise, once the plan is confirmed (or immediately, when the data is clean
  and synthetic, on end-to-end requests and on an `auto_draft` action from
  [`capture-pr-offer`](../capture-pr-offer/SKILL.md)), hand off to:
  - [`capture-screenshot`](../capture-screenshot/SKILL.md) for still images and annotated comparisons
  - [`capture-video`](../capture-video/SKILL.md) followed by [`capture-edit`](../capture-edit/SKILL.md) for animated demos
  - [`capture-share`](../capture-share/SKILL.md) once the user reviews and approves the local artifact
