#!/usr/bin/env python3
"""Run a hash-gated diagnostic persisted-query request to HKJC."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from hkjc_client import HKT, HkjcClientError, fetch_draws


ROOT = Path(__file__).resolve().parents[1]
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
    now = datetime.now(HKT).date()
    start_date = now - timedelta(days=30)
    try:
        draws = fetch_draws(start_date, now)
    except HkjcClientError as error:
        print(f"HKJC probe failed: {error}", file=sys.stderr)
        return 1

    print(f"Fetched {len(draws)} draws from {start_date} through {now} HKT")
    print(json.dumps(draws, ensure_ascii=False, indent=2))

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
