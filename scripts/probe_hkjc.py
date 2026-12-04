#!/usr/bin/env python3
"""Run a hash-gated diagnostic persisted-query request to HKJC."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
QUERY_PATH = ROOT / "reference" / "marksix_query.graphql"
URL = "https://info.cld.hkjc.com/graphql/base/"
EXPECTED_QUERY_SHA256 = "aec773939e5736ed92a648cbe70ce90823f81d2221760c7b463dbd09ca0b9ace"
HKT = timezone(timedelta(hours=8), name="HKT")
PRIZE_TYPES = {
    "頭獎": 1,
    "二獎": 2,
    "三獎": 3,
    "四獎": 4,
    "五獎": 5,
    "六獎": 6,
    "七獎": 7,
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "1st": 1,
    "2nd": 2,
    "3rd": 3,
    "4th": 4,
    "5th": 5,
    "6th": 6,
    "7th": 7,
}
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


def load_query() -> tuple[str, str]:
    try:
        query = QUERY_PATH.read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"cannot read {QUERY_PATH}: {error}") from error
    if not query:
        raise ValueError(f"{QUERY_PATH} is empty")

    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
    print(f"Query SHA-256: {digest}")
    if digest != EXPECTED_QUERY_SHA256:
        raise ValueError(
            "query digest does not match the approved source; refusing HTTP request"
        )
    return query, digest


def parse_numbers(value: object) -> list[int]:
    if isinstance(value, list):
        return [int(str(number).replace(",", "").strip()) for number in value]
    if isinstance(value, int) and not isinstance(value, bool):
        return [value]
    if isinstance(value, str):
        pieces = re.findall(r"\d+", value)
        if pieces:
            return [int(piece) for piece in pieces]
    raise ValueError(f"cannot parse draw numbers from {value!r}")


def parse_decimal(value: object) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("boolean is not a numeric value")
    try:
        return Decimal(str(value).replace(",", "").strip())
    except InvalidOperation as error:
        raise ValueError(f"cannot parse numeric value {value!r}") from error


def draw_id(draw: dict[str, object]) -> str:
    year = int(str(draw["year"]))
    number = int(str(draw["no"]))
    return f"{year % 100:02d}/{number:03d}"


def tier_from_type(value: object) -> int | None:
    label = str(value).strip().lower()
    if label in PRIZE_TYPES:
        return PRIZE_TYPES[label]
    for prize_type, tier in PRIZE_TYPES.items():
        if len(prize_type) > 3 and prize_type in label:
            return tier
    match = re.search(r"(?<!\d)([1-7])(?:st|nd|rd|th)?(?!\d)", label)
    if match:
        return int(match.group(1))
    return None


def display(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


def compare_value(
    counts: dict[str, list[int]],
    field: str,
    draw_no: str,
    expected: object,
    actual: object,
) -> None:
    counts[field][1] += 1
    if expected == actual:
        counts[field][0] += 1
        outcome = "MATCH"
    else:
        outcome = "MISMATCH"
    print(
        f"  {outcome} {field}: local={display(expected)} "
        f"response={display(actual)} ({draw_no})"
    )


def compare_returned_draws(
    draws: list[object], local_by_id: dict[str, dict[str, object]]
) -> None:
    counts = {
        "numbers": [0, 0],
        "special": [0, 0],
        "dividend": [0, 0],
        "winning_unit_raw": [0, 0],
    }
    for raw_draw in draws:
        if not isinstance(raw_draw, dict):
            print(f"Skipping non-object lottery draw: {display(raw_draw)}")
            continue
        try:
            identifier = draw_id(raw_draw)
        except (KeyError, TypeError, ValueError):
            print(f"Skipping draw without a valid year/no: {display(raw_draw)}")
            continue

        draw_result = raw_draw.get("drawResult")
        if not isinstance(draw_result, dict):
            draw_result = {}
        pool = raw_draw.get("lotteryPool")
        if not isinstance(pool, dict):
            pool = {}
        prizes = pool.get("lotteryPrizes")
        if not isinstance(prizes, list):
            prizes = []

        print(f"Draw {identifier}")
        print(f"  date: {display(raw_draw.get('drawDate'))}")
        print(f"  drawnNo: {display(draw_result.get('drawnNo'))}")
        print(f"  xDrawnNo: {display(draw_result.get('xDrawnNo'))}")
        print(f"  status: {display(raw_draw.get('status'))}")
        print(f"  unitBet: {display(pool.get('unitBet'))}")
        for prize in prizes:
            if isinstance(prize, dict):
                print(
                    "  prize: "
                    f"type={display(prize.get('type'))} "
                    f"winningUnit={display(prize.get('winningUnit'))} "
                    f"dividend={display(prize.get('dividend'))}"
                )

        local = local_by_id.get(identifier)
        if local is None:
            print("  Local comparison: unavailable (draw not in data/draws.json)")
            continue

        try:
            remote_numbers = sorted(parse_numbers(draw_result.get("drawnNo")))
        except ValueError:
            remote_numbers = draw_result.get("drawnNo")
        compare_value(
            counts,
            "numbers",
            identifier,
            sorted(local["numbers"]),
            remote_numbers,
        )
        try:
            remote_special = parse_numbers(draw_result.get("xDrawnNo"))
            remote_special_value: object = remote_special[0] if len(remote_special) == 1 else remote_special
        except ValueError:
            remote_special_value = draw_result.get("xDrawnNo")
        compare_value(
            counts,
            "special",
            identifier,
            local["special"],
            remote_special_value,
        )

        local_prizes = {
            int(prize["tier"]): prize for prize in local.get("prizes", [])
        }
        remote_prizes_by_tier: dict[int, dict[str, object]] = {}
        for prize in prizes:
            if not isinstance(prize, dict):
                continue
            tier = tier_from_type(prize.get("type"))
            if tier is not None and tier not in remote_prizes_by_tier:
                remote_prizes_by_tier[tier] = prize

        for tier in range(1, 8):
            local_prize = local_prizes.get(tier)
            remote_prize = remote_prizes_by_tier.get(tier)
            if local_prize is None:
                continue
            if remote_prize is None:
                compare_value(
                    counts,
                    "dividend",
                    identifier,
                    local_prize["dividend"],
                    None,
                )
                compare_value(
                    counts,
                    "winning_unit_raw",
                    identifier,
                    local_prize["winning_unit_raw"],
                    None,
                )
                continue
            try:
                actual_dividend: object = parse_decimal(remote_prize.get("dividend"))
            except ValueError:
                actual_dividend = remote_prize.get("dividend")
            try:
                actual_winning_unit: object = parse_decimal(
                    remote_prize.get("winningUnit")
                )
            except ValueError:
                actual_winning_unit = remote_prize.get("winningUnit")
            compare_value(
                counts,
                "dividend",
                identifier,
                parse_decimal(local_prize["dividend"]),
                actual_dividend,
            )
            compare_value(
                counts,
                "winning_unit_raw",
                identifier,
                parse_decimal(local_prize["winning_unit_raw"]),
                actual_winning_unit,
            )

    print("Probe comparison summary:")
    for field, (matches, total) in counts.items():
        print(f"  {field}: {matches}/{total} matched")


def main() -> int:
    configure_output()
    try:
        query, digest = load_query()
    except ValueError as error:
        print(f"HKJC probe stopped: {error}", file=sys.stderr)
        return 1

    now = datetime.now(HKT).date()
    start_date = now - timedelta(days=30)
    body = {
        "operationName": "marksixResult",
        "variables": {
            "drawType": "All",
            "startDate": start_date.strftime("%Y%m%d"),
            "endDate": now.strftime("%Y%m%d"),
        },
        "extensions": {
            "persistedQuery": {
                "version": 1,
                "sha256Hash": digest,
            }
        },
        "query": query,
    }
    try:
        response = requests.post(
            URL,
            headers=HEADERS,
            json=body,
            timeout=30,
            verify=True,
        )
    except requests.RequestException as error:
        print(f"HKJC probe request failed: {error}", file=sys.stderr)
        return 1

    print(f"HTTP status: {response.status_code}")
    print(response.text, end="" if response.text.endswith("\n") else "\n")
    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("HKJC response was not valid JSON.", file=sys.stderr)
        return 1
    if response.status_code < 200 or response.status_code >= 300:
        return 1
    if isinstance(payload, dict) and payload.get("errors"):
        print("GraphQL errors:", file=sys.stderr)
        for error in payload["errors"]:
            print(display(error), file=sys.stderr)
        return 1

    data = payload.get("data") if isinstance(payload, dict) else None
    draws = data.get("lotteryDraws") if isinstance(data, dict) else None
    if not isinstance(draws, list):
        print("HKJC response did not contain a lotteryDraws array.", file=sys.stderr)
        return 1

    try:
        local_draws = json.loads(
            (ROOT / "data" / "draws.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as error:
        print(f"cannot read data/draws.json: {error}", file=sys.stderr)
        return 1
    if not isinstance(local_draws, list):
        print("data/draws.json must contain an array.", file=sys.stderr)
        return 1
    local_by_id = {
        draw["draw_no"]: draw
        for draw in local_draws
        if isinstance(draw, dict) and isinstance(draw.get("draw_no"), str)
    }
    compare_returned_draws(draws, local_by_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
