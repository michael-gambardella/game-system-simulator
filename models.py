"""
models.py

Core data models for the LOTRO-style game systems simulator.
All models use Pydantic for strict validation, mimicking how a real
game engine would enforce schema integrity on designer-authored data.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class ItemRarity(str, Enum):
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    INCOMPARABLE = "incomparable"
    LEGENDARY = "legendary"


class CraftingProfession(str, Enum):
    WEAPONSMITH = "weaponsmith"
    METALSMITH = "metalsmith"
    TAILOR = "tailor"
    JEWELLER = "jeweller"
    SCHOLAR = "scholar"
    COOK = "cook"
    WOODWORKER = "woodworker"
    FARMER = "farmer"


class HobbyType(str, Enum):
    FISHING = "fishing"
    FARMING = "farming"


class ProfessionTier(str, Enum):
    APPRENTICE = "apprentice"
    JOURNEYMAN = "journeyman"
    EXPERT = "expert"
    ARTISAN = "artisan"
    MASTER = "master"
    SUPREME = "supreme"
    WESTFOLD = "westfold"
    EASTEMNET = "eastemnet"
    WESTEMNET = "westemnet"
    ANORIEN = "anorien"

    def rank(self) -> int:
        """Return numeric rank for progression comparisons."""
        order = list(ProfessionTier)
        return order.index(self)


# ---------------------------------------------------------------------------
# Item Models
# ---------------------------------------------------------------------------

class Item(BaseModel):
    """Represents a craftable or rewarded item in the game database."""

    id: str = Field(..., description="Unique item identifier, e.g. 'item_sword_of_gondor'")
    name: str = Field(..., min_length=1, max_length=128)
    rarity: ItemRarity = ItemRarity.COMMON
    item_level: int = Field(..., ge=1, le=500)
    value_in_copper: int = Field(default=0, ge=0, description="Base vendor sell value")
    is_bound_on_acquire: bool = False
    tags: list[str] = Field(default_factory=list, description="Designer tags, e.g. ['weapon', 'one-hand']")

    @model_validator(mode="after")
    def legendary_must_be_high_ilvl(self) -> "Item":
        if self.rarity == ItemRarity.LEGENDARY and self.item_level < 50:
            raise ValueError(
                f"Legendary item '{self.id}' must have item_level >= 50, got {self.item_level}"
            )
        return self


class Ingredient(BaseModel):
    """A required ingredient in a crafting recipe."""

    item_id: str
    quantity: int = Field(..., ge=1, le=9999)


class CraftingRecipe(BaseModel):
    """
    Represents a single crafting recipe.

    Mirrors how a real game data pipeline would represent a recipe row
    in a designer-maintained database/spreadsheet.
    """

    id: str = Field(..., description="Unique recipe identifier")
    name: str
    profession: CraftingProfession
    tier: ProfessionTier
    output_item_id: str
    output_quantity: int = Field(default=1, ge=1)
    ingredients: list[Ingredient] = Field(..., min_length=1)
    xp_reward: int = Field(..., ge=0, description="Crafting XP awarded on success")
    craft_time_seconds: float = Field(..., gt=0)
    critical_success_chance: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Probability of critical craft yielding bonus output",
    )
    critical_output_bonus: int = Field(
        default=1,
        ge=0,
        description="Extra items produced on a critical craft",
    )
    requires_facility: Optional[str] = Field(
        default=None,
        description="e.g. 'forge', 'oven'. None means craftable anywhere.",
    )

    @model_validator(mode="after")
    def validate_no_duplicate_ingredients(self) -> "CraftingRecipe":
        ids = [ing.item_id for ing in self.ingredients]
        if len(ids) != len(set(ids)):
            raise ValueError(
                f"Recipe '{self.id}' has duplicate ingredient entries. "
                "Combine quantities instead."
            )
        return self


# ---------------------------------------------------------------------------
# Hobby Models
# ---------------------------------------------------------------------------

class HobbyRewardEntry(BaseModel):
    """One row in a hobby reward table, weighted for loot-table sampling."""

    item_id: str
    weight: float = Field(..., gt=0.0, description="Relative drop weight")
    min_quantity: int = Field(default=1, ge=1)
    max_quantity: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def max_gte_min(self) -> "HobbyRewardEntry":
        if self.max_quantity < self.min_quantity:
            raise ValueError(
                f"max_quantity ({self.max_quantity}) must be >= "
                f"min_quantity ({self.min_quantity}) for item '{self.item_id}'"
            )
        return self


class HobbyRewardTable(BaseModel):
    """
    A named reward table for a hobby activity (e.g. 'fishing_shire_pond').
    Contains weighted entries that drive loot-table sampling.
    """

    id: str
    hobby: HobbyType
    display_name: str
    entries: list[HobbyRewardEntry] = Field(..., min_length=1)
    level_requirement: int = Field(default=1, ge=1)

    @property
    def total_weight(self) -> float:
        return sum(e.weight for e in self.entries)

    def normalized_probabilities(self) -> dict[str, float]:
        """Return each item_id mapped to its drop probability (0–1)."""
        tw = self.total_weight
        return {e.item_id: round(e.weight / tw, 6) for e in self.entries}


# ---------------------------------------------------------------------------
# Progression Models
# ---------------------------------------------------------------------------

class ProfessionProgressionTier(BaseModel):
    """XP thresholds and unlock information for a single tier."""

    tier: ProfessionTier
    xp_required: int = Field(..., ge=0)
    unlocks_recipes: list[str] = Field(
        default_factory=list,
        description="Recipe IDs unlocked when reaching this tier",
    )


class ProfessionProgression(BaseModel):
    """Full progression ladder for one crafting profession."""

    profession: CraftingProfession
    tiers: list[ProfessionProgressionTier] = Field(
        ...,
        description="Must be ordered from lowest to highest tier",
    )

    @model_validator(mode="after")
    def tiers_must_be_ascending(self) -> "ProfessionProgression":
        for i in range(1, len(self.tiers)):
            prev = self.tiers[i - 1].xp_required
            curr = self.tiers[i].xp_required
            if curr <= prev:
                raise ValueError(
                    f"Profession '{self.profession}': tier XP thresholds must be "
                    f"strictly ascending. Got {prev} then {curr}."
                )
        return self

    def tier_at_xp(self, xp: int) -> ProfessionTier:
        """Return the highest tier the player has reached given total XP."""
        current = self.tiers[0].tier
        for pt in self.tiers:
            if xp >= pt.xp_required:
                current = pt.tier
            else:
                break
        return current

    def xp_to_next_tier(self, xp: int) -> Optional[int]:
        """Return XP still needed to reach the next tier, or None if maxed."""
        for pt in self.tiers:
            if xp < pt.xp_required:
                return pt.xp_required - xp
        return None
