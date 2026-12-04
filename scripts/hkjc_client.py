#!/usr/bin/env python3
"""Shared, hash-verified client for HKJC's persisted GraphQL query."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[1]
QUERY_PATH = ROOT / "reference" / "marksix_query.graphql"
URL = "https://info.cld.hkjc.com/graphql/base/"
EXPECTED_QUERY_SHA256 = "aec773939e5736ed92a648cbe70ce90823f81d2221760c7b463dbd09ca0b9ace"
REQUEST_TIMEOUT = 30
MAX_ATTEMPTS = 3
HKT = timezone(timedelta(hours=8), name="HKT")
HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://bet.hkjc.com",
    "Referer": "https://bet.hkjc.com/",
    "Accept-Encoding": "gzip, deflate",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}


class HkjcClientError(RuntimeError):
    """Raised when an HKJC request or response cannot be used safely."""


def _query() -> tuple[str, str]:
    try:
        query = QUERY_PATH.read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise HkjcClientError(f"cannot read {QUERY_PATH}: {error}") from error
    if not query:
        raise HkjcClientError(f"{QUERY_PATH} is empty")

    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
    if digest != EXPECTED_QUERY_SHA256:
        raise HkjcClientError(
            "persisted-query SHA-256 mismatch; refusing to send the request "
            f"(got {digest})"
        )
    return query, digest


def _format_date(value: date | str) -> str:
    if isinstance(value, datetime):
        return value.date().strftime("%Y%m%d")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    if isinstance(value, str):
        if len(value) == 8 and value.isdigit():
            return value
        try:
            return date.fromisoformat(value).strftime("%Y%m%d")
        except ValueError as error:
            raise ValueError(f"date must be YYYY-MM-DD or YYYYMMDD: {value!r}") from error
    raise TypeError("date arguments must be datetime.date or strings")


def fetch_draws(
    start_date: date | str, end_date: date | str
) -> list[dict[str, Any]]:
    """Fetch lottery draws within an inclusive date range."""
    start_token = _format_date(start_date)
    end_token = _format_date(end_date)
    start_value = datetime.strptime(start_token, "%Y%m%d").date()
    end_value = datetime.strptime(end_token, "%Y%m%d").date()
    if start_value > end_value:
        raise ValueError("start_date must be on or before end_date")

    query, digest = _query()
    body = {
        "operationName": "marksixResult",
        "variables": {
            "drawType": "All",
            "startDate": start_token,
            "endDate": end_token,
        },
        "extensions": {
            "persistedQuery": {
                "version": 1,
                "sha256Hash": digest,
            }
        },
        "query": query,
    }

    response: requests.Response | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = requests.post(
                URL,
                headers=HEADERS,
                json=body,
                timeout=REQUEST_TIMEOUT,
                verify=True,
            )
            break
        except requests.exceptions.SSLError as error:
            raise HkjcClientError(f"HKJC TLS request failed: {error}") from error
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt + 1 == MAX_ATTEMPTS:
                raise HkjcClientError(
                    f"HKJC network request failed after {MAX_ATTEMPTS} attempts: {error}"
                ) from error
            time.sleep(2**attempt)
        except requests.RequestException as error:
            raise HkjcClientError(f"HKJC request failed: {error}") from error

    if response is None:
        raise HkjcClientError("HKJC network request ended without a response")
    if response.status_code != 200:
        raise HkjcClientError(
            f"HKJC returned HTTP {response.status_code}: {response.text}"
        )
    try:
        payload = response.json()
    except ValueError as error:
        raise HkjcClientError("HKJC response was not valid JSON") from error
    if not isinstance(payload, dict):
        raise HkjcClientError("HKJC response JSON must be an object")

    errors = payload.get("errors")
    if errors:
        raise HkjcClientError(
            "HKJC GraphQL errors: "
            + json.dumps(errors, ensure_ascii=False, separators=(",", ":"))
        )
    data = payload.get("data")
    if not isinstance(data, dict) or "lotteryDraws" not in data:
        raise HkjcClientError("HKJC response is missing data.lotteryDraws")
    draws = data["lotteryDraws"]
    if not isinstance(draws, list):
        raise HkjcClientError("HKJC data.lotteryDraws must be an array")
    return draws
