"""Pure data handling for MyFitnessPal diary, goal and exercise data."""

from __future__ import annotations

from datetime import date
from numbers import Number
from typing import Any

_POUNDS_TO_KG = 0.45359237


def _nutrient_value(value: Any) -> float | None:
    """Convert an MFP nutrient value to a simple float."""
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, Number):
        return float(value)
    return None


def _normalize_nutrients(raw: dict[str, Any] | None) -> dict[str, float]:
    """Keep only numeric nutrient values."""
    out: dict[str, float] = {}
    for key, value in (raw or {}).items():
        numeric = _nutrient_value(value)
        if numeric is not None:
            out[key] = numeric
    return out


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
            selected = {**default_goal, **daily}
            source = "daily"
            break

    return _normalize_nutrients(selected), source, selected


def _assigns_exercise_energy(goal_config: dict[str, Any]) -> bool:
    """Return whether MFP assigns exercise energy to the day's nutrition goals."""
    value = goal_config.get("assign_exercise_energy")
    if isinstance(value, bool):
        return value
    if isinstance(value, Number):
        return bool(value)

    normalized = str(value or "").strip().lower()
    return normalized not in {"", "0", "false", "no", "none", "off", "disabled"}


def _percentage_fraction(value: Any) -> float | None:
    """Normalize an MFP percentage field to a 0..1 fraction."""
    percentage = _nutrient_value(value)
    if percentage is None or percentage < 0:
        return None
    return percentage / 100 if percentage > 1 else percentage


def _apply_exercise_energy_to_goals(
    base_goals: dict[str, float],
    goal_config: dict[str, Any],
    goal_adjustment_calories: float | None,
) -> dict[str, float]:
    """Apply MFP's exercise-energy allocation to calorie and macro goals."""
    goals = dict(base_goals)
    if (
        goal_adjustment_calories is None
        or not _assigns_exercise_energy(goal_config)
    ):
        return goals

    energy = goals.get("energy")
    if energy is not None:
        goals["energy"] = energy + goal_adjustment_calories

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
        goals[nutrient] = (
            base_value
            + (goal_adjustment_calories * fraction / calories_per_gram)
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
    """Aggregate numeric nutrition values for all diary entries."""
    totals: dict[str, float] = {}
    for entry in entries:
        for key, value in _normalize_nutrients(
            entry.get("nutritional_contents")
        ).items():
            totals[key] = totals.get(key, 0.0) + value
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
    duration_seconds = entry.get("duration")
    if not isinstance(duration_seconds, Number):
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
        "calories": _nutrient_value(entry.get("energy")),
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
        "calories": _nutrient_value(entry.get("energy")),
        "created_at": entry.get("created_at"),
        "contents": contents if isinstance(contents, list) else [],
    }


def _normalize_exercise_diary(
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float, float, float]:
    """Split real exercise from adjustments and calculate daily exercise totals."""
    exercise_entries: list[dict[str, Any]] = []
    calorie_adjustments: list[dict[str, Any]] = []

    for entry in entries:
        if _is_calorie_adjustment(entry):
            calorie_adjustments.append(_normalize_calorie_adjustment(entry))
        else:
            exercise_entries.append(_normalize_exercise_entry(entry))

    exercise_calories = sum(
        entry.get("calories") or 0.0 for entry in exercise_entries
    )
    adjustment_calories = sum(
        entry.get("calories") or 0.0 for entry in calorie_adjustments
    )
    goal_adjustment_calories = exercise_calories + adjustment_calories
    exercise_duration_minutes = sum(
        entry.get("duration_minutes") or 0.0 for entry in exercise_entries
    )

    return (
        exercise_entries,
        calorie_adjustments,
        round(exercise_calories, 2),
        round(exercise_duration_minutes, 2),
        round(goal_adjustment_calories, 2),
    )

