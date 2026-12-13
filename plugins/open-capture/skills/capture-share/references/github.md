# GitHub PR Media Upload Playbook

Only execute these upload steps **after** the user has reviewed the local draft
and explicitly approved uploading or posting to GitHub.

## Pre-Flight Checks

1. Verify GitHub CLI authentication:
   ```bash
   gh auth status
   ```
2. Check file size (GitHub free and standard repositories cap video user
   attachments at `<= 10 MB`; if larger, lower `render.width` or `render.fps` in
   `screenplay.json` and re-render).
3. Create an isolated temporary directory and fetch the current PR body so
   existing sections are preserved:
   ```bash
   TMP_DIR="$(mktemp -d)"
   trap 'rm -rf "$TMP_DIR"' EXIT
   gh pr view <PR_NUMBER> --json body -q .body > "$TMP_DIR/pr-body.md"
   ```
4. If you use Option B's automated `uploads.github.com` upload, note that it
   uses `jq` to parse the JSON response (if `jq` is absent, substitute a
   `node -e` fallback such as
   `node -e 'const d = JSON.parse(require("node:fs").readFileSync(0, "utf8")); process.stdout.write(d.href || d.url || d.asset_url || "");'`).

## Option A: `gh pr edit --attach` (When Supported by Installed `gh`)

First test whether the installed `gh` version supports `--attach`:

```bash
gh pr edit --help | grep -q -- '--attach'
```

If `grep` exits `0`, copy `"$TMP_DIR/pr-body.md"` to
`"$TMP_DIR/pr-body-updated.md"`, append or place the `### Demo` section with
the uploaded attachment URL or local reference, and run:

```bash
cp "$TMP_DIR/pr-body.md" "$TMP_DIR/pr-body-updated.md"
# Append your ### Demo section to "$TMP_DIR/pr-body-updated.md", then:
gh pr edit <PR_NUMBER> --body-file "$TMP_DIR/pr-body-updated.md" --attach ./demo.webm
```

Or post as a PR comment:

```bash
gh pr comment <PR_NUMBER> --body-file "$TMP_DIR/pr-comment.md" --attach ./demo.webm
```

## Option B: User Drag-and-Drop or User-Attachments Binary Upload

When `--attach` is unavailable on stock `gh`:

1. **User drag-and-drop (no Git repository storage)**: Provide the local draft
   file path and the formatted `### Demo` Markdown block to the user so they can
   drag and drop `demo.webm` (or `annotated.png`) directly into the GitHub PR
   description or comment box in their browser, which automatically mints a
   `https://github.com/user-attachments/assets/<uuid>` URL.
2. **Automated user-context binary upload (`uploads.github.com`)**: Uses the
   undocumented `uploads.github.com/user-attachments/assets` endpoint when
   authenticated with a user OAuth token or user PAT (`gho_` / `ghp_`).
   Note that GitHub App installation tokens (`ghs_`) are rejected with HTTP
   `404` by `uploads.github.com`. Pass the `Authorization` header via `curl -K -`
   stdin (avoiding token exposure in `ps` process arguments) and send the raw
   binary body (do **not** use `gh api -F "file=@..."`, which sends multipart
   form fields instead of a raw binary stream):
   ```bash
   REPO_ID="$(gh api "repos/{owner}/{repo}" --jq .id)"
   ASSET_URL="$(
     printf 'header = "Authorization: Bearer %s"\n' "$(gh auth token)" \
     | curl --fail-with-body -sS -K - -X POST \
       -H "Accept: application/json" \
       -H "Content-Type: video/webm" \
       --data-binary "@./demo.webm" \
       "https://uploads.github.com/user-attachments/assets?name=demo.webm&content_type=video/webm&repository_id=${REPO_ID}" \
     | jq -r '.href // .url // .asset_url // empty'
   )"
   ```
   (For PNG screenshots, change `Content-Type` and `content_type` to `image/png`
   and `name` to the `.png` filename.)

Embed the returned `$ASSET_URL` (`https://github.com/user-attachments/assets/<uuid>`) into
`"$TMP_DIR/pr-body-updated.md"`:

- **Video**: place the **bare** URL on its own line (without `![...]()` syntax)
  so GitHub renders an inline `<video>` player.
- **Image**: `![Demo screenshot](https://github.com/user-attachments/assets/<uuid>)`.

Then update the PR body:

```bash
gh pr edit <PR_NUMBER> --body-file "$TMP_DIR/pr-body-updated.md"
```

## Option C: Orphan Media Branch Fallback (Last Resort)

> [!WARNING]
> Committing binary videos to a Git branch permanently increases repository object storage. Use an orphan `media/pr-<PR_NUMBER>` branch **only** after explicit user approval when attachment uploads are unavailable (such as restricted token scopes or GitHub Enterprise Server), and delete the remote media branch once the PR is merged or closed.

1. Render `cover.png` at `edit.cover.at_ms` using MCP `capture_render_frame`
   (`{ screenplay_path: "screenplay.json", at_ms: <cover_at_ms>, output: "cover.png" }`)
   or CLI:
   ```bash
   open-capture frame screenplay.json --at-ms <cover_at_ms> -o cover.png
   ```
2. Derive the host-aware repository URL from `gh pr view` (works across
   `github.com`, private repos, and GitHub Enterprise Server) and push a
   standalone single-commit branch from `"$TMP_DIR/media"` (compatible with
   Git `>= 1.8.5` and safe whether `media/pr-<PR_NUMBER>` is new or already
   exists; note that pushing to `origin` requires write access to the target
   remote — use your fork remote if contributing to an upstream repo — and may
   require commit signing if branch protection enforces signed commits):
   ```bash
   PR_NUMBER="<PR_NUMBER>"
   PR_URL="$(gh pr view "$PR_NUMBER" --json url -q .url)"
   REPO_WEB_URL="${PR_URL%/pull/*}"
   REMOTE_URL="$(git remote get-url origin)"

   mkdir -p "$TMP_DIR/media"
   git -C "$TMP_DIR/media" init
   git -C "$TMP_DIR/media" remote add origin "$REMOTE_URL"
   git -C "$TMP_DIR/media" fetch origin "refs/heads/media/pr-${PR_NUMBER}:refs/remotes/origin/media/pr-${PR_NUMBER}" 2>/dev/null || true
   git -C "$TMP_DIR/media" checkout -b "media/pr-${PR_NUMBER}"

   cp cover.png demo.webm "$TMP_DIR/media/"
   git -C "$TMP_DIR/media" add cover.png demo.webm
   git -C "$TMP_DIR/media" commit -m "Add PR #${PR_NUMBER} demo media"
   git -C "$TMP_DIR/media" push --force-with-lease origin "media/pr-${PR_NUMBER}"
   ```
3. Embed the host-aware `?raw=true` cover image and video download link in
   `"$TMP_DIR/pr-body-updated.md"` (avoiding `raw.githubusercontent.com`, which
   fails with `404` on private repositories and GitHub Enterprise Server) and
   update the PR description:
   ```markdown
   [![Watch demo video](<REPO_WEB_URL>/blob/media/pr-<PR_NUMBER>/cover.png?raw=true)](<REPO_WEB_URL>/blob/media/pr-<PR_NUMBER>/demo.webm?raw=true)

   [Download demo.webm](<REPO_WEB_URL>/blob/media/pr-<PR_NUMBER>/demo.webm?raw=true)
   ```
   ```bash
   gh pr edit "$PR_NUMBER" --body-file "$TMP_DIR/pr-body-updated.md"
   ```
4. After the PR is merged or closed, delete the remote media branch:
   ```bash
   git push origin --delete "media/pr-${PR_NUMBER}"
   ```

## Before / After Layout

Follow the 2-column Markdown table template in [SKILL.md](../SKILL.md):

- **PNG screenshots**: use `![Before](<before-url>)` and `![After](<after-url>)`
  inside the table cells.
- **Videos**: GitHub table cells require **bare** `https://github.com/user-attachments/assets/<uuid>`
  URLs (without `![...]()` prefix) to render inline `<video>` players, or you
  can stitch both videos into one synchronized asset via
  `capture_stitch_comparison` (`open-capture stitch before.webm after.webm -o comparison.webm`).
