"""Data coordinator for MyFitnessPal."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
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
    CONF_SLOWER_OVERNIGHT,
    CONF_UPDATE_INTERVAL,
    DEFAULT_SLOWER_OVERNIGHT,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_UPDATE_MINUTES,
    DOMAIN,
    MANUAL_REFRESH_MIN_GAP,
    OVERNIGHT_END,
    OVERNIGHT_INTERVAL,
    OVERNIGHT_START,
    UPDATE_INTERVAL_CHOICES,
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

# Goals change rarely: they are read at start, then at most this often.
GOALS_INTERVAL = timedelta(hours=6)
# If a goals read that is due fails, the last record is used up to this age.
GOALS_MAX_AGE = timedelta(hours=12)
# A goals read that failed is tried again no sooner than this.
GOALS_RETRY = timedelta(hours=1)
# A water read that was refused or unusable is tried again no sooner than this.
WATER_RETRY = timedelta(hours=1)

# MyFitnessPal is asked at most this often, whatever asks for an update.
MIN_REQUEST_GAP = MANUAL_REFRESH_MIN_GAP

# Waits that hold for every account: "too many requests" is about where the
# requests come from, not who they are for.
SHARED_WAIT = "*"
SHARED_WATER_WAIT = "*:water"

# The coordinator's fields that outlive a reload of the entry.
_REMEMBERED = (
    "_good",
    "_goals_record",
    "_last_asked",
    "_goals_failed_at",
    "_goals_fail_kind",
    "_rejected_token",
    "_water_wait_kind",
    "_last_round_ok",
)

_PARSE_ERRORS = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)

# After an update in which nothing answered, wait this long before asking
# again, however often setup is retried in the meantime.
OUTAGE_PAUSE = DEFAULT_UPDATE_INTERVAL - timedelta(minutes=1)

_ERROR_KINDS: tuple[tuple[type[MfpError], str], ...] = (
    (MfpRejected, "rejected"),
    (MfpThrottled, "throttled"),
    (MfpUnavailable, "unavailable"),
    (MfpBadReply, "bad_reply"),
)


def read_options(options: Mapping[str, Any]) -> tuple[int, bool]:
    """Return (minutes between updates, slower overnight) from stored options.

    A stored value that isn't one of the allowed ones, however it got there,
    is ignored in favor of the default, so nothing faster than 15 minutes is
    ever used.
    """
    minutes = options.get(CONF_UPDATE_INTERVAL)
    if (
        isinstance(minutes, bool)
        or not isinstance(minutes, int)
        or minutes not in UPDATE_INTERVAL_CHOICES
    ):
        minutes = DEFAULT_UPDATE_MINUTES
    slower = options.get(CONF_SLOWER_OVERNIGHT)
    if not isinstance(slower, bool):
        slower = DEFAULT_SLOWER_OVERNIGHT
    return minutes, slower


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
        self._goals_record: tuple[datetime, dict[str, Any]] | None = None
        self._goals_wanted = False
        self._last_asked: datetime | None = None
        self._goals_failed_at: datetime | None = None
        self._goals_fail_kind = "unavailable"
        self._rejected_token: str | None = None
        self._water_wait_kind = "throttled"
        self._last_round_ok = True
        self._closing = False
        # The sign-in this coordinator's client works from. The entry's can
        # move on without it, when the account is signed in again.
        self._client_token = entry.data.get(CONF_REFRESH_TOKEN)
        self._update_lock = asyncio.Lock()
        # What a reload must not forget: when MyFitnessPal was last asked,
        # the goals on hand, a refused token and the last day read. Without
        # it every reload (enabling a sensor causes one) would ask again at
        # once.
        self._memory: dict[str, Any] = (
            hass.data.setdefault(DOMAIN, {})
            .setdefault("memory", {})
            .setdefault(entry.entry_id, {})
        )
        for name in _REMEMBERED:
            if name in self._memory:
                setattr(self, name, self._memory[name])

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_UPDATE_INTERVAL,
        )
        self.apply_options()

    def interval_at(self, local_now: datetime) -> timedelta:
        """Return how long to wait after an update made at this local time.

        The daytime interval comes from the options. With the overnight
        option on, an update made from 00:00 to 06:00 waits an hour instead,
        but not past 06:00 by more than the daytime interval, and never
        less than the daytime interval.
        """
        minutes, slower = read_options(self.entry.options)
        daytime = timedelta(minutes=minutes)
        if not slower or daytime >= OVERNIGHT_INTERVAL:
            return daytime
        if not OVERNIGHT_START <= local_now.time() < OVERNIGHT_END:
            return daytime
        end = local_now.replace(
            hour=OVERNIGHT_END.hour,
            minute=OVERNIGHT_END.minute,
            second=0,
            microsecond=0,
        )
        # The base class counts from a whole second of its own clock, up to a
        # second earlier than now, so allow for that.
        until_end = dt_util.as_utc(end) - dt_util.as_utc(local_now)
        return min(OVERNIGHT_INTERVAL, max(daytime, until_end + timedelta(seconds=1)))

    def apply_options(self) -> None:
        """Choose the interval for the next scheduled update.

        The base class reads update_interval when it schedules, after each
        update. Setting it moves nothing that is already scheduled and makes
        no request.
        """
        self.update_interval = self.interval_at(dt_util.now())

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
        self, target_date: date, skip: frozenset[str]
    ) -> tuple[dict[str, Any], dict[str, MfpError | None], str | None]:
        """Ask each source once. Runs in the executor.

        One failure never stops the others, with three exceptions, after
        which nothing more is asked in that update: a refusal, a request to
        slow down, and a failure to renew the sign-in (the next read would
        only repeat it).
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
            if stop or name in skip:
                errors[name] = None
                continue
            try:
                values[name] = calls[name]()
            except MfpError as err:
                errors[name] = err
                # Stop after a refusal, a "slow down", or a failed renewal of
                # the sign-in, however it failed: the next read would only
                # try the same renewal again.
                # A refusal of the goals alone, after the diary answered, is
                # not the sign-in failing: the water read still goes ahead.
                goals_alone = (
                    name == "goals"
                    and isinstance(err, MfpRejected)
                    and "diary" in values
                )
                stop = (
                    (isinstance(err, (MfpRejected, MfpThrottled)) and not goals_alone)
                    or err.sign_in
                    or (isinstance(err, MfpUnavailable) and not client.signed_in)
                )
        return values, errors, client.refresh_token

    @property
    def _pauses(self) -> dict[str, datetime]:
        """Return the times before which nothing, or no water, may be asked.

        Kept outside the coordinator, so a setup that is retried still waits.
        """
        return self.hass.data.setdefault(DOMAIN, {}).setdefault("paused_until", {})

    def _wait(self, key: str, shared: str, now: datetime) -> datetime | None:
        """Return when a wait ends: this account's own or the shared one."""
        latest: datetime | None = None
        for name in (key, shared):
            until = self._pauses.get(name)
            if until is None:
                continue
            if now >= until:
                del self._pauses[name]
            elif latest is None or until > latest:
                latest = until
        return latest

    def _is_paused(self, key: str, shared: str, now: datetime) -> bool:
        return self._wait(key, shared, now) is not None

    async def async_wait_idle(self) -> None:
        """Start no more updates and wait for one under way to finish.

        Called before unloading, so the update's renewed sign-in is saved and
        nothing it does lands after a new coordinator has taken over.
        """
        # First, or an update that was just due could begin behind the wait.
        self._closing = True
        async with self._update_lock:
            pass

    def resume(self) -> None:
        """Take updates again, after an unload that did not go through."""
        self._closing = False

    def request_goals(self) -> None:
        """Read the goals again on the next update, however recent they are."""
        self._goals_wanted = True

    def paused_until(self) -> datetime | None:
        """Return when updates resume if all of them are waiting, else None."""
        return self._wait(self.entry.entry_id, SHARED_WAIT, dt_util.utcnow())

    def water_paused_until(self) -> datetime | None:
        """Return when water is asked again if only water is waiting."""
        return self._wait(
            f"{self.entry.entry_id}:water", SHARED_WATER_WAIT, dt_util.utcnow()
        )

    async def async_manual_refresh(self) -> None:
        """Re-read the goals and refresh now, for a person who asked for it.

        Refuses, without any request, if asked less than a minute after the
        last time, or while updates are waiting.
        """
        now = dt_util.utcnow()
        last = self._last_asked
        if last is not None and timedelta(0) <= now - last < MANUAL_REFRESH_MIN_GAP:
            wait = int((MANUAL_REFRESH_MIN_GAP - (now - last)).total_seconds()) + 1
            raise HomeAssistantError(
                f"MyFitnessPal was refreshed a moment ago; try again in {wait} seconds"
            )
        until = self.paused_until()
        if until is not None:
            raise HomeAssistantError(
                "MyFitnessPal is not being asked right now; updates resume at "
                f"{dt_util.as_local(until).strftime('%H:%M')}"
            )
        self.request_goals()
        await self.async_request_refresh()

    def _save_token(self, refresh_token: str | None) -> None:
        """Store a rotated refresh token, whatever else happened."""
        stored = self.entry.data.get(CONF_REFRESH_TOKEN)
        if stored != self._client_token:
            # The account was signed in again since this client was made:
            # that newer sign-in is not replaced by this one's.
            return
        if refresh_token and refresh_token != stored:
            self._client_token = refresh_token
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
        # One update at a time, whatever asked for it.
        async with self._update_lock:
            if self._closing:
                # Nothing is asked, and what is shown stays as it is: a
                # failed update stays failed.
                if self.data is not None and self.last_update_success:
                    return self.data
                raise UpdateFailed("The integration is being unloaded")
            try:
                data = await self._update()
                self._memory["data"] = data
                self._last_round_ok = True
                return data
            except Exception:
                # What is held is from before this failure. An update that is
                # cancelled part-way is not counted as one.
                self._last_round_ok = False
                raise
            finally:
                for name in _REMEMBERED:
                    self._memory[name] = getattr(self, name)

    def _parse_goals(self, raw: dict[str, Any], target_date: date) -> Any | None:
        try:
            return self._parse("goals", raw, target_date)
        except _PARSE_ERRORS:
            return None

    async def _update(self) -> MyFitnessPalData:
        # The next update is scheduled after this one ends, however it ends.
        self.apply_options()
        now = dt_util.utcnow()
        all_key = self.entry.entry_id
        water_key = f"{all_key}:water"
        target_date = dt_util.now().date()

        # After a refusal nothing is asked with the same token again: only
        # signing in again changes it.
        if self._rejected_token is not None:
            if self.entry.data.get(CONF_REFRESH_TOKEN) == self._rejected_token:
                raise ConfigEntryAuthFailed("MyFitnessPal refused the sign-in")
            self._rejected_token = None

        # Whatever asks for an update (the schedule, the button, a service
        # call), MyFitnessPal is asked at most once a minute.
        # The one exception is a new day: what is held is yesterday's.
        # A clock that was set back does not count as "a moment ago".
        if (
            self._last_asked is not None
            and timedelta(0) <= now - self._last_asked < MIN_REQUEST_GAP
        ):
            # After a reload the day read before it is still good.
            held = self.data if self.data is not None else self._memory.get("data")
            # Only what the last round itself produced: if that round failed,
            # an older day on hand is not brought back as current.
            if held is None or not self._last_round_ok:
                raise UpdateFailed("MyFitnessPal was asked a moment ago")
            if held.date == target_date.isoformat():
                return held

        paused = self._is_paused(all_key, SHARED_WAIT, now)
        # Water comes from a different host with its own limits: when only
        # that host has a problem, only water waits.
        water_paused = self._is_paused(water_key, SHARED_WATER_WAIT, now)

        record = self._goals_record
        goals_due = (
            record is None or self._goals_wanted or now - record[0] >= GOALS_INTERVAL
        )
        goals_retry_wait = False
        if (
            goals_due
            and not self._goals_wanted
            and self._goals_failed_at is not None
            and now - self._goals_failed_at < GOALS_RETRY
        ):
            # A goals read that failed is not tried again on every update.
            goals_due = False
            goals_retry_wait = True

        values: dict[str, Any] = {}
        errors: dict[str, MfpError | None] = {}
        goals_skipped = False
        if not paused:
            skip = set()
            if water_paused:
                skip.add("water")
            if not goals_due:
                skip.add("goals")
            stored = self.entry.data.get(CONF_REFRESH_TOKEN)
            if stored != self._client_token:
                # The account was signed in again: work from that sign-in,
                # not from the one this client was made with.
                await self.hass.async_add_executor_job(self.close)
                # Only once the new client exists, so a failure here is
                # tried again by the next update.
                await self._async_setup()
                self._client_token = stored
            self._last_asked = now
            goals_wanted = self._goals_wanted
            self._goals_wanted = False
            values, errors, refresh_token = await self.hass.async_add_executor_job(
                self._read, target_date, frozenset(skip)
            )
            self._save_token(refresh_token)
            # Goals that were due but never asked, because an earlier read
            # ended the update: still due, and not a failed read.
            goals_skipped = (
                goals_due and "goals" not in values and errors.get("goals") is None
            )
            if goals_skipped:
                self._goals_wanted = goals_wanted
        answered = set(values)

        # The diary and goals reads prove whether the sign-in still holds; a
        # refusal from the water host alone does not.
        # A refusal of the goals alone, in an update whose diary read worked,
        # is the goals read failing, not the sign-in: it waits its hour.
        for name, err in errors.items():
            if isinstance(err, MfpRejected) and name != "water":
                if name == "goals" and "diary" in values:
                    continue
                if self.entry.data.get(CONF_REFRESH_TOKEN) != self._client_token:
                    # Refused with a sign-in that has been replaced since
                    # the update began: the new one has yet to be tried.
                    raise UpdateFailed("MyFitnessPal refused the old sign-in") from err
                self._rejected_token = self._client_token
                raise ConfigEntryAuthFailed("MyFitnessPal refused the sign-in") from err
        for name, err in errors.items():
            if isinstance(err, MfpThrottled):
                # Bounded as a number first: a huge value has no timedelta.
                seconds = min(
                    max(float(err.retry_after or 0), 0.0),
                    THROTTLE_MAX_PAUSE.total_seconds(),
                )
                pause = max(timedelta(seconds=seconds), THROTTLE_MIN_PAUSE)
                # Being told to slow down is about this Home Assistant, not
                # one account: every account waits.
                self._pauses[
                    SHARED_WATER_WAIT if name == "water" else SHARED_WAIT
                ] = now + pause
                if name == "water":
                    self._water_wait_kind = "throttled"
                _LOGGER.warning(
                    "MyFitnessPal asked for fewer %s requests; waiting %d minutes",
                    "water" if name == "water" else "diary and goals",
                    pause.total_seconds() // 60,
                )
        water_error = errors.get("water")
        if isinstance(water_error, (MfpRejected, MfpBadReply)):
            # A water host that refuses or sends something unusable is not
            # asked again on every update.
            self._pauses[water_key] = now + WATER_RETRY
            self._water_wait_kind = _error_kind(water_error)

        parsed: dict[str, Any] = {}
        sources: dict[str, SourceStatus] = {}

        # Goals: a fresh reply if there is a usable one, else the record on
        # hand, read against today's date so a per-weekday goal follows the
        # calendar.
        goals_error: str | None = None
        if "goals" in values:
            fresh = self._parse_goals(values["goals"], target_date)
            if fresh is not None:
                parsed["goals"] = fresh
                self._goals_record = record = (now, values["goals"])
                self._goals_failed_at = None
                sources["goals"] = SourceStatus(ok=True, updated=now)
            else:
                goals_error = "bad_reply"
        elif goals_due:
            goals_error = "waiting" if paused else _error_kind(errors.get("goals"))
        elif goals_retry_wait:
            # Still the failure from the last attempt, until the retry.
            goals_error = self._goals_fail_kind
        if "goals" not in sources:
            if (
                goals_error is not None
                and not paused
                and not goals_retry_wait
                and not goals_skipped
            ):
                self._goals_failed_at = now
                self._goals_fail_kind = goals_error
            kept_goals = (
                self._parse_goals(record[1], target_date)
                if record is not None and now - record[0] <= GOALS_MAX_AGE
                else None
            )
            if kept_goals is not None:
                assert record is not None
                parsed["goals"] = kept_goals
                sources["goals"] = SourceStatus(
                    ok=goals_error is None,
                    updated=record[0],
                    error=goals_error,
                    stale=goals_error is not None,
                )
            else:
                sources["goals"] = SourceStatus(
                    ok=False,
                    updated=record[0] if record else None,
                    error=goals_error or "skipped",
                )

        for name in ("diary", "water"):
            kind: str | None = None
            if name in values:
                try:
                    parsed[name] = self._parse(name, values[name], target_date)
                except _PARSE_ERRORS:
                    kind = "bad_reply"
            elif paused:
                kind = "waiting"
            elif name == "water" and water_paused:
                # A wait every account shares is always a "slow down".
                shared = self._pauses.get(SHARED_WATER_WAIT)
                kind = (
                    "throttled"
                    if shared is not None and now < shared
                    else self._water_wait_kind
                )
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

        if not paused and not any(sources[name].ok for name in answered):
            # Nothing answered: wait before asking again, however often
            # setup is retried in the meantime.
            self._pauses.setdefault(all_key, now + OUTAGE_PAUSE)
        if not any(status.has_value for status in sources.values()):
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
