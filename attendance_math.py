"""Exact denominator-shift attendance math and risk classification."""

from __future__ import annotations

from typing import Any


def summarize_attendance(attended: int, held: int, remaining: int) -> dict[str, Any]:
    """Compute exact percentage, 75% recovery streak, and risk classification."""
    if held < 0 or attended < 0 or remaining < 0:
        raise ValueError("Attendance counts and remaining classes must be non-negative.")
    if attended > held:
        raise ValueError(f"attended ({attended}) cannot exceed held ({held}).")

    if held == 0:
        return {
            "attended": 0,
            "held": 0,
            "remaining_scheduled_classes": remaining,
            "percentage": 0.0,
            "classes_needed_for_75": 0,
            "risk_status": "SAFE",
            "below_65": False,
        }

    percentage = round((attended / held) * 100.0, 2)
    # Exact integer inequality: (A + x) / (H + x) >= 3/4  <=>  x >= 3H - 4A
    classes_needed = max(0, 3 * held - 4 * attended)
    is_safe = 4 * attended >= 3 * held
    below_65 = 20 * attended < 13 * held

    if is_safe:
        risk_status = "SAFE"
    elif classes_needed <= remaining:
        risk_status = "AT_RISK_RECOVERABLE"
    else:
        risk_status = "CRITICAL_UNRECOVERABLE"

    return {
        "attended": attended,
        "held": held,
        "remaining_scheduled_classes": remaining,
        "percentage": percentage,
        "classes_needed_for_75": classes_needed,
        "risk_status": risk_status,
        "below_65": below_65,
    }


def simulate_counts(
    attended: int,
    held: int,
    remaining: int,
    miss_classes: int = 0,
    attend_classes: int = 0,
) -> dict[str, Any]:
    """Project before/after attendance and risk status for missing/attending upcoming classes."""
    if miss_classes < 0 or attend_classes < 0:
        raise ValueError("miss_classes and attend_classes must be non-negative.")

    before = summarize_attendance(attended, held, remaining)
    delta = miss_classes + attend_classes
    new_attended = attended + attend_classes
    new_held = held + delta
    new_remaining = max(0, remaining - delta)
    after = summarize_attendance(new_attended, new_held, new_remaining)

    return {
        "miss_classes": miss_classes,
        "attend_classes": attend_classes,
        "exceeds_remaining_scheduled": delta > remaining,
        "before": before,
        "after": after,
    }
