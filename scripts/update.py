#!/usr/bin/env python3
"""Incrementally update the normalized draw data from HKJC."""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from hkjc_client import HKT, HkjcClientError, fetch_draws
from seed import validate_normalized_draws


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "draws.json"
META_PATH = ROOT / "data" / "meta.json"
FINAL_STATUS = "Result"
HKJC_SOURCE = "HKJC GraphQL persisted query"
PRIZE_TIERS = set(range(1, 8))


def parse_integer(value: Any, description: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{description} must be an integer")
    try:
        numeric = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation as error:
        raise ValueError(f"{description} must be an integer: {value!r}") from error
    if not numeric.is_finite() or numeric != numeric.to_integral_value():
        raise ValueError(f"{description} must be an integer: {value!r}")
    return int(numeric)


def parse_number(value: Any, description: str) -> int | float:
    if isinstance(value, bool):
        raise ValueError(f"{description} must be numeric")
    try:
        numeric = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation as error:
        raise ValueError(f"{description} must be numeric: {value!r}") from error
    if not numeric.is_finite():
        raise ValueError(f"{description} must be finite: {value!r}")
    if numeric == numeric.to_integral_value():
        return int(numeric)
    number = float(numeric)
    if not math.isfinite(number):
        raise ValueError(f"{description} is outside the supported numeric range")
    return number


def parse_numbers(value: Any) -> list[int]:
    if isinstance(value, list):
        return [parse_integer(number, "main number") for number in value]
    if isinstance(value, str):
        parts = re.findall(r"\d+", value)
        if parts:
            return [int(part) for part in parts]
    raise ValueError(f"cannot parse drawnNo: {value!r}")


def format_draw_no(draw: dict[str, Any]) -> str:
    year = parse_integer(draw.get("year"), "draw year")
    number = parse_integer(draw.get("no"), "draw number")
    return f"{year % 100:02d}/{number:03d}"


def parse_draw_date(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"drawDate must be a non-empty string: {value!r}")
    date_text = re.split(r"[T+]", value, maxsplit=1)[0]
    try:
        return date.fromisoformat(date_text).isoformat()
    except ValueError as error:
        raise ValueError(f"drawDate is not an ISO date: {value!r}") from error


def optional_string(value: Any, description: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{description} must be a string or null")
    return value or None


def pending_reason(draw: dict[str, Any]) -> tuple[str | None, str]:
    try:
        identifier = format_draw_no(draw)
    except ValueError:
        identifier = "<unknown>"
    status = draw.get("status")
    if status != FINAL_STATUS:
        return identifier, f"status={status!r}, waiting for {FINAL_STATUS!r}"

    draw_result = draw.get("drawResult")
    pool = draw.get("lotteryPool")
    if not isinstance(draw_result, dict):
        return identifier, "drawResult is missing"
    if not isinstance(pool, dict):
        return identifier, "lotteryPool is missing"
    if not draw_result.get("drawnNo") or draw_result.get("xDrawnNo") in (None, ""):
        return identifier, "drawnNo or xDrawnNo is missing"
    if not draw.get("drawDate"):
        return identifier, "drawDate is missing"
    for field in ("unitBet", "totalInvestment", "jackpot"):
        if pool.get(field) in (None, ""):
            return identifier, f"lotteryPool.{field} is missing"

    prizes = pool.get("lotteryPrizes")
    if not isinstance(prizes, list):
        return identifier, "lotteryPool.lotteryPrizes is missing"
    tiers: dict[int, dict[str, Any]] = {}
    for prize in prizes:
        if not isinstance(prize, dict):
            continue
        try:
            tier = parse_integer(prize.get("type"), "prize type")
        except ValueError:
            continue
        if tier in PRIZE_TIERS:
            if tier in tiers:
                return identifier, f"duplicate prize tier {tier}"
            tiers[tier] = prize
    missing_tiers = sorted(PRIZE_TIERS - tiers.keys())
    if missing_tiers:
        return identifier, f"missing prize tiers {missing_tiers}"
    for tier in sorted(PRIZE_TIERS):
        prize = tiers[tier]
        if prize.get("dividend") in (None, ""):
            return identifier, f"tier {tier} dividend is missing"
        if prize.get("winningUnit") in (None, ""):
            return identifier, f"tier {tier} winningUnit is missing"
    return None, ""


def normalize_api_draw(draw: dict[str, Any]) -> dict[str, Any]:
    identifier = format_draw_no(draw)
    draw_result = draw["drawResult"]
    pool = draw["lotteryPool"]
    prizes = pool["lotteryPrizes"]
    prizes_by_tier = {}
    for prize in prizes:
        if not isinstance(prize, dict):
            continue
        try:
            tier = parse_integer(prize.get("type"), f"{identifier}: prize type")
        except ValueError:
            continue
        if tier in PRIZE_TIERS:
            prizes_by_tier[tier] = prize

    snowball_fields = {
        "code": optional_string(draw.get("snowballCode"), "snowballCode"),
        "name_en": optional_string(
            draw.get("snowballName_en"), "snowballName_en"
        ),
        "name_zh": optional_string(
            draw.get("snowballName_ch"), "snowballName_ch"
        ),
    }
    snowball = snowball_fields if any(snowball_fields.values()) else None
    return {
        "draw_no": identifier,
        "date": parse_draw_date(draw["drawDate"]),
        "numbers": sorted(parse_numbers(draw_result["drawnNo"])),
        "special": parse_integer(draw_result["xDrawnNo"], f"{identifier}: xDrawnNo"),
        "snowball": snowball,
        "unit_bet": parse_integer(pool["unitBet"], f"{identifier}: unitBet"),
        "total_investment": parse_integer(
            pool["totalInvestment"], f"{identifier}: totalInvestment"
        ),
        "jackpot": parse_integer(pool["jackpot"], f"{identifier}: jackpot"),
        "prizes": [
            {
                "tier": tier,
                "dividend": parse_integer(
                    prizes_by_tier[tier]["dividend"],
                    f"{identifier}: tier {tier} dividend",
                ),
                "winning_unit_raw": parse_number(
                    prizes_by_tier[tier]["winningUnit"],
                    f"{identifier}: tier {tier} winningUnit",
                ),
            }
            for tier in sorted(PRIZE_TIERS)
        ],
    }


def display(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


def log_field_diffs(
    draw_no: str, previous: dict[str, Any], updated: dict[str, Any]
) -> None:
    for field in (
        "date",
        "numbers",
        "special",
        "snowball",
        "unit_bet",
        "total_investment",
        "jackpot",
    ):
        old_value = previous.get(field)
        new_value = updated.get(field)
        if field == "snowball":
            old_snowball = old_value or {}
            new_snowball = new_value or {}
            for name in ("code", "name_en", "name_zh"):
                old_name = old_snowball.get(name)
                new_name = new_snowball.get(name)
                if old_name != new_name:
                    print(
                        f"Updated {draw_no} {field}.{name}: "
                        f"{display(old_name)} -> {display(new_name)}"
                    )
        elif old_value != new_value:
            print(
                f"Updated {draw_no} {field}: "
                f"{display(old_value)} -> {display(new_value)}"
            )

    old_prizes = {prize["tier"]: prize for prize in previous["prizes"]}
    new_prizes = {prize["tier"]: prize for prize in updated["prizes"]}
    for tier in sorted(PRIZE_TIERS):
        for field in ("dividend", "winning_unit_raw"):
            old_value = old_prizes[tier][field]
            new_value = new_prizes[tier][field]
            if old_value != new_value:
                print(
                    f"Updated {draw_no} prizes.tier{tier}.{field}: "
                    f"{display(old_value)} -> {display(new_value)}"
                )


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def write_if_changed(path: Path, content: str) -> bool:
    try:
        current = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = None
    if current == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def main() -> int:
    configure_output()
    today = datetime.now(HKT).date()
    start_date = today - timedelta(days=45)
    try:
        fetched_draws = fetch_draws(start_date, today)
        existing_draws = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        metadata = json.loads(META_PATH.read_text(encoding="utf-8"))
        if not isinstance(existing_draws, list) or not isinstance(metadata, dict):
            raise ValueError("data/draws.json and data/meta.json have invalid shapes")
        validate_normalized_draws(existing_draws)
        if not isinstance(metadata.get("sources"), list):
            raise ValueError("data/meta.json sources must be an array")

        existing_by_id = {draw["draw_no"]: draw for draw in existing_draws}
        seen_fetched_ids: set[str] = set()
        added = 0
        updated_count = 0
        pending = 0
        unchanged = 0
        for fetched in fetched_draws:
            if not isinstance(fetched, dict):
                raise ValueError("HKJC lotteryDraws contains a non-object item")
            try:
                identifier = format_draw_no(fetched)
            except ValueError:
                identifier = None
            if identifier is not None:
                if identifier in seen_fetched_ids:
                    raise ValueError(f"HKJC returned duplicate draw {identifier}")
                seen_fetched_ids.add(identifier)

            pending_id, reason = pending_reason(fetched)
            if reason:
                print(f"Pending {pending_id or identifier or '<unknown>'}: {reason}")
                pending += 1
                continue

            normalized = normalize_api_draw(fetched)
            validate_normalized_draws([normalized])
            previous = existing_by_id.get(normalized["draw_no"])
            if previous is None:
                existing_by_id[normalized["draw_no"]] = normalized
                added += 1
                print(f"Added {normalized['draw_no']}")
                continue
            if previous == normalized:
                unchanged += 1
                continue
            log_field_diffs(normalized["draw_no"], previous, normalized)
            existing_by_id[normalized["draw_no"]] = normalized
            updated_count += 1

        all_draws = sorted(
            existing_by_id.values(), key=lambda draw: (draw["date"], draw["draw_no"])
        )
        validate_normalized_draws(all_draws)
        draws_content = json_text(all_draws)
        draws_changed = write_if_changed(DATA_PATH, draws_content)

        metadata["draw_count"] = len(all_draws)
        metadata["first_draw"] = all_draws[0]["draw_no"]
        metadata["last_draw"] = all_draws[-1]["draw_no"]
        if added or updated_count:
            if HKJC_SOURCE not in metadata["sources"]:
                metadata["sources"].append(HKJC_SOURCE)
        if draws_changed:
            metadata["generated_at"] = (
                datetime.now(timezone.utc)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )
        metadata_changed = write_if_changed(META_PATH, json_text(metadata))
    except (
        HkjcClientError,
        KeyError,
        OSError,
        TypeError,
        UnicodeError,
        json.JSONDecodeError,
        ValueError,
    ) as error:
        print(f"update.py: {error}", file=sys.stderr)
        return 1

    print(
        f"fetched={len(fetched_draws)} added={added} updated={updated_count} "
        f"pending={pending} unchanged={unchanged}"
    )
    if not draws_changed and not metadata_changed:
        print("No data or metadata changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
