"""Single source of truth for repair-pipeline configuration constants.

Imported by both ``generate_markdown.py`` (initial draft) and
``rewrite_policy.py`` (B5 P2 rewrite) to avoid circular dependency and
to prevent the "two temperatures" drift that originally seeded the
B4-era 0.25 vs 0.3 inconsistency.

Length boundaries (MIN/MAX/TARGET) remain in ``expression_data.py``
which is the length SSOT — do NOT duplicate them here.
"""
from __future__ import annotations


# Temperature for the initial full-document draft.
# 0.3 keeps the model close to the structural template / target band
# and cuts borderline-character-count failures vs. earlier 0.7.
DRAFT_TEMPERATURE: float = 0.3

# Temperature for P2 single-paragraph rewrite.
# Explicitly aliased to DRAFT_TEMPERATURE: user directive 2026-06-28
# locks the repair pipeline to the SAME temperature as the draft to
# avoid drift between modules.  If you want to tune them separately
# later, do it here, not by introducing a new constant elsewhere.
REPAIR_TEMPERATURE: float = DRAFT_TEMPERATURE


__all__ = ["DRAFT_TEMPERATURE", "REPAIR_TEMPERATURE"]
