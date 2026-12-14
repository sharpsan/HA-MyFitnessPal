"""A small, read-only door to the mfp-api library.

Every request to MyFitnessPal goes through this module, and every failure
leaves it as one of the MfpError classes below. Nothing here includes a token,
a password or a response body in an error message.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import datetime
import math
import re
import time
from typing import Any

import httpx
from mfp_api import MfpApiError, MfpAuth, MfpAuthError, MfpClient, MfpSession, TokenInfo

_FOOD_FIELDS = ("food", "nutritional_contents", "serving_size", "meal_name", "servings")
_EXERCISE_FIELDS = (
    "exercise",
    "duration",
    "energy",
    "sets",
    "reps_per_set",
    "weight_per_set",
)
_DIARY_FIELDS = list(dict.fromkeys(_FOOD_FIELDS + _EXERCISE_FIELDS))

_FAILED_RE = re.compile(
    r"^(client_credentials token request|clientKeys request"
    r"|authorization_code token exchange|refresh_token exchange"
    r"|GET /users/\{id\}) failed: (\d{3})(?!\d)"
)
_NO_REDIRECT_RE = re.compile(r"^oauth/authorize did not redirect \(status (\d{3})\)")
_AUTHORIZE_ERROR_RE = re.compile(r"^oauth/authorize error: (\S+)")
# The only codes read as "the sign-in server said no to these credentials".
_AUTHORIZE_REFUSED = frozenset({"access_denied", "invalid_grant"})
# An error code is quoted in a message only when it looks like one.
_CODE_RE = re.compile(r"^[a-z_]{1,40}$")


class MfpError(Exception):
    """Base class for everything this module raises."""

    # True when the failure came from signing in or renewing the token, so
    # the next read would only run into it again.
    sign_in = False


class MfpRejected(MfpError):
    """The account refused us: the credentials or the refresh token."""


class MfpThrottled(MfpError):
    """MyFitnessPal asked us to slow down (HTTP 429 or 403)."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class MfpUnavailable(MfpError):
    """A network error, a timeout, a server error, or something unclear."""


class MfpBadReply(MfpError):
    """A reply with the wrong shape, or any other client error."""


def _retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _from_status(status: int, retry_header: str | None) -> MfpError:
    """Map the status of a data reply to an error."""
    if status in (429, 403):
        return MfpThrottled(
            f"MyFitnessPal throttled the request (status {status})",
            _retry_after(retry_header),
        )
    if status >= 500:
        return MfpUnavailable(f"MyFitnessPal server error (status {status})")
    if status == 401:
        return MfpRejected("MyFitnessPal rejected the credentials (status 401)")
    return MfpBadReply(f"MyFitnessPal refused the request (status {status})")


def _from_auth_error(err: MfpAuthError) -> MfpError:
    """Map a library sign-in error, which carries its status only in text.

    Anything unclear is "unavailable": a wrong "rejected" would stop polling
    until the user signs in again.
    """
    text = str(err)

    if match := _FAILED_RE.match(text):
        operation, status = match.group(1), int(match.group(2))
        if status in (429, 403):
            return MfpThrottled(f"MyFitnessPal throttled {operation} (status {status})")
        if status >= 500:
            return MfpUnavailable(f"MyFitnessPal {operation} failed (status {status})")
        if operation == "refresh_token exchange" and status in (400, 401):
            return MfpRejected(f"MyFitnessPal refused the refresh token (status {status})")
        return MfpUnavailable(f"MyFitnessPal {operation} failed (status {status})")

    if match := _NO_REDIRECT_RE.match(text):
        status = int(match.group(1))
        if status in (429, 403):
            return MfpThrottled(f"MyFitnessPal throttled sign-in (status {status})")
        if status == 401:
            return MfpRejected(f"MyFitnessPal refused the sign-in (status {status})")
        return MfpUnavailable(f"MyFitnessPal sign-in failed (status {status})")

    if match := _AUTHORIZE_ERROR_RE.match(text):
        code = match.group(1)
        if code in _AUTHORIZE_REFUSED:
            return MfpRejected("MyFitnessPal refused the sign-in")
        if _CODE_RE.match(code):
            return MfpUnavailable(f"MyFitnessPal sign-in is unavailable ({code})")
        return MfpUnavailable("MyFitnessPal sign-in is unavailable")

    if text.startswith("session has no refresh_token"):
        return MfpRejected("There is no refresh token to sign in with")

    return MfpUnavailable("MyFitnessPal sign-in could not be completed")


@contextmanager
def _guard() -> Iterator[None]:
    """Turn what the library and httpx raise into MfpError classes."""
    try:
        yield
    except MfpError:
        raise
    except MfpAuthError as err:
        # The library's text embeds the reply body, so do not chain it.
        mapped = _from_auth_error(err)
        mapped.sign_in = True
        raise mapped from None
    except MfpApiError as err:
        raise _from_status(
            err.response.status_code, err.response.headers.get("Retry-After")
        ) from None
    except httpx.HTTPError:
        raise MfpUnavailable("Could not reach MyFitnessPal") from None
    except Exception as err:  # noqa: BLE001
        # Whatever else the library trips over is a reply it could not use.
        # Only the type is kept: the text may quote the reply.
        raise MfpBadReply(
            f"MyFitnessPal sent a reply that could not be used ({type(err).__name__})"
        ) from None


def _check_status(response: httpx.Response) -> None:
    if not 200 <= response.status_code < 300:
        raise _from_status(response.status_code, response.headers.get("Retry-After"))


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        raise MfpBadReply("MyFitnessPal reply was not JSON") from None
    if not isinstance(body, dict):
        raise MfpBadReply("MyFitnessPal reply was not a JSON object")
    return body


def login(
    username: str, password: str, *, http: httpx.Client | None = None
) -> tuple[str, str]:
    """Sign in and return (domain_user_id, refresh_token).

    Blocking. The password is used for this call only.
    """
    auth: MfpAuth | None = None
    try:
        with _guard():
            auth = MfpAuth(http)
            session = auth.login(username, password)
        token = session.user_token.refresh_token
        if not token or not session.domain_user_id:
            raise MfpBadReply("MyFitnessPal sign-in returned no refresh token")
        return session.domain_user_id, token
    finally:
        if auth is not None:
            auth.close()
        elif http is not None:
            http.close()


class Client:
    """Reads one account's diary, goals and water. Blocking; use an executor."""

    def __init__(
        self,
        refresh_token: str,
        domain_user_id: str,
        *,
        http: httpx.Client | None = None,
        auth_http: httpx.Client | None = None,
    ) -> None:
        self._closed = False
        self._stored_token = refresh_token
        self._http = http
        self._auth_http = auth_http
        self._auth: MfpAuth | None = None
        try:
            with _guard():
                if self._http is None:
                    self._http = httpx.Client(timeout=30.0, follow_redirects=True)
                self._auth = MfpAuth(auth_http)
                session = MfpSession(
                    user_token=TokenInfo(
                        access_token="",
                        refresh_token=refresh_token,
                        id_token=None,
                        expires_at=0,
                    ),
                    domain_user_id=domain_user_id,
                )
                self._lib = MfpClient(session, self._auth, self._http)
        except BaseException:
            self.close()
            raise

    @property
    def signed_in(self) -> bool:
        """Return whether the sign-in on hand is still good for a request.

        False means the next request has to renew it first.
        """
        try:
            expires_at = self._lib._session.user_token.expires_at  # noqa: SLF001
            # The library renews half a minute early; so does this answer.
            return float(expires_at) - 30 > time.time()
        except (AttributeError, TypeError, ValueError):
            return False

    @property
    def refresh_token(self) -> str:
        """The current refresh token, after any refresh the library did."""
        # The library swaps its session object on refresh and has no public
        # accessor for it.
        token = self._lib._session.user_token.refresh_token  # noqa: SLF001
        return token or self._stored_token

    def _get(self, path: str, params: dict[str, Any]) -> httpx.Response:
        with _guard():
            response = self._lib._api_get(path, params=params)  # noqa: SLF001
        _check_status(response)
        return response

    def diary(self, day: datetime.date) -> tuple[list[dict], list[dict]]:
        """Return (food entries, exercise entries) for a day, in one request."""
        response = self._get(
            "/v2/diary",
            {
                "entry_date": day.isoformat(),
                "types": "food_entry,exercise_entry",
                "fields[]": _DIARY_FIELDS,
            },
        )
        items = _json_object(response).get("items")
        if not isinstance(items, list):
            raise MfpBadReply("MyFitnessPal diary reply had no item list")
        food: list[dict] = []
        exercise: list[dict] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind == "food_entry":
                food.append(item)
            elif kind == "exercise_entry":
                exercise.append(item)
        return food, exercise

    def goals(self) -> dict:
        """Return the first goals record."""
        # The library's own get_goals indexes the reply without checking it.
        response = self._get("/v2/nutrient-goals", {})
        items = _json_object(response).get("items")
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            raise MfpBadReply("MyFitnessPal goals reply had no goals record")
        return items[0]

    def water_ml(self, day: datetime.date) -> float | None:
        """Return the water logged for a day in millilitres, or None."""
        with _guard():
            value = self._lib.get_water(day)
        if value is None:
            return None
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise MfpBadReply("MyFitnessPal water reply was not a number")
        return float(value)

    def close(self) -> None:
        """Close what this client opened. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        for closable in (self._http, self._auth or self._auth_http):
            if closable is None:
                continue
            try:
                closable.close()
            except Exception:  # noqa: BLE001, S110
                pass
