"""Behavior contracts for auth responses; upstream integrations are isolated, schemas are real."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from allauth.core.exceptions import ImmediateHttpResponse
from auth.api import continue_signup_to_provider
from auth.api.validators import ProviderContinueSignupValidator
from auth.serializers import AuthConfigSerializer, AuthSocialSignupError
from django.http import HttpResponse, HttpResponseRedirect, HttpResponseServerError
from pydantic import ValidationError


@pytest.fixture
def assert_response(request):
    def check(response, expected_status, expected_json):
        actual = {"status": response.status_code, "json": response.json()}
        assert actual == {"status": expected_status, "json": expected_json}
        snapshot = os.environ.get("COURSE_RESPONSE_SNAPSHOT")
        if snapshot:
            with Path(snapshot).open("a") as out:
                out.write(
                    json.dumps({"case": request.node.name, **actual}, sort_keys=True)
                    + "\n"
                )

    return check


@pytest.fixture
def pending_signup():
    sociallogin = SimpleNamespace(state={"data": {}})
    with (
        patch("auth.api.session_store", return_value=SimpleNamespace()),
        patch("auth.api.flows.signup.get_pending_signup", return_value=sociallogin),
        patch("auth.api.clear_pending_signup"),
    ):
        yield sociallogin


@pytest.mark.parametrize(
    ("providers", "expected"),
    [
        ([], []),
        (
            [{"id": "dummy", "name": "Dummy"}],
            [{"id": "dummy", "name": "Dummy", "clientId": None}],
        ),
        (
            [{"id": "a", "name": "A", "client_id": "public-id"}],
            [{"id": "a", "name": "A", "clientId": "public-id"}],
        ),
        (
            [{"id": "a", "name": "A", "clientId": "camel-id"}],
            [{"id": "a", "name": "A", "clientId": "camel-id"}],
        ),
        (
            [{"id": "z", "name": "Z"}, {"id": "a", "name": "A"}],
            [
                {"id": "z", "name": "Z", "clientId": None},
                {"id": "a", "name": "A", "clientId": None},
            ],
        ),
        (
            [{"id": "a", "name": "A", "client_id": "snake", "clientId": "camel"}],
            [{"id": "a", "name": "A", "clientId": "camel"}],
        ),
        (
            [
                {
                    "id": "a",
                    "name": "A",
                    "client_secret": "never-output",
                    "password": "never-output",
                    "access": "never-output",
                    "internal": True,
                }
            ],
            [{"id": "a", "name": "A", "clientId": None}],
        ),
    ],
    ids=[
        "empty",
        "default-null",
        "snake-case",
        "camel-case",
        "order",
        "alias-priority",
        "no-secrets",
    ],
)
def test_auth_config_exact_http_contract(
    sync_client, assert_response, providers, expected
):
    raw = {
        "socialaccount": {"providers": providers, "secret": "never-output"},
        "password": "never-output",
    }
    with patch(
        "allauth.headless.socialaccount.response.get_config_data", return_value=raw
    ):
        response = sync_client.get("/auth/config")
    assert_response(response, 200, {"data": {"socialaccount": {"providers": expected}}})


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"socialaccount": {}},
        {"socialaccount": None},
        {"socialaccount": {"providers": None}},
        {"socialaccount": {"providers": [{"id": "a"}]}},
        {"socialaccount": {"providers": [{"name": "A"}]}},
        {"socialaccount": {"providers": [{"id": 123, "name": "A"}]}},
        {"socialaccount": {"providers": [{"id": "a", "name": "A", "client_id": []}]}},
    ],
)
def test_auth_config_rejects_invalid_upstream_payload(raw):
    with pytest.raises(ValidationError):
        AuthConfigSerializer.model_validate(raw)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "access=a&refresh=r&username=user",
            {"access": "a", "refresh": "r", "username": "user"},
        ),
        (
            "access=first&access=second&refresh=r&username=user",
            {"access": "first", "refresh": "r", "username": "user"},
        ),
        (
            "access=&access=nonempty&refresh=r&username=user",
            {"access": "nonempty", "refresh": "r", "username": "user"},
        ),
        (
            "access=a%2Bb&refresh=r%2F1&username=A%20B",
            {"access": "a+b", "refresh": "r/1", "username": "A B"},
        ),
        (
            "access=a&refresh=r&username=user&password=never-output&secret=never-output",
            {"access": "a", "refresh": "r", "username": "user"},
        ),
        (
            "access=a&refresh=r&username=user&error=unverified&error_process=login",
            {"access": "a", "refresh": "r", "username": "user"},
        ),
    ],
    ids=[
        "token",
        "first-duplicate",
        "blank-dropped",
        "decoding",
        "token-whitelist",
        "access-priority",
    ],
)
def test_continue_signup_token_exact_http_contract(
    sync_client, pending_signup, assert_response, query, expected
):
    with patch(
        "auth.api.process_signup",
        return_value=HttpResponseRedirect("/callback?" + query),
    ):
        response = sync_client.post(
            "/auth/provider/continue_signup", json={"socialSessionKey": "session"}
        )
    assert_response(response, 200, expected)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "error=unverified&error_process=login",
            {
                "error": "unverified",
                "errorProcess": "login",
                "socialSessionKey": None,
                "email": None,
            },
        ),
        (
            "error=missing_terms_acceptance&error_process=login&socialSessionKey=s",
            {
                "error": "missing_terms_acceptance",
                "errorProcess": "login",
                "socialSessionKey": "s",
                "email": None,
            },
        ),
        (
            "error=unverified&errorProcess=login&email=a%40example.com",
            {
                "error": "unverified",
                "errorProcess": "login",
                "socialSessionKey": None,
                "email": "a@example.com",
            },
        ),
        (
            "error=unverified&error_process=login&social_session_key=snake",
            {
                "error": "unverified",
                "errorProcess": "login",
                "socialSessionKey": "snake",
                "email": None,
            },
        ),
        (
            "error=first&error=second&error_process=login&email=",
            {
                "error": "first",
                "errorProcess": "login",
                "socialSessionKey": None,
                "email": None,
            },
        ),
        (
            "error=unverified&error_process=login&refresh=never-output&password=never-output",
            {
                "error": "unverified",
                "errorProcess": "login",
                "socialSessionKey": None,
                "email": None,
            },
        ),
    ],
    ids=[
        "error-null",
        "session-camel",
        "error-camel",
        "session-snake",
        "error-first-blank",
        "error-whitelist",
    ],
)
def test_continue_signup_error_exact_http_contract(
    sync_client, pending_signup, assert_response, query, expected
):
    with patch(
        "auth.api.process_signup",
        return_value=HttpResponseRedirect("/callback?" + query),
    ):
        response = sync_client.post(
            "/auth/provider/continue_signup", json={"socialSessionKey": "session"}
        )
    assert_response(response, 200, expected)


def test_continue_signup_immediate_redirect(
    sync_client, pending_signup, assert_response
):
    exception = ImmediateHttpResponse(
        HttpResponseRedirect("/callback?error=unverified&error_process=login")
    )
    with patch("auth.api.process_signup", side_effect=exception):
        response = sync_client.post(
            "/auth/provider/continue_signup", json={"socialSessionKey": "session"}
        )
    assert_response(
        response,
        200,
        {
            "error": "unverified",
            "errorProcess": "login",
            "socialSessionKey": None,
            "email": None,
        },
    )


@pytest.mark.parametrize(
    "query",
    [
        "",
        "access=a",
        "access=&refresh=r&username=user",
        "error=unverified",
        "access=a&error=unverified&error_process=login",
    ],
)
def test_continue_signup_invalid_response_is_not_silently_accepted(
    pending_signup, query
):
    request = SimpleNamespace()
    form = ProviderContinueSignupValidator(social_session_key="session")
    with (
        patch(
            "auth.api.process_signup",
            return_value=HttpResponseRedirect("/callback?" + query),
        ),
        pytest.raises(ValidationError),
    ):
        continue_signup_to_provider.__wrapped__(request, form)


def test_continue_signup_no_pending_returns_404(
    sync_client, pending_signup, assert_response
):
    with patch("auth.api.flows.signup.get_pending_signup", return_value=None):
        response = sync_client.post(
            "/auth/provider/continue_signup", json={"socialSessionKey": "session"}
        )
    assert_response(
        response,
        404,
        {
            "error": {
                "code": "not-found",
                "detail": "not-found-error",
                "msg": "No pending social login found",
            }
        },
    )


def test_continue_signup_server_error_returns_424(
    sync_client, pending_signup, assert_response
):
    with patch("auth.api.process_signup", return_value=HttpResponseServerError()):
        response = sync_client.post(
            "/auth/provider/continue_signup", json={"socialSessionKey": "session"}
        )
    assert_response(
        response,
        424,
        {
            "error": {
                "code": "failed-dependency",
                "detail": "failed-dependency",
                "msg": "Unexpected user state, probably an attempt to login to an existing user account using an untrusted email from provider",
            }
        },
    )


def test_continue_signup_unexpected_response_still_raises(pending_signup):
    response = HttpResponse("unexpected")
    with (
        patch("auth.api.process_signup", return_value=response),
        pytest.raises(ValueError) as exc,
    ):
        continue_signup_to_provider.__wrapped__(
            SimpleNamespace(),
            ProviderContinueSignupValidator(social_session_key="session"),
        )
    assert exc.value.args == (response,)


def test_signup_error_exact_fields_from_object():
    value = SimpleNamespace(
        error="unverified",
        error_process="login",
        email="a@example.com",
        password="never-output",
    )
    assert AuthSocialSignupError.model_validate(value).model_dump(by_alias=True) == {
        "error": "unverified",
        "errorProcess": "login",
        "socialSessionKey": None,
        "email": "a@example.com",
    }


@pytest.mark.parametrize(
    ("terms", "privacy", "accepted"),
    [
        (False, False, False),
        (True, False, False),
        (False, True, False),
        (True, True, True),
    ],
)
def test_continue_signup_preserves_terms_and_session_side_effects(
    pending_signup, terms, privacy, accepted
):
    request = SimpleNamespace()
    form = ProviderContinueSignupValidator(
        social_session_key="session",
        accept_terms_of_service=terms,
        accept_privacy_policy=privacy,
    )
    response = HttpResponseRedirect("/callback?error=unverified&error_process=login")
    with (
        patch("auth.api.process_signup", return_value=response) as process,
        patch("auth.api.clear_pending_signup") as clear,
        patch("auth.api.session_store", return_value="stored-session") as store,
    ):
        result = continue_signup_to_provider.__wrapped__(request, form)
    assert result.error == "unverified"
    assert pending_signup.state["data"] == {"accepted_terms": accepted}
    assert request.session == "stored-session"
    store.assert_called_once_with("session")
    clear.assert_called_once_with(request)
    process.assert_called_once_with(request, pending_signup)
