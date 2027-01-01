# File classification and disposition

This is the single source of truth for classifying repository and runtime files and for deciding what to keep, archive, or consider removing. Do not repeat these rules in templates, guides, or scripts; reference this file and apply the labels that fit the file. Asset priority and audit status live in [account-classification-and-prioritization.md](account-classification-and-prioritization.md).

## How to label a file

Public source, documentation, and templates are `public` and `current` by location; they do not need a label unless an exception applies. Working records and reports use one line near the top, before the first `##` section:

```text
Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
```

Only `sensitivity` and `lifecycle` are source labels. `review_after` is optional runtime metadata (not a source label); omit it when not applicable. Disposition is derived from the labels and the file origin using the rules below. A `hold` lifecycle overrides every removal or archive decision. Missing or placeholder labels default to `sensitivity=sensitive` and `lifecycle=review_due` for runtime files, so an unclassified file is reviewed rather than removed.

File origins are determined by location and Git state:

- `source` / `template` — tracked public repository files; default `public` / `current`.
- `generated` — ignored local build/diagram/video artifacts; default `internal` / `obsolete`.
- `runtime` — files under `$PERSONAL_SECURITY_HOME` or `~/.personal-security`; default `sensitive` / `review_due`.

## Retention and sharing

- Keep `check-results.jsonl` append-only. Rotate or archive yearly or after 12 months and encrypt the archive at rest.
- Keep reports and evidence only as long as needed for the audit, incident, or backup purpose. Archive older reports by default; delete only after the removal guards and explicit approval.
- Runtime files may set `review_after=YYYY-MM-DD`. When that date has passed: a `current` file is derived as `review`, a `review_due` file is derived as `archive`, and a `hold` file remains `hold`. This ages files without deleting them; deletion still needs the removal guards and explicit approval.
- Check retention at the yearly review. Respect legal or incident holds before deleting or archiving anything.
- Use generic labels such as `Email A`, `Bank A`, or `Phone A`.
- Before sharing a report or writing chat output, follow the output rules in [evidence-collection.md](evidence-collection.md#chat-output-and-transcripts); remove account email addresses, phone numbers, family names, hostnames, IP addresses, and other PII. Keep labels in reports/reviews/ledgers; use [session-notes.md](../templates/session-notes.md) only as the optional private label-to-identifier map.
- Keep only redacted references in `evidence/`; delete raw screenshots after extracting the needed observation. Never store passwords, PINs, OTPs, recovery codes, tokens, cookies, full account/card numbers, ID scans, statements, health records, or full message bodies.
- Repository-local `workspace/`, `reports/`, `evidence/`, and `private/` paths are ignored as a safety guardrail only. They are not supported runtime locations.

## Removal guards

A `remove_candidate` is never deleted automatically. All guards must hold, and the user must explicitly approve deletion:

1. No legal, incident, open-finding, or retention hold.
2. No current file, asset register row, finding, report, or handoff still references it.
3. A generated artifact is reproducible from tracked source, or a verified backup exists.
4. The applicable retention period has ended and removal is approved.

## Machine-readable rules

The JSON block below is the authoritative vocabulary and rule table used by [classify.py](../scripts/classify.py). Update it here only.

```json
{
  "schema_version": 1,
  "sensitivity": {
    "public": "Publishable repository source, documentation, templates, and public checks; contains no private data.",
    "internal": "Local generated or non-published material; not private account content but not intended for publication.",
    "sensitive": "Private runtime notes, reports, evidence, and ledgers; never commit or share publicly.",
    "regulated": "Private data with legal, health, financial, or identity sensitivity; restrict access, sharing, and retention.",
    "unknown": "Not classified; treat as private and do not remove."
  },
  "lifecycle": {
    "current": "Current source of truth or actively used record; review date has not passed.",
    "review_due": "Past next review, unverified, or missing classification; review before deciding disposition.",
    "obsolete": "Old format, generated build artifact, or unsupported path; not authoritative source.",
    "superseded": "Replaced by a newer file, report, or artifact and kept only for history or retention.",
    "hold": "Legal, incident, open-finding, or retention hold; never remove or alter until it clears."
  },
  "disposition": {
    "keep": "Current and needed.",
    "review": "Review needed before keeping, archiving, or removing.",
    "archive": "Retain outside active use, encrypted or access-restricted, until retention ends.",
    "remove_candidate": "Candidate for removal only after every removal guard and explicit approval.",
    "hold": "Do not remove or alter until the hold clears."
  },
  "origins": {
    "source": {
      "sensitivity": "public",
      "lifecycle": "current"
    },
    "template": {
      "sensitivity": "public",
      "lifecycle": "current"
    },
    "generated": {
      "sensitivity": "internal",
      "lifecycle": "obsolete"
    },
    "runtime": {
      "sensitivity": "sensitive",
      "lifecycle": "review_due"
    }
  },
  "disposition_rules": [
    {
      "lifecycle": ["hold"],
      "disposition": "hold"
    },
    {
      "lifecycle": ["current"],
      "disposition": "keep"
    },
    {
      "lifecycle": ["review_due"],
      "disposition": "review"
    },
    {
      "lifecycle": ["obsolete", "superseded"],
      "origin": ["generated"],
      "disposition": "remove_candidate"
    },
    {
      "lifecycle": ["obsolete", "superseded"],
      "disposition": "archive"
    }
  ],
  "aging_rules": {
    "metadata": "review_after",
    "origin": "runtime",
    "when_passed": {
      "current": "review",
      "review_due": "archive"
    }
  }
}
```
