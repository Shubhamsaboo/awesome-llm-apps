# Needs-user list

> One consolidated list for the audit. No passwords, PINs, OTPs, recovery codes,
> tokens, cookies, full account/card numbers, or PII. Use generic labels and asset
> IDs in chat and summaries; never repeat full email addresses or other identifiers.
> Keep the filled-in list in the private data directory; share only redacted summaries.
> If a detail needs a real identifier, point the user to the private report/review file
> and section; keep any mapping only in private `~/.personal-security/session-notes.md`.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

Collect human-only actions here during a full-register or single-item audit.
The agent should not stop the whole audit for each one: queue it, continue
other safe read-only checks, and return to it after the user resolves it.

## Human actions

| ID | Assets / checks | Exact action only the user can do | Why blocked | Status |
|---|---|---|---|---|
| U-01 | A-001 / recovery email | Open the email provider's account security settings and verify the recovery email | Needs user login / verification | Open |
|  |  |  |  |  |

## Notes

- Deduplicate by human action, not by asset: one phone unlock or bank login may resolve several checks.
- Do not ask the user for secrets; ask them to perform the step in the official app/site and confirm the resulting state.
- After the user completes an action, re-run the affected checks before changing an `UNKNOWN` row to `PASS` or `FAIL`.
