"""Unit tests for the pure helpers in coordinator.py (synthetic data)."""

from datetime import date

import pytest

from custom_components.myfitnesspal import coordinator as c

# 2031-03-03 is a Monday.
MONDAY = date(2031, 3, 3)


def food(energy, **extra):
    return {"nutritional_contents": {"energy": energy, **extra}}


def test_nutrient_value_accepts_numbers_and_value_dicts():
    assert c._nutrient_value(5) == 5.0
    assert c._nutrient_value({"value": 2.5, "unit": "g"}) == 2.5
    assert c._nutrient_value(None) is None
    assert c._nutrient_value("12") is None
    assert c._nutrient_value({"unit": "g"}) is None


def test_normalize_nutrients_drops_non_numeric():
    raw = {"energy": {"value": 100}, "protein": 3, "fat": None, "note": "x"}
    assert c._normalize_nutrients(raw) == {"energy": 100.0, "protein": 3.0}
    assert c._normalize_nutrients(None) == {}


def test_sum_totals_adds_across_entries():
    entries = [
        food({"value": 200}, protein=5),
        food({"value": 150.5}, protein={"value": 2}),
    ]
    assert c._sum_totals(entries) == {"energy": 350.5, "protein": 7.0}


def test_sum_totals_missing_stays_missing_and_zero_stays_zero():
    totals = c._sum_totals([food(100, fiber=0), food(50)])
    assert totals["fiber"] == 0.0
    assert "sugar" not in totals


def test_remaining_only_where_total_and_goal_known():
    remaining = c._remaining_values(
        {"energy": 500.0, "fiber": 0.0}, {"energy": 2000.0, "fiber": 25.0, "fat": 60.0}
    )
    assert remaining == {"energy": 1500.0, "fiber": 25.0}


def test_effective_goals_default_and_daily_override():
    raw = {
        "default_goal": {"energy": 2000, "protein": 100},
        "daily_goals": [{"day_of_week": "Monday", "energy": 1800}],
    }
    goals, source, _ = c._effective_goals(raw, MONDAY)
    assert (goals, source) == ({"energy": 1800.0, "protein": 100.0}, "daily")

    goals, source, _ = c._effective_goals(raw, date(2031, 3, 4))  # Tuesday
    assert (goals, source) == ({"energy": 2000.0, "protein": 100.0}, "default")


def test_effective_goals_short_day_name_and_bad_day_ignored():
    raw = {
        "default_goal": {"energy": 2000},
        "daily_goals": [{"day_of_week": 3, "energy": 1}, {"day_of_week": " MON ", "energy": 1700}],
    }
    goals, source, _ = c._effective_goals(raw, MONDAY)
    assert goals["energy"] == 1700.0 and source == "daily"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), (1, True), (0, False), ("yes", True),
     ("off", False), ("", False), (None, False)],
)
def test_assigns_exercise_energy(value, expected):
    assert c._assigns_exercise_energy({"assign_exercise_energy": value}) is expected


def test_exercise_energy_applied_to_goals_by_percentage():
    base = {"energy": 2000.0, "carbohydrates": 250.0, "protein": 100.0, "fat": 60.0}
    config = {
        "assign_exercise_energy": True,
        "exercise_carbohydrates_percentage": 50,  # >1 means percent
        "exercise_protein_percentage": 0.25,  # <=1 means fraction
    }
    goals = c._apply_exercise_energy_to_goals(base, config, 400.0)
    assert goals["energy"] == 2400.0
    assert goals["carbohydrates"] == pytest.approx(250 + 400 * 0.5 / 4)
    assert goals["protein"] == pytest.approx(100 + 400 * 0.25 / 4)
    assert goals["fat"] == 60.0  # no percentage given


def test_exercise_energy_not_applied_when_disabled_or_unknown():
    base = {"energy": 2000.0}
    assert c._apply_exercise_energy_to_goals(base, {}, 400.0) == base
    assert c._apply_exercise_energy_to_goals(
        base, {"assign_exercise_energy": True}, None
    ) == base


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"value": 10, "unit": "kg"}, 10.0),
        ({"value": 500, "unit": "grams"}, 0.5),
        ({"value": 100, "unit": "Pounds"}, 45.359237),
        ({"value": 100, "unit": "stone"}, None),
        ({"value": "x", "unit": "kg"}, None),
        ("100 lb", None),
    ],
)
def test_weight_in_kg(raw, expected):
    result = c._weight_in_kg(raw)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_exercise_diary_splits_adjustments_from_exercise():
    diary = [
        {
            "id": "ex1",
            "exercise": {"description": "Example Run", "type": "cardio"},
            "duration": 1800,
            "energy": {"value": 300},
        },
        {
            "id": "ex2",
            "exercise": {"description": "Example Squat", "type": "strength"},
            "sets": 3,
            "reps_per_set": 5,
            "weight_per_set": {"value": 100, "unit": "pounds"},
            "energy": 50,
        },
        {
            "id": "adj1",
            "is_calorie_adjustment": True,
            "exercise": {"description": "Example Partner Sync"},
            "energy": 120,
        },
        {
            "id": "adj2",
            "exercise": {"description": "Example Partner 2", "is_calorie_adjustment": True},
            "energy": 30,
        },
    ]
    ex, adj, ex_cal, minutes, goal_adj = c._normalize_exercise_diary(diary)

    assert [e["id"] for e in ex] == ["ex1", "ex2"]
    assert [a["id"] for a in adj] == ["adj1", "adj2"]
    assert ex_cal == 350.0  # adjustments excluded
    assert goal_adj == 500.0  # adjustments included
    assert minutes == 30.0
    assert ex[0]["duration_minutes"] == 30.0
    assert ex[1]["weight_kg"] == pytest.approx(45.359, abs=1e-3)
    assert ex[1]["duration_minutes"] is None
    assert adj[0]["contents"] == []


def test_normalize_entries_trims_and_tolerates_missing_parts():
    out = c._normalize_entries(
        [
            {
                "id": "e1",
                "meal_name": "Breakfast",
                "food": {"description": "Example Oatmeal", "brand_name": "Example Co"},
                "servings": 2,
                "serving_size": {"value": 40, "unit": "g", "gram_weight": 40},
                "nutritional_contents": {"energy": {"value": 150}, "junk": None},
                "extra": "dropped",
            },
            {"id": "e2"},
        ]
    )
    assert out[0]["food"] == "Example Oatmeal"
    assert out[0]["nutrients"] == {"energy": 150.0}
    assert "extra" not in out[0]
    assert out[1]["food"] is None and out[1]["nutrients"] == {}
