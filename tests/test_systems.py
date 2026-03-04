"""
tests/test_systems.py

Comprehensive test suite for the LOTRO Game Systems Simulator.

Tests cover:
  - Model validation (Pydantic schema enforcement)
  - Database loading and cross-validation
  - Crafting simulation correctness
  - Hobby reward sampling distribution
  - Progression tier logic
  - Reporter output formatting
"""

from __future__ import annotations

import json
import random
import tempfile
from pathlib import Path

import pytest

# Allow import from parent directory
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from models import (
    CraftingProfession,
    CraftingRecipe,
    HobbyRewardTable,
    HobbyType,
    Ingredient,
    Item,
    ItemRarity,
    ProfessionProgression,
    ProfessionProgressionTier,
    ProfessionTier,
)
from database import GameDatabase
from simulation import (
    Inventory,
    PlayerProfessionState,
    craft,
    perform_hobby_action,
    simulate_crafting_session,
    simulate_hobby_session,
)
from reporter import recipe_balance_report, reward_table_report, session_summary_report


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def iron_ore() -> Item:
    return Item(id="item_iron_ore", name="Iron Ore", item_level=4, value_in_copper=8)


@pytest.fixture
def iron_ingot() -> Item:
    return Item(id="item_iron_ingot", name="Iron Ingot", item_level=5, value_in_copper=20)


@pytest.fixture
def smelt_recipe(iron_ingot: Item, iron_ore: Item) -> CraftingRecipe:
    return CraftingRecipe(
        id="recipe_smelt_iron",
        name="Smelt Iron Ingot",
        profession=CraftingProfession.METALSMITH,
        tier=ProfessionTier.APPRENTICE,
        output_item_id=iron_ingot.id,
        output_quantity=2,
        ingredients=[Ingredient(item_id=iron_ore.id, quantity=3)],
        xp_reward=10,
        craft_time_seconds=5.0,
        critical_success_chance=0.1,
        critical_output_bonus=1,
    )


@pytest.fixture
def full_inventory(iron_ore: Item) -> Inventory:
    inv = Inventory()
    inv.add(iron_ore.id, 999)
    return full_inventory


@pytest.fixture
def sample_db(tmp_path: Path) -> GameDatabase:
    """Load a real GameDatabase from the project data directory."""
    data_dir = Path(__file__).parent.parent / "data"
    return GameDatabase.load(data_dir)


# ---------------------------------------------------------------------------
# Model Validation Tests
# ---------------------------------------------------------------------------

class TestItemValidation:
    def test_valid_item_creates_successfully(self):
        item = Item(id="item_test", name="Test Item", item_level=10)
        assert item.id == "item_test"

    def test_legendary_requires_ilvl_50(self):
        with pytest.raises(ValueError, match="item_level >= 50"):
            Item(id="item_bad", name="Bad Legend", item_level=10, rarity=ItemRarity.LEGENDARY)

    def test_legendary_at_ilvl_50_is_valid(self):
        item = Item(id="item_ok", name="OK Legend", item_level=50, rarity=ItemRarity.LEGENDARY)
        assert item.rarity == ItemRarity.LEGENDARY

    def test_item_level_must_be_positive(self):
        with pytest.raises(ValueError):
            Item(id="item_bad", name="Bad", item_level=0)


class TestRecipeValidation:
    def test_duplicate_ingredients_rejected(self):
        with pytest.raises(ValueError, match="duplicate ingredient"):
            CraftingRecipe(
                id="recipe_bad",
                name="Bad Recipe",
                profession=CraftingProfession.WEAPONSMITH,
                tier=ProfessionTier.APPRENTICE,
                output_item_id="item_sword",
                ingredients=[
                    Ingredient(item_id="item_ore", quantity=2),
                    Ingredient(item_id="item_ore", quantity=3),  # duplicate!
                ],
                xp_reward=10,
                craft_time_seconds=5.0,
            )

    def test_critical_chance_out_of_range_rejected(self):
        with pytest.raises(ValueError):
            CraftingRecipe(
                id="recipe_bad",
                name="Bad Recipe",
                profession=CraftingProfession.WEAPONSMITH,
                tier=ProfessionTier.APPRENTICE,
                output_item_id="item_sword",
                ingredients=[Ingredient(item_id="item_ore", quantity=1)],
                xp_reward=10,
                craft_time_seconds=5.0,
                critical_success_chance=1.5,  # > 1.0, invalid
            )


class TestHobbyRewardTableValidation:
    def test_max_less_than_min_rejected(self):
        with pytest.raises(ValueError, match="max_quantity"):
            from models import HobbyRewardEntry
            HobbyRewardEntry(item_id="item_fish", weight=1.0, min_quantity=5, max_quantity=2)


class TestProgressionValidation:
    def test_descending_xp_thresholds_rejected(self):
        with pytest.raises(ValueError, match="strictly ascending"):
            ProfessionProgression(
                profession=CraftingProfession.COOK,
                tiers=[
                    ProfessionProgressionTier(tier=ProfessionTier.APPRENTICE, xp_required=0),
                    ProfessionProgressionTier(tier=ProfessionTier.JOURNEYMAN, xp_required=1000),
                    ProfessionProgressionTier(tier=ProfessionTier.EXPERT, xp_required=500),  # wrong!
                ],
            )


# ---------------------------------------------------------------------------
# Progression Logic Tests
# ---------------------------------------------------------------------------

class TestProfessionProgression:
    @pytest.fixture
    def weaponsmith_prog(self) -> ProfessionProgression:
        return ProfessionProgression(
            profession=CraftingProfession.WEAPONSMITH,
            tiers=[
                ProfessionProgressionTier(tier=ProfessionTier.APPRENTICE, xp_required=0),
                ProfessionProgressionTier(tier=ProfessionTier.JOURNEYMAN, xp_required=500),
                ProfessionProgressionTier(tier=ProfessionTier.EXPERT, xp_required=2000),
            ],
        )

    def test_tier_at_zero_xp_is_apprentice(self, weaponsmith_prog):
        assert weaponsmith_prog.tier_at_xp(0) == ProfessionTier.APPRENTICE

    def test_tier_at_exact_threshold(self, weaponsmith_prog):
        assert weaponsmith_prog.tier_at_xp(500) == ProfessionTier.JOURNEYMAN

    def test_tier_between_thresholds(self, weaponsmith_prog):
        assert weaponsmith_prog.tier_at_xp(750) == ProfessionTier.JOURNEYMAN

    def test_tier_at_max_xp(self, weaponsmith_prog):
        assert weaponsmith_prog.tier_at_xp(99999) == ProfessionTier.EXPERT

    def test_xp_to_next_tier_from_start(self, weaponsmith_prog):
        assert weaponsmith_prog.xp_to_next_tier(0) == 500

    def test_xp_to_next_tier_at_max_returns_none(self, weaponsmith_prog):
        assert weaponsmith_prog.xp_to_next_tier(99999) is None


# ---------------------------------------------------------------------------
# Inventory Tests
# ---------------------------------------------------------------------------

class TestInventory:
    def test_add_and_has(self):
        inv = Inventory()
        inv.add("item_ore", 5)
        assert inv.has("item_ore", 5)
        assert not inv.has("item_ore", 6)

    def test_consume_reduces_quantity(self):
        inv = Inventory()
        inv.add("item_ore", 10)
        inv.consume("item_ore", 4)
        assert inv.has("item_ore", 6)

    def test_consume_to_zero_removes_key(self):
        inv = Inventory()
        inv.add("item_ore", 3)
        inv.consume("item_ore", 3)
        assert "item_ore" not in inv.items

    def test_consume_insufficient_raises(self):
        inv = Inventory()
        inv.add("item_ore", 2)
        with pytest.raises(ValueError, match="Cannot consume"):
            inv.consume("item_ore", 5)

    def test_copy_is_independent(self):
        inv = Inventory()
        inv.add("item_ore", 5)
        copy = inv.copy()
        copy.consume("item_ore", 2)
        assert inv.items["item_ore"] == 5  # original unchanged


# ---------------------------------------------------------------------------
# Crafting Simulation Tests
# ---------------------------------------------------------------------------

class TestCraftingSimulation:
    @pytest.fixture
    def recipe(self) -> CraftingRecipe:
        return CraftingRecipe(
            id="recipe_test",
            name="Test Recipe",
            profession=CraftingProfession.METALSMITH,
            tier=ProfessionTier.APPRENTICE,
            output_item_id="item_output",
            output_quantity=1,
            ingredients=[Ingredient(item_id="item_mat", quantity=2)],
            xp_reward=10,
            craft_time_seconds=5.0,
            critical_success_chance=0.0,  # no crits for predictable tests
            critical_output_bonus=1,
        )

    def test_successful_craft_produces_item(self, recipe):
        inv = Inventory()
        inv.add("item_mat", 10)
        result = craft(recipe, inv, rng=random.Random(42))
        assert result.success
        assert inv.items.get("item_output") == 1
        assert inv.items.get("item_mat") == 8  # consumed 2

    def test_craft_fails_without_ingredients(self, recipe):
        inv = Inventory()
        result = craft(recipe, inv, rng=random.Random(42))
        assert not result.success
        assert result.xp_earned == 0
        assert "item_output" not in inv.items

    def test_critical_craft_produces_bonus(self):
        recipe = CraftingRecipe(
            id="recipe_crit",
            name="Crit Recipe",
            profession=CraftingProfession.METALSMITH,
            tier=ProfessionTier.APPRENTICE,
            output_item_id="item_out",
            output_quantity=1,
            ingredients=[Ingredient(item_id="item_mat", quantity=1)],
            xp_reward=10,
            craft_time_seconds=5.0,
            critical_success_chance=1.0,  # always crit
            critical_output_bonus=2,
        )
        inv = Inventory()
        inv.add("item_mat", 5)
        result = craft(recipe, inv, rng=random.Random(0))
        assert result.critical
        assert result.items_produced["item_out"] == 3  # 1 base + 2 bonus

    def test_session_stops_when_out_of_mats(self, recipe):
        inv = Inventory()
        inv.add("item_mat", 4)  # enough for exactly 2 crafts
        prof = PlayerProfessionState(profession=CraftingProfession.METALSMITH)
        report = simulate_crafting_session(recipe, inv, prof, repetitions=10, rng=random.Random(0))
        assert report.crafts_succeeded == 2
        assert report.crafts_attempted == 3  # 2 success + 1 failed attempt

    def test_xp_accumulates_on_profession_state(self, recipe):
        inv = Inventory()
        inv.add("item_mat", 20)
        prof = PlayerProfessionState(profession=CraftingProfession.METALSMITH, xp=0)
        simulate_crafting_session(recipe, inv, prof, repetitions=5, rng=random.Random(0))
        assert prof.xp == 50  # 5 crafts × 10 xp each


# ---------------------------------------------------------------------------
# Hobby Simulation Tests
# ---------------------------------------------------------------------------

class TestHobbySimulation:
    @pytest.fixture
    def fishing_table(self) -> HobbyRewardTable:
        from models import HobbyRewardEntry
        return HobbyRewardTable(
            id="table_test_fish",
            hobby=HobbyType.FISHING,
            display_name="Test Pond",
            level_requirement=1,
            entries=[
                HobbyRewardEntry(item_id="item_common_fish", weight=90.0, min_quantity=1, max_quantity=1),
                HobbyRewardEntry(item_id="item_rare_fish",   weight=10.0, min_quantity=1, max_quantity=1),
            ],
        )

    def test_hobby_action_adds_to_inventory(self, fishing_table):
        inv = Inventory()
        result = perform_hobby_action(fishing_table, inv, rng=random.Random(42))
        total = sum(inv.items.values())
        assert total >= 1

    def test_hobby_session_returns_correct_count(self, fishing_table):
        inv = Inventory()
        results = simulate_hobby_session(fishing_table, inv, actions=50, rng=random.Random(0))
        assert len(results) == 50

    def test_reward_distribution_roughly_matches_weights(self, fishing_table):
        """
        Over a large sample, rare drops should be ~10% of pulls.
        Uses a generous tolerance since this is a probabilistic test.
        """
        inv = Inventory()
        rng = random.Random(12345)
        simulate_hobby_session(fishing_table, inv, actions=1000, rng=rng)
        total = sum(inv.items.values())
        rare_count = inv.items.get("item_rare_fish", 0)
        rare_rate = rare_count / total
        # Should be near 10%; accept 5%–18% as reasonable variance
        assert 0.05 <= rare_rate <= 0.18, f"Rare drop rate {rare_rate:.2%} out of expected range"

    def test_normalized_probabilities_sum_to_one(self, fishing_table):
        probs = fishing_table.normalized_probabilities()
        assert abs(sum(probs.values()) - 1.0) < 1e-6


# ---------------------------------------------------------------------------
# Database Tests
# ---------------------------------------------------------------------------

class TestGameDatabase:
    def test_loads_successfully(self):
        data_dir = Path(__file__).parent.parent / "data"
        db = GameDatabase.load(data_dir)
        assert len(db.all_items) > 0
        assert len(db.all_recipes) > 0

    def test_cross_validation_catches_missing_output_item(self, tmp_path: Path):
        # Write valid items
        (tmp_path / "items.json").write_text(
            '[{"id":"item_mat","name":"Mat","item_level":1}]'
        )
        # Recipe references a non-existent output item
        (tmp_path / "recipes.json").write_text(json.dumps([{
            "id": "recipe_bad", "name": "Bad",
            "profession": "metalsmith", "tier": "apprentice",
            "output_item_id": "item_does_not_exist",
            "ingredients": [{"item_id": "item_mat", "quantity": 1}],
            "xp_reward": 5, "craft_time_seconds": 5.0,
        }]))
        (tmp_path / "reward_tables.json").write_text("[]")
        (tmp_path / "progressions.json").write_text("[]")

        with pytest.raises(ValueError, match="cross-validation failed"):
            GameDatabase.load(tmp_path)

    def test_get_recipe_returns_none_for_unknown(self):
        data_dir = Path(__file__).parent.parent / "data"
        db = GameDatabase.load(data_dir)
        assert db.get_recipe("recipe_does_not_exist") is None


# ---------------------------------------------------------------------------
# Reporter Tests
# ---------------------------------------------------------------------------

class TestReporter:
    def test_recipe_report_contains_recipe_name(self):
        data_dir = Path(__file__).parent.parent / "data"
        db = GameDatabase.load(data_dir)
        items_map = {i.id: i for i in db.all_items}
        output = recipe_balance_report(db.all_recipes, items_map)
        assert "Short Sword" in output or "Smelt Iron" in output

    def test_reward_table_report_contains_table_name(self):
        data_dir = Path(__file__).parent.parent / "data"
        db = GameDatabase.load(data_dir)
        output = reward_table_report(db.all_reward_tables)
        assert "Shire Pond" in output

    def test_session_report_includes_totals(self):
        from simulation import SessionReport
        report = SessionReport(profession=CraftingProfession.METALSMITH)
        report.crafts_attempted = 5
        report.crafts_succeeded = 5
        report.total_xp_earned = 50
        report.items_produced = {"item_iron_ingot": 10}
        report.ingredients_consumed = {"item_iron_ore": 15}
        output = session_summary_report(report, CraftingProfession.METALSMITH)
        assert "50" in output
        assert "item_iron_ingot" in output
