"""Pure data handling for MyFitnessPal diary, goal and exercise data."""

from __future__ import annotations

from datetime import date
import math
from numbers import Number
from typing import Any

_POUNDS_TO_KG = 0.45359237


def _finite(value: Any) -> float | None:
    """Return a real, finite number as a float; anything else is None."""
    if isinstance(value, bool) or not isinstance(value, Number):
        return None
    try:
        numeric = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _nutrient_value(value: Any) -> float | None:
    """Convert an MFP nutrient value to a simple float."""
    if isinstance(value, dict):
        value = value.get("value")
    return _finite(value)


_KILOJOULES_PER_CALORIE = 4.184


def _energy_value(value: Any) -> float | None:
    """Convert an MFP energy value to calories, or None when it can't be.

    A plain number, or a dict without a unit, is taken as calories. A unit of
    calories is used as is, kilojoules are converted, and any other unit is
    unknown rather than mislabeled.
    """
    unit: Any = None
    if isinstance(value, dict):
        unit = value.get("unit")
        value = value.get("value")
    numeric = _finite(value)
    if numeric is None:
        return None
    if unit is None or unit == "":
        return numeric
    if not isinstance(unit, str):
        return None
    normalized = unit.strip().lower()
    if normalized in {"", "calories"}:
        return numeric
    if normalized == "kilojoules":
        return numeric / _KILOJOULES_PER_CALORIE
    return None


# Goal-object fields that are settings, not nutrient goals.
_GOAL_SETTING_KEYS = frozenset(
    {
        "meal_goals",
        "assign_exercise_energy",
        "day_of_week",
        "group_id",
        "default_group_id",
        "valid_from",
        "valid_to",
        "updated_at",
    }
)


def _is_goal_setting(key: str) -> bool:
    return key in _GOAL_SETTING_KEYS or (
        key.startswith("exercise_") and key.endswith("_percentage")
    )


def _normalize_nutrients(raw: dict[str, Any] | None) -> dict[str, float]:
    """Keep only numeric nutrient values; energy is converted to calories."""
    out: dict[str, float] = {}
    for key, value in (raw or {}).items():
        numeric = _energy_value(value) if key == "energy" else _nutrient_value(value)
        if numeric is not None:
            out[key] = numeric
    return out


def _normalize_goal_nutrients(raw: dict[str, Any]) -> dict[str, float]:
    """Keep only the nutrient goals of a goal object, never its settings."""
    return _normalize_nutrients(
        {key: value for key, value in raw.items() if not _is_goal_setting(key)}
    )


def _effective_goals(
    raw: dict[str, Any], target_date: date
) -> tuple[dict[str, float], str, dict[str, Any]]:
    """Return the base numeric goal bundle and raw goal config for a date.

    MFP provides a default goal plus optional per-day overrides. We only select
    a daily override when its day_of_week can be matched unambiguously; otherwise
    we safely fall back to default_goal. Daily overrides inherit any exercise
    allocation metadata omitted from the default goal. Exercise energy is then
    applied separately after the exercise diary has been fetched.
    """
    default_goal = raw.get("default_goal") or {}
    selected = dict(default_goal)
    source = "default"

    weekday_names = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )
    target_name = weekday_names[target_date.weekday()]
    target_short = target_name[:3]

    for daily in raw.get("daily_goals") or []:
        day = daily.get("day_of_week")
        if not isinstance(day, str):
            continue
        normalized = day.strip().lower()
        if normalized in {target_name, target_short}:
            # A field the day leaves out, or sends as null, comes from the default.
            selected = {
                **default_goal,
                **{key: value for key, value in daily.items() if value is not None},
            }
            source = "daily"
            break

    return _normalize_goal_nutrients(selected), source, selected


def _assigns_exercise_energy(goal_config: dict[str, Any]) -> bool | None:
    """Return whether MFP assigns exercise energy to the day's goals.

    True or False when the setting says so, None when it is unknown.
    """
    value = goal_config.get("assign_exercise_energy")
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if not normalized:
            return None
        return normalized != "off"
    return None


def _goal_adjustment_state(
    goal_config: dict[str, Any], goal_adjustment_calories: float | None
) -> str:
    """Return "applied", "off" or "unknown" for the day's goal adjustment."""
    assigns = _assigns_exercise_energy(goal_config)
    if assigns is None:
        return "unknown"
    if not assigns:
        return "off"
    if goal_adjustment_calories is None:
        return "unknown"
    return "applied"


def _percentage_fraction(value: Any) -> float | None:
    """Turn a whole-percent MFP field (1 is 1 %) into a 0..1 fraction."""
    percentage = _finite(value)
    if percentage is None or percentage < 0 or percentage > 100:
        return None
    return percentage / 100


def _apply_exercise_energy_to_goals(
    base_goals: dict[str, float],
    goal_config: dict[str, Any],
    goal_adjustment_calories: float | None,
) -> dict[str, float]:
    """Apply MFP's exercise-energy allocation to calorie and macro goals.

    Goals stay as the base goals unless the adjustment state is "applied".
    An adjusted goal is never below zero.
    """
    goals = dict(base_goals)
    if _goal_adjustment_state(goal_config, goal_adjustment_calories) != "applied":
        return goals
    assert goal_adjustment_calories is not None

    energy = goals.get("energy")
    if energy is not None:
        goals["energy"] = max(0.0, energy + goal_adjustment_calories)

    macro_rules = {
        "carbohydrates": ("exercise_carbohydrates_percentage", 4.0),
        "fat": ("exercise_fat_percentage", 9.0),
        "protein": ("exercise_protein_percentage", 4.0),
    }
    for nutrient, (percentage_key, calories_per_gram) in macro_rules.items():
        base_value = goals.get(nutrient)
        fraction = _percentage_fraction(goal_config.get(percentage_key))
        if base_value is None or fraction is None:
            continue
        goals[nutrient] = max(
            0.0,
            base_value + (goal_adjustment_calories * fraction / calories_per_gram),
        )

    return goals


def _remaining_values(
    totals: dict[str, float], goals: dict[str, float]
) -> dict[str, float]:
    """Calculate remaining values only where both consumed and goal are known."""
    return {
        key: goal - totals[key]
        for key, goal in goals.items()
        if key in totals
    }


def _normalize_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Trim diary entries to attributes useful in Home Assistant."""
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        food = entry.get("food") or {}
        serving_size = entry.get("serving_size") or {}
        normalized.append(
            {
                "id": entry.get("id"),
                "meal": entry.get("meal_name"),
                "food": food.get("description"),
                "brand": food.get("brand_name"),
                "servings": entry.get("servings"),
                "serving_size": {
                    "value": serving_size.get("value"),
                    "unit": serving_size.get("unit"),
                    "gram_weight": serving_size.get("gram_weight"),
                },
                "nutrients": _normalize_nutrients(entry.get("nutritional_contents")),
            }
        )
    return normalized


def _sum_totals(entries: list[dict[str, Any]]) -> dict[str, float]:
    """Aggregate numeric nutrition values for all diary entries.

    If an entry gives an energy value that can't be read (an unknown unit),
    the day's energy total is unknown, not a sum that leaves it out.
    """
    totals: dict[str, float] = {}
    energy_unknown = False
    for entry in entries:
        contents = entry.get("nutritional_contents") or {}
        energy = contents.get("energy")
        if isinstance(energy, dict) and energy.get("value") is None:
            # No value at all is a food without calories, like a bare null.
            energy = None
        if energy is not None and _energy_value(energy) is None:
            energy_unknown = True
        for key, value in _normalize_nutrients(contents).items():
            totals[key] = totals.get(key, 0.0) + value
    if energy_unknown:
        totals.pop("energy", None)
    return totals


# The nutrients that have a sensor (the nutrient_key of each sensor description).
SENSOR_NUTRIENT_KEYS: tuple[str, ...] = (
    "energy",
    "carbohydrates",
    "protein",
    "fat",
    "fiber",
    "sugar",
    "saturated_fat",
    "polyunsaturated_fat",
    "monounsaturated_fat",
    "trans_fat",
    "cholesterol",
    "sodium",
    "potassium",
    "added_sugars",
)


def _day_totals(entries: list[dict[str, Any]]) -> dict[str, float]:
    """Return the day's totals; a diary read with no entries is a real zero.

    With entries, a nutrient none of them provided stays out of the result.
    """
    if not entries:
        return {key: 0.0 for key in SENSOR_NUTRIENT_KEYS}
    return _sum_totals(entries)


def _weight_in_kg(raw: Any) -> float | None:
    """Normalize a MyFitnessPal exercise weight to kilograms."""
    if not isinstance(raw, dict):
        return None

    value = raw.get("value")
    if not isinstance(value, Number):
        return None

    unit = str(raw.get("unit") or "").strip().lower()
    numeric = float(value)

    if unit in {"kilogram", "kilograms", "kg"}:
        return numeric
    if unit in {"gram", "grams", "g"}:
        return numeric / 1000
    if unit in {"pound", "pounds", "lb", "lbs"}:
        return numeric * _POUNDS_TO_KG

    return None


def _is_calorie_adjustment(entry: dict[str, Any]) -> bool:
    """Return whether an exercise diary item is a partner calorie adjustment."""
    exercise = entry.get("exercise") or {}
    return bool(
        entry.get("is_calorie_adjustment")
        or exercise.get("is_calorie_adjustment")
    )


def _normalize_exercise_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Normalize a real cardio or strength exercise diary entry."""
    exercise = entry.get("exercise") or {}
    # A real length of time: finite and not negative. Anything else is unknown.
    duration_seconds = _finite(entry.get("duration"))
    if duration_seconds is not None and duration_seconds < 0:
        duration_seconds = None

    raw_weight = entry.get("weight_per_set")
    weight_kg = _weight_in_kg(raw_weight)

    return {
        "id": entry.get("id"),
        "date": entry.get("date"),
        "name": exercise.get("description"),
        "type": exercise.get("type"),
        "mets": _nutrient_value(exercise.get("mets")),
        "duration_seconds": float(duration_seconds) if duration_seconds is not None else None,
        "duration_minutes": round(float(duration_seconds) / 60, 2)
        if duration_seconds is not None
        else None,
        "calories": _energy_value(entry.get("energy")),
        "start_time": entry.get("start_time"),
        "created_at": entry.get("created_at"),
        "avg_heart_rate": entry.get("avg_heart_rate"),
        "max_heart_rate": entry.get("max_heart_rate"),
        "sets": entry.get("sets"),
        "reps_per_set": entry.get("reps_per_set"),
        "total_reps": entry.get("quantity"),
        "weight_kg": round(weight_kg, 3) if weight_kg is not None else None,
        "raw_weight": raw_weight if isinstance(raw_weight, dict) else None,
    }


def _normalize_calorie_adjustment(entry: dict[str, Any]) -> dict[str, Any]:
    """Normalize partner calorie-adjustment metadata separately from exercise."""
    exercise = entry.get("exercise") or {}
    contents = entry.get("contents")
    return {
        "id": entry.get("id"),
        "date": entry.get("date"),
        "name": exercise.get("description"),
        "calories": _energy_value(entry.get("energy")),
        "created_at": entry.get("created_at"),
        "contents": contents if isinstance(contents, list) else [],
    }


def _energy_is_unknown(raw: dict[str, Any], normalized: dict[str, Any]) -> bool:
    """Return whether a real exercise entry's calories can't be known.

    Strength entries come from MyFitnessPal without calories, so a strength
    entry with no energy at all counts as zero. Any other entry without a
    usable energy value, and any entry whose energy has an unreadable unit,
    makes the day's exercise calories unknown.
    """
    if normalized["calories"] is not None:
        return False
    is_strength = str(normalized["type"] or "").strip().lower() == "strength"
    energy = raw.get("energy")
    if isinstance(energy, dict) and energy.get("value") is None:
        energy = None
    return not (is_strength and energy is None)


def _normalize_exercise_diary(
    entries: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    float | None,
    float,
    float | None,
]:
    """Split real exercise from adjustments and calculate daily exercise totals.

    The exercise calories and the goal-adjustment figure are None when any
    contributing entry has no usable energy.
    """
    exercise_entries: list[dict[str, Any]] = []
    calorie_adjustments: list[dict[str, Any]] = []
    exercise_unknown = False
    adjustments_unknown = False

    for entry in entries:
        if _is_calorie_adjustment(entry):
            normalized = _normalize_calorie_adjustment(entry)
            calorie_adjustments.append(normalized)
            if normalized["calories"] is None:
                adjustments_unknown = True
        else:
            normalized = _normalize_exercise_entry(entry)
            exercise_entries.append(normalized)
            if _energy_is_unknown(entry, normalized):
                exercise_unknown = True

    exercise_duration_minutes = sum(
        entry.get("duration_minutes") or 0.0 for entry in exercise_entries
    )
    exercise_calories: float | None = None
    goal_adjustment_calories: float | None = None
    if not exercise_unknown:
        exercise_calories = sum(
            entry.get("calories") or 0.0 for entry in exercise_entries
        )
        if not adjustments_unknown:
            goal_adjustment_calories = exercise_calories + sum(
                entry.get("calories") or 0.0 for entry in calorie_adjustments
            )

    return (
        exercise_entries,
        calorie_adjustments,
        round(exercise_calories, 2) if exercise_calories is not None else None,
        round(exercise_duration_minutes, 2),
        round(goal_adjustment_calories, 2)
        if goal_adjustment_calories is not None
        else None,
    )
