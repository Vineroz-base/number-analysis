#!/usr/bin/env python3
"""Compare normalized draws with the independent reference/all.json dataset."""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DRAWS_PATH = ROOT / "data" / "draws.json"
REFERENCE_PATH = ROOT / "reference" / "all.json"
REPORT_PATH = ROOT / "reports" / "validation.csv"
TIER_COUNT = 7
WINNING_UNIT_TOLERANCE = 0.05
REFERENCE_CUTOFF = date(2002, 7, 4)
CSV_FIELDS = (
    "draw_no",
    "source_presence",
    "check",
    "tier",
    "generated_value",
    "reference_value",
    "details",
)


def parse_integer(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer value")
    if isinstance(value, int):
        return value
    return int(str(value).replace(",", "").strip())


def parse_number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("boolean is not a numeric value")
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "").strip())


def parse_numbers(value: Any) -> list[int]:
    if isinstance(value, list):
        return [parse_integer(number) for number in value]
    if isinstance(value, str):
        return [parse_integer(part) for part in value.split("+")]
    raise ValueError("expected an array or plus-separated main numbers")


def parse_date(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("expected a date string")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def index_by_draw_no(records: list[dict[str, Any]], field: str) -> dict[str, dict[str, Any]]:
    indexed = {}
    for record in records:
        draw_no = record.get(field)
        if not isinstance(draw_no, str) or not draw_no:
            raise ValueError(f"{field} entry is missing a draw number")
        if draw_no in indexed:
            raise ValueError(f"duplicate draw number {draw_no} in {field} data")
        indexed[draw_no] = record
    return indexed


def record_mismatch(
    mismatches: list[dict[str, Any]],
    draw_no: str,
    check: str,
    generated: Any,
    reference: Any,
    tier: int | str = "",
    details: str = "",
) -> None:
    mismatches.append(
        {
            "draw_no": draw_no,
            "source_presence": "both",
            "check": check,
            "tier": tier,
            "generated_value": json.dumps(generated, ensure_ascii=False),
            "reference_value": json.dumps(reference, ensure_ascii=False),
            "details": details,
        }
    )


def compare() -> tuple[
    dict[str, tuple[int, int]],
    dict[str, list[float]],
    list[dict[str, Any]],
    int,
    int,
    int,
]:
    draws = json.loads(DRAWS_PATH.read_text(encoding="utf-8"))
    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    if not isinstance(draws, list) or not isinstance(reference, list):
        raise ValueError("draws.json and reference/all.json must both contain arrays")
    seed_by_id = index_by_draw_no(draws, "draw_no")
    reference_by_id = index_by_draw_no(reference, "id")
    overlap = seed_by_id.keys() & reference_by_id.keys()

    checks: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    ratios: dict[str, list[float]] = {"5": [], "10": []}
    mismatches: list[dict[str, Any]] = []

    def check_value(name: str, draw_no: str, generated: Any, expected: Any) -> None:
        checks[name][1] += 1
        if generated == expected:
            checks[name][0] += 1
        else:
            record_mismatch(mismatches, draw_no, name, generated, expected)

    for draw_no in sorted(overlap):
        draw = seed_by_id[draw_no]
        ref = reference_by_id[draw_no]
        try:
            check_value(
                "numbers",
                draw_no,
                sorted(parse_integer(number) for number in draw["numbers"]),
                sorted(parse_numbers(ref["no"])),
            )
            check_value(
                "special",
                draw_no,
                parse_integer(draw["special"]),
                parse_integer(ref["sno"]),
            )
            check_value(
                "date",
                draw_no,
                parse_date(draw["date"]),
                parse_date(ref["date"]),
            )
            check_value(
                "total_investment",
                draw_no,
                parse_integer(draw["total_investment"]),
                parse_integer(ref["inv"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{draw_no}: could not compare draw fields: {error}") from error

        try:
            unit_bet = str(parse_integer(draw["unit_bet"]))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{draw_no}: invalid unit_bet: {error}") from error
        for prize in draw.get("prizes", []):
            tier = parse_integer(prize["tier"])
            if tier < 1 or tier > TIER_COUNT:
                raise ValueError(f"{draw_no}: invalid prize tier {tier}")
            dividend_check = f"dividend tier {tier}"
            winning_check = f"winning_unit_raw/10 vs p{tier}u (tier {tier})"

            try:
                dividend = parse_integer(prize["dividend"])
                expected_dividend = parse_integer(ref[f"p{tier}"])
                check_value(dividend_check, draw_no, dividend, expected_dividend)
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"{draw_no}: could not compare tier {tier} dividend: {error}") from error

            try:
                raw_winning_unit = parse_number(prize["winning_unit_raw"])
                expected_unit = parse_number(ref[f"p{tier}u"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(
                    f"{draw_no}: could not compare tier {tier} winning unit: {error}"
                ) from error

            checks[winning_check][1] += 1
            actual_unit = raw_winning_unit / 10
            if math.isclose(
                actual_unit,
                expected_unit,
                rel_tol=0.0,
                abs_tol=WINNING_UNIT_TOLERANCE,
            ):
                checks[winning_check][0] += 1
            else:
                record_mismatch(
                    mismatches,
                    draw_no,
                    winning_check,
                    actual_unit,
                    expected_unit,
                    tier=tier,
                    details=(
                        f"winning_unit_raw={raw_winning_unit:g}; "
                        f"tolerance={WINNING_UNIT_TOLERANCE:g}"
                    ),
                )
            if expected_unit != 0:
                ratios.setdefault(unit_bet, []).append(raw_winning_unit / expected_unit)

    seed_only = sorted(seed_by_id.keys() - reference_by_id.keys())
    reference_only = sorted(reference_by_id.keys() - seed_by_id.keys())
    reference_only_before_cutoff = 0
    for draw_no in seed_only:
        mismatches.append(
            {
                "draw_no": draw_no,
                "source_presence": "seed_only",
                "check": "reference_draw_missing",
                "tier": "",
                "generated_value": "present",
                "reference_value": "",
                "details": "",
            }
        )
    for draw_no in reference_only:
        try:
            reference_date = date.fromisoformat(
                parse_date(reference_by_id[draw_no]["date"])
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"{draw_no}: could not validate reference-only draw date: {error}"
            ) from error
        mismatches.append(
            {
                "draw_no": draw_no,
                "source_presence": "reference_only",
                "check": "seed_draw_missing",
                "tier": "",
                "generated_value": "",
                "reference_value": "present",
                "details": "",
            }
        )
        if reference_date < REFERENCE_CUTOFF:
            reference_only_before_cutoff += 1
        else:
            mismatches.append(
                {
                    "draw_no": draw_no,
                    "source_presence": "reference_only",
                    "check": "reference_only_not_before_cutoff",
                    "tier": "",
                    "generated_value": "",
                    "reference_value": reference_date.isoformat(),
                    "details": f"expected date before {REFERENCE_CUTOFF.isoformat()}",
                }
            )
    return (
        dict(checks),
        ratios,
        mismatches,
        len(seed_only),
        len(reference_only),
        reference_only_before_cutoff,
    )


def main() -> int:
    try:
        (
            checks,
            ratios,
            mismatches,
            seed_only_count,
            reference_only_count,
            reference_only_before_cutoff,
        ) = compare()
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with REPORT_PATH.open("w", encoding="utf-8", newline="") as report:
            writer = csv.DictWriter(report, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(mismatches)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"validate.py: {error}", file=sys.stderr)
        return 1

    overlap_count = checks.get("numbers", [0, 0])[1]
    print(f"Overlapping draws: {overlap_count}")
    for name in sorted(checks):
        matches, total = checks[name]
        print(f"{name}: {matches}/{total} matched")
    print(
        f"Draws present only in seed data: {seed_only_count}; "
        f"only in reference: {reference_only_count}"
    )
    date_check_passed = reference_only_before_cutoff == reference_only_count
    date_check_status = "confirmed" if date_check_passed else "FAILED"
    print(
        f"Reference-only draws dated before {REFERENCE_CUTOFF.isoformat()}: "
        f"{reference_only_before_cutoff}/{reference_only_count} ({date_check_status})"
    )
    for unit_bet in ("5", "10"):
        observations = ratios.get(unit_bet, [])
        if not observations:
            print(f"winning_unit_raw/pNu ratio for unit_bet={unit_bet}: no nonzero pNu observations")
            continue
        print(
            f"winning_unit_raw/pNu ratio for unit_bet={unit_bet}: "
            f"n={len(observations)}, mean={statistics.mean(observations):.6g}, "
            f"median={statistics.median(observations):.6g}, "
            f"min={min(observations):.6g}, max={max(observations):.6g}"
        )
    for unit_bet in sorted(set(ratios) - {"5", "10"}):
        observations = ratios[unit_bet]
        print(
            f"winning_unit_raw/pNu ratio for unit_bet={unit_bet}: "
            f"n={len(observations)}, mean={statistics.mean(observations):.6g}, "
            f"median={statistics.median(observations):.6g}, "
            f"min={min(observations):.6g}, max={max(observations):.6g}"
        )
    print(f"Wrote {len(mismatches)} mismatch/source-only rows to reports/validation.csv")
    return 0 if date_check_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
