"""A read-only data feed over Home Assistant's websocket API.

Subscribing never asks MyFitnessPal for anything: the feed only reads what
the coordinator already holds and listens for its updates.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .coordinator import SOURCES, MyFitnessPalCoordinator

FEED_VERSION = 1

ERR_AMBIGUOUS = "ambiguous"

_REGISTERED = "websocket_registered"
# Subscribers by entry id. They outlive a reload of the entry: the feed goes
# quiet while it is unloaded and carries on when it is loaded again.
_SUBSCRIBERS = "feed_subscribers"

type _Send = Callable[[dict[str, Any]], None]


def _subscribers(hass: HomeAssistant, entry_id: str) -> set[_Send]:
    store = hass.data.setdefault(DOMAIN, {}).setdefault(_SUBSCRIBERS, {})
    return store.setdefault(entry_id, set())


@callback
def async_attach(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Send this entry's updates to its subscribers until it is unloaded."""
    coordinator: MyFitnessPalCoordinator = entry.runtime_data
    entry_id = entry.entry_id

    @callback
    def _publish(message: dict[str, Any] | None = None) -> None:
        subscribers = list(_subscribers(hass, entry_id))
        if not subscribers:
            return
        if message is None:
            message = day_message(coordinator)
        for send in subscribers:
            send(message)

    @callback
    def _update() -> None:
        _publish()

    remove = coordinator.async_add_listener(_update)

    @callback
    def _detach() -> None:
        remove()
        # Tell subscribers there is nothing to show until it loads again.
        _publish(_empty_message(entry_id))

    entry.async_on_unload(_detach)
    _publish()


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands once per Home Assistant instance."""
    store = hass.data.setdefault(DOMAIN, {})
    if store.get(_REGISTERED):
        return
    store[_REGISTERED] = True
    websocket_api.async_register_command(hass, ws_accounts)
    websocket_api.async_register_command(hass, ws_subscribe)


def _loaded_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def resolve_entry(
    entries: Sequence[Any], entry_id: str | None
) -> tuple[Any | None, tuple[str, str] | None]:
    """Pick the entry a subscription is for.

    Returns (entry, None) or (None, (error code, message)).
    """
    if entry_id is not None:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry, None
        return None, (
            websocket_api.ERR_NOT_FOUND,
            "No loaded MyFitnessPal account has that entry_id",
        )
    if not entries:
        return None, (
            websocket_api.ERR_NOT_FOUND,
            "No MyFitnessPal account is loaded",
        )
    if len(entries) > 1:
        return None, (
            ERR_AMBIGUOUS,
            "More than one MyFitnessPal account is loaded; pass entry_id",
        )
    return entries[0], None


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _meals(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    meals: dict[str, dict[str, Any]] = {}
    for entry in entries:
        raw = entry.get("meal")
        name = raw if isinstance(raw, str) and raw.strip() else ""
        meal = meals.setdefault(name, {"name": name, "calories": None, "entries": []})
        meal["entries"].append(entry)
        nutrients = entry.get("nutrients")
        energy = _number(nutrients.get("energy")) if isinstance(nutrients, dict) else None
        if energy is not None:
            meal["calories"] = (meal["calories"] or 0) + energy
    return list(meals.values())


def _empty_message(entry_id: str) -> dict[str, Any]:
    return {
        "version": FEED_VERSION,
        "entry_id": entry_id,
        "date": None,
        "ok": False,
        "waiting_until": None,
        "sources": {},
        "totals": {},
        "goals": {},
        "base_goals": {},
        "remaining": {},
        "goal_adjustment": None,
        "goal_source": None,
        "water_ml": None,
        "has_diary": False,
        "meals": [],
        "exercise": None,
    }


def day_message(coordinator: MyFitnessPalCoordinator) -> dict[str, Any]:
    """Return the day as the feed sends it. Reads only; asks nothing."""
    data = coordinator.data
    waiting = coordinator.paused_until()
    message = _empty_message(coordinator.entry.entry_id)
    message["ok"] = bool(coordinator.last_update_success and data is not None)
    message["waiting_until"] = waiting.isoformat() if waiting is not None else None
    if data is None:
        return message

    for name in SOURCES:
        status = data.sources.get(name)
        if status is not None:
            message["sources"][name] = {
                "ok": status.ok,
                "stale": status.stale,
                "error": status.error,
                "updated": status.updated.isoformat() if status.updated else None,
            }
    diary = data.sources.get("diary")
    has_diary = diary is not None and diary.has_value

    message.update(
        date=data.date,
        totals=dict(data.totals),
        goals=dict(data.goals),
        base_goals=dict(data.base_goals),
        remaining=dict(data.remaining),
        goal_adjustment=data.goal_adjustment_state,
        goal_source=data.goal_source,
        water_ml=data.water_ml,
        has_diary=has_diary,
        meals=_meals(data.entries) if has_diary else [],
    )
    if data.exercise_entries is not None:
        message["exercise"] = {
            "entries": data.exercise_entries,
            "calorie_adjustments": data.calorie_adjustments or [],
            "calories": data.exercise_calories,
            "duration_minutes": data.exercise_duration_minutes,
        }
    return message


@websocket_api.websocket_command({vol.Required("type"): "myfitnesspal/accounts"})
@websocket_api.require_admin
@callback
def ws_accounts(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List the loaded accounts."""
    accounts = sorted(
        (
            {"entry_id": entry.entry_id, "title": entry.title}
            for entry in _loaded_entries(hass)
        ),
        key=lambda account: account["title"],
    )
    connection.send_result(msg["id"], {"accounts": accounts})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "myfitnesspal/subscribe",
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the day now and after every update of the chosen account."""
    entry, error = resolve_entry(_loaded_entries(hass), msg.get("entry_id"))
    if entry is None:
        assert error is not None
        connection.send_error(msg["id"], *error)
        return

    msg_id = msg["id"]
    entry_id = entry.entry_id

    @callback
    def _send(message: dict[str, Any]) -> None:
        connection.send_event(msg_id, message)

    @callback
    def _unsubscribe() -> None:
        # Not _subscribers(): that would bring back a removed entry's set.
        store = hass.data.get(DOMAIN, {}).get(_SUBSCRIBERS, {})
        store.get(entry_id, set()).discard(_send)

    _subscribers(hass, entry_id).add(_send)
    connection.subscriptions[msg_id] = _unsubscribe

    connection.send_result(msg_id)
    _send(day_message(entry.runtime_data))
