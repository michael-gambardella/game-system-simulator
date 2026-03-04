# LOTRO Game Systems Simulator

A production-grade Python tool for simulating and analyzing Lord of the Rings Online–style **crafting**, **hobby**, and **reward systems**. Built to mirror real game designer workflows: data-driven JSON configs, strict schema validation, loot-table balancing, and crafting progression simulation.

---

## Overview

This tool models core MMO game systems that a systems designer would own day-to-day:

- **Crafting system** — Recipes with ingredients, XP rewards, critical craft chances, and facility requirements
- **Hobby system** — Weighted reward tables for activities like fishing and farming (Shire Pond, Shire Fields)
- **Profession progression** — XP-gated tier ladders (Apprentice → Master) with recipe unlocks
- **Balance reporter** — Outputs XP/min rates, drop probabilities, and session summaries for designer review (exportable to CSV for Excel/Sheets)

---

## Project Structure

```
game-system-simulator/
├── models.py          # Pydantic data models — Items, Recipes, Reward Tables, Progressions
├── database.py        # Data loader with cross-validation (referential integrity checks)
├── simulation.py      # Stateless crafting & hobby simulation engine
├── reporter.py        # Balance report generators (text + CSV)
├── main.py            # CLI entry point
├── requirements.txt   # Python dependencies
├── data/
│   ├── items.json
│   ├── recipes.json
│   ├── reward_tables.json
│   └── progressions.json
└── tests/
    └── test_systems.py  # Full pytest suite
```

---

## Installation

```bash
# Python 3.11+ required
python -m venv .venv

# Activate the virtual environment
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

---

## Usage

### Recipe Balance Report

```bash
# Full recipe report
python main.py report recipes

# Filter to one profession
python main.py report recipes --profession weaponsmith

# Export as CSV (for Excel/Sheets balancing)
python main.py report recipes --csv --out recipes_balance.csv
```

**Example output:**
```
Recipe                                   Tier         XP   XP/min  Crit% Output Rarity
---------------------------------------------------------------------------------------
Smelt Iron Ingot                         apprentice    8     96.0   5.0%  common
Craft Short Sword                        apprentice   20    100.0   7.0%  common
Forge Elven Blade                        journeyman   60    180.0  10.0%  uncommon
Forge Sting (Replica)                    artisan     500    500.0   3.0%  legendary
```

### Reward Table Drop Probability Report

```bash
python main.py report rewards
```

```
[Shire Pond Fishing]  (hobby: fishing, level req: 1)
  Item ID                                 Prob  Bar
  item_small_fish                       60.00%  ########################  (qty: 1-3)
  item_old_boot                         20.00%  ########  (qty: 1)
  item_silver_scale_fish                15.00%  ######  (qty: 1-2)
  item_athelas_herb                      4.00%  ##  (qty: 1)
  item_ancient_hook                      1.00%  #  (qty: 1)
```

### Simulate a Crafting Session

```bash
# Simulate 25 Elven Blade crafts starting at 400 XP
python main.py simulate craft recipe_elven_blade --count 25 --starting-xp 400

# Use a fixed RNG seed for reproducible results
python main.py simulate craft recipe_short_sword --count 10 --seed 42
```

```
==================================================
  CRAFTING SESSION: WEAPONSMITH
==================================================
  Attempts:       25
  Succeeded:      25  (100.0%)
  Critical crafts: 3  (12.0% of successes)
  Total XP:       1,500

  Items Produced:
    item_elven_blade                    x28

  Ingredients Consumed:
    item_iron_ingot                     x200
    item_leather_scraps                 x75

  Profession: WEAPONSMITH
  [############------------------] 1,900/2,000 XP  --  JOURNEYMAN
  100 XP to next tier
```

### Simulate a Hobby Session

```bash
python main.py simulate hobby fishing_shire_pond --actions 30
```

---

## Extending the System

All game data lives in JSON files under `data/`. Adding new content requires no code changes:

**Add a new item:**
```json
// data/items.json
{
  "id": "item_longbow_of_lorien",
  "name": "Longbow of Lórien",
  "rarity": "rare",
  "item_level": 35,
  "value_in_copper": 1200,
  "tags": ["weapon", "ranged", "elven"]
}
```

**Add a new recipe:**
```json
// data/recipes.json
{
  "id": "recipe_longbow_lorien",
  "name": "Craft Longbow of Lórien",
  "profession": "woodworker",
  "tier": "expert",
  "output_item_id": "item_longbow_of_lorien",
  "output_quantity": 1,
  "ingredients": [
    {"item_id": "item_mallorn_wood", "quantity": 5},
    {"item_id": "item_elven_thread", "quantity": 3}
  ],
  "xp_reward": 120,
  "craft_time_seconds": 25.0,
  "critical_success_chance": 0.08,
  "critical_output_bonus": 1,
  "requires_facility": "woodworking_bench"
}
```

The database loader validates all references at startup — if `item_mallorn_wood` doesn't exist in `items.json`, you'll get a clear error before any simulation runs.

---

## Running Tests

```bash
pytest tests/ -v
```

The test suite covers:
- Pydantic schema enforcement (invalid data rejected at model boundary)
- Referential integrity in the database loader
- Crafting simulation correctness (ingredient consumption, crit bonus, early stopping)
- Loot table statistical distribution (1000-sample probabilistic test)
- Profession progression tier logic
- Reporter output formatting

---

## Design Decisions

**Why stateless simulation functions?**  
`craft()` and `perform_hobby_action()` take inventory as a parameter rather than storing it internally. This makes them trivial to test, easy to replay from a saved state, and safe to run in parallel — the same pattern used in real game server architectures.

**Why Pydantic for data models?**  
Game data is designer-authored, which means it's prone to typos, missing fields, and broken references. Pydantic enforces schema at load time and provides clear, actionable error messages. This mirrors how production engines (e.g. those using Unreal's data table pipeline) validate designer data before it reaches simulation code.

**Why JSON config files instead of a database?**  
JSON is version-control friendly, diff-readable, and can be edited by designers without a database client — the same pattern used in Perforce-managed game data at many studios.

---

## Tech Stack

| Tool | Purpose |
|------|---------|
| Python 3.11+ | Core language |
| Pydantic v2 | Data validation and schema enforcement |
| pytest | Unit and integration testing |
| argparse | CLI interface |
| JSON | Designer-editable game data configs |

---