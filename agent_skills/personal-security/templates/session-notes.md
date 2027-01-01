# Private session notes

> Private label-to-identifier map only. Keep the filled-in copy in the private data directory (`~/.personal-security/session-notes.md` by default), never in the repository. Store the minimum real identifiers needed to connect labels to accounts; do not store passwords, PINs, OTPs, recovery codes, tokens, cookies, or full message bodies.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

Use labels and asset IDs in chat, reports, reviews, ledgers, and the [needs-user list](needs-user.md). This file is the only place where a label may map to a real identifier. If a real value is not operationally needed, leave it blank and rely on the label alone.

| Label / asset ID | Field | Real identifier / note | Why needed | Review / delete |
|---|---|---|---|---|
| Email A (A-001) | Sign-in address |  |  |  |
| Recovery email B (A-017) | Sign-in address |  |  |  |
| Phone A (A-003) | Recovery phone |  |  |  |

## Rules

- Never copy a value from this file into chat, a public file, or a shared report.
- When the user needs a sensitive detail, point them to the private report/review file and section; let them open it locally.
- Remove rows that are no longer needed and delete the file when it is no longer required.
