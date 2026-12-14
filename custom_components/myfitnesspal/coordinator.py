"""Data coordinator for MyFitnessPal."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import logging
from typing import Any

import httpx
from mfp_api import MfpApiError, MfpAuth, MfpAuthError, MfpClient, MfpSession, TokenInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from .model import (
    _apply_exercise_energy_to_goals,
    _effective_goals,
    _normalize_entries,
    _normalize_exercise_diary,
    _nutrient_value,
    _remaining_values,
    _sum_totals,
)

_LOGGER = logging.getLogger(__name__)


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
    water_ml: float | None
    exercise_entries: list[dict[str, Any]] | None
    calorie_adjustments: list[dict[str, Any]] | None
    exercise_calories: float | None
    exercise_duration_minutes: float | None


class MyFitnessPalCoordinator(DataUpdateCoordinator[MyFitnessPalData]):
    """Coordinate MyFitnessPal polling."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._client: MfpClient | None = None

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_UPDATE_INTERVAL,
        )

    def _create_client(self) -> MfpClient:
        """Create synchronous mfp-api clients outside the HA event loop."""
        auth = MfpAuth()
        stored_session = MfpSession(
            user_token=TokenInfo(
                access_token="",
                refresh_token=self.entry.data[CONF_REFRESH_TOKEN],
                id_token=None,
                expires_at=0,
            ),
            domain_user_id=self.entry.data[CONF_DOMAIN_USER_ID],
        )
        return MfpClient(stored_session, auth)

    async def _async_setup(self) -> None:
        """Initialize blocking HTTP clients in Home Assistant's executor."""
        if self._client is None:
            self._client = await self.hass.async_add_executor_job(
                self._create_client
            )

    def _fetch(self, target_date: date) -> tuple[MyFitnessPalData, str | None]:
        client = self._client
        if client is None:
            raise UpdateFailed("MyFitnessPal client was not initialized")

        entries = client.get_food_diary(target_date)
        raw_goals = client.get_goals()
        totals = _sum_totals(entries)
        base_goals, goal_source, goal_config = _effective_goals(raw_goals, target_date)

        # Water is exposed by MFP through a separate website JSON endpoint. Keep
        # it optional so a water-endpoint problem never takes down core diary data.
        water_ml: float | None = None
        try:
            water_ml = _nutrient_value(client.get_water(target_date))
        except (MfpApiError, httpx.HTTPError) as err:
            _LOGGER.debug("Could not read MyFitnessPal water intake: %s", err)

        # Exercise uses a separate diary request. Keep it fail-soft so an
        # exercise-specific endpoint problem does not take down nutrition data.
        exercise_entries: list[dict[str, Any]] | None = None
        calorie_adjustments: list[dict[str, Any]] | None = None
        exercise_calories: float | None = None
        exercise_duration_minutes: float | None = None
        goal_adjustment_calories: float | None = None
        try:
            raw_exercise = client.get_exercise_diary(target_date)
            (
                exercise_entries,
                calorie_adjustments,
                exercise_calories,
                exercise_duration_minutes,
                goal_adjustment_calories,
            ) = _normalize_exercise_diary(raw_exercise)
        except MfpAuthError:
            raise
        except MfpApiError as err:
            if err.response.status_code == 401:
                raise
            _LOGGER.debug("Could not read MyFitnessPal exercise diary: %s", err)
        except httpx.HTTPError as err:
            _LOGGER.debug("Could not read MyFitnessPal exercise diary: %s", err)

        goals = _apply_exercise_energy_to_goals(
            base_goals,
            goal_config,
            goal_adjustment_calories,
        )

        data = MyFitnessPalData(
            date=target_date.isoformat(),
            totals=totals,
            entries=_normalize_entries(entries),
            base_goals=base_goals,
            goals=goals,
            goal_source=goal_source,
            remaining=_remaining_values(totals, goals),
            goal_adjustment_calories=goal_adjustment_calories,
            water_ml=water_ml,
            exercise_entries=exercise_entries,
            calorie_adjustments=calorie_adjustments,
            exercise_calories=exercise_calories,
            exercise_duration_minutes=exercise_duration_minutes,
        )

        # mfp-api 0.1.0 does not expose the current session publicly. The package is
        # pinned to a commit, so this isolated access lets us persist rotated refresh
        # tokens without storing the user's MFP password in Home Assistant.
        refresh_token = client._session.user_token.refresh_token  # noqa: SLF001
        return data, refresh_token

    async def _async_update_data(self) -> MyFitnessPalData:
        target_date = dt_util.now().date()

        try:
            data, refresh_token = await self.hass.async_add_executor_job(
                self._fetch, target_date
            )
        except MfpAuthError as err:
            raise ConfigEntryAuthFailed("MyFitnessPal authentication failed") from err
        except MfpApiError as err:
            if err.response.status_code == 401:
                raise ConfigEntryAuthFailed(
                    "MyFitnessPal rejected the authentication token"
                ) from err
            raise UpdateFailed(f"MyFitnessPal API error: {err}") from err
        except httpx.HTTPError as err:
            raise UpdateFailed(f"Could not connect to MyFitnessPal: {err}") from err

        if refresh_token and refresh_token != self.entry.data.get(CONF_REFRESH_TOKEN):
            new_data = {**self.entry.data, CONF_REFRESH_TOKEN: refresh_token}
            self.hass.config_entries.async_update_entry(self.entry, data=new_data)

        return data

    def close(self) -> None:
        """Close HTTP clients."""
        if self._client is not None:
            self._client.close()

    @property
    def account_name(self) -> str:
        """Return configured account name."""
        return self.entry.data.get(CONF_USERNAME, self.entry.title)

    @property
    def domain_user_id(self) -> str:
        """Return the MFP domain user ID."""
        return self.entry.data[CONF_DOMAIN_USER_ID]
