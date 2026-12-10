# Up Banking REST API v1 Reference

- **Base URL:** `https://api.up.com.au/api/v1`
- **Authentication:** `Authorization: Bearer <UP_API_TOKEN>` (Personal Access Token starting with `up:pat:`)
- **Official Docs:** `https://developer.up.com.au/` and `https://api.up.com.au/getting_started`

## Endpoints Mapped to `upbank-api` MCP Tools

| Endpoint | Tool | Notes |
| --- | --- | --- |
| `GET /util/ping` | `up_ping` | Verifies token and returns `meta.id` and `meta.statusEmoji` |
| `GET /accounts` | `up_list_accounts` | Filter by `account_type` (`SAVER`, `TRANSACTIONAL`, `HOME_LOAN`) and `ownership_type` (`INDIVIDUAL`, `JOINT`) |
| `GET /accounts/{id}` | `up_get_account` | Returns single account resource and balance |
| `GET /transactions` & `GET /accounts/{accountId}/transactions` | `up_list_transactions` | Pass `account_id` to scope to one account; filter by `status` (`HELD`, `SETTLED`), `since`, `until` (RFC-3339), `category`, `tag` |
| `GET /transactions/{id}` | `up_get_transaction` | Full transaction details including `rawText`, `message`, `cardPurchaseMethod`, `foreignAmount`, `cashback`, `roundUp` |
| `GET /categories` | `up_list_categories` | Optional `parent` category ID filter |
| `GET /categories/{id}` | `up_get_category` | Single category resource |
| `PATCH /transactions/{transactionId}/relationships/category` | `up_set_transaction_category` | Sets `category_id` (or `null` to de-categorize) |
| `GET /tags` | `up_list_tags` | Paginated list of tags currently in use |
| `POST /transactions/{transactionId}/relationships/tags` | `up_add_transaction_tags` | Adds 1..6 tag labels (`up` limit: max 6 tags per transaction) |
| `DELETE /transactions/{transactionId}/relationships/tags` | `up_remove_transaction_tags` | Removes one or more tag labels |
| `GET /attachments` | `up_list_attachments` | Lists transaction receipt/file attachments |
| `GET /attachments/{id}` | `up_get_attachment` | Returns attachment metadata including expiring `fileURL` |
| `GET /webhooks` | `up_list_webhooks` | Lists configured webhooks |
| `POST /webhooks` | `up_create_webhook` | `url` (max 300 chars), optional `description` (max 64 chars). Returns `secretKey` once |
| `GET /webhooks/{id}` | `up_get_webhook` | Retrieves webhook configuration |
| `DELETE /webhooks/{id}` | `up_delete_webhook` | Permanently deletes webhook |
| `POST /webhooks/{webhookId}/ping` | `up_ping_webhook` | Triggers a `PING` webhook delivery event |
| `GET /webhooks/{webhookId}/logs` | `up_list_webhook_logs` | Lists webhook delivery attempts and HTTP status logs |

## Pagination

List endpoints use opaque cursor pagination via `links.prev` and `links.next`:
- Use `page_size` (`1`–`100`) to control page length.
- Pass `links.next` directly as `next_url` to fetch the next page, or set `max_pages` (`1`–`20`) to aggregate multiple pages in one tool call.

## Webhooks & Signature Verification

Webhook event types: `TRANSACTION_CREATED`, `TRANSACTION_SETTLED`, `TRANSACTION_DELETED`, `PING`.
Up signs every webhook POST payload using HMAC-SHA256 with the webhook's `secretKey` and sends the hex digest in the `X-Up-Signature` header.
