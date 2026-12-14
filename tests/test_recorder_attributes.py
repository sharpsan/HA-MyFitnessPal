"""Which sensor attributes go to the recorder. Invented data only."""

from unittest.mock import MagicMock

from homeassistant.helpers.json import json_bytes

from custom_components.myfitnesspal import sensor

from test_coordinator import _state, setup  # noqa: F401  (setup is a fixture)

# What the recorder stores as an entity's attributes is capped at this.
RECORDER_LIMIT = 16384

_NUTRIENTS = (
    "energy carbohydrates protein fat fiber sugar saturated_fat "
    "polyunsaturated_fat monounsaturated_fat trans_fat cholesterol sodium "
    "potassium added_sugars vitamin_a vitamin_c calcium iron"
).split()


def _food(i):
    return {
        "id": f"00000000-0000-4000-8000-{i:012d}",
        "meal_name": "Breakfast",
        "food": {"description": f"Example Food Number {i}", "brand_name": "Example"},
        "servings": 1.5,
        "serving_size": {"value": 100.0, "unit": "gram", "gram_weight": 100.0},
        "nutritional_contents": {
            name: {"value": 12.5, "unit": "x"} for name in _NUTRIENTS
        },
    }


def _exercise(i):
    return {
        "id": f"exercise-{i}",
        "exercise": {"description": f"Example Workout {i}", "type": "cardio"},
        "energy": {"value": 100, "unit": "calories"},
        "duration": 1800,
    }


def test_the_big_attributes_are_left_out_of_the_recorder():
    assert sensor.MyFitnessPalDiarySensor._unrecorded_attributes == {"entries"}
    assert sensor.MyFitnessPalExerciseDiarySensor._unrecorded_attributes == {
        "entries",
        "calorie_adjustments",
    }


def _recorded_bytes(state, unrecorded):
    return len(
        json_bytes(
            {k: v for k, v in state.attributes.items() if k not in unrecorded}
        )
    )


async def test_a_large_diary_stays_well_under_the_recorder_limit(hass, setup):
    client = MagicMock()
    client.diary.return_value = (
        [_food(i) for i in range(100)],
        [_exercise(i) for i in range(40)],
    )
    client.goals.return_value = {
        "default_goal": {name: 100 for name in _NUTRIENTS}
    }
    client.water_ml.return_value = 500.0
    client.refresh_token = "example-refresh-token"
    await setup(client)

    diary = _state(hass, "diary")
    exercise = _state(hass, "exercise_diary")

    # Still in the state, for templates and automations.
    assert len(diary.attributes["entries"]) == 100
    assert len(exercise.attributes["entries"]) == 40
    assert "calorie_adjustments" in exercise.attributes

    # In full they are far over the limit; what is recorded is not.
    full = len(json_bytes(dict(diary.attributes)))
    assert full > RECORDER_LIMIT
    recorded = _recorded_bytes(
        diary, sensor.MyFitnessPalDiarySensor._unrecorded_attributes
    )
    assert recorded < RECORDER_LIMIT // 2
    recorded = _recorded_bytes(
        exercise, sensor.MyFitnessPalExerciseDiarySensor._unrecorded_attributes
    )
    assert recorded < RECORDER_LIMIT // 2
    # Everything else is still recorded.
    assert {"date", "totals", "goals", "remaining", "water_ml"} <= set(
        diary.attributes
    ) - {"entries"}
