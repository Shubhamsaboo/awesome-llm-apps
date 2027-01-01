# Data layout

Private audit data lives **outside the skill repository** in a per-user data directory. The repository is public source and must never contain live notes, reports, ledgers, or evidence.

## Location

Resolution order for the data directory:

1. explicit `--workspace` / script argument;
2. `PERSONAL_SECURITY_HOME` environment variable;
3. `~/.personal-security` (computed from the user's home directory; portable across Linux, macOS, and Windows).

```text
$PERSONAL_SECURITY_HOME/
  README.md                # start-here index of the layout
  asset-register.md        # copy of templates/asset-register.md
  needs-user.md            # consolidated list of human-only actions
  check-results.jsonl      # append-only deterministic check ledger
  assets/A-001.md ...      # asset notes; copy of notes/asset-note.md
  notes/                   # worksheets and private maps (0600)
    asset-note.md          # template copy for new asset notes
    session-notes.md       # optional private label-to-identifier map
    evidence-packet.md     # template copy for redacted manual checks
    official-contacts.md   # official-contact worksheet
  reviews/A-001.md ...     # finding reviews
  reports/YYYY-MM-DD.md    # dated private report or snapshot
  reports/data/            # derived CSV exports (checks/assets/actions) — regenerate, never hand-edit
  evidence/                # redacted references only; no secrets
  work/                    # agent-created helper scripts/tools used during audits
  tmp/                     # disposable scratch output; safe to clean anytime
```

Initialize a new directory:

```bash
python3 scripts/init-workspace.py
# or choose a path:
PERSONAL_SECURITY_HOME=/path/to/private-data python3 scripts/init-workspace.py
```

Print the resolved path:

```bash
python3 scripts/workspace_path.py
```

The scripts reject a data directory inside the skill repository. Do not symlink the private data directory into the repo or a skill checkout.

## Agent working files and authority

This directory is the **only authoritative audit store**. Any file an agent creates during an audit — helper scripts, dumps, scratch output, downloaded evidence — goes under `$PERSONAL_SECURITY_HOME/` (`work/` for reusable scripts, `tmp/` for disposable output, `evidence/` for kept evidence). Nothing audit-related is written elsewhere.

Some stores are created by the agent harness itself, outside this directory — conversation summaries, agent memory databases, browser audit profiles, session transcripts. These are **host-managed byproducts**:

- They are readable context, never the system of record. If useful information exists only there, promote the generic part (status, lesson, decision) into this directory and leave the raw file untouched.
- They persist beyond the chat and may contain PII. Do not delete them (they hold useful history); minimize PII at source via the labels-only rule, and sweep them periodically for identifier patterns — report counts, never contents.
- Never rely on them for audit state: a different agent or session must be able to reconstruct the audit from this directory alone.

## Security boundary

- The default data directory is outside the public checkout, so someone with access to the skill source cannot read private data through the repository.
- Use private permissions (`0700` directories, `0600` files); `init-workspace.py` creates these by default.
- This is still only a local directory: the same OS user, processes running as that user, and root can read it. For stronger separation use a separate OS account or an encrypted volume, and unlock it only during the audit.
- Do not keep the data directory in cloud sync, a public backup, or the agent skills folder. If you back it up, encrypt the backup.
- Keep only redacted references in `evidence/`; follow the retention, sharing, and removal rules in [file-classification.md](file-classification.md).
- If a label needs a real identifier, keep the map only in the optional `~/.personal-security/notes/session-notes.md` (`0600`); all reports, reviews, notes, and ledgers use labels. If no real value is needed, leave it blank or delete the file.
- For the full map of canonical vs host-managed stores (agent transcripts, memory DBs, browser profiles), see [data-locations.md](data-locations.md).

## Classification and retention

Use [file-classification.md](file-classification.md) for the single set of sensitivity and lifecycle labels, retention rules, sharing rules, and derived disposition decisions. Runtime notes and reports carry the applicable label line described there.

## Check results

Every row in `check-results.jsonl` must match [check-results.schema.json](check-results.schema.json). Apply [finding-rules.md](finding-rules.md#exhaust-before-declaring-unknown) for `UNKNOWN`/`NOT_APPLICABLE`; record the collection modes attempted and remaining blocker in the row's fields/notes, and human-only blockers in the consolidated needs-user list. `check-results.py` also validates asset `Audit status` values from the private asset register and asset notes: `validated` needs at least one `PASS` row, `decided` needs a rationale, and `not_applicable` needs a reason. See [account-classification-and-prioritization.md](account-classification-and-prioritization.md).

```bash
python3 scripts/check-results.py --allow-empty
python3 scripts/check-results.py --coverage
```

Both commands use the resolved data directory by default. An empty ledger is allowed with `--allow-empty` for a new data directory; `--coverage` reports missing checks until result rows are recorded.
