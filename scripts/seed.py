#!/usr/bin/env python3
"""Generate normalized draw data from the committed DRAWS_DATA assignment."""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "reference" / "data.js"
DATA_DIR = ROOT / "data"
MINIMUM_DATE = date(2002, 7, 4)
PRIZE_TIERS = (
    "頭獎",
    "二獎",
    "三獎",
    "四獎",
    "五獎",
    "六獎",
    "七獎",
)
ASSIGNMENT = re.compile(r"\bwindow\s*\.\s*DRAWS_DATA\s*=")


def extract_draws_data(source: str) -> dict[str, Any]:
    """Decode only the JSON value assigned to window.DRAWS_DATA."""
    matches = list(ASSIGNMENT.finditer(source))
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one window.DRAWS_DATA assignment; found {len(matches)}"
        )

    value_start = matches[0].end()
    decoder = json.JSONDecoder()
    while value_start < len(source) and source[value_start].isspace():
        value_start += 1
    try:
        payload, _ = decoder.raw_decode(source, value_start)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"could not decode window.DRAWS_DATA JSON at line {error.lineno}, "
            f"column {error.colno}: {error.msg}"
        ) from error

    if not isinstance(payload, dict) or not isinstance(payload.get("draws"), list):
        raise ValueError("window.DRAWS_DATA must be an object containing a draws array")
    return payload


def require_integer(value: Any, description: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{description} must be an integer")
    return value


def normalize_draw(draw: dict[str, Any]) -> dict[str, Any]:
    draw_no = draw.get("draw_no")
    if not isinstance(draw_no, str) or not draw_no:
        raise ValueError("draw is missing a valid draw_no")

    try:
        draw_date = date.fromisoformat(draw["date"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{draw_no}: date must be an ISO YYYY-MM-DD date") from error

    numbers = draw.get("main_numbers")
    if not isinstance(numbers, list) or len(numbers) != 6:
        raise ValueError(f"{draw_no}: expected exactly six main numbers")
    numbers = [require_integer(number, f"{draw_no}: main number") for number in numbers]
    if len(set(numbers)) != 6:
        raise ValueError(f"{draw_no}: main numbers must be unique")
    if any(number < 1 or number > 49 for number in numbers):
        raise ValueError(f"{draw_no}: main numbers must be in the range 1..49")

    special = require_integer(draw.get("special_number"), f"{draw_no}: special number")
    if special in numbers:
        raise ValueError(f"{draw_no}: special number must not be one of the main numbers")

    source_prizes = draw.get("prizes")
    if not isinstance(source_prizes, dict):
        raise ValueError(f"{draw_no}: prizes must be an object")
    prizes = []
    for tier, source_key in enumerate(PRIZE_TIERS, start=1):
        prize = source_prizes.get(source_key)
        if not isinstance(prize, dict):
            raise ValueError(f"{draw_no}: missing prize tier {tier} ({source_key})")
        dividend = require_integer(prize.get("amount"), f"{draw_no}: tier {tier} dividend")
        winning_unit_raw = prize.get("winners")
        if (
            isinstance(winning_unit_raw, bool)
            or not isinstance(winning_unit_raw, (int, float))
        ):
            raise ValueError(f"{draw_no}: tier {tier} winners must be numeric")
        prizes.append(
            {
                "tier": tier,
                "dividend": dividend,
                "winning_unit_raw": winning_unit_raw,
            }
        )

    pool = source_prizes.get("_pool")
    if not isinstance(pool, dict):
        raise ValueError(f"{draw_no}: prizes are missing _pool")
    for field in ("unit_bet", "total_investment", "jackpot"):
        if field not in pool:
            raise ValueError(f"{draw_no}: _pool is missing {field}")

    snowball = None
    if draw.get("is_snowball"):
        snowball = {
            "code": None,
            "name_en": None,
            "name_zh": draw.get("snowball_name"),
        }

    return {
        "draw_no": draw_no,
        "date": draw_date.isoformat(),
        "numbers": sorted(numbers),
        "special": special,
        "snowball": snowball,
        "unit_bet": pool["unit_bet"],
        "total_investment": pool["total_investment"],
        "jackpot": pool["jackpot"],
        "prizes": prizes,
    }


def validate_normalized_draws(draws: list[dict[str, Any]]) -> None:
    seen_draws: set[str] = set()
    for draw in draws:
        if not isinstance(draw, dict):
            raise ValueError("draws array contains a non-object item")
        draw_no = draw.get("draw_no")
        if not isinstance(draw_no, str) or not draw_no:
            raise ValueError("draw is missing a valid draw_no")
        if draw_no in seen_draws:
            raise ValueError(f"duplicate draw_no: {draw_no}")
        seen_draws.add(draw_no)

        try:
            date.fromisoformat(draw["date"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{draw_no}: date must be an ISO YYYY-MM-DD date") from error

        numbers = draw.get("numbers")
        if not isinstance(numbers, list) or len(numbers) != 6:
            raise ValueError(f"{draw_no}: expected exactly six main numbers")
        numbers = [
            require_integer(number, f"{draw_no}: main number") for number in numbers
        ]
        if len(set(numbers)) != 6:
            raise ValueError(f"{draw_no}: main numbers must be unique")
        if numbers != sorted(numbers):
            raise ValueError(f"{draw_no}: main numbers must be sorted")
        if any(number < 1 or number > 49 for number in numbers):
            raise ValueError(f"{draw_no}: main numbers must be in the range 1..49")

        special = require_integer(draw.get("special"), f"{draw_no}: special number")
        if special < 1 or special > 49:
            raise ValueError(f"{draw_no}: special number must be in the range 1..49")
        if special in numbers:
            raise ValueError(
                f"{draw_no}: special number must not be one of the main numbers"
            )

        snowball = draw.get("snowball")
        if snowball is not None:
            if not isinstance(snowball, dict):
                raise ValueError(f"{draw_no}: snowball must be null or an object")
            for field in ("code", "name_en", "name_zh"):
                if field not in snowball or (
                    snowball[field] is not None
                    and not isinstance(snowball[field], str)
                ):
                    raise ValueError(
                        f"{draw_no}: snowball.{field} must be a string or null"
                    )

        for field in ("unit_bet", "total_investment", "jackpot"):
            require_integer(draw.get(field), f"{draw_no}: {field}")

        prizes = draw.get("prizes")
        if not isinstance(prizes, list) or len(prizes) != len(PRIZE_TIERS):
            raise ValueError(f"{draw_no}: expected all seven prize tiers")
        tiers: set[int] = set()
        for prize in prizes:
            if not isinstance(prize, dict):
                raise ValueError(f"{draw_no}: each prize tier must be an object")
            tier = require_integer(prize.get("tier"), f"{draw_no}: prize tier")
            if tier < 1 or tier > len(PRIZE_TIERS) or tier in tiers:
                raise ValueError(f"{draw_no}: invalid or duplicate prize tier {tier}")
            tiers.add(tier)
            require_integer(prize.get("dividend"), f"{draw_no}: tier {tier} dividend")
            winning_unit_raw = prize.get("winning_unit_raw")
            if (
                isinstance(winning_unit_raw, bool)
                or not isinstance(winning_unit_raw, (int, float))
            ):
                raise ValueError(f"{draw_no}: tier {tier} winners must be numeric")
            if isinstance(winning_unit_raw, float) and not math.isfinite(winning_unit_raw):
                raise ValueError(f"{draw_no}: tier {tier} winners must be finite")
        if tiers != set(range(1, len(PRIZE_TIERS) + 1)):
            raise ValueError(f"{draw_no}: missing one or more prize tiers")


def main() -> int:
    try:
        payload = extract_draws_data(SOURCE.read_text(encoding="utf-8"))
        eligible = []
        seen_draws: set[str] = set()
        for raw_draw in payload["draws"]:
            if not isinstance(raw_draw, dict):
                raise ValueError("draws array contains a non-object item")
            draw_no = raw_draw.get("draw_no", "<unknown>")
            try:
                draw_date = date.fromisoformat(raw_draw["date"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"{draw_no}: date must be an ISO YYYY-MM-DD date") from error
            if draw_date < MINIMUM_DATE:
                continue
            normalized = normalize_draw(raw_draw)
            if normalized["draw_no"] in seen_draws:
                raise ValueError(f"duplicate draw_no: {normalized['draw_no']}")
            seen_draws.add(normalized["draw_no"])
            eligible.append(normalized)

        if not eligible:
            raise ValueError("no draws dated 2002-07-04 or later were found")
        eligible.sort(key=lambda draw: (draw["date"], draw["draw_no"]))
        validate_normalized_draws(eligible)

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "draws.json").write_text(
            json.dumps(eligible, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
        metadata = {
            "generated_at": datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "draw_count": len(eligible),
            "first_draw": eligible[0]["draw_no"],
            "last_draw": eligible[-1]["draw_no"],
            "sources": ["reference/data.js"],
        }
        (DATA_DIR / "meta.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError) as error:
        print(f"seed.py: {error}", file=sys.stderr)
        return 1

    print(
        f"Generated {len(eligible)} draws "
        f"({eligible[0]['draw_no']} {eligible[0]['date']} through "
        f"{eligible[-1]['draw_no']} {eligible[-1]['date']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
