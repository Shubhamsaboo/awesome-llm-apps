# AI assistants & agents

> No credentials, tokens, OAuth codes, API keys or personal data in this file.

This is generic guidance; provider menus and agent capabilities change.

## 1. Inventory

- Assistant/agent account, app, provider and owner.
- What it can access: email, calendar, contacts, drive/files, messaging, payments, devices or other tools.
- MCP servers/plugins/connectors and any autonomous/standing actions.
- Who configured it, and whether it can act without confirmation.
- Check data use and retention with [data use & training](data-use-and-training.md).

## 2. Access & permissions

- Choose the access/automation path using [access and automation](../../references/access-and-automation.md); do not duplicate its decision order here.
- Review connected apps/OAuth grants and scopes; remove unused or overly broad access.
- Use least privilege; separate agent identity where possible; avoid standing payment or irreversible automation.
- Keep credentials in the password manager/secret store, not in notes or chat.
- Apply the data-use decision in [baseline-controls.md](../../references/baseline-controls.md#data-use-and-training--stop-by-default); a training-off setting does not restrict what the agent can access.
- Check for unexpected agents, tools, scheduled tasks or installed connectors.

## 3. Recovery / incident

- Revoke agent tokens/OAuth grants, change the account password, and rotate exposed API keys.
- Review action logs and connected tools; notify the provider.
- If money or personal data was involved, contact the bank/payment provider and report to 1930 / cybercrime.gov.in in India.
- Check other accounts using the same recovery email/phone.

## 4. Review

- New tools/scopes, agent behavior changes, breach alerts, credential changes.
- Confirm the agent still needs the access it has.
- Re-check data use/training, chat history retention, connector data, policy, and plan/tier changes.
