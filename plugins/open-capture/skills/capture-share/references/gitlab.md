# GitLab MR Media Upload Playbook

Only execute these upload steps **after** the user has reviewed the local draft
and explicitly approved uploading or posting to GitLab.

## Pre-Flight Checks

1. Verify `glab` CLI authentication (including self-hosted GitLab instances via
   `GITLAB_HOST`, or confirm a `GITLAB_TOKEN` with `api` scope) and confirm
   `jq` is available (use `node -e` as a fallback if `jq` is not installed):
   ```bash
   glab auth status
   ```
2. Check file size against the GitLab project or instance maximum attachment
   limit (typically 10–100 MB; if larger, lower `render.width` or `render.fps`
   in `screenplay.json` and re-render).
3. Create an isolated temporary directory and fetch the **raw** MR description
   Markdown via the REST API so `glab mr view` CLI headers are not mixed into
   the body:
   ```bash
   TMP_DIR="$(mktemp -d)"
   trap 'rm -rf "$TMP_DIR"' EXIT
   glab api "projects/:fullpath/merge_requests/<MR_IID>" | jq -r '.description // ""' > "$TMP_DIR/mr-body.md"
   ```
   - `:fullpath` is automatically expanded by `glab` to the current repository's
     URL-encoded `namespace%2Fproject` path.
   - `<MR_IID>` is the project-scoped merge request number without the leading
     `!` (for example, `42` for `!42`).

## Option A: Upload via `glab` CLI (Recommended)

Upload each video (`.webm` / `.mp4`) or screenshot (`.png`) to the project
uploads endpoint using `--form` (do **not** use `-F "file=@..."`, which sends a
JSON field in `glab api` and fails with HTTP `400 file is missing`):

```bash
glab api --method POST "projects/:fullpath/uploads" --form "file=@./demo.webm"
```

## Option B: Upload via `curl` & GitLab REST API

When calling the GitLab REST API directly (supporting both `gitlab.com` and
self-hosted `GITLAB_HOST` instances, where `PROJECT_ID` is the numeric project
ID or URL-encoded `namespace%2Fproject`), normalize `GITLAB_HOST` so a bare
hostname receives `https://` and pass `PRIVATE-TOKEN` via `curl -K -` stdin
(avoiding token exposure in `ps` process arguments):

```bash
GITLAB_BASE_URL="${GITLAB_HOST:-https://gitlab.com}"
case "$GITLAB_BASE_URL" in
  http://*|https://*) ;;
  *) GITLAB_BASE_URL="https://${GITLAB_BASE_URL}" ;;
esac

printf 'header = "PRIVATE-TOKEN: %s"\n' "${GITLAB_TOKEN}" \
  | curl --fail-with-body -sS -K - \
    --request POST \
    --form "file=@./demo.webm" \
    "${GITLAB_BASE_URL}/api/v4/projects/${PROJECT_ID}/uploads"
```

Both Option A and Option B return JSON containing a ready-to-embed `markdown`
string (e.g., `![demo](/uploads/<hash>/demo.webm)`), `full_path`, and `url`.

## Embedding & Updating the MR

Assemble the single-item `### Demo` block or 2-column `### Visual Comparison`
table in `"$TMP_DIR/mr-body-updated.md"` following [SKILL.md](../SKILL.md):

- **Single video or image**: Paste the returned `.markdown` string directly.
  GitLab renders `![demo](/uploads/<hash>/demo.webm)` and `.mp4` uploads inside
  an inline `<video>` player.
- **Before / After comparison**: Place both returned `.markdown` strings into
  the 2-column Markdown table from [SKILL.md](../SKILL.md), or generate a single
  synchronized side-by-side asset with `capture_stitch_comparison`
  (`open-capture stitch before.webm after.webm -o comparison.webm`) and upload
  that single file.

Update the MR description via a JSON `PUT` payload on stdin so large Markdown
descriptions do not hit shell argument length limits:

```bash
jq -Rs '{description: .}' "$TMP_DIR/mr-body-updated.md" \
  | glab api --method PUT "projects/:fullpath/merge_requests/<MR_IID>" --input -
```

Or post as an MR discussion comment via stdin JSON:

```bash
jq -Rs '{body: .}' "$TMP_DIR/mr-comment.md" \
  | glab api --method POST "projects/:fullpath/merge_requests/<MR_IID>/notes" --input -
```
