"""
simulation.py

Simulates crafting sessions and hobby activities.

This module is intentionally stateless — callers pass in current player
state and receive updated state + event logs back. That makes it easy to
test, replay, and reason about without hidden side effects.
"""

from __future__ import annotations

import random
import logging
from dataclasses import dataclass, field

from models import (
    CraftingProfession,
    CraftingRecipe,
    HobbyRewardTable,
    HobbyRewardEntry,
    ProfessionTier,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Player State
# ---------------------------------------------------------------------------

@dataclass
class Inventory:
    """Simple item bag: maps item_id -> quantity."""

    items: dict[str, int] = field(default_factory=dict)

    def has(self, item_id: str, quantity: int) -> bool:
        return self.items.get(item_id, 0) >= quantity

    def consume(self, item_id: str, quantity: int) -> None:
        if not self.has(item_id, quantity):
            raise ValueError(
                f"Cannot consume {quantity}x '{item_id}': "
                f"only have {self.items.get(item_id, 0)}"
            )
        self.items[item_id] -= quantity
        if self.items[item_id] == 0:
            del self.items[item_id]

    def add(self, item_id: str, quantity: int) -> None:
        self.items[item_id] = self.items.get(item_id, 0) + quantity

    def copy(self) -> "Inventory":
        return Inventory(items=dict(self.items))


@dataclass
class PlayerProfessionState:
    """Tracks a player's XP and tier for one profession."""

    profession: CraftingProfession
    xp: int = 0
    tier: ProfessionTier = ProfessionTier.APPRENTICE


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass
class CraftResult:
    recipe_id: str
    success: bool
    critical: bool
    items_produced: dict[str, int]       # item_id -> qty
    ingredients_consumed: dict[str, int]  # item_id -> qty
    xp_earned: int
    message: str


@dataclass
class HobbyResult:
    table_id: str
    items_received: dict[str, int]  # item_id -> qty
    message: str


@dataclass
class SessionReport:
    """Summary of a multi-craft simulation session."""

    profession: CraftingProfession
    crafts_attempted: int = 0
    crafts_succeeded: int = 0
    critical_crafts: int = 0
    total_xp_earned: int = 0
    items_produced: dict[str, int] = field(default_factory=dict)
    ingredients_consumed: dict[str, int] = field(default_factory=dict)
    events: list[str] = field(default_factory=list)

    def record(self, result: CraftResult) -> None:
        self.crafts_attempted += 1
        if result.success:
            self.crafts_succeeded += 1
        if result.critical:
            self.critical_crafts += 1
        self.total_xp_earned += result.xp_earned
        for iid, qty in result.items_produced.items():
            self.items_produced[iid] = self.items_produced.get(iid, 0) + qty
        for iid, qty in result.ingredients_consumed.items():
            self.ingredients_consumed[iid] = self.ingredients_consumed.get(iid, 0) + qty
        self.events.append(result.message)


# ---------------------------------------------------------------------------
# Crafting Simulation
# ---------------------------------------------------------------------------

def craft(
    recipe: CraftingRecipe,
    inventory: Inventory,
    rng: random.Random | None = None,
) -> CraftResult:
    """
    Attempt a single craft. Mutates *inventory* on success.

    Args:
        recipe:    The recipe being executed.
        inventory: The player's current inventory (mutated in place).
        rng:       Optional seeded RNG for deterministic testing.

    Returns:
        A CraftResult describing what happened.
    """
    rng = rng or random.Random()

    # Check ingredients
    missing = [
        ing for ing in recipe.ingredients
        if not inventory.has(ing.item_id, ing.quantity)
    ]
    if missing:
        names = ", ".join(f"{ing.quantity}x {ing.item_id}" for ing in missing)
        return CraftResult(
            recipe_id=recipe.id,
            success=False,
            critical=False,
            items_produced={},
            ingredients_consumed={},
            xp_earned=0,
            message=f"Missing ingredients for '{recipe.name}': {names}",
        )

    # Consume ingredients
    consumed: dict[str, int] = {}
    for ing in recipe.ingredients:
        inventory.consume(ing.item_id, ing.quantity)
        consumed[ing.item_id] = ing.quantity

    # Determine critical
    is_critical = rng.random() < recipe.critical_success_chance
    output_qty = recipe.output_quantity + (recipe.critical_output_bonus if is_critical else 0)

    # Add output to inventory
    inventory.add(recipe.output_item_id, output_qty)

    msg = (
        f"{'** Critical craft!' if is_critical else 'Craft complete:'} "
        f"'{recipe.name}' → {output_qty}x {recipe.output_item_id} "
        f"(+{recipe.xp_reward} XP)"
    )

    logger.debug(msg)

    return CraftResult(
        recipe_id=recipe.id,
        success=True,
        critical=is_critical,
        items_produced={recipe.output_item_id: output_qty},
        ingredients_consumed=consumed,
        xp_earned=recipe.xp_reward,
        message=msg,
    )


def simulate_crafting_session(
    recipe: CraftingRecipe,
    inventory: Inventory,
    profession_state: PlayerProfessionState,
    repetitions: int,
    rng: random.Random | None = None,
) -> SessionReport:
    """
    Run *repetitions* crafts of *recipe*, updating inventory and XP.

    Stops early if the player runs out of ingredients.
    """
    if repetitions < 1:
        raise ValueError("repetitions must be >= 1")

    rng = rng or random.Random()
    report = SessionReport(profession=recipe.profession)

    for _ in range(repetitions):
        result = craft(recipe, inventory, rng=rng)
        report.record(result)
        if result.success:
            profession_state.xp += result.xp_earned
        else:
            # Out of materials — no point continuing
            break

    return report


# ---------------------------------------------------------------------------
# Hobby Simulation
# ---------------------------------------------------------------------------

def _weighted_choice(entries: list[HobbyRewardEntry], rng: random.Random) -> HobbyRewardEntry:
    """Select one entry using weighted random sampling."""
    population = entries
    weights = [e.weight for e in population]
    return rng.choices(population, weights=weights, k=1)[0]


def perform_hobby_action(
    table: HobbyRewardTable,
    inventory: Inventory,
    rng: random.Random | None = None,
) -> HobbyResult:
    """
    Perform one hobby action (e.g. cast a fishing line).

    Draws a reward from *table* using weighted sampling and adds it to
    *inventory*.
    """
    rng = rng or random.Random()

    chosen = _weighted_choice(table.entries, rng)
    qty = rng.randint(chosen.min_quantity, chosen.max_quantity)
    inventory.add(chosen.item_id, qty)

    msg = f"[{table.display_name}] Received {qty}x {chosen.item_id}"
    logger.debug(msg)

    return HobbyResult(
        table_id=table.id,
        items_received={chosen.item_id: qty},
        message=msg,
    )


def simulate_hobby_session(
    table: HobbyRewardTable,
    inventory: Inventory,
    actions: int,
    rng: random.Random | None = None,
) -> list[HobbyResult]:
    """Run *actions* hobby actions and return all results."""
    if actions < 1:
        raise ValueError("actions must be >= 1")
    rng = rng or random.Random()
    return [perform_hobby_action(table, inventory, rng=rng) for _ in range(actions)]
