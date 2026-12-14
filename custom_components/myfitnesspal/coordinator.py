"""Data coordinator for MyFitnessPal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import (
    Client,
    MfpBadReply,
    MfpError,
    MfpRejected,
    MfpThrottled,
    MfpUnavailable,
)
from .const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from .model import (
    _apply_exercise_energy_to_goals,
    _day_totals,
    _effective_goals,
    _goal_adjustment_state,
    _normalize_entries,
    _normalize_exercise_diary,
    _nutrient_value,
    _remaining_values,
)

_LOGGER = logging.getLogger(__name__)

# One request each, asked in this order.
SOURCES = ("diary", "goals", "water")

# A source that fails keeps its last good value for the same day this long.
STALE_AFTER = timedelta(hours=1)

# How long to stay quiet after MyFitnessPal asks us to slow down.
THROTTLE_MIN_PAUSE = timedelta(hours=1)
THROTTLE_MAX_PAUSE = timedelta(hours=24)

_ERROR_KINDS: tuple[tuple[type[MfpError], str], ...] = (
    (MfpRejected, "rejected"),
    (MfpThrottled, "throttled"),
    (MfpUnavailable, "unavailable"),
    (MfpBadReply, "bad_reply"),
)


def _error_kind(err: MfpError | None) -> str:
    if err is None:
        return "skipped"
    for cls, kind in _ERROR_KINDS:
        if isinstance(err, cls):
            return kind
    return "unavailable"


@dataclass(slots=True)
class SourceStatus:
    """How one read went on the latest update."""

    ok: bool
    updated: datetime | None
    error: str | None = None
    stale: bool = False

    @property
    def has_value(self) -> bool:
        """Return whether a value, fresh or kept, is being shown."""
        return self.ok or self.stale


@dataclass(slots=True)
class MyFitnessPalData:
    """Normalized daily MyFitnessPal data."""

    date: str
    totals: dict[str, float]
    entries: list[dict[str, Any]]
    base_goals: dict[str, float]
    goals: dict[str, float]
    goal_source: str
    remaining: dict[str, float]
    goal_adjustment_calories: float | None
    goal_adjustment_state: str | None
    water_ml: float | None
    exercise_entries: list[dict[str, Any]] | None
    calorie_adjustments: list[dict[str, Any]] | None
    exercise_calories: float | None
    exercise_duration_minutes: float | None
    sources: dict[str, SourceStatus] = field(default_factory=dict)


class MyFitnessPalCoordinator(DataUpdateCoordinator[MyFitnessPalData]):
    """Coordinate MyFitnessPal polling."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._client: Client | None = None
        self._good: dict[str, tuple[date, datetime, Any]] = {}

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_UPDATE_INTERVAL,
        )

    def _create_client(self) -> Client:
        """Create the blocking client outside the HA event loop."""
        return Client(
            self.entry.data[CONF_REFRESH_TOKEN],
            self.entry.data[CONF_DOMAIN_USER_ID],
        )

    async def _async_setup(self) -> None:
        """Initialize blocking HTTP clients in Home Assistant's executor."""
        if self._client is None:
            try:
                self._client = await self.hass.async_add_executor_job(
                    self._create_client
                )
            except MfpError as err:
                raise UpdateFailed(f"Could not start the MyFitnessPal client: {err}") from err

    def _read(
        self, target_date: date
    ) -> tuple[dict[str, Any], dict[str, MfpError | None], str | None]:
        """Ask each source once. Runs in the executor.

        One failure never stops the others, except a refusal or a request to
        slow down: after either, nothing more is asked.
        """
        client = self._client
        if client is None:
            raise UpdateFailed("MyFitnessPal client was not initialized")

        calls = {
            "diary": lambda: client.diary(target_date),
            "goals": client.goals,
            "water": lambda: client.water_ml(target_date),
        }
        values: dict[str, Any] = {}
        errors: dict[str, MfpError | None] = {}
        stop = False
        for name in SOURCES:
            if stop:
                errors[name] = None
                continue
            try:
                values[name] = calls[name]()
            except MfpError as err:
                errors[name] = err
                stop = isinstance(err, (MfpRejected, MfpThrottled))
        return values, errors, client.refresh_token

    @property
    def _pauses(self) -> dict[str, datetime]:
        """Return when each entry may ask again after being told to slow down.

        Kept outside the coordinator, so a setup that is retried still waits.
        """
        return self.hass.data.setdefault(DOMAIN, {}).setdefault("paused_until", {})

    def _save_token(self, refresh_token: str | None) -> None:
        """Store a rotated refresh token, whatever else happened."""
        if refresh_token and refresh_token != self.entry.data.get(CONF_REFRESH_TOKEN):
            new_data = {**self.entry.data, CONF_REFRESH_TOKEN: refresh_token}
            self.hass.config_entries.async_update_entry(self.entry, data=new_data)

    @staticmethod
    def _parse(name: str, value: Any, target_date: date) -> Any:
        """Turn one raw reply into what the sensors use."""
        if name == "diary":
            food, exercise = value
            return {
                "totals": _day_totals(food),
                "entries": _normalize_entries(food),
                "exercise": _normalize_exercise_diary(exercise),
            }
        if name == "goals":
            return _effective_goals(value, target_date)
        return _nutrient_value(value)

    async def _async_update_data(self) -> MyFitnessPalData:
        now = dt_util.utcnow()
        paused_until = self._pauses.get(self.entry.entry_id)
        if paused_until is not None:
            if now < paused_until:
                raise UpdateFailed(
                    "Waiting after MyFitnessPal asked for fewer requests"
                )
            del self._pauses[self.entry.entry_id]

        target_date = dt_util.now().date()
        values, errors, refresh_token = await self.hass.async_add_executor_job(
            self._read, target_date
        )
        self._save_token(refresh_token)

        for err in errors.values():
            if isinstance(err, MfpRejected):
                raise ConfigEntryAuthFailed("MyFitnessPal refused the sign-in") from err
        for err in errors.values():
            if isinstance(err, MfpThrottled):
                pause = timedelta(seconds=err.retry_after or 0)
                pause = min(max(pause, THROTTLE_MIN_PAUSE), THROTTLE_MAX_PAUSE)
                self._pauses[self.entry.entry_id] = now + pause
                _LOGGER.warning(
                    "MyFitnessPal asked for fewer requests; waiting %d minutes",
                    pause.total_seconds() // 60,
                )
                break

        parsed: dict[str, Any] = {}
        sources: dict[str, SourceStatus] = {}
        for name in SOURCES:
            kind: str | None = None
            if name in values:
                try:
                    parsed[name] = self._parse(name, values[name], target_date)
                except (
                    ArithmeticError,
                    AttributeError,
                    LookupError,
                    TypeError,
                    ValueError,
                ):
                    kind = "bad_reply"
            else:
                kind = _error_kind(errors.get(name))

            if kind is None:
                self._good[name] = (target_date, now, parsed[name])
                sources[name] = SourceStatus(ok=True, updated=now)
                continue

            _LOGGER.debug("MyFitnessPal %s read failed: %s", name, kind)
            kept = self._good.get(name)
            if kept and kept[0] == target_date and now - kept[1] <= STALE_AFTER:
                parsed[name] = kept[2]
                sources[name] = SourceStatus(
                    ok=False, updated=kept[1], error=kind, stale=True
                )
            else:
                sources[name] = SourceStatus(
                    ok=False, updated=kept[1] if kept else None, error=kind
                )

        if not any(status.ok for status in sources.values()):
            raise UpdateFailed(
                "MyFitnessPal did not answer: "
                + ", ".join(f"{name} {sources[name].error}" for name in SOURCES)
            )

        diary = parsed.get("diary")
        totals: dict[str, float] = diary["totals"] if diary else {}
        (
            exercise_entries,
            calorie_adjustments,
            exercise_calories,
            exercise_duration_minutes,
            goal_adjustment_calories,
        ) = diary["exercise"] if diary else (None, None, None, None, None)

        base_goals, goal_source, goal_config = parsed.get(
            "goals", ({}, "unavailable", {})
        )
        goals = _apply_exercise_energy_to_goals(
            base_goals,
            goal_config,
            goal_adjustment_calories,
        )
        goal_adjustment_state = (
            _goal_adjustment_state(goal_config, goal_adjustment_calories)
            if base_goals
            else None
        )

        # A day with nothing logged is a real zero for every nutrient that has
        # a goal, so the whole goal is remaining.
        if diary and not diary["entries"]:
            totals = {**{key: 0.0 for key in goals}, **totals}

        return MyFitnessPalData(
            date=target_date.isoformat(),
            totals=totals,
            entries=diary["entries"] if diary else [],
            base_goals=base_goals,
            goals=goals,
            goal_source=goal_source,
            remaining=_remaining_values(totals, goals),
            goal_adjustment_calories=goal_adjustment_calories,
            goal_adjustment_state=goal_adjustment_state,
            water_ml=parsed.get("water"),
            exercise_entries=exercise_entries,
            calorie_adjustments=calorie_adjustments,
            exercise_calories=exercise_calories,
            exercise_duration_minutes=exercise_duration_minutes,
            sources=sources,
        )

    def close(self) -> None:
        """Close HTTP clients."""
        client, self._client = self._client, None
        if client is not None:
            client.close()

    @property
    def account_name(self) -> str:
        """Return configured account name."""
        return self.entry.data.get(CONF_USERNAME, self.entry.title)

    @property
    def domain_user_id(self) -> str:
        """Return the MFP domain user ID."""
        return self.entry.data[CONF_DOMAIN_USER_ID]
