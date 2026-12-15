"""Tests for the Electricity Maps Home Assistant provider."""

import pytest
from fastapi import HTTPException

from elephant.config import ProviderConfig
from elephant.providers import electricitymaps_homeassistant
from elephant.providers.electricitymaps_homeassistant import ElectricityMapsHomeAssistantProvider


def _payload(status: str = "ok", data: dict | None = None) -> dict:
    if data is None:
        data = {"datetime": "2023-10-02T08:00:00.000Z", "carbonIntensity": 474, "fossilFuelPercentage": 42.22}
    return {"status": status, "countryCode": "DE", "data": data, "units": {"carbonIntensity": "gCO2eq/kWh"}}


def _provider(monkeypatch, payload: dict, captured: dict | None = None) -> ElectricityMapsHomeAssistantProvider:
    provider = ElectricityMapsHomeAssistantProvider(ProviderConfig(api_token="token"))

    def fake_get(params: dict) -> dict:
        if captured is not None:
            captured["params"] = params
        return payload

    monkeypatch.setattr(provider, "_get", fake_get)
    return provider


def test_requires_token() -> None:
    with pytest.raises(ValueError):
        ElectricityMapsHomeAssistantProvider(ProviderConfig())


def test_current_maps_response(monkeypatch) -> None:
    captured = {}
    provider = _provider(monkeypatch, _payload(), captured)

    rows = provider.get_current("DE")

    assert captured["params"] == {"zone": "DE"}
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == {"region", "time", "carbon_intensity", "provider", "resolution", "estimation"}
    assert row["region"] == "DE"
    assert row["time"].isoformat() == "2023-10-02T08:00:00+00:00"
    assert row["carbon_intensity"] == 474
    assert row["provider"] == "electricitymaps_homeassistant"
    assert row["resolution"] == "hour"
    assert row["estimation"] is True


def test_historical_returns_latest_and_future_is_empty(monkeypatch) -> None:
    provider = _provider(monkeypatch, _payload())

    assert len(provider.get_historical("DE")) == 1
    assert provider.get_future("DE") == []


@pytest.mark.parametrize(
    "payload",
    [
        _payload(status="no-data", data={}),
        _payload(data={"datetime": "2023-10-02T08:00:00.000Z", "carbonIntensity": None, "fossilFuelPercentage": None}),
    ],
)
def test_missing_data_returns_empty(monkeypatch, payload: dict) -> None:
    assert _provider(monkeypatch, payload).get_current("DE") == []


def test_unknown_status_raises_http_exception(monkeypatch) -> None:
    with pytest.raises(HTTPException):
        _provider(monkeypatch, _payload(status="something-else")).get_current("DE")


def test_request_error_raises_http_exception(monkeypatch) -> None:
    provider = ElectricityMapsHomeAssistantProvider(ProviderConfig(api_token="token"))

    def fail(*args, **kwargs):
        raise electricitymaps_homeassistant.RequestException("boom")

    monkeypatch.setattr(electricitymaps_homeassistant.requests, "get", fail)

    with pytest.raises(HTTPException):
        provider.get_current("DE")
