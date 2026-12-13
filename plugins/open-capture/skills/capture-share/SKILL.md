---
name: capture-share
description: >-
  Uploads approved demo videos or screenshots and formats single-item or
  Before/After Markdown for GitHub pull requests and GitLab merge requests. Use
  this skill after a user has reviewed and approved a local open-capture draft.
---

# Share Approved Media on PRs & MRs

> [!IMPORTANT]
> **Mandatory Approval Gate**: Never upload files, create branches, push commits, or edit a remote PR/MR description or comment until the user has reviewed the local draft and explicitly approved sharing it.

## 1. Choose the Presentation Layout

### Single Demo Video or Screenshot

Provide a short 1-line summary above the media link or embed so reviewers know
what to inspect:

```markdown
### Demo

Demonstrates the updated filter bar clearing active selections in one click.

<media-url-or-markdown-image>
```

### Before / After Comparison (2-Column Markdown Table)

Use a side-by-side 2-column Markdown table for matched Before/After pairs:

```markdown
### Visual Comparison

| Before | After |
| :---: | :---: |
| ![Before](<before-image-url>) | ![After](<after-image-url>) |
```

For Before/After **videos**:

- On GitHub, place **bare** `https://github.com/user-attachments/assets/<uuid>`
  video URLs inside the table cells (without `![...]()` image syntax) so GitHub
  renders inline `<video>` players, OR
- Generate a single synchronized side-by-side video with
  `capture_stitch_comparison`
  (`open-capture stitch before.webm after.webm -o comparison.webm`) and upload
  that single asset.

## 2. Follow the Host-Specific Upload Playbook

Read the reference matching the repository's forge before running upload
commands:

- **GitHub**: [github.md](./references/github.md) — covers `gh pr edit --attach`
  (when supported by the installed `gh` CLI), user drag-and-drop or binary
  `uploads.github.com` user-attachment upload, and the last-resort orphan media
  branch fallback with host-aware cover PNG preview.
- **GitLab**: [gitlab.md](./references/gitlab.md) — covers
  `POST /api/v4/projects/:id/uploads` via `glab api --form` or `curl`, Markdown
  embed assembly, and MR description/note updates.

## 3. Verify Before Posting

1. Confirm CLI authentication (`gh auth status` on GitHub; `glab auth status` or
   `GITLAB_TOKEN` on GitLab, including self-hosted `GITLAB_HOST` instances).
2. Confirm file format and size fit host limits (GitHub: `<= 10 MB` for
   free and standard repositories; GitLab: check the project/instance maximum
   attachment size, typically 10–100 MB — reduce `render.width`/`render.fps` or
   trim clips in [`capture-edit`](../capture-edit/SKILL.md) if needed).
3. Confirm no unredacted tokens, secrets, or local filesystem paths appear in
   the media or Markdown caption.
4. Preserve all existing PR/MR body sections when updating — append or replace
   only the designated Demo / Visual Comparison section.
5. Report the updated PR/MR URL and uploaded asset link(s) back to the user.
