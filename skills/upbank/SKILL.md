---
name: upbank
description: >-
  Query and manage Up Bank accounts, Savers, transactions, categories, tags,
  attachments, and webhooks using Up's official read-only MCP server
  (upbank-mcp) and the Up Banking REST API v1 MCP server (upbank-api). Use when
  the user asks about Up Bank balances, spending summaries, transaction search,
  categorizing, tagging, receipts/attachments, or Up webhooks.
---

# Up Bank Integration

This plugin provides two complementary MCP servers under the `upbank` bundle:

1. **`upbank-mcp`** (`https://mcp.up.com.au/mcp`) — Up's official **read-only** OAuth MCP server for conversational exploration of accounts, Savers, and spending history.
2. **`upbank-api`** (local stdio MCP server backed by `UP_API_TOKEN`) — Direct **Up Banking REST API v1** access (`https://api.up.com.au/api/v1`) covering reads plus **category updates, tag management, attachment retrieval, and webhook management**.

## Choosing the Right Server

| Task | Preferred server | Why |
| --- | --- | --- |
| Quick read-only Q&A (balances, spending trends, subscriptions) | `upbank-mcp` (or `upbank-api` if OAuth isn't signed in) | `upbank-mcp` is Up's official read-only OAuth server |
| Exact REST filtering (`since`/`until`, `HELD`/`SETTLED`, `account_id`, `tag`, `category`) | `upbank-api` | Full Up API v1 query parameter and cursor control |
| Assign or clear a transaction's category | `upbank-api` (`up_set_transaction_category`) | Write capability requires Personal Access Token |
| Add or remove transaction tags | `upbank-api` (`up_add_transaction_tags`, `up_remove_transaction_tags`) | Write capability requires Personal Access Token |
| Inspect/fetch receipt attachments | `upbank-api` (`up_list_attachments`, `up_get_attachment`) | Exposes expiring `fileURL` links |
| Create, test, inspect, or delete webhooks | `upbank-api` (`up_*_webhook*`) | Requires Personal Access Token |

## Up Bank Scope Clarification

Up's Personal Access Token REST API v1 supports **reading banking data, categorizing transactions, tagging transactions, reading attachments, and managing webhooks** — it does **not** expose endpoints to transfer funds or initiate payments. Tell the user clearly if they ask to move money or make a payment (those actions must be done in the Up mobile app).

## Workflow Guidelines

1. **Verify connectivity if needed**:
   - If `upbank-mcp` reports unauthorized, instruct the user to click **Authenticate** on `upbank-mcp` in Customizations / MCP Servers and approve the prompt in the Up app.
   - If `upbank-api` reports missing `UP_API_TOKEN`, instruct the user to configure `UP_API_TOKEN` on the `upbank` plugin page in Customizations (never ask them to paste the token into chat).
   - Call `up_ping` to verify a Personal Access Token before running multi-step workflows if auth status is unclear.
2. **Respect transaction semantics**:
   - Amounts include `value` (decimal string, e.g. `"-14.50"`) and `valueInBaseUnits` (integer cents, e.g. `-1450`) in `AUD`. Negative values are outgoing debits/spending; positive values are incoming credits/refunds.
   - Distinguish `HELD` (pending; impacts `availableBalance`) from `SETTLED` (finalized; impacts `currentBalance`).
   - Account types are `TRANSACTIONAL` (Spending), `SAVER` (Savers), and `HOME_LOAN`; ownership types are `INDIVIDUAL` and `JOINT` (2Up).
3. **Confirm before mutations**:
   - Before calling `up_set_transaction_category`, `up_add_transaction_tags`, `up_remove_transaction_tags`, `up_create_webhook`, `up_delete_webhook`, or `up_ping_webhook`, summarize the target transaction(s)/webhook and intended changes and get explicit user confirmation.
   - When categorizing, fetch `up_list_categories` first so you pass a valid category `id` (or `null` to de-categorize).
   - Note that Up enforces a maximum of **6 tags per transaction**.
   - When creating a webhook (`up_create_webhook`), highlight that `secretKey` is returned **only once** in the creation response and warn the user to store it securely for `X-Up-Signature` HMAC-SHA256 verification.

For full Up API v1 endpoint parameters, pagination behavior, and webhook event payloads, read `references/up-api-v1.md`.
