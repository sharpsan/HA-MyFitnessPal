"""Tests for the module that fronts the mfp-api library.

All data is invented and nothing reaches the network: every request is
answered by httpx.MockTransport.
"""

import base64
import datetime
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import jwt
import mfp_api
from mfp_api.auth import CLIENT_ID, IDENTITY_BASE_URL
import pytest

from custom_components.myfitnesspal import client as client_module
from custom_components.myfitnesspal.client import (
    Client,
    MfpBadReply,
    MfpError,
    MfpRejected,
    MfpThrottled,
    MfpUnavailable,
    login,
)

DAY = datetime.date(2030, 1, 15)
STORED = "stored-refresh-token"
ROTATED = "rotated-refresh-token"
SECRET = "SECRET-TOKEN-abc123"
BODY_SECRET = "SECRET-BODY-xyz789"
IDENTITY_HOST = httpx.URL(IDENTITY_BASE_URL).host


class Server:
    """A fake MyFitnessPal that records requests and answers by route."""

    def __init__(self, **routes):
        self.requests: list[httpx.Request] = []
        self.refresh_status = 200
        self.refresh_body = None
        self.routes = routes

    def data_requests(self):
        return [r for r in self.requests if r.url.host != IDENTITY_HOST]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == IDENTITY_HOST:
            if b"client_credentials" in request.content:
                return httpx.Response(
                    200, json={"access_token": "client-token", "expires_in": 3600}
                )
            if self.refresh_status != 200:
                return httpx.Response(
                    self.refresh_status, text=self.refresh_body or BODY_SECRET
                )
            return httpx.Response(
                200,
                json={
                    "access_token": "access-token",
                    "refresh_token": ROTATED,
                    "expires_in": 3600,
                },
            )
        route = self.routes[request.url.path]
        if isinstance(route, Exception):
            raise route
        if callable(route):
            return route(request)
        return route


def make(server: Server) -> Client:
    transport = httpx.MockTransport(server)
    return Client(
        STORED,
        "example-user",
        http=httpx.Client(transport=transport),
        auth_http=httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL),
    )


def json_reply(body, status=200, headers=None):
    return httpx.Response(status, json=body, headers=headers)


DIARY = "/v2/diary"
GOALS = "/v2/nutrient-goals"
WATER = "/food/water"


def read_diary(c):
    return c.diary(DAY)


def read_goals(c):
    return c.goals()


def read_water(c):
    return c.water_ml(DAY)


READS = {"diary": (DIARY, read_diary), "goals": (GOALS, read_goals), "water": (WATER, read_water)}


# diary ------------------------------------------------------------------------


def test_diary_splits_entries_and_ignores_unknown_types():
    food = {"type": "food_entry", "id": "f1", "meal_name": "Test breakfast"}
    exercise = {"type": "exercise_entry", "id": "e1", "duration": 600}
    server = Server(
        **{
            DIARY: json_reply(
                {
                    "items": [
                        food,
                        {"type": "weigh_in", "id": "w1"},
                        exercise,
                        "not a dict",
                        None,
                        {"id": "no-type"},
                        {"type": "food_entry", "id": "f2"},
                    ]
                }
            )
        }
    )
    c = make(server)
    foods, exercises = c.diary(DAY)
    c.close()
    assert [f["id"] for f in foods] == ["f1", "f2"]
    assert exercises == [exercise]


def test_diary_makes_one_request_with_the_expected_params():
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    c.diary(DAY)
    c.close()

    (request,) = server.data_requests()
    assert request.method == "GET"
    assert request.url.host == "api.myfitnesspal.com"
    assert request.url.path == "/v2/diary"
    params = request.url.params
    assert params["entry_date"] == "2030-01-15"
    assert params["types"] == "food_entry,exercise_entry"
    assert params.get_list("fields[]") == [
        "food",
        "nutritional_contents",
        "serving_size",
        "meal_name",
        "servings",
        "exercise",
        "duration",
        "energy",
        "sets",
        "reps_per_set",
        "weight_per_set",
    ]


@pytest.mark.parametrize(
    "response",
    [
        json_reply({}),
        json_reply({"items": None}),
        json_reply({"items": {"a": 1}}),
        json_reply([]),
        json_reply("text"),
        httpx.Response(200, text="<html>Sign in</html>"),
    ],
)
def test_diary_bad_shapes(response):
    c = make(Server(**{DIARY: response}))
    with pytest.raises(MfpBadReply):
        c.diary(DAY)
    c.close()


# goals ------------------------------------------------------------------------


def test_goals_returns_first_record():
    server = Server(
        **{GOALS: json_reply({"items": [{"default_goal": {"energy": 2000}}, {"x": 1}]})}
    )
    c = make(server)
    assert c.goals() == {"default_goal": {"energy": 2000}}
    c.close()
    (request,) = server.data_requests()
    assert request.url.path == "/v2/nutrient-goals"


@pytest.mark.parametrize(
    "response",
    [
        json_reply({"items": []}),
        json_reply({}),
        json_reply({"items": None}),
        json_reply({"items": "abc"}),
        json_reply({"items": [1]}),
        json_reply({"items": [None]}),
        json_reply([{"a": 1}]),
        httpx.Response(200, text="not json"),
    ],
)
def test_goals_bad_shapes(response):
    c = make(Server(**{GOALS: response}))
    with pytest.raises(MfpBadReply):
        c.goals()
    c.close()


# water ------------------------------------------------------------------------


def test_water_value_and_request():
    server = Server(**{WATER: json_reply({"item": {"milliliters": 750}})})
    c = make(server)
    value = c.water_ml(DAY)
    c.close()
    assert value == 750.0
    assert isinstance(value, float)
    (request,) = server.data_requests()
    assert request.url.host == "www.myfitnesspal.com"
    assert request.url.params["date"] == "2030-01-15"


@pytest.mark.parametrize(
    "body",
    [{"item": {"milliliters": None}}, {"item": {}}, {"item": None}, {}],
)
def test_water_missing_is_none(body):
    c = make(Server(**{WATER: json_reply(body)}))
    assert c.water_ml(DAY) is None
    c.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>Sign in</html>"),
        json_reply({"item": {"milliliters": "lots"}}),
        json_reply({"item": {"milliliters": True}}),
        json_reply({"item": "abc"}),
        json_reply([1]),
    ],
)
def test_water_bad_replies(response):
    c = make(Server(**{WATER: response}))
    with pytest.raises(MfpBadReply):
        c.water_ml(DAY)
    c.close()


# HTTP statuses ----------------------------------------------------------------


@pytest.mark.parametrize("read", sorted(READS))
@pytest.mark.parametrize(
    ("status", "headers", "expected", "retry_after"),
    [
        (429, {"Retry-After": "30"}, MfpThrottled, 30.0),
        (429, {}, MfpThrottled, None),
        (429, {"Retry-After": "Wed, 21 Oct 2037 07:28:00 GMT"}, MfpThrottled, None),
        (429, {"Retry-After": "inf"}, MfpThrottled, None),
        (429, {"Retry-After": "nan"}, MfpThrottled, None),
        (429, {"Retry-After": "-5"}, MfpThrottled, None),
        (429, {"Retry-After": "0"}, MfpThrottled, 0.0),
        (403, {}, MfpThrottled, None),
        (500, {}, MfpUnavailable, None),
        (503, {}, MfpUnavailable, None),
        (404, {}, MfpBadReply, None),
        (400, {}, MfpBadReply, None),
        (401, {}, MfpRejected, None),
    ],
)
def test_http_status_classes(read, status, headers, expected, retry_after):
    path, call = READS[read]
    response = httpx.Response(status, text=BODY_SECRET, headers=headers)
    c = make(Server(**{path: response}))
    with pytest.raises(expected) as err:
        call(c)
    c.close()
    assert type(err.value) is expected
    assert err.value.sign_in is False
    if expected is MfpThrottled:
        assert err.value.retry_after == retry_after
    assert BODY_SECRET not in str(err.value)
    assert err.value.__cause__ is None


@pytest.mark.parametrize("read", sorted(READS))
def test_401_is_retried_once_after_a_refresh_then_rejected(read):
    path, call = READS[read]
    server = Server(**{path: httpx.Response(401, text="no")})
    c = make(server)
    with pytest.raises(MfpRejected):
        call(c)
    c.close()
    assert len(server.data_requests()) == 2


@pytest.mark.parametrize("read", sorted(READS))
def test_transport_error_is_unavailable(read):
    path, call = READS[read]
    c = make(Server(**{path: httpx.ConnectTimeout("slow")}))
    with pytest.raises(MfpUnavailable) as err:
        call(c)
    c.close()
    assert err.value.sign_in is False


def test_transport_error_while_refreshing_is_unavailable():
    def boom(request):
        raise httpx.ConnectError("down")

    transport = httpx.MockTransport(boom)
    c = Client(
        STORED,
        "example-user",
        http=httpx.Client(transport=transport),
        auth_http=httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL),
    )
    with pytest.raises(MfpUnavailable):
        c.diary(DAY)
    c.close()


# the library's sign-in errors -------------------------------------------------


@pytest.mark.parametrize(
    ("code", "quoted"),
    [
        ("login_required", True),
        ("interaction_required", True),
        (f"x{SECRET}", False),
        ("a" * 41, False),
    ],
)
def test_an_authorize_error_code_is_named_only_when_it_looks_like_one(
    monkeypatch, code, quoted
):
    def raising(self, path, **kwargs):
        raise mfp_api.MfpAuthError(f"oauth/authorize error: {code} {BODY_SECRET}")

    monkeypatch.setattr(mfp_api.MfpClient, "_api_get", raising)
    c = make(Server())
    with pytest.raises(MfpUnavailable) as err:
        c.diary(DAY)
    c.close()
    assert (code in str(err.value)) is quoted
    assert BODY_SECRET not in str(err.value)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("refresh_token exchange failed: 400 {}", MfpRejected),
        ("refresh_token exchange failed: 401 {}", MfpRejected),
        ("refresh_token exchange failed: 403 {}", MfpThrottled),
        ("refresh_token exchange failed: 429 {}", MfpThrottled),
        ("refresh_token exchange failed: 500 {}", MfpUnavailable),
        ("refresh_token exchange failed: 503 unavailable", MfpUnavailable),
        ("refresh_token exchange failed: 404 gone", MfpUnavailable),
        ("client_credentials token request failed: 429 slow down", MfpThrottled),
        ("client_credentials token request failed: 401 no", MfpUnavailable),
        ("client_credentials token request failed: 502 bad gateway", MfpUnavailable),
        ("authorization_code token exchange failed: 400 bad", MfpUnavailable),
        ("authorization_code token exchange failed: 429 slow", MfpThrottled),
        ("authorization_code token exchange failed: 500 oops", MfpUnavailable),
        ("clientKeys request failed: 403 no", MfpThrottled),
        ("clientKeys request failed: 503 down", MfpUnavailable),
        ("GET /users/{id} failed: 401 no", MfpUnavailable),
        ("GET /users/{id} failed: 429 slow", MfpThrottled),
        ("GET /users/{id} failed: 500 down", MfpUnavailable),
        ("oauth/authorize did not redirect (status 401): page", MfpRejected),
        ("oauth/authorize did not redirect (status 400): page", MfpUnavailable),
        ("oauth/authorize did not redirect (status 429): page", MfpThrottled),
        ("oauth/authorize did not redirect (status 403): page", MfpThrottled),
        ("oauth/authorize did not redirect (status 503): page", MfpUnavailable),
        ("oauth/authorize did not redirect (status 200): page", MfpUnavailable),
        ("oauth/authorize error: access_denied bad credentials", MfpRejected),
        ("oauth/authorize error: invalid_grant bad credentials", MfpRejected),
        ("oauth/authorize error: unknown ", MfpUnavailable),
        ("oauth/authorize error: invalid_request malformed", MfpUnavailable),
        ("oauth/authorize error: invalid_client no", MfpUnavailable),
        ("oauth/authorize error: temporarily_unavailable try later", MfpUnavailable),
        ("oauth/authorize error: server_error oops", MfpUnavailable),
        ("session has no refresh_token", MfpRejected),
        ("No 'sig' signing key found for client_id in /clientKeys: {}", MfpUnavailable),
        ("could not decode token to find user id: bad", MfpUnavailable),
        ("no user id claim found in token: {}", MfpUnavailable),
        ("no MFP domain account link found in user record: {}", MfpUnavailable),
        ("something nobody planned for", MfpUnavailable),
        ("", MfpUnavailable),
    ],
)
def test_auth_error_forms(monkeypatch, message, expected):
    text = f"{message} {SECRET} {BODY_SECRET}"

    def raising(self, path, **kwargs):
        raise mfp_api.MfpAuthError(text)

    monkeypatch.setattr(mfp_api.MfpClient, "_api_get", raising)
    c = make(Server())
    with pytest.raises(MfpError) as err:
        c.diary(DAY)
    c.close()
    assert type(err.value) is expected
    assert err.value.sign_in is True
    assert SECRET not in str(err.value)
    assert BODY_SECRET not in str(err.value)
    assert err.value.__cause__ is None


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, MfpRejected),
        (401, MfpRejected),
        (429, MfpThrottled),
        (503, MfpUnavailable),
        (404, MfpUnavailable),
    ],
)
def test_refresh_failure_through_the_real_library(status, expected):
    server = Server(**{DIARY: json_reply({"items": []})})
    server.refresh_status = status
    server.refresh_body = f"{SECRET} {BODY_SECRET}"
    c = make(server)
    with pytest.raises(MfpError) as err:
        c.diary(DAY)
    c.close()
    assert type(err.value) is expected
    assert err.value.sign_in is True
    assert SECRET not in str(err.value)
    assert BODY_SECRET not in str(err.value)
    assert err.value.__cause__ is None
    assert not server.data_requests()


def test_refresh_reply_without_a_token_is_a_bad_reply():
    server = Server(**{DIARY: json_reply({"items": []})})

    original = server.__call__

    def handler(request):
        if request.url.host == IDENTITY_HOST and b"client_credentials" not in request.content:
            return json_reply({"unexpected": True})
        return original(request)

    transport = httpx.MockTransport(handler)
    c = Client(
        STORED,
        "example-user",
        http=httpx.Client(transport=transport),
        auth_http=httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL),
    )
    with pytest.raises(MfpBadReply):
        c.diary(DAY)
    c.close()


def test_any_2xx_status_is_a_reply():
    c = make(Server(**{DIARY: json_reply({"items": []}, status=299)}))
    assert c.diary(DAY) == ([], [])
    c.close()


# refresh token ----------------------------------------------------------------


def test_refresh_token_reflects_a_refresh():
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    assert c.refresh_token == STORED
    c.diary(DAY)
    assert c.refresh_token == ROTATED
    c.close()


def test_refresh_token_falls_back_to_the_stored_one():
    c = make(Server())
    c._lib._session = SimpleNamespace(user_token=SimpleNamespace(refresh_token=None))
    assert c.refresh_token == STORED
    c.close()


# login ------------------------------------------------------------------------


class SignIn:
    """A fake sign-in server for the whole login flow."""

    def __init__(self):
        key = base64.urlsafe_b64encode(b"k" * 32).decode().rstrip("=")
        self.keys = {
            "_embedded": {
                "clientKeys": [
                    {
                        "clientId": CLIENT_ID,
                        "key": {"alg": "HS256", "kid": "k1", "k": key, "use": "sig"},
                    }
                ]
            }
        }
        self.id_token = jwt.encode({"sub": "uacf-test"}, "s" * 32, algorithm="HS256")
        self.authorize = httpx.Response(
            302, headers={"location": "mfp://identity/callback?code=test-code"}
        )
        self.token_exchange_status = 200
        self.error = None
        self.seen: list[str] = []

    def __call__(self, request):
        path = request.url.path
        self.seen.append(path)
        if self.error is not None:
            raise self.error
        if path == "/oauth/token" and b"client_credentials" in request.content:
            return json_reply({"access_token": "client-token", "expires_in": 3600})
        if path == "/clientKeys":
            return json_reply(self.keys)
        if path == "/oauth/authorize":
            return self.authorize
        if path == "/oauth/token":
            if self.token_exchange_status != 200:
                return httpx.Response(self.token_exchange_status, text=BODY_SECRET)
            return json_reply(
                {
                    "access_token": "user-access",
                    "refresh_token": "login-refresh-token",
                    "id_token": self.id_token,
                    "expires_in": 3600,
                }
            )
        if path == "/users/uacf-test":
            return json_reply(
                {"accountLinks": [{"domain": "MFP", "domainUserId": "example-domain-id"}]}
            )
        return httpx.Response(404)


def sign_in_client(server):
    return httpx.Client(
        transport=httpx.MockTransport(server), base_url=IDENTITY_BASE_URL
    )


def test_login_success_closes_what_it_opened():
    server = SignIn()
    http = sign_in_client(server)
    assert login("test@example.invalid", "test-password", http=http) == (
        "example-domain-id",
        "login-refresh-token",
    )
    assert http.is_closed


def test_login_refused_credentials_are_rejected():
    server = SignIn()
    server.authorize = httpx.Response(
        302,
        headers={"location": "mfp://identity/callback?error=access_denied&error_description=no"},
    )
    http = sign_in_client(server)
    with pytest.raises(MfpRejected) as err:
        login("test@example.invalid", "wrong", http=http)
    assert "wrong" not in str(err.value)
    assert http.is_closed


def test_login_outage_is_not_a_refusal():
    server = SignIn()
    server.token_exchange_status = 503
    http = sign_in_client(server)
    with pytest.raises(MfpUnavailable) as err:
        login("test@example.invalid", "test-password", http=http)
    assert BODY_SECRET not in str(err.value)
    assert http.is_closed


def test_login_network_error_is_unavailable():
    server = SignIn()
    server.error = httpx.ConnectError("down")
    http = sign_in_client(server)
    with pytest.raises(MfpUnavailable):
        login("test@example.invalid", "test-password", http=http)
    assert http.is_closed


def test_login_throttled():
    server = SignIn()
    server.authorize = httpx.Response(429, text="slow")
    http = sign_in_client(server)
    with pytest.raises(MfpThrottled):
        login("test@example.invalid", "test-password", http=http)


# close ------------------------------------------------------------------------


def test_close_is_idempotent_and_closes_both_clients():
    transport = httpx.MockTransport(Server())
    http = httpx.Client(transport=transport)
    auth_http = httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL)
    c = Client(STORED, "example-user", http=http, auth_http=auth_http)
    assert not http.is_closed
    assert not auth_http.is_closed
    c.close()
    c.close()
    assert http.is_closed
    assert auth_http.is_closed


def test_close_closes_each_client_once_and_swallows_their_errors():
    http = MagicMock()
    auth_http = MagicMock()
    http.close.side_effect = RuntimeError("already gone")
    c = Client(STORED, "example-user", http=http, auth_http=auth_http)
    auth = MagicMock()
    c._auth = auth
    c.close()
    c.close()
    assert http.close.call_count == 1
    assert auth.close.call_count == 1


def test_failed_construction_closes_what_was_opened():
    transport = httpx.MockTransport(Server())
    http = httpx.Client(transport=transport)
    auth_http = httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL)

    def broken(*args, **kwargs):
        raise RuntimeError("construction failed")

    with (
        patch.object(client_module, "MfpClient", broken),
        pytest.raises(MfpBadReply),
    ):
        Client(STORED, "example-user", http=http, auth_http=auth_http)
    assert http.is_closed
    assert auth_http.is_closed


def test_failed_auth_construction_closes_the_given_clients():
    transport = httpx.MockTransport(Server())
    http = httpx.Client(transport=transport)
    auth_http = httpx.Client(transport=transport, base_url=IDENTITY_BASE_URL)

    def broken(*args, **kwargs):
        raise RuntimeError("auth failed")

    with (
        patch.object(client_module, "MfpAuth", broken),
        pytest.raises(MfpBadReply),
    ):
        Client(STORED, "example-user", http=http, auth_http=auth_http)
    assert http.is_closed
    assert auth_http.is_closed


# no secrets in errors ---------------------------------------------------------


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_no_token_or_body_in_error_text(status):
    body = f"{SECRET} {BODY_SECRET}"
    server = Server(
        **{
            DIARY: httpx.Response(status, text=body),
            WATER: httpx.Response(status, text=body),
        }
    )
    c = make(server)
    for call in (read_diary, read_water):
        with pytest.raises(MfpError) as err:
            call(c)
        assert SECRET not in str(err.value)
        assert BODY_SECRET not in str(err.value)
        assert SECRET not in repr(err.value)
    c.close()


# source scans -----------------------------------------------------------------

SOURCE = Path(client_module.__file__).read_text(encoding="utf-8")


def test_library_still_has_the_private_read_this_module_relies_on():
    assert hasattr(mfp_api.MfpClient, "_api_get")
    assert hasattr(mfp_api.MfpClient, "get_water")


@pytest.mark.parametrize(
    "name",
    [
        "add_food_entry",
        "delete_diary_entry",
        "set_measurement",
        "delete_measurement",
        "create_catalog_exercise",
        "delete_catalog_exercise",
        "log_exercise",
        "delete_exercise_entry",
        "set_goals",
        "set_water",
        "_api_post",
        "_api_delete",
        "get_report",
    ],
)
def test_source_never_mentions_a_write_or_report_method(name):
    assert name not in SOURCE


def test_source_has_no_home_assistant_import():
    assert "homeassistant" not in SOURCE


def test_client_does_not_expose_the_library_client():
    c = make(Server())
    public = [name for name in dir(c) if not name.startswith("_")]
    assert sorted(public) == [
        "close",
        "diary",
        "goals",
        "refresh_token",
        "signed_in",
        "water_ml",
    ]
    for name in public:
        value = getattr(type(c), name)
        assert not isinstance(value, mfp_api.MfpClient)
    c.close()


def test_a_new_client_is_not_signed_in_until_a_read_signs_it_in():
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    assert c.signed_in is False
    c.diary(DAY)
    assert c.signed_in is True
    c.close()


def test_a_client_whose_access_token_has_expired_is_not_signed_in():
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    c.diary(DAY)
    assert c.signed_in is True
    c._lib._session.user_token.expires_at = time.time() - 1
    assert c.signed_in is False
    c.close()


def test_a_sign_in_about_to_run_out_counts_as_run_out():
    """The library renews half a minute early, so that is when it is asked."""
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    c.diary(DAY)
    c._lib._session.user_token.expires_at = time.time() + 20
    assert c.signed_in is False
    c._lib._session.user_token.expires_at = time.time() + 60
    assert c.signed_in is True
    c.close()


@pytest.mark.parametrize("session", [None, object()])
def test_a_client_without_a_usable_session_is_not_signed_in(session):
    c = make(Server())
    c._lib._session = session
    assert c.signed_in is False
    c.close()


def test_a_second_read_on_the_same_client_is_one_request_in_all():
    server = Server(**{DIARY: json_reply({"items": []})})
    c = make(server)
    c.diary(DAY)
    first = len(server.requests)
    c.diary(DAY)
    c.close()
    # The first read also signs in (two token requests); later reads do not.
    assert first == 3
    assert len(server.requests) == first + 1


@pytest.mark.parametrize("error", [NotImplementedError("x"), RuntimeError(SECRET), OSError("x")])
def test_an_unplanned_library_error_is_a_bad_reply_without_its_text(error):
    def boom(request):
        raise error

    server = Server(**{DIARY: boom})
    c = make(server)
    with pytest.raises(MfpBadReply) as caught:
        c.diary(DAY)
    c.close()
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None
