"""
main.py

CLI entry point for the LOTRO Game Systems Simulator.

Usage examples:
    python main.py report recipes
    python main.py report recipes --csv --out recipes_balance.csv
    python main.py report rewards
    python main.py simulate craft recipe_short_sword --count 20
    python main.py simulate hobby fishing_shire_pond --actions 50
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
from pathlib import Path

from database import GameDatabase
from models import CraftingProfession
from reporter import (
    recipe_balance_csv,
    recipe_balance_report,
    reward_table_report,
    session_summary_report,
    progression_summary,
)
from simulation import (
    PlayerProfessionState,
    simulate_crafting_session,
    simulate_hobby_session,
    Inventory,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

DATA_DIR = Path(__file__).parent / "data"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotro-systems",
        description="LOTRO-style Game Systems Simulator — balance tool for designers",
    )
    parser.add_argument("--data-dir", default=str(DATA_DIR), help="Path to data directory")
    parser.add_argument("--seed", type=int, default=None, help="RNG seed for reproducible runs")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")

    sub = parser.add_subparsers(dest="command", required=True)

    # --- report ---
    report_p = sub.add_parser("report", help="Generate balance reports")
    report_sub = report_p.add_subparsers(dest="report_type", required=True)

    rec_p = report_sub.add_parser("recipes", help="Recipe balance report")
    rec_p.add_argument("--profession", help="Filter to one profession")
    rec_p.add_argument("--csv", action="store_true", help="Output as CSV")
    rec_p.add_argument("--out", help="Write output to file instead of stdout")

    report_sub.add_parser("rewards", help="Reward table drop probability report")

    # --- simulate ---
    sim_p = sub.add_parser("simulate", help="Run a simulation")
    sim_sub = sim_p.add_subparsers(dest="sim_type", required=True)

    craft_p = sim_sub.add_parser("craft", help="Simulate a crafting session")
    craft_p.add_argument("recipe_id", help="Recipe ID to craft")
    craft_p.add_argument("--count", type=int, default=10, help="Number of crafts to attempt")
    craft_p.add_argument(
        "--starting-xp", type=int, default=0, help="Starting profession XP"
    )

    hobby_p = sim_sub.add_parser("hobby", help="Simulate a hobby session")
    hobby_p.add_argument("table_id", help="Reward table ID")
    hobby_p.add_argument("--actions", type=int, default=20, help="Number of actions to perform")

    return parser


def cmd_report_recipes(db: GameDatabase, args: argparse.Namespace) -> None:
    recipes = db.all_recipes
    if args.profession:
        try:
            prof = CraftingProfession(args.profession.lower())
        except ValueError:
            valid = [p.value for p in CraftingProfession]
            print(f"Unknown profession '{args.profession}'. Valid: {', '.join(valid)}")
            sys.exit(1)
        recipes = [r for r in recipes if r.profession == prof]

    items_map = {item.id: item for item in db.all_items}

    if args.csv:
        output = recipe_balance_csv(recipes, items_map)
    else:
        output = recipe_balance_report(recipes, items_map)

    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Report written to {args.out}")
    else:
        print(output)


def cmd_report_rewards(db: GameDatabase) -> None:
    print(reward_table_report(db.all_reward_tables))


def cmd_simulate_craft(db: GameDatabase, args: argparse.Namespace, rng: random.Random) -> None:
    recipe = db.get_recipe(args.recipe_id)
    if recipe is None:
        print(f"Recipe not found: '{args.recipe_id}'")
        print("Available recipes:")
        for r in db.all_recipes:
            print(f"  {r.id}")
        sys.exit(1)

    # Build an inventory with enough ingredients for the full run
    inventory = Inventory()
    for ing in recipe.ingredients:
        inventory.add(ing.item_id, ing.quantity * args.count)

    profession_state = PlayerProfessionState(
        profession=recipe.profession,
        xp=args.starting_xp,
    )

    report = simulate_crafting_session(
        recipe=recipe,
        inventory=inventory,
        profession_state=profession_state,
        repetitions=args.count,
        rng=rng,
    )

    print(session_summary_report(report, recipe.profession))

    # Show progression update
    progression = db.get_progression(recipe.profession)
    if progression:
        new_tier = progression.tier_at_xp(profession_state.xp)
        xp_needed = progression.xp_to_next_tier(profession_state.xp)
        max_xp = xp_needed + profession_state.xp if xp_needed else profession_state.xp
        print(f"\n  Profession: {recipe.profession.value.upper()}")
        print(f"  {progression_summary(profession_state.xp, max_xp, new_tier.value)}")
        if xp_needed:
            print(f"  {xp_needed:,} XP to next tier")
        else:
            print("  MAX TIER REACHED")


def cmd_simulate_hobby(db: GameDatabase, args: argparse.Namespace, rng: random.Random) -> None:
    table = db.get_reward_table(args.table_id)
    if table is None:
        print(f"Reward table not found: '{args.table_id}'")
        print("Available tables:")
        for t in db.all_reward_tables:
            print(f"  {t.id}")
        sys.exit(1)

    inventory = Inventory()
    results = simulate_hobby_session(table, inventory, actions=args.actions, rng=rng)

    print(f"\n[{table.display_name}] — {args.actions} actions")
    print("-" * 50)
    for result in results:
        print(f"  {result.message}")

    print("\n  Final inventory:")
    for item_id, qty in sorted(inventory.items.items()):
        print(f"    {item_id:<35} x{qty}")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    rng = random.Random(args.seed)

    try:
        db = GameDatabase.load(args.data_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Failed to load database: {exc}")
        sys.exit(1)

    if args.command == "report":
        if args.report_type == "recipes":
            cmd_report_recipes(db, args)
        elif args.report_type == "rewards":
            cmd_report_rewards(db)

    elif args.command == "simulate":
        if args.sim_type == "craft":
            cmd_simulate_craft(db, args, rng)
        elif args.sim_type == "hobby":
            cmd_simulate_hobby(db, args, rng)


if __name__ == "__main__":
    main()
