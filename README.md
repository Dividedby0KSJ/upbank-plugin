<img src="5%20REAL%20rating.png" alt="5 REAL rating" width="120" align="right" />

# Up Bank Antigravity Plugin

Connects Antigravity to both **Up's official read-only MCP server** (`https://mcp.up.com.au/mcp`) and the **Up Banking REST API v1** (`https://api.up.com.au/api/v1`).

> **Disclaimer:** This is an unofficial community plugin and is not affiliated with, endorsed by, or sponsored by Up or Bendigo and Adelaide Bank Limited.

## Included Components

- **MCP Server `upbank-mcp`** — Hosted Streamable HTTP connection to `https://mcp.up.com.au/mcp` using Up's OAuth 2.0 + PKCE sign-in (read-only access to accounts, Savers, and spending history).
- **MCP Server `upbank-api`** — Local Python stdio MCP server wrapping all Up Banking REST API v1 endpoints via your Personal Access Token (`UP_API_TOKEN`), adding:
  - Filtered account & transaction queries (`HELD`/`SETTLED`, RFC-3339 date ranges, categories, tags, cursor pagination)
  - Transaction categorization (`PATCH /transactions/{id}/relationships/category`)
  - Tag management (`POST` / `DELETE /transactions/{id}/relationships/tags`)
  - Receipt attachments (`GET /attachments`, `GET /attachments/{id}`)
  - Webhook lifecycle & logs (`GET`/`POST`/`DELETE /webhooks`, `ping`, `logs`)
- **Skill `upbank`** — Guides the agent on choosing between `upbank-mcp` and `upbank-api`, Up transaction/category/tag semantics, and pagination.
- **Rules (`rules/AGENTS.md`)** — Enforces secret hygiene, AUD/`HELD`-vs-`SETTLED` clarity, and confirmation before write operations.

## Prerequisites

- **Python 3.10+** with `python3` available on your `PATH` (uses Python's standard library only—no external `pip` packages required).
  - **Windows note:** If the Microsoft Store `python3` App Execution Alias intercepts `python3`, either disable the alias under **Settings → Apps → Advanced app settings → App execution aliases** or update `"command"` in `mcp_config.json` to point to your installed Python executable.

## Setup

### 1. Configure `UP_API_TOKEN` (for `upbank-api`)

1. Generate a Personal Access Token in the Up app (**Swipe right → Data sharing → Personal Access Token**) or via [api.up.com.au/getting_started](https://api.up.com.au/getting_started).
2. Open this plugin's page in **Customizations → Installed → Up Bank**, paste your `up:pat:...` token into **`UP_API_TOKEN`**, and enable the plugin.

> Note: Keep `UP_API_TOKEN` private. If you only want read-only `upbank-mcp` access temporarily, you can disable `upbank-api` in `mcp_config.json`, though configuring `UP_API_TOKEN` unlocks full API v1 access.

### 2. Sign in to `upbank-mcp` (OAuth)

1. In **Customizations → Installed** (or under **MCP Servers**), click **Authenticate** next to `upbank_upbank-mcp` (or `upbank-mcp`).
2. Complete the Up OAuth sign-in in your browser and confirm the approval prompt in the Up mobile app.

## Revoking Access

- **Up MCP (OAuth):** Open the Up app → **Profile → Data sharing** and revoke the connection.
- **Personal Access Token:** Revoke or regenerate your token in the Up app under **Data sharing → Personal Access Token**.

---

## AI Disclosure

- **Development:** This repository—including `plugin.json`, `mcp_config.json`, the Python stdio MCP server (`scripts/upbank_api_mcp.py`), the `upbank` skill and API reference, rules, and documentation—was designed, written, tested, and iterated with AI coding assistance under the repository owner's direction, live testing, and review.
- **Runtime AI Usage:** When enabled in Antigravity (or another compatible MCP client), this plugin connects the AI agent to Up Bank's official read-only MCP server (`https://mcp.up.com.au/mcp`) and the Up Banking REST API v1 (`https://api.up.com.au/api/v1`) to read account/transaction data and execute user-approved category, tag, and webhook actions.
- **Responsibility:** Review all scripts and configuration before use, keep your `UP_API_TOKEN` private, and verify any transaction category, tag, or webhook changes against your Up app.
