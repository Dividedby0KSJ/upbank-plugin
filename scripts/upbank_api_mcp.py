#!/usr/bin/env python3
"""Zero-dependency MCP stdio server for the Up Banking REST API v1."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API_BASE_URL = "https://api.up.com.au/api/v1"
SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
SERVER_INFO = {
    "name": "upbank-api",
    "version": "1.0.0",
}
SERVER_INSTRUCTIONS = (
    "Provides authenticated access to the Up Banking REST API v1 using a Personal Access "
    "Token (UP_API_TOKEN). Supports accounts, transactions, categories (read + categorize), "
    "tags (read + add/remove), attachments, and webhooks (read + create/delete/ping/logs). "
    "For general read-only spending questions when OAuth is connected, prefer upbank-mcp."
)
DEFAULT_TIMEOUT_SECONDS = 30
MAX_PAGINATED_PAGES = 20


class UpApiError(RuntimeError):
    """Raised when configuration, input validation, or an Up API call fails."""


def _get_token() -> str:
    """Return a configured UP_API_TOKEN or raise an actionable setup error."""
    token = os.environ.get("UP_API_TOKEN", "").strip()
    if not token or token == "${UP_API_TOKEN}":
        raise UpApiError(
            "UP_API_TOKEN is not configured. Open the Up Bank plugin settings in "
            "Antigravity Customizations and paste your Personal Access Token "
            "(starts with 'up:pat:') from Up app -> Swipe right -> Data sharing -> "
            "Personal Access Token (https://api.up.com.au/getting_started)."
        )
    return token


def _redact_token(text: str, token: str) -> str:
    """Ensure the Personal Access Token never leaks in error messages."""
    if token and token in text:
        return text.replace(token, "[REDACTED]")
    return text


def _quote_segment(value: str, field_name: str) -> str:
    """Validate and URL-encode a required path parameter."""
    cleaned = str(value).strip() if value is not None else ""
    if not cleaned:
        raise UpApiError(f"Missing required parameter '{field_name}'.")
    return urllib.parse.quote(cleaned, safe="")


def _validate_next_url(next_url: str) -> str:
    """Ensure pagination URLs strictly target the Up API v1 origin."""
    cleaned = next_url.strip()
    if not cleaned.startswith(f"{API_BASE_URL}/"):
        raise UpApiError(
            "Invalid 'next_url': pagination URLs must start with "
            f"'{API_BASE_URL}/'."
        )
    return cleaned


def _clamp_max_pages(raw_value: Any) -> int:
    """Bound automatic page fetching to avoid excessive API calls."""
    if raw_value is None:
        return 1
    try:
        pages = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise UpApiError("'max_pages' must be an integer.") from exc
    if pages < 1:
        return 1
    return min(pages, MAX_PAGINATED_PAGES)


def _clamp_page_size(raw_value: Any) -> int | None:
    """Validate Up API page[size] parameter (1..100)."""
    if raw_value is None:
        return None
    try:
        size = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise UpApiError("'page_size' must be an integer.") from exc
    if size < 1 or size > 100:
        raise UpApiError("'page_size' must be between 1 and 100.")
    return size


def _build_url(path: str, query_params: dict[str, Any] | None = None) -> str:
    """Construct an Up API URL with non-empty query parameters."""
    url = f"{API_BASE_URL}{path}"
    if not query_params:
        return url
    filtered = [
        (key, str(val))
        for key, val in query_params.items()
        if val is not None and str(val) != ""
    ]
    if not filtered:
        return url
    return f"{url}?{urllib.parse.urlencode(filtered)}"


def _request_json(
    method: str,
    url: str,
    body: dict[str, Any] | None = None,
    opener: Any = urllib.request.urlopen,
) -> dict[str, Any]:
    """Execute an authenticated HTTP request against Up API v1."""
    token = _get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "antigravity-upbank-plugin/1.0.0",
    }
    data_bytes: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with opener(req, timeout=DEFAULT_TIMEOUT_SECONDS) as resp:
            status = getattr(resp, "status", resp.getcode())
            raw_bytes = resp.read()
            if status == 204 or not raw_bytes:
                return {"status": status, "ok": True}
            return json.loads(raw_bytes.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw_err = exc.read().decode("utf-8", errors="replace")
        detail = _redact_token(raw_err, token)
        try:
            parsed = json.loads(detail)
            errors = parsed.get("errors")
            if isinstance(errors, list) and errors:
                summary = "; ".join(
                    f"{e.get('status', exc.code)} {e.get('title', 'Error')}: "
                    f"{e.get('detail', '')}".strip()
                    for e in errors
                )
                raise UpApiError(f"Up API HTTP {exc.code}: {summary}") from exc
        except json.JSONDecodeError:
            pass
        raise UpApiError(f"Up API HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        msg = _redact_token(str(exc.reason), token)
        raise UpApiError(f"Network error contacting Up API: {msg}") from exc


def _fetch_paginated(
    first_url: str,
    max_pages: int,
    opener: Any = urllib.request.urlopen,
) -> dict[str, Any]:
    """Fetch one or more cursor-paginated pages from an Up API list endpoint."""
    first_resp = _request_json("GET", first_url, opener=opener)
    if max_pages <= 1:
        return first_resp

    combined_data = list(first_resp.get("data", []))
    current = first_resp
    pages_fetched = 1

    while pages_fetched < max_pages:
        next_link = (current.get("links") or {}).get("next")
        if not next_link:
            break
        validated_next = _validate_next_url(next_link)
        current = _request_json("GET", validated_next, opener=opener)
        combined_data.extend(current.get("data", []))
        pages_fetched += 1

    return {
        "data": combined_data,
        "links": current.get("links", {}),
        "meta": {
            "pagesFetched": pages_fetched,
            "totalItemsReturned": len(combined_data),
        },
    }


def _list_resource(
    path: str,
    query_params: dict[str, Any],
    args: dict[str, Any],
    opener: Any = urllib.request.urlopen,
) -> dict[str, Any]:
    """Shared handler for paginated list endpoints supporting next_url and max_pages."""
    next_url = args.get("next_url")
    url = _validate_next_url(next_url) if next_url else _build_url(path, query_params)
    max_pages = _clamp_max_pages(args.get("max_pages"))
    return _fetch_paginated(url, max_pages=max_pages, opener=opener)


def _tag_payload(tags: Any) -> dict[str, Any]:
    """Build Up API tag relationship payload from a non-empty list of tag strings."""
    if not isinstance(tags, list) or not tags:
        raise UpApiError("'tags' must be a non-empty array of tag strings.")
    cleaned = [str(tag).strip() for tag in tags if str(tag).strip()]
    if not cleaned:
        raise UpApiError("'tags' must contain at least one non-empty tag string.")
    return {"data": [{"type": "tags", "id": tag} for tag in cleaned]}


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------

def _handle_ping(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    return _request_json("GET", _build_url("/util/ping"), opener=opener)


def _handle_list_accounts(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    query = {
        "page[size]": _clamp_page_size(args.get("page_size")),
        "filter[accountType]": args.get("account_type"),
        "filter[ownershipType]": args.get("ownership_type"),
    }
    return _list_resource("/accounts", query, args, opener=opener)


def _handle_get_account(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    account_id = _quote_segment(args.get("account_id", ""), "account_id")
    return _request_json("GET", _build_url(f"/accounts/{account_id}"), opener=opener)


def _handle_list_transactions(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    account_id = args.get("account_id")
    path = (
        f"/accounts/{_quote_segment(account_id, 'account_id')}/transactions"
        if account_id
        else "/transactions"
    )
    query = {
        "page[size]": _clamp_page_size(args.get("page_size")),
        "filter[status]": args.get("status"),
        "filter[since]": args.get("since"),
        "filter[until]": args.get("until"),
        "filter[category]": args.get("category"),
        "filter[tag]": args.get("tag"),
    }
    return _list_resource(path, query, args, opener=opener)


def _handle_get_transaction(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    tx_id = _quote_segment(args.get("transaction_id", ""), "transaction_id")
    return _request_json("GET", _build_url(f"/transactions/{tx_id}"), opener=opener)


def _handle_list_categories(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    query = {"filter[parent]": args.get("parent")}
    return _request_json("GET", _build_url("/categories", query), opener=opener)


def _handle_get_category(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    category_id = _quote_segment(args.get("category_id", ""), "category_id")
    return _request_json("GET", _build_url(f"/categories/{category_id}"), opener=opener)


def _handle_set_transaction_category(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    tx_id = _quote_segment(args.get("transaction_id", ""), "transaction_id")
    if "category_id" not in args:
        raise UpApiError(
            "Missing 'category_id'. Provide a category ID string or null to de-categorize."
        )
    category_id = args.get("category_id")
    if category_id is None:
        payload: dict[str, Any] = {"data": None}
    else:
        cleaned = str(category_id).strip()
        if not cleaned:
            raise UpApiError("'category_id' cannot be an empty string; pass null to clear.")
        payload = {"data": {"type": "categories", "id": cleaned}}
    result = _request_json(
        "PATCH",
        _build_url(f"/transactions/{tx_id}/relationships/category"),
        body=payload,
        opener=opener,
    )
    result["transaction_id"] = args["transaction_id"]
    result["category_id"] = category_id
    return result


def _handle_list_tags(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    query = {"page[size]": _clamp_page_size(args.get("page_size"))}
    return _list_resource("/tags", query, args, opener=opener)


def _handle_add_transaction_tags(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    tx_id = _quote_segment(args.get("transaction_id", ""), "transaction_id")
    payload = _tag_payload(args.get("tags"))
    if len(payload["data"]) > 6:
        raise UpApiError("Up API allows at most 6 tags per transaction.")
    result = _request_json(
        "POST",
        _build_url(f"/transactions/{tx_id}/relationships/tags"),
        body=payload,
        opener=opener,
    )
    result["transaction_id"] = args["transaction_id"]
    result["added_tags"] = [item["id"] for item in payload["data"]]
    return result


def _handle_remove_transaction_tags(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    tx_id = _quote_segment(args.get("transaction_id", ""), "transaction_id")
    payload = _tag_payload(args.get("tags"))
    result = _request_json(
        "DELETE",
        _build_url(f"/transactions/{tx_id}/relationships/tags"),
        body=payload,
        opener=opener,
    )
    result["transaction_id"] = args["transaction_id"]
    result["removed_tags"] = [item["id"] for item in payload["data"]]
    return result


def _handle_list_attachments(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    return _list_resource("/attachments", {}, args, opener=opener)


def _handle_get_attachment(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    attachment_id = _quote_segment(args.get("attachment_id", ""), "attachment_id")
    return _request_json("GET", _build_url(f"/attachments/{attachment_id}"), opener=opener)


def _handle_list_webhooks(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    query = {"page[size]": _clamp_page_size(args.get("page_size"))}
    return _list_resource("/webhooks", query, args, opener=opener)


def _handle_create_webhook(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    url_val = str(args.get("url", "")).strip()
    if not url_val.startswith(("http://", "https://")):
        raise UpApiError("'url' must be a valid HTTP or HTTPS URL (max 300 chars).")
    if len(url_val) > 300:
        raise UpApiError("'url' must not exceed 300 characters.")
    attributes: dict[str, Any] = {"url": url_val}
    description = args.get("description")
    if description is not None:
        desc_str = str(description).strip()
        if len(desc_str) > 64:
            raise UpApiError("'description' must not exceed 64 characters.")
        attributes["description"] = desc_str or None
    payload = {"data": {"attributes": attributes}}
    return _request_json("POST", _build_url("/webhooks"), body=payload, opener=opener)


def _handle_get_webhook(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    webhook_id = _quote_segment(args.get("webhook_id", ""), "webhook_id")
    return _request_json("GET", _build_url(f"/webhooks/{webhook_id}"), opener=opener)


def _handle_delete_webhook(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    webhook_id = _quote_segment(args.get("webhook_id", ""), "webhook_id")
    result = _request_json("DELETE", _build_url(f"/webhooks/{webhook_id}"), opener=opener)
    result["deleted_webhook_id"] = args["webhook_id"]
    return result


def _handle_ping_webhook(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    webhook_id = _quote_segment(args.get("webhook_id", ""), "webhook_id")
    return _request_json("POST", _build_url(f"/webhooks/{webhook_id}/ping"), opener=opener)


def _handle_list_webhook_logs(args: dict[str, Any], opener: Any) -> dict[str, Any]:
    webhook_id = _quote_segment(args.get("webhook_id", ""), "webhook_id")
    query = {"page[size]": _clamp_page_size(args.get("page_size"))}
    return _list_resource(f"/webhooks/{webhook_id}/logs", query, args, opener=opener)


def _read_only_annotations() -> dict[str, bool]:
    return {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }


def _write_annotations(*, destructive: bool = False, idempotent: bool = False) -> dict[str, bool]:
    return {
        "readOnlyHint": False,
        "destructiveHint": destructive,
        "idempotentHint": idempotent,
        "openWorldHint": True,
    }


_PAGINATION_PROPS: dict[str, Any] = {
    "page_size": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100,
        "description": "Records per page (1-100).",
    },
    "next_url": {
        "type": "string",
        "description": "Opaque cursor URL from a previous response's links.next field.",
    },
    "max_pages": {
        "type": "integer",
        "minimum": 1,
        "maximum": MAX_PAGINATED_PAGES,
        "description": "Maximum pages to fetch automatically (default 1, max 20).",
    },
}


TOOLS: list[dict[str, Any]] = [
    {
        "name": "up_ping",
        "description": "Verify the UP_API_TOKEN Personal Access Token and return the authenticated Up user ID.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": _read_only_annotations(),
        "handler": _handle_ping,
    },
    {
        "name": "up_list_accounts",
        "description": "List Up Bank accounts (Spending, Savers, Home Loan; Individual or Joint/2Up) with balances.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_type": {
                    "type": "string",
                    "enum": ["SAVER", "TRANSACTIONAL", "HOME_LOAN"],
                    "description": "Filter by account type.",
                },
                "ownership_type": {
                    "type": "string",
                    "enum": ["INDIVIDUAL", "JOINT"],
                    "description": "Filter by Individual vs Joint (2Up) ownership.",
                },
                **_PAGINATION_PROPS,
            },
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_accounts,
    },
    {
        "name": "up_get_account",
        "description": "Retrieve full details and current balance for a single Up Bank account by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Up account UUID."},
            },
            "required": ["account_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_get_account,
    },
    {
        "name": "up_list_transactions",
        "description": "List Up Bank transactions across all accounts or for a specific account_id, with status, RFC-3339 date range, category, tag, and cursor pagination.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Optional account UUID; if omitted, lists transactions across all accounts.",
                },
                "status": {
                    "type": "string",
                    "enum": ["HELD", "SETTLED"],
                    "description": "Filter by transaction status.",
                },
                "since": {
                    "type": "string",
                    "description": "Start timestamp inclusive in RFC-3339 format (e.g. 2026-01-01T00:00:00+10:00).",
                },
                "until": {
                    "type": "string",
                    "description": "End timestamp exclusive in RFC-3339 format (e.g. 2026-02-01T00:00:00+10:00).",
                },
                "category": {
                    "type": "string",
                    "description": "Filter by Up category ID (parent or child category).",
                },
                "tag": {
                    "type": "string",
                    "description": "Filter by exact tag label.",
                },
                **_PAGINATION_PROPS,
            },
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_transactions,
    },
    {
        "name": "up_get_transaction",
        "description": "Retrieve full details for a single Up Bank transaction by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "transaction_id": {"type": "string", "description": "Up transaction UUID."},
            },
            "required": ["transaction_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_get_transaction,
    },
    {
        "name": "up_list_categories",
        "description": "List Up Bank spending categories and parent/child relationships.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "parent": {
                    "type": "string",
                    "description": "Optional parent category ID to filter child categories.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_categories,
    },
    {
        "name": "up_get_category",
        "description": "Retrieve details for a single Up Bank category by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category_id": {"type": "string", "description": "Up category ID (e.g. 'groceries')."},
            },
            "required": ["category_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_get_category,
    },
    {
        "name": "up_set_transaction_category",
        "description": "Assign or clear the category on an Up Bank transaction. Pass null for category_id to de-categorize.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "transaction_id": {"type": "string", "description": "Up transaction UUID."},
                "category_id": {
                    "type": ["string", "null"],
                    "description": "Target category ID from up_list_categories, or null to de-categorize.",
                },
            },
            "required": ["transaction_id", "category_id"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=False, idempotent=True),
        "handler": _handle_set_transaction_category,
    },
    {
        "name": "up_list_tags",
        "description": "List all custom transaction tags currently used in the user's Up Bank account.",
        "inputSchema": {
            "type": "object",
            "properties": {**_PAGINATION_PROPS},
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_tags,
    },
    {
        "name": "up_add_transaction_tags",
        "description": "Add one or more tags (max 6 total per transaction) to an Up Bank transaction.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "transaction_id": {"type": "string", "description": "Up transaction UUID."},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": 6,
                    "description": "Tag labels to attach.",
                },
            },
            "required": ["transaction_id", "tags"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=False, idempotent=True),
        "handler": _handle_add_transaction_tags,
    },
    {
        "name": "up_remove_transaction_tags",
        "description": "Remove one or more tags from an Up Bank transaction.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "transaction_id": {"type": "string", "description": "Up transaction UUID."},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Tag labels to remove.",
                },
            },
            "required": ["transaction_id", "tags"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=True, idempotent=True),
        "handler": _handle_remove_transaction_tags,
    },
    {
        "name": "up_list_attachments",
        "description": "List receipt/file attachments uploaded to Up Bank transactions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "next_url": _PAGINATION_PROPS["next_url"],
                "max_pages": _PAGINATION_PROPS["max_pages"],
            },
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_attachments,
    },
    {
        "name": "up_get_attachment",
        "description": "Retrieve metadata and a temporary download URL (fileURL) for a transaction attachment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "attachment_id": {"type": "string", "description": "Up attachment UUID."},
            },
            "required": ["attachment_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_get_attachment,
    },
    {
        "name": "up_list_webhooks",
        "description": "List configured Up Bank webhooks.",
        "inputSchema": {
            "type": "object",
            "properties": {**_PAGINATION_PROPS},
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_webhooks,
    },
    {
        "name": "up_create_webhook",
        "description": "Create an Up Bank webhook for real-time transaction events. Note: secretKey is returned only once in this response.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Destination HTTP or HTTPS URL (max 300 characters).",
                },
                "description": {
                    "type": "string",
                    "description": "Optional webhook description (max 64 characters).",
                },
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=False, idempotent=False),
        "handler": _handle_create_webhook,
    },
    {
        "name": "up_get_webhook",
        "description": "Retrieve details for a specific Up Bank webhook by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "webhook_id": {"type": "string", "description": "Up webhook UUID."},
            },
            "required": ["webhook_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_get_webhook,
    },
    {
        "name": "up_delete_webhook",
        "description": "Permanently delete an Up Bank webhook by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "webhook_id": {"type": "string", "description": "Up webhook UUID."},
            },
            "required": ["webhook_id"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=True, idempotent=True),
        "handler": _handle_delete_webhook,
    },
    {
        "name": "up_ping_webhook",
        "description": "Send a test PING event to an Up Bank webhook endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "webhook_id": {"type": "string", "description": "Up webhook UUID."},
            },
            "required": ["webhook_id"],
            "additionalProperties": False,
        },
        "annotations": _write_annotations(destructive=False, idempotent=False),
        "handler": _handle_ping_webhook,
    },
    {
        "name": "up_list_webhook_logs",
        "description": "Retrieve delivery attempt logs for a specific Up Bank webhook.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "webhook_id": {"type": "string", "description": "Up webhook UUID."},
                **_PAGINATION_PROPS,
            },
            "required": ["webhook_id"],
            "additionalProperties": False,
        },
        "annotations": _read_only_annotations(),
        "handler": _handle_list_webhook_logs,
    },
]

TOOL_HANDLERS = {tool["name"]: tool["handler"] for tool in TOOLS}


def _public_tool_definitions() -> list[dict[str, Any]]:
    """Return MCP-compliant tool definitions without internal handler callables."""
    return [
        {
            "name": tool["name"],
            "description": tool["description"],
            "inputSchema": tool["inputSchema"],
            "annotations": tool["annotations"],
        }
        for tool in TOOLS
    ]


def handle_rpc_message(
    message: dict[str, Any],
    opener: Any = urllib.request.urlopen,
) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request or notification and return response dict or None."""
    msg_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    if not isinstance(method, str):
        if msg_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32600, "message": "Invalid Request: missing method."},
        }

    # Notifications have no id and expect no reply.
    if msg_id is None:
        return None

    if method == "initialize":
        requested_version = params.get("protocolVersion")
        protocol_version = (
            requested_version
            if requested_version in SUPPORTED_PROTOCOL_VERSIONS
            else SUPPORTED_PROTOCOL_VERSIONS[0]
        )
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": SERVER_INSTRUCTIONS,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": _public_tool_definitions()},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": "Tool arguments must be a JSON object."}],
                    "isError": True,
                },
            }
        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
            }
        try:
            data = handler(arguments, opener)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                    "isError": False,
                },
            }
        except UpApiError as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
        except Exception as exc:  # pragma: no cover - defensive fallback
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"Unexpected server error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _write_message(payload: dict[str, Any]) -> None:
    """Write one newline-delimited UTF-8 JSON-RPC message to stdout."""
    encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def main() -> int:
    """Run the stdio MCP server loop."""
    while True:
        raw_line = sys.stdin.buffer.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_message(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            )
            continue
        if not isinstance(message, dict):
            _write_message(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request: expected JSON object."},
                }
            )
            continue
        response = handle_rpc_message(message)
        if response is not None:
            _write_message(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
