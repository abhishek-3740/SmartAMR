"""Canonical bacterial species normalization.

The trained scikit-learn pipeline's OneHotEncoder was fitted on lowercase species
names (see ``MODEL_SPECIES`` below, taken from the actual model artifact).  All
API inputs are normalized through this module before reaching the model so that
capitalization differences never silently fall into ``handle_unknown='ignore'``
(zero-encoding) and unsupported species are rejected explicitly.
"""

from __future__ import annotations

import re
from typing import Iterable

# Authoritative OneHotEncoder categories from the trained model, excluding the
# "nan" placeholder category (which represents missing species and is NOT a
# valid user-selectable species).
MODEL_SPECIES: tuple[str, ...] = (
    "acinetobacter baumannii",
    "citrobacter spp",
    "enterobacteria spp",
    "escherichia coli",
    "klebsiella pneumoniae",
    "morganella morganii",
    "proteus mirabilis",
    "pseudomonas aeruginosa",
    "serratia marcescens",
)

# Friendly display labels (used by frontend/display helpers).
SPECIES_DISPLAY_NAMES: dict[str, str] = {
    "acinetobacter baumannii": "Acinetobacter baumannii",
    "citrobacter spp": "Citrobacter spp",
    "enterobacteria spp": "Enterobacteria spp",
    "escherichia coli": "Escherichia coli",
    "klebsiella pneumoniae": "Klebsiella pneumoniae",
    "morganella morganii": "Morganella morganii",
    "proteus mirabilis": "Proteus mirabilis",
    "pseudomonas aeruginosa": "Pseudomonas aeruginosa",
    "serratia marcescens": "Serratia marcescens",
}

# Explicit aliases accepted in addition to the model's canonical categories.
# Keys/values are in normalized (collapsed whitespace + casefolded) form.
SPECIES_ALIASES: dict[str, str] = {
    "e. coli": "escherichia coli",
    "e.coli": "escherichia coli",
    "e coli": "escherichia coli",
    "k. pneumoniae": "klebsiella pneumoniae",
    "k.pneumoniae": "klebsiella pneumoniae",
    "p. aeruginosa": "pseudomonas aeruginosa",
    "p.aeruginosa": "pseudomonas aeruginosa",
    "a. baumannii": "acinetobacter baumannii",
    "a.baumannii": "acinetobacter baumannii",
    "p. mirabilis": "proteus mirabilis",
    "p.mirabilis": "proteus mirabilis",
    "s. marcescens": "serratia marcescens",
    "s.marcescens": "serratia marcescens",
    "citrobacter spp.": "citrobacter spp",
    "enterobacteria spp.": "enterobacteria spp",
    "morganela morganii": "morganella morganii",
    "morganella morganii": "morganella morganii",
}

_WHITESPACE_RE = re.compile(r"\s+")


class UnsupportedSpeciesError(ValueError):
    """Raised when a bacterial species is empty or not supported by the model."""


def normalize_species(value: str) -> str:
    """Return the canonical lowercase model category for ``value``.

    Leading/trailing and repeated whitespace is removed and matching is
    case-insensitive.  Raises ``UnsupportedSpeciesError`` (a ``ValueError``) for
    empty values, the ``nan`` placeholder, or any unsupported species.
    """
    if not isinstance(value, str):
        raise UnsupportedSpeciesError("Bacterial species must be a string.")

    normalized = _WHITESPACE_RE.sub(" ", value.strip()).casefold()
    if not normalized or normalized in {"nan", "none", "null"}:
        raise UnsupportedSpeciesError(
            "Bacterial species is required. Supported species: "
            + ", ".join(SPECIES_DISPLAY_NAMES[s] for s in MODEL_SPECIES)
        )

    normalized = SPECIES_ALIASES.get(normalized, normalized)
    if normalized not in MODEL_SPECIES:
        supported = ", ".join(SPECIES_DISPLAY_NAMES[s] for s in MODEL_SPECIES)
        raise UnsupportedSpeciesError(
            f"Unsupported bacterial species {value!r}. Supported species: {supported}"
        )
    return normalized


def normalize_species_list(values: Iterable[str]) -> list[str]:
    """Normalize and de-duplicate a list of species while preserving order."""
    result: list[str] = []
    for value in values:
        canonical = normalize_species(value)
        if canonical not in result:
            result.append(canonical)
    return result


def species_display_name(canonical: str) -> str:
    """Return the human-readable display name for a canonical species key."""
    return SPECIES_DISPLAY_NAMES.get(canonical, canonical)
