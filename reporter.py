"""
reporter.py

Generates balance reports for designers.

Outputs human-readable summaries and machine-readable CSV that a
designer could import into Excel/Sheets for economy balancing — which
mirrors a real workflow at studios like Standing Stone Games.
"""

from __future__ import annotations

import csv
import io
import math
from typing import Sequence

from models import CraftingProfession, CraftingRecipe, HobbyRewardTable, Item
from simulation import SessionReport


# ---------------------------------------------------------------------------
# Recipe Balance Report
# ---------------------------------------------------------------------------

def recipe_balance_report(
    recipes: Sequence[CraftingRecipe],
    items: dict[str, Item],
) -> str:
    """
    Return a formatted text table summarizing recipe balance metrics.

    Columns: name, tier, xp/craft, xp/minute, crit%, output item rarity.
    """
    header = (
        f"{'Recipe':<40} {'Tier':<12} {'XP':>6} {'XP/min':>8} "
        f"{'Crit%':>6} {'Output Rarity':<15}"
    )
    separator = "-" * len(header)
    lines = [header, separator]

    for recipe in sorted(recipes, key=lambda r: (r.profession.value, r.tier.rank())):
        xp_per_min = (recipe.xp_reward / recipe.craft_time_seconds) * 60
        item = items.get(recipe.output_item_id)
        rarity = item.rarity.value if item else "unknown"

        lines.append(
            f"{recipe.name:<40} {recipe.tier.value:<12} {recipe.xp_reward:>6} "
            f"{xp_per_min:>8.1f} {recipe.critical_success_chance * 100:>5.1f}% "
            f"{rarity:<15}"
        )

    return "\n".join(lines)


def recipe_balance_csv(
    recipes: Sequence[CraftingRecipe],
    items: dict[str, Item],
) -> str:
    """Return recipe balance data as a CSV string (Excel-importable)."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "recipe_id", "name", "profession", "tier",
        "xp_reward", "craft_time_seconds", "xp_per_minute",
        "critical_success_chance_pct", "output_item_id", "output_item_rarity",
        "output_quantity", "requires_facility",
    ])

    for recipe in recipes:
        item = items.get(recipe.output_item_id)
        xp_per_min = (recipe.xp_reward / recipe.craft_time_seconds) * 60
        writer.writerow([
            recipe.id,
            recipe.name,
            recipe.profession.value,
            recipe.tier.value,
            recipe.xp_reward,
            recipe.craft_time_seconds,
            round(xp_per_min, 2),
            round(recipe.critical_success_chance * 100, 2),
            recipe.output_item_id,
            item.rarity.value if item else "unknown",
            recipe.output_quantity,
            recipe.requires_facility or "",
        ])

    return output.getvalue()


# ---------------------------------------------------------------------------
# Reward Table / Loot Distribution Report
# ---------------------------------------------------------------------------

def reward_table_report(tables: Sequence[HobbyRewardTable]) -> str:
    """
    Return a formatted text report of drop probabilities per reward table.

    Useful for designers sanity-checking that loot tables are balanced.
    """
    lines: list[str] = []

    for table in tables:
        lines.append(f"\n[{table.display_name}]  (hobby: {table.hobby.value}, level req: {table.level_requirement})")
        lines.append(f"  {'Item ID':<35} {'Prob':>8}  Bar")
        probs = table.normalized_probabilities()
        for entry in sorted(table.entries, key=lambda e: -e.weight):
            prob = probs[entry.item_id]
            bar = "#" * math.ceil(prob * 40)
            qty_range = (
                f"{entry.min_quantity}"
                if entry.min_quantity == entry.max_quantity
                else f"{entry.min_quantity}-{entry.max_quantity}"
            )
            lines.append(f"  {entry.item_id:<35} {prob * 100:>7.2f}%  {bar}  (qty: {qty_range})")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Session Summary Report
# ---------------------------------------------------------------------------

def session_summary_report(report: SessionReport, profession: CraftingProfession) -> str:
    """Human-readable summary of a simulated crafting session."""
    success_rate = (
        report.crafts_succeeded / report.crafts_attempted * 100
        if report.crafts_attempted > 0
        else 0.0
    )
    crit_rate = (
        report.critical_crafts / report.crafts_succeeded * 100
        if report.crafts_succeeded > 0
        else 0.0
    )

    lines = [
        f"\n{'='*50}",
        f"  CRAFTING SESSION: {profession.value.upper()}",
        f"{'='*50}",
        f"  Attempts:       {report.crafts_attempted}",
        f"  Succeeded:      {report.crafts_succeeded}  ({success_rate:.1f}%)",
        f"  Critical crafts:{report.critical_crafts}  ({crit_rate:.1f}% of successes)",
        f"  Total XP:       {report.total_xp_earned:,}",
        "",
        "  Items Produced:",
    ]
    for item_id, qty in sorted(report.items_produced.items()):
        lines.append(f"    {item_id:<35} x{qty}")

    lines.append("")
    lines.append("  Ingredients Consumed:")
    for item_id, qty in sorted(report.ingredients_consumed.items()):
        lines.append(f"    {item_id:<35} x{qty}")

    lines.append("=" * 50)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Progression Report
# ---------------------------------------------------------------------------

def progression_summary(xp: int, max_xp: int, tier_name: str) -> str:
    """One-line ASCII progress bar for profession tier."""
    filled = int((xp / max_xp) * 30) if max_xp > 0 else 30
    bar = "#" * filled + "-" * (30 - filled)
    return f"[{bar}] {xp:,}/{max_xp:,} XP  --  {tier_name.upper()}"
