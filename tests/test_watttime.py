"""Tests for the WattTime provider."""

import pytest
from fastapi import HTTPException

from elephant.config import ProviderConfig
from elephant.providers import watttime
from elephant.providers.watttime import WattTimeProvider


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise watttime.HTTPError(f"status {self.status_code}")


def _payload(units: str = "percentile") -> dict:
    return {
        "data": [
            {"point_time": "2024-01-01T00:00:00+00:00", "value": 42.0},
            {"point_time": "2024-01-01T00:05:00+00:00", "value": None},
        ],
        "meta": {"units": units, "data_point_period_seconds": 300, "region": "CAISO_NORTH"},
    }


def _provider() -> WattTimeProvider:
    return WattTimeProvider(ProviderConfig(username="user", password="pass"))


def test_requires_credentials() -> None:
    with pytest.raises(ValueError):
        WattTimeProvider(ProviderConfig(api_token="token"))


def test_current_returns_signal_index(monkeypatch) -> None:
    provider = _provider()
    captured = {}

    def fake_get(path: str, params: dict):
        captured["path"] = path
        captured["params"] = params
        return _FakeResponse(_payload())

    monkeypatch.setattr(provider, "_get", fake_get)

    rows = provider.get_current("CAISO_NORTH")

    assert captured["path"] == "/v3/signal-index"
    assert captured["params"] == {"region": "CAISO_NORTH", "signal_type": "co2_moer"}
    assert len(rows) == 1
    assert rows[0]["carbon_intensity"] == 42.0
    assert rows[0]["resolution"] == "5_minutes"
    assert rows[0]["estimation"] is False
    assert set(rows[0]) == {"region", "time", "carbon_intensity", "provider", "resolution", "estimation"}


def test_historical_returns_current_and_future_is_empty(monkeypatch) -> None:
    provider = _provider()
    monkeypatch.setattr(provider, "_get", lambda path, params: _FakeResponse(_payload()))

    assert provider.get_historical("CAISO_NORTH") == provider.get_current("CAISO_NORTH")
    assert provider.get_future("CAISO_NORTH") == []


def test_unknown_units_raise_http_exception(monkeypatch) -> None:
    provider = _provider()
    monkeypatch.setattr(provider, "_get", lambda path, params: _FakeResponse(_payload("lbs_co2_per_mwh")))

    with pytest.raises(HTTPException):
        provider.get_historical("CAISO_NORTH")


def test_relogin_after_401(monkeypatch) -> None:
    provider = _provider()
    calls = {"login": 0, "data": 0}

    def fake_requests_get(url, **kwargs):
        if url.endswith("/login"):
            calls["login"] += 1
            return _FakeResponse({"token": f"token{calls['login']}"})
        calls["data"] += 1
        if kwargs["headers"]["Authorization"] == "Bearer token1":
            return _FakeResponse({}, status_code=401)
        return _FakeResponse(_payload())

    monkeypatch.setattr(watttime.requests, "get", fake_requests_get)

    rows = provider.get_current("CAISO_NORTH")

    assert calls == {"login": 2, "data": 2}
    assert len(rows) == 1


def test_failed_login_raises_http_exception(monkeypatch) -> None:
    provider = _provider()
    monkeypatch.setattr(watttime.requests, "get", lambda url, **kwargs: _FakeResponse({}, status_code=403))

    with pytest.raises(HTTPException):
        provider.get_current("CAISO_NORTH")
