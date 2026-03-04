"""
database.py

Loads, validates, and indexes all game data from JSON config files.
Acts as the single source of truth for items, recipes, reward tables,
and profession progression — analogous to how a live-service game
engine loads its data tables at startup.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from models import (
    CraftingProfession,
    CraftingRecipe,
    HobbyRewardTable,
    Item,
    ProfessionProgression,
)

logger = logging.getLogger(__name__)


class GameDatabase:
    """
    In-memory registry of all game data.

    Load once at startup; treat as immutable after load. All lookups are
    O(1) via pre-built indexes.
    """

    def __init__(self) -> None:
        self._items: dict[str, Item] = {}
        self._recipes: dict[str, CraftingRecipe] = {}
        self._reward_tables: dict[str, HobbyRewardTable] = {}
        self._progressions: dict[CraftingProfession, ProfessionProgression] = {}

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, data_dir: str | Path) -> "GameDatabase":
        """
        Load all data files from *data_dir* and return a fully validated database.

        Expected directory structure:
            data_dir/
                items.json
                recipes.json
                reward_tables.json
                progressions.json
        """
        data_dir = Path(data_dir)
        db = cls()
        db._load_items(data_dir / "items.json")
        db._load_recipes(data_dir / "recipes.json")
        db._load_reward_tables(data_dir / "reward_tables.json")
        db._load_progressions(data_dir / "progressions.json")
        db._cross_validate()
        logger.info(
            "Database loaded: %d items, %d recipes, %d reward tables, %d progressions",
            len(db._items),
            len(db._recipes),
            len(db._reward_tables),
            len(db._progressions),
        )
        return db

    def _load_items(self, path: Path) -> None:
        raw = _read_json(path)
        for entry in raw:
            item = Item.model_validate(entry)
            if item.id in self._items:
                raise ValueError(f"Duplicate item id: '{item.id}' in {path}")
            self._items[item.id] = item

    def _load_recipes(self, path: Path) -> None:
        raw = _read_json(path)
        for entry in raw:
            recipe = CraftingRecipe.model_validate(entry)
            if recipe.id in self._recipes:
                raise ValueError(f"Duplicate recipe id: '{recipe.id}' in {path}")
            self._recipes[recipe.id] = recipe

    def _load_reward_tables(self, path: Path) -> None:
        raw = _read_json(path)
        for entry in raw:
            table = HobbyRewardTable.model_validate(entry)
            if table.id in self._reward_tables:
                raise ValueError(f"Duplicate reward_table id: '{table.id}' in {path}")
            self._reward_tables[table.id] = table

    def _load_progressions(self, path: Path) -> None:
        raw = _read_json(path)
        for entry in raw:
            prog = ProfessionProgression.model_validate(entry)
            if prog.profession in self._progressions:
                raise ValueError(f"Duplicate progression for profession: '{prog.profession}'")
            self._progressions[prog.profession] = prog

    # ------------------------------------------------------------------
    # Cross-validation
    # ------------------------------------------------------------------

    def _cross_validate(self) -> None:
        """
        Ensure all foreign-key style references between data tables resolve.
        Catches designer errors (e.g. a recipe referencing a non-existent item)
        at load time rather than at runtime.
        """
        errors: list[str] = []

        for recipe in self._recipes.values():
            if recipe.output_item_id not in self._items:
                errors.append(
                    f"Recipe '{recipe.id}' output_item_id '{recipe.output_item_id}' not found in items"
                )
            for ing in recipe.ingredients:
                if ing.item_id not in self._items:
                    errors.append(
                        f"Recipe '{recipe.id}' ingredient '{ing.item_id}' not found in items"
                    )

        for table in self._reward_tables.values():
            for entry in table.entries:
                if entry.item_id not in self._items:
                    errors.append(
                        f"RewardTable '{table.id}' entry item_id '{entry.item_id}' not found in items"
                    )

        for prog in self._progressions.values():
            for tier in prog.tiers:
                for recipe_id in tier.unlocks_recipes:
                    if recipe_id not in self._recipes:
                        errors.append(
                            f"Progression '{prog.profession}' tier '{tier.tier}' "
                            f"references unknown recipe '{recipe_id}'"
                        )

        if errors:
            formatted = "\n  - ".join(errors)
            raise ValueError(
                f"Database cross-validation failed with {len(errors)} error(s):\n  - {formatted}"
            )

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------

    def get_item(self, item_id: str) -> Optional[Item]:
        return self._items.get(item_id)

    def require_item(self, item_id: str) -> Item:
        item = self.get_item(item_id)
        if item is None:
            raise KeyError(f"Item not found: '{item_id}'")
        return item

    def get_recipe(self, recipe_id: str) -> Optional[CraftingRecipe]:
        return self._recipes.get(recipe_id)

    def recipes_for_profession(self, profession: CraftingProfession) -> list[CraftingRecipe]:
        return [r for r in self._recipes.values() if r.profession == profession]

    def get_reward_table(self, table_id: str) -> Optional[HobbyRewardTable]:
        return self._reward_tables.get(table_id)

    def get_progression(self, profession: CraftingProfession) -> Optional[ProfessionProgression]:
        return self._progressions.get(profession)

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------

    @property
    def all_items(self) -> list[Item]:
        return list(self._items.values())

    @property
    def all_recipes(self) -> list[CraftingRecipe]:
        return list(self._recipes.values())

    @property
    def all_reward_tables(self) -> list[HobbyRewardTable]:
        return list(self._reward_tables.values())


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _read_json(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Data file not found: {path}")
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON array in {path}, got {type(data).__name__}")
    return data
