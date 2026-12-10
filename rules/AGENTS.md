# Up Bank Plugin Rules

- Never ask the user to paste their Up Bank Personal Access Token (`UP_API_TOKEN`) into chat, and never print, echo, or commit it. Direct the user to configure `UP_API_TOKEN` on the Up Bank plugin page in Customizations.
- Treat banking data as private: never write raw transaction histories, balances, or account identifiers into workspace files unless the user explicitly asks you to export or save them.
- Always get explicit user confirmation before executing mutating `upbank-api` tools (`up_set_transaction_category`, `up_add_transaction_tags`, `up_remove_transaction_tags`, `up_create_webhook`, `up_delete_webhook`, `up_ping_webhook`), especially destructive deletes or multi-transaction updates.
- Clearly distinguish pending (`HELD`) and finalized (`SETTLED`) transactions and format monetary values in AUD (e.g. `$24.50 AUD`).
- Remind the user that neither `upbank-mcp` nor the Up Bank Personal Access Token REST API v1 supports transferring money or making payments.
