"""Diagnostics for MyFitnessPal.

The file people attach to bug reports. It describes how the integration is
doing and the shape of what it holds, never the content: no values, names,
dates or identifiers.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import (
    SOURCES,
    MyFitnessPalCoordinator,
    MyFitnessPalData,
    SourceStatus,
    read_options,
)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _source(status: SourceStatus) -> dict[str, Any]:
    return {
        "ok": status.ok,
        "stale": status.stale,
        "error": status.error,
        "updated": _iso(status.updated),
    }


def _count(items: list[Any] | None) -> int | None:
    return None if items is None else len(items)


def _entry_shape(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe the food entries without any of their content."""
    keys: set[str] = set()
    labels: dict[Any, str] = {}
    per_meal: dict[str, int] = {}
    for entry in entries:
        keys.update(str(key) for key in entry)
        meal = entry.get("meal")
        label = labels.setdefault(meal, f"meal {len(labels) + 1}")
        per_meal[label] = per_meal.get(label, 0) + 1
    return {
        "count": len(entries),
        "keys": sorted(keys),
        "per_meal": per_meal,
    }


def _data_shape(data: MyFitnessPalData) -> dict[str, Any]:
    return {
        "shown_date_is_today": data.date == dt_util.now().date().isoformat(),
        "food_entries": _entry_shape(data.entries),
        "exercise_entries": _count(data.exercise_entries),
        "calorie_adjustments": _count(data.calorie_adjustments),
        "total_keys": sorted(data.totals),
        "goal_keys": sorted(data.goals),
        "remaining_keys": sorted(data.remaining),
        "goal_source": data.goal_source,
        "goal_adjustment_state": data.goal_adjustment_state,
        "has_water_ml": _is_number(data.water_ml),
        "has_exercise_calories": _is_number(data.exercise_calories),
        "has_exercise_duration_minutes": _is_number(data.exercise_duration_minutes),
        "has_goal_adjustment_calories": _is_number(data.goal_adjustment_calories),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return what is useful for debugging and nothing personal."""
    integration = await async_get_integration(hass, DOMAIN)
    minutes, slower = read_options(entry.options)

    result: dict[str, Any] = {
        "integration": {
            "version": str(integration.version) if integration.version else None,
            "requirements": list(integration.requirements),
        },
        "entry_data": async_redact_data(dict(entry.data), set(entry.data)),
        "options": {
            "update_interval_minutes": minutes,
            "slower_overnight": slower,
        },
    }

    coordinator: MyFitnessPalCoordinator | None = getattr(entry, "runtime_data", None)
    if not isinstance(coordinator, MyFitnessPalCoordinator):
        result["coordinator"] = None
        return result

    interval = coordinator.update_interval
    paused = coordinator.paused_until()
    # The water wait is kept in the shared record, not on the coordinator.
    record = hass.data.get(DOMAIN, {}).get("paused_until", {})
    water_until = record.get(f"{entry.entry_id}:water")
    if water_until is not None and dt_util.utcnow() >= water_until:
        water_until = None

    data = coordinator.data
    sources = data.sources if data is not None else {}
    updated = [s.updated for s in sources.values() if s.updated is not None]

    result["coordinator"] = {
        "update_interval_seconds": (
            int(interval.total_seconds()) if interval is not None else None
        ),
        "last_update_success": coordinator.last_update_success,
        "latest_source_update": _iso(max(updated)) if updated else None,
        "updates_waiting": paused is not None,
        "updates_waiting_until": _iso(paused),
        "water_waiting": water_until is not None,
        "water_waiting_until": _iso(water_until),
        "sources": {
            name: _source(sources[name]) for name in SOURCES if name in sources
        },
        "data": _data_shape(data) if data is not None else None,
    }
    return result
