"""Unit tests for the pure helpers in model.py (synthetic data)."""

from datetime import date

import pytest

from custom_components.myfitnesspal import model as c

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
    [
        ("off", False), (" OFF ", False), ("Off", False),
        ("on", True), ("anything", True), ("yes", True),
        (True, True), (False, False),
        ("", None), ("   ", None), (None, None), (1, None), (0, None), (1.0, None),
        (["off"], None),
    ],
)
def test_assigns_exercise_energy(value, expected):
    assert c._assigns_exercise_energy({"assign_exercise_energy": value}) is expected


def test_assigns_exercise_energy_missing_is_unknown():
    assert c._assigns_exercise_energy({}) is None


@pytest.mark.parametrize(
    ("config", "calories", "state"),
    [
        ({"assign_exercise_energy": "on"}, 300.0, "applied"),
        ({"assign_exercise_energy": True}, 0.0, "applied"),
        ({"assign_exercise_energy": "off"}, 300.0, "off"),
        ({"assign_exercise_energy": "off"}, None, "off"),
        ({"assign_exercise_energy": "on"}, None, "unknown"),
        ({}, 300.0, "unknown"),
        ({"assign_exercise_energy": 1}, 300.0, "unknown"),
        ({"assign_exercise_energy": ""}, 300.0, "unknown"),
    ],
)
def test_goal_adjustment_state(config, calories, state):
    assert c._goal_adjustment_state(config, calories) == state


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1, 0.01), (50, 0.5), (0.5, 0.005), (0, 0.0), (100, 1.0), (12.5, 0.125)],
)
def test_percentage_fraction_is_always_whole_percent(value, expected):
    assert c._percentage_fraction(value) == pytest.approx(expected)


@pytest.mark.parametrize(
    "value",
    [None, "50", True, False, -1, 100.5, 101, float("nan"), float("inf"), {"value": 50}],
)
def test_percentage_fraction_rejects_what_is_not_a_percent(value):
    assert c._percentage_fraction(value) is None


def test_exercise_energy_applied_to_goals_by_percentage():
    base = {"energy": 2000.0, "carbohydrates": 250.0, "protein": 100.0, "fat": 60.0}
    config = {
        "assign_exercise_energy": True,
        "exercise_carbohydrates_percentage": 50,
        "exercise_protein_percentage": 1,  # 1 %, not 100 %
    }
    goals = c._apply_exercise_energy_to_goals(base, config, 400.0)
    assert goals["energy"] == 2400.0
    assert goals["carbohydrates"] == pytest.approx(250 + 400 * 0.5 / 4)
    assert goals["protein"] == pytest.approx(100 + 400 * 0.01 / 4)
    assert goals["fat"] == 60.0  # no percentage given


def test_exercise_energy_becomes_fat_at_nine_calories_a_gram():
    base = {"energy": 2000.0, "fat": 60.0}
    config = {"assign_exercise_energy": True, "exercise_fat_percentage": 30}
    goals = c._apply_exercise_energy_to_goals(base, config, 450.0)
    assert goals["fat"] == pytest.approx(60 + 450 * 0.3 / 9)


@pytest.mark.parametrize("bad", [None, "50", True, -5, 150])
def test_a_bad_percentage_leaves_only_that_macro_unadjusted(bad):
    base = {"energy": 2000.0, "carbohydrates": 250.0, "protein": 100.0}
    config = {
        "assign_exercise_energy": "on",
        "exercise_carbohydrates_percentage": bad,
        "exercise_protein_percentage": 40,
    }
    goals = c._apply_exercise_energy_to_goals(base, config, 400.0)
    assert goals["energy"] == 2400.0
    assert goals["carbohydrates"] == 250.0
    assert goals["protein"] == pytest.approx(100 + 400 * 0.4 / 4)


def test_exercise_energy_not_applied_when_disabled_or_unknown():
    base = {"energy": 2000.0}
    assert c._apply_exercise_energy_to_goals(base, {}, 400.0) == base
    assert c._apply_exercise_energy_to_goals(
        base, {"assign_exercise_energy": "off"}, 400.0
    ) == base
    assert c._apply_exercise_energy_to_goals(
        base, {"assign_exercise_energy": True}, None
    ) == base


def test_an_adjusted_goal_never_goes_below_zero():
    base = {"energy": 300.0, "carbohydrates": 10.0, "protein": 5.0}
    config = {
        "assign_exercise_energy": "on",
        "exercise_carbohydrates_percentage": 50,
        "exercise_protein_percentage": 100,
    }
    goals = c._apply_exercise_energy_to_goals(base, config, -800.0)
    assert goals == {"energy": 0.0, "carbohydrates": 0.0, "protein": 0.0}


# A goals record shaped like MyFitnessPal's, with invented numbers.
_GOAL = {
    "energy": {"value": 2000, "unit": "calories"},
    "carbohydrates": 250,
    "protein": 100,
    "fat": 60,
    "saturated_fat": 20,
    "fiber": 30,
    "sodium": 2300,
    "vitamin_a": 900,
    "meal_goals": [{"meal_index": 0, "energy": {"value": 500, "unit": "calories"}}],
    "assign_exercise_energy": "off",
    "exercise_carbohydrates_percentage": 50,
    "exercise_fat_percentage": 20,
    "exercise_protein_percentage": 30,
    "exercise_saturated_fat_percentage": 0,
    "exercise_sugar_percentage": 0,
}


def _record():
    return {
        "valid_from": "2031-01-01",
        "valid_to": "2031-12-31",
        "default_group_id": "g-0",
        "updated_at": "2031-01-01T00:00:00Z",
        "default_goal": dict(_GOAL),
        "daily_goals": [
            {**_GOAL, "day_of_week": "monday", "group_id": "g-1",
             "energy": {"value": 1800, "unit": "calories"}, "protein": 120,
             "assign_exercise_energy": "on"},
            {**_GOAL, "day_of_week": "tuesday", "group_id": "g-2",
             "energy": {"value": 2200, "unit": "calories"}},
        ],
    }


NUTRIENT_GOALS = {
    "energy", "carbohydrates", "protein", "fat", "saturated_fat", "fiber",
    "sodium", "vitamin_a",
}


def test_goals_contain_only_nutrients_never_settings():
    goals, source, config = c._effective_goals(_record(), date(2031, 3, 5))
    assert source == "default"
    assert set(goals) == NUTRIENT_GOALS
    assert goals["energy"] == 2000.0
    # The settings are still there for the adjustment.
    assert config["assign_exercise_energy"] == "off"
    assert config["exercise_protein_percentage"] == 30


def test_daily_override_for_the_right_weekday_keeps_settings_out():
    goals, source, config = c._effective_goals(_record(), MONDAY)
    assert source == "daily"
    assert set(goals) == NUTRIENT_GOALS
    assert goals["energy"] == 1800.0 and goals["protein"] == 120.0
    assert config["assign_exercise_energy"] == "on"

    goals, source, _ = c._effective_goals(_record(), date(2031, 3, 4))
    assert (source, goals["energy"]) == ("daily", 2200.0)


def test_goal_settings_and_non_numbers_are_never_nutrients():
    raw = {
        "default_goal": {
            "energy": 2000,
            "assign_exercise_energy": True,
            "exercise_protein_percentage": 20,
            "exercise_future_percentage": 5,
            "meal_goals": [],
            "group_id": "g",
            "day_of_week": "monday",
            "note": "text",
            "flag": True,
            "new_nutrient": 7,
        }
    }
    goals, _source, _config = c._effective_goals(raw, date(2031, 3, 5))
    assert goals == {"energy": 2000.0, "new_nutrient": 7.0}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (250, 250.0),
        ({"value": 250}, 250.0),
        ({"value": 250, "unit": "calories"}, 250.0),
        ({"value": 250, "unit": " Calories "}, 250.0),
        ({"value": 4184, "unit": "kilojoules"}, 1000.0),
        ({"value": 4184, "unit": "KILOJOULES"}, 1000.0),
        ({"value": 250, "unit": "joules"}, None),
        ({"value": 250, "unit": 5}, None),
        ({"value": "250", "unit": "calories"}, None),
        (True, None),
        (None, None),
        ("250", None),
    ],
)
def test_energy_value_checks_the_unit(value, expected):
    result = c._energy_value(value)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_goal_energy_in_kilojoules_is_converted():
    raw = {"default_goal": {"energy": {"value": 8368, "unit": "kilojoules"}}}
    goals, _source, _config = c._effective_goals(raw, MONDAY)
    assert goals["energy"] == pytest.approx(2000.0)


def test_goal_energy_with_an_unknown_unit_is_left_out():
    raw = {"default_goal": {"energy": {"value": 2000, "unit": "joules"}, "protein": 90}}
    goals, _source, _config = c._effective_goals(raw, MONDAY)
    assert goals == {"protein": 90.0}


def test_food_energy_units_in_totals_and_entries():
    entries = [
        food({"value": 100, "unit": "calories"}),
        food({"value": 418.4, "unit": "kilojoules"}),
        food(50),
    ]
    assert c._sum_totals(entries)["energy"] == pytest.approx(250.0)
    assert c._normalize_entries(entries)[1]["nutrients"]["energy"] == pytest.approx(100.0)


def test_one_food_entry_with_an_unknown_energy_unit_makes_the_total_unknown():
    entries = [food({"value": 100, "unit": "calories"}, protein=5),
               food({"value": 9, "unit": "joules"}, protein=2)]
    totals = c._sum_totals(entries)
    assert "energy" not in totals
    assert totals["protein"] == 7.0
    assert "energy" not in c._normalize_entries(entries)[1]["nutrients"]


def _cardio(**extra):
    return {"exercise": {"description": "Example Run", "type": "cardio"}, **extra}


def test_exercise_without_energy_makes_the_calories_unknown():
    diary = [_cardio(id="a", energy={"value": 200}), _cardio(id="b", energy=None),
             {"id": "adj", "is_calorie_adjustment": True, "energy": 100}]
    ex, adj, ex_cal, _minutes, goal_adj = c._normalize_exercise_diary(diary)
    assert [e["id"] for e in ex] == ["a", "b"]
    assert len(adj) == 1
    assert ex_cal is None and goal_adj is None


@pytest.mark.parametrize("energy", [None, "300", True, {"unit": "calories"}])
def test_cardio_entry_with_unusable_energy_is_unknown(energy):
    entry = _cardio(id="a")
    if energy is not None:
        entry["energy"] = energy
    _ex, _adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary([entry])
    assert ex_cal is None and goal_adj is None


def test_strength_entry_without_energy_still_counts_as_zero():
    strength = {"id": "s", "exercise": {"description": "Example Squat", "type": "Strength"},
                "sets": 3, "reps_per_set": 5}
    _ex, _adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary(
        [strength, _cardio(id="a", energy=200)]
    )
    assert (ex_cal, goal_adj) == (200.0, 200.0)


def test_strength_entry_with_unreadable_energy_is_unknown():
    strength = {"id": "s", "exercise": {"type": "strength"},
                "energy": {"value": 50, "unit": "joules"}}
    _ex, _adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary([strength])
    assert ex_cal is None and goal_adj is None


def test_exercise_energy_units():
    diary = [
        _cardio(id="a", energy={"value": 418.4, "unit": "kilojoules"}),
        {"id": "adj", "is_calorie_adjustment": True,
         "energy": {"value": 50, "unit": "calories"}},
    ]
    ex, _adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary(diary)
    assert ex[0]["calories"] == pytest.approx(100.0)
    assert ex_cal == 100.0 and goal_adj == 150.0

    _ex, _adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary(
        [_cardio(id="a", energy={"value": 5, "unit": "joules"})]
    )
    assert ex_cal is None and goal_adj is None


def test_a_calorie_adjustment_with_unknown_energy_makes_the_goal_figure_unknown():
    diary = [_cardio(id="a", energy=200),
             {"id": "adj", "is_calorie_adjustment": True,
              "energy": {"value": 5, "unit": "joules"}}]
    _ex, adj, ex_cal, _m, goal_adj = c._normalize_exercise_diary(diary)
    assert adj[0]["calories"] is None
    assert ex_cal == 200.0 and goal_adj is None


def test_no_exercise_is_a_known_zero():
    assert c._normalize_exercise_diary([]) == ([], [], 0.0, 0.0, 0.0)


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


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), 10**400])
def test_numbers_that_are_not_finite_are_unknown(bad):
    assert c._nutrient_value(bad) is None
    assert c._nutrient_value({"value": bad}) is None
    assert c._energy_value({"unit": "calories", "value": bad}) is None
    assert c._percentage_fraction(bad) is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 10**400])
def test_a_non_finite_exercise_figure_is_unknown_and_never_applied(bad):
    entries = [{"id": "e1", "exercise": {"type": "cardio"}, "energy": {"value": bad}}]
    _, _, calories, _, adjustment = c._normalize_exercise_diary(entries)
    assert calories is None
    assert adjustment is None
    config = {"assign_exercise_energy": "on"}
    assert c._goal_adjustment_state(config, adjustment) == "unknown"
    assert c._apply_exercise_energy_to_goals({"energy": 2000.0}, config, adjustment) == {
        "energy": 2000.0
    }


def test_a_non_finite_food_value_never_reaches_the_totals():
    entries = [
        {"nutritional_contents": {"energy": {"value": float("nan")}, "fat": float("inf")}}
    ]
    assert c._sum_totals(entries) == {}


def test_a_null_in_a_daily_goal_inherits_the_default():
    raw = {
        "default_goal": {"energy": {"value": 2000, "unit": "calories"}, "assign_exercise_energy": "off"},
        "daily_goals": [
            {"day_of_week": "tuesday", "energy": {"value": 1800, "unit": "calories"}, "assign_exercise_energy": None}
        ],
    }
    goals, source, config = c._effective_goals(raw, date(2030, 1, 15))
    assert date(2030, 1, 15).weekday() == 1
    assert source == "daily"
    assert goals == {"energy": 1800.0}
    assert c._assigns_exercise_energy(config) is False


def test_a_strength_entry_with_a_null_energy_value_counts_as_zero():
    entries = [{"id": "e1", "exercise": {"type": "strength"}, "energy": {"value": None}}]
    _, _, calories, _, adjustment = c._normalize_exercise_diary(entries)
    assert calories == 0
    assert adjustment == 0


@pytest.mark.parametrize(
    ("duration", "seconds", "minutes"),
    [
        (1800, 1800.0, 30.0),
        (90.5, 90.5, 1.51),
        (0, 0.0, 0.0),
        (float("nan"), None, None),
        (float("inf"), None, None),
        (float("-inf"), None, None),
        (-1, None, None),
        (-0.001, None, None),
        (True, None, None),
        (False, None, None),
        ("1800", None, None),
        (None, None, None),
        (10**400, None, None),
        ([5], None, None),
    ],
)
def test_exercise_duration_is_known_only_when_it_is_a_real_length_of_time(
    duration, seconds, minutes
):
    entry = c._normalize_exercise_entry(
        {"id": "ex1", "exercise": {"description": "Example Run"}, "duration": duration}
    )
    assert entry["duration_seconds"] == seconds
    assert entry["duration_minutes"] == minutes
