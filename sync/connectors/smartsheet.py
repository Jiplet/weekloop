"""smartsheet.py: reference connector for pushing sync rows to a Smartsheet.

What this does
--------------
Adds one row per sync row to a Smartsheet sheet, matching your columns BY NAME (never
by ID: column ids differ per sheet and are not stable across a sheet copy). Fetches
the name-to-id mapping at run time via GET /sheets/{id}, then writes with POST
/sheets/{id}/rows. Never deletes or updates a row: this connector only ever adds.

Uses the stdlib (urllib) rather than the `requests` or `smartsheet-python-sdk`
packages, so this file has zero extra dependencies beyond a network connection and an
API key. That is a deliberate trade-off for a reference implementation: production use
on a large sheet may want the official SDK for pagination, retries, and rate-limit
backoff, none of which this file implements.

Gotchas learned running this against a real multi-region Smartsheet setup
------------------------------------------------------------------------
1. **Region matters.** The API base URL differs by data region (e.g. a global tenant
   vs a regionally-hosted one). Set `smartsheet.api_base` in your config, do not
   assume the default.
2. **Some tenants MFA-block reads on a raw API token while writes still succeed.** If
   your organisation enforces an MFA policy on interactive sessions, a plain bearer
   token can get `403` on `GET /sheets/{id}` while `POST /sheets/{id}/rows` on the same
   sheet works fine. Symptom: push_rows() works, then --verify (which calls
   read_rows(), i.e. another GET) fails with a 403, not a "row not found". If you hit
   this, verify through a different path (the Smartsheet UI, or a tool that is exempt
   from the MFA policy) rather than assuming the push silently failed.
3. **Multi-select columns lie about their own type on read.** If you add a
   MULTI_PICKLIST column to your sheet, a plain GET reports it back as a text column
   and joins its values into one comma-separated string, unless you ask for
   `?level=2`. This connector does not use multi-select columns for the row schema
   below, but it is worth knowing if you extend it.
4. **Never delete rows from here.** The whole point of the split (see the README's
   design notes) is that the shared sheet is a derived, append-only log. If a row was
   wrong, fix it in the shared tool directly or push a correction row: do not give a
   sync script delete access to a tool other people also edit by hand.

Config (under `smartsheet:` in weekloop.config.yaml):
    api_base: https://api.smartsheet.com/2.0   # region-specific, see gotcha 1
    sheet_id: "0000000000000000"
    columns:                                    # your sheet's column NAMES
      initiative: Initiative
      week_ending: Week Ending
      entry: Entry
      sector: Sector
      health: Health
      update: Update
      owner: Owner
      ask: Ask / Next Step

Auth: reads SMARTSHEET_API_KEY from the environment (set it in your shell, or in a
gitignored .env you source yourself: this file does not read .env for you).

Usage: not run directly. sync/sync.py imports push_rows() and read_rows().
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

ROW_TO_COLUMN_KEY = {
    "Initiative": "initiative",
    "Week Ending": "week_ending",
    "Entry": "entry",
    "Sector": "sector",
    "Health": "health",
    "Update": "update",
    "Owner": "owner",
    "Ask": "ask",
}


class SmartsheetError(RuntimeError):
    pass


def _api_key() -> str:
    key = os.environ.get("SMARTSHEET_API_KEY")
    if not key:
        raise SmartsheetError("SMARTSHEET_API_KEY is not set in the environment")
    return key


def _request(method: str, url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {_api_key()}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        if exc.code == 403:
            raise SmartsheetError(
                f"{method} {url} -> 403. If this is a GET, this may be the MFA-policy "
                f"trap documented at the top of this file, not a real permissions "
                f"problem. Body: {body}"
            ) from exc
        raise SmartsheetError(f"{method} {url} -> {exc.code}: {body}") from exc


def _get_sheet(config: dict) -> dict:
    cfg = config["smartsheet"]
    url = f"{cfg['api_base']}/sheets/{cfg['sheet_id']}"
    return _request("GET", url)


def _column_ids(sheet: dict, columns_cfg: dict) -> dict:
    """Map our internal column keys (initiative, week_ending, ...) to Smartsheet
    column ids, by matching columns_cfg[key] (a column NAME) against the sheet."""
    by_name = {c["title"]: c["id"] for c in sheet["columns"]}
    ids = {}
    for key, name in columns_cfg.items():
        if name not in by_name:
            raise SmartsheetError(f"column {name!r} (config key {key!r}) not found on the sheet")
        ids[key] = by_name[name]
    return ids


def rows_to_cell_payload(rows: list[dict], column_ids: dict) -> list[dict]:
    """Pure function, no network: build the Smartsheet row/cell payload shape.

    Split out from push_rows() so it can be unit tested without a live sheet.
    `column_ids` maps our internal keys (initiative, week_ending, ...) to Smartsheet
    column ids, as returned by _column_ids().
    """
    payload = []
    for row in rows:
        cells = []
        for row_key, col_key in ROW_TO_COLUMN_KEY.items():
            if col_key not in column_ids:
                continue
            cells.append({"columnId": column_ids[col_key], "value": row.get(row_key, "")})
        payload.append({"toBottom": True, "cells": cells})
    return payload


def push_rows(rows: list[dict], config: dict) -> dict:
    cfg = config["smartsheet"]
    sheet = _get_sheet(config)
    column_ids = _column_ids(sheet, cfg["columns"])
    payload = rows_to_cell_payload(rows, column_ids)

    url = f"{cfg['api_base']}/sheets/{cfg['sheet_id']}/rows"
    result = _request("POST", url, payload)
    written = result.get("result", result)
    count = len(written) if isinstance(written, list) else 1
    return {"pushed": count}


def read_rows(config: dict) -> list[dict]:
    cfg = config["smartsheet"]
    sheet = _get_sheet(config)
    column_ids = _column_ids(sheet, cfg["columns"])
    id_to_key = {column_ids[col_key]: row_key for row_key, col_key in ROW_TO_COLUMN_KEY.items() if col_key in column_ids}

    rows = []
    for row in sheet.get("rows", []):
        parsed = {}
        for cell in row.get("cells", []):
            key = id_to_key.get(cell.get("columnId"))
            if key:
                parsed[key] = cell.get("value", "")
        if parsed:
            rows.append(parsed)
    return rows
