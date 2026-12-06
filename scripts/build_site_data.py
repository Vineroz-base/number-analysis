#!/usr/bin/env python3
"""Build compact browser data and repeat-analysis report from normalized draws."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DRAW_FILE = ROOT / "data" / "draws.json"
META_FILE = ROOT / "data" / "meta.json"
SITE_DATA_FILE = ROOT / "docs" / "data.min.json"
REPEATS_FILE = ROOT / "reports" / "repeats.md"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from seed import validate_normalized_draws  # noqa: E402


def dividend_summary(draws: list[dict[str, Any]]) -> dict[int, dict[int, Counter[int]]]:
    grouped: dict[int, dict[int, Counter[int]]] = defaultdict(
        lambda: defaultdict(Counter)
    )
    for draw in draws:
        unit_bet = draw["unit_bet"]
        if unit_bet not in (5, 10):
            continue
        for prize in draw["prizes"]:
            if prize["tier"] >= 4:
                grouped[unit_bet][prize["tier"]][prize["dividend"]] += 1
    return grouped


def verify_dividends(
    draws: list[dict[str, Any]],
) -> dict[int, dict[int, Counter[int]]]:
    summary = dividend_summary(draws)
    for unit_bet in (5, 10):
        for tier in range(4, 8):
            counts = summary[unit_bet][tier]
            if not counts:
                raise ValueError(
                    f"no tier {tier} dividends found for unit_bet={unit_bet}"
                )
    for unit_bet in (5, 10):
        tier7_values = summary[unit_bet][7]
        if len(tier7_values) != 1:
            rendered = ", ".join(
                f"{value} ({count})" for value, count in sorted(tier7_values.items())
            )
            raise ValueError(
                f"tier 7 dividend is not fixed for unit_bet={unit_bet}: {rendered}"
            )
    return summary


def expected_return_breakdown(
    draws: list[dict[str, Any]],
) -> dict[str, Any]:
    unit_draws = [draw for draw in draws if draw["unit_bet"] == 10]
    if not unit_draws:
        raise ValueError("no unit_bet=10 draws available for expected return")

    total_outcomes = math.comb(49, 6) * 43
    probabilities = [
        43 / total_outcomes,
        (6 * 43) / total_outcomes,
        (6 * 43 * 42) / total_outcomes,
        (math.comb(6, 4) * 2 * math.comb(43, 2)) / total_outcomes,
        (math.comb(6, 4) * math.comb(43, 2) * 41) / total_outcomes,
        (math.comb(6, 3) * 3 * math.comb(43, 3)) / total_outcomes,
        (math.comb(6, 3) * math.comb(43, 3) * 40) / total_outcomes,
    ]

    tiers = []
    for tier in range(1, 8):
        payouts = [(draw["prizes"][tier - 1]["dividend"],
                    draw["prizes"][tier - 1]["winning_unit_raw"])
                   for draw in unit_draws]
        if tier <= 3:
            paid_payouts = [
                dividend
                for dividend, winning_unit_raw in payouts
                if dividend != 0 and winning_unit_raw != 0
            ]
            if not paid_payouts:
                raise ValueError(
                    f"no winning payouts for tier {tier} in unit_bet=10 draws"
                )
            average_dividend = sum(paid_payouts) / len(paid_payouts)
            sample_count = len(paid_payouts)
        else:
            distinct = {dividend for dividend, _ in payouts}
            if len(distinct) != 1:
                raise ValueError(
                    f"tier {tier} dividend is not fixed for unit_bet=10: "
                    f"{', '.join(map(str, sorted(distinct)))}"
                )
            average_dividend = next(iter(distinct))
            sample_count = len(payouts)
        tiers.append(
            {
                "tier": tier,
                "probability": probabilities[tier - 1],
                "average_dividend": average_dividend,
                "sample_count": sample_count,
                "expected_contribution": probabilities[tier - 1] * average_dividend,
            }
        )

    return {
        "unit_bet": 10,
        "total": sum(tier["expected_contribution"] for tier in tiers),
        "tiers": tiers,
    }


def analyze_repeats(
    draws: list[dict[str, Any]],
) -> tuple[dict[str, Any], Counter[int], list[list[dict[str, Any]]]]:
    combinations: dict[tuple[int, ...], list[dict[str, str]]] = defaultdict(list)
    for draw in draws:
        combinations[tuple(draw["numbers"])].append(
            {"draw_no": draw["draw_no"], "date": draw["date"]}
        )
    exact_repeats = [
        {"numbers": list(numbers), "draws": entries}
        for numbers, entries in sorted(combinations.items())
        if len(entries) > 1
    ]

    masks = [
        sum(1 << (number - 1) for number in draw["numbers"]) for draw in draws
    ]
    overlap_counts: Counter[int] = Counter({overlap: 0 for overlap in range(7)})
    maximum = -1
    maximum_pair_count = 0
    examples: list[list[dict[str, str]]] = []
    for first in range(len(draws)):
        for second in range(first + 1, len(draws)):
            overlap = (masks[first] & masks[second]).bit_count()
            overlap_counts[overlap] += 1
            if overlap > maximum:
                maximum = overlap
                maximum_pair_count = 1
                examples = [[
                    {
                        "draw_no": draws[first]["draw_no"],
                        "date": draws[first]["date"],
                    },
                    {
                        "draw_no": draws[second]["draw_no"],
                        "date": draws[second]["date"],
                    },
                ]]
            elif overlap == maximum:
                maximum_pair_count += 1
                if len(examples) < 10:
                    examples.append([
                        {
                            "draw_no": draws[first]["draw_no"],
                            "date": draws[first]["date"],
                        },
                        {
                            "draw_no": draws[second]["draw_no"],
                            "date": draws[second]["date"],
                        },
                    ])

    exact_pair_count = sum(len(group["draws"]) * (len(group["draws"]) - 1) // 2
                           for group in exact_repeats)
    stats = {
        "draw_count": len(draws),
        "pair_count": len(draws) * (len(draws) - 1) // 2,
        "exact_repeat_combination_count": len(exact_repeats),
        "exact_repeat_pair_count": exact_pair_count,
        "exact_repeats": exact_repeats,
        "closest_pair": {
            "shared_main_numbers": maximum,
            "pair_count": maximum_pair_count,
            "examples": examples,
        },
        "overlap_distribution": {
            str(overlap): overlap_counts[overlap] for overlap in range(7)
        },
    }
    return stats, overlap_counts, exact_repeats


def markdown_report(
    stats: dict[str, Any],
    overlap_counts: Counter[int],
    exact_repeats: list[list[dict[str, Any]]],
    dividend_stats: dict[int, dict[int, Counter[int]]],
    expected_return: dict[str, Any],
) -> str:
    lines = [
        "# Repeated combinations and overlaps",
        "",
        f"- Draws analyzed: {stats['draw_count']:,}",
        f"- Draw pairs analyzed: {stats['pair_count']:,}",
        "",
        "## Exact repeated six-number combinations",
        "",
    ]
    if not exact_repeats:
        lines.append("None.")
    else:
        for repeated in exact_repeats:
            numbers = ", ".join(map(str, repeated["numbers"]))
            draws = ", ".join(
                f"{draw['draw_no']} ({draw['date']})" for draw in repeated["draws"]
            )
            lines.append(f"- `{numbers}`: {draws}")
    closest = stats["closest_pair"]
    lines.extend(
        [
            "",
            "## Closest pair",
            "",
            (
                f"- Maximum shared main numbers: "
                f"{closest['shared_main_numbers']} of 6"
            ),
            f"- Pairs attaining the maximum: {closest['pair_count']:,}",
            "- Examples (up to 10):",
        ]
    )
    for pair in closest["examples"]:
        first, second = pair
        lines.append(
            f"  - {first['draw_no']} ({first['date']}) and "
            f"{second['draw_no']} ({second['date']})"
        )
    lines.extend(
        [
            "",
            "## Pairwise overlap distribution",
            "",
            "| Shared main numbers | Number of draw pairs |",
            "| ---: | ---: |",
        ]
    )
    for overlap in range(7):
        lines.append(f"| {overlap} | {overlap_counts[overlap]:,} |")
    lines.extend(
        [
            "",
            "## Expected return per HK$10 unit bet",
            "",
            (
                "Tier 1–3 averages include only unit-bet-10 draws with both a "
                "nonzero dividend and nonzero winning unit. Tier 4–7 use the "
                "fixed unit-bet-10 dividend."
            ),
            "",
            "| Tier | Probability | Dividend basis (HK$) | Sample draws | Expected contribution (HK$) |",
            "| ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for tier in expected_return["tiers"]:
        lines.append(
            f"| {tier['tier']} | 1 in {1 / tier['probability']:,.0f} | "
            f"{tier['average_dividend']:,.2f} | {tier['sample_count']:,} | "
            f"{tier['expected_contribution']:.6f} |"
        )
    lines.extend(
        [
            f"| **Total** |  |  |  | **{expected_return['total']:.6f}** |",
            "",
            "## Dividend unit check",
            "",
            "Distinct tier 4–7 dividends and draw counts by unit bet:",
            "",
            "| Unit bet | Tier | Dividend | Draw count |",
            "| ---: | ---: | ---: | ---: |",
        ]
    )
    for unit_bet in (5, 10):
        for tier in range(4, 8):
            for dividend, count in sorted(dividend_stats[unit_bet][tier].items()):
                lines.append(f"| {unit_bet} | {tier} | {dividend:,} | {count:,} |")
    lines.extend(
        [
            "",
            (
                "Tier 7 has one fixed dividend per unit-bet era; the build stops "
                "with an error if that check fails."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def compact_draw(draw: dict[str, Any]) -> list[Any]:
    prizes = sorted(draw["prizes"], key=lambda prize: prize["tier"])
    if [prize["tier"] for prize in prizes] != list(range(1, 8)):
        raise ValueError(f"{draw['draw_no']}: expected all seven prize tiers")
    snowball = draw["snowball"]
    return [
        draw["draw_no"],
        draw["date"],
        draw["numbers"],
        draw["special"],
        draw["unit_bet"],
        snowball["code"] if snowball else None,
        [prize["dividend"] for prize in prizes],
        [prize["winning_unit_raw"] for prize in prizes],
    ]


def main() -> int:
    try:
        draws = json.loads(DRAW_FILE.read_text(encoding="utf-8"))
        if not isinstance(draws, list) or not draws:
            raise ValueError("data/draws.json must contain a non-empty draw array")
        validate_normalized_draws(draws)
        meta = json.loads(META_FILE.read_text(encoding="utf-8"))
        if meta.get("draw_count") != len(draws):
            raise ValueError(
                f"data/meta.json draw_count {meta.get('draw_count')} does not "
                f"match data/draws.json count {len(draws)}"
            )
        dividend_stats = verify_dividends(draws)
        expected_return = expected_return_breakdown(draws)
        stats, overlap_counts, exact_repeats = analyze_repeats(draws)
        stats["expected_return_per_10"] = expected_return
        site_payload = {
            "generated_at": meta["generated_at"],
            "draws": [compact_draw(draw) for draw in draws],
            "stats": stats,
        }
        report = markdown_report(
            stats, overlap_counts, exact_repeats, dividend_stats, expected_return
        )
        SITE_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        REPEATS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SITE_DATA_FILE.write_text(
            json.dumps(site_payload, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        REPEATS_FILE.write_text(report, encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"build_site_data.py: {error}", file=sys.stderr)
        return 1

    print(f"Built {len(draws):,} draws into docs/data.min.json")
    print(f"Repeat analysis written to reports/repeats.md")
    for unit_bet in (5, 10):
        for tier in range(4, 8):
            rendered = ", ".join(
                f"{value} ({count:,})"
                for value, count in sorted(dividend_stats[unit_bet][tier].items())
            )
            print(f"unit_bet={unit_bet} tier={tier}: {rendered}")
    print(
        "Tier 7 fixed dividends: "
        + ", ".join(
            f"unit_bet={unit_bet} HK${next(iter(dividend_stats[unit_bet][7])):,}"
            for unit_bet in (5, 10)
        )
    )
    print(
        f"Exact repeated combinations: {stats['exact_repeat_combination_count']}; "
        f"closest pair shares {stats['closest_pair']['shared_main_numbers']} "
        f"main numbers ({stats['closest_pair']['pair_count']:,} pairs)"
    )
    print(
        f"Expected return per HK$10: HK${expected_return['total']:.6f} "
        "(tiers 1-3 average only winning payouts)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
