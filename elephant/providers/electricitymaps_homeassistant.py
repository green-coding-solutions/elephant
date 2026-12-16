"""Electricity Maps provider for keys issued for Home Assistant.

These keys only work on the `/v5/home-assistant` endpoint and for the one zone
chosen in the Electricity Maps portal. The endpoint returns only the latest
value, so this provider has no history or forecast.
"""

import logging
from datetime import datetime
from typing import List

import requests
from fastapi import HTTPException
from requests import HTTPError, RequestException

from elephant.config import ProviderConfig

from .base import CarbonIntensityProvider


logger = logging.getLogger(__name__)

URL = "https://api.electricitymaps.com/v5/home-assistant"
PROVIDER_NAME = "electricitymaps_homeassistant"
RESOLUTION = "hour"


class ElectricityMapsHomeAssistantProvider(CarbonIntensityProvider):
    """Provider for Electricity Maps Home Assistant API keys."""

    def __init__(self, config: ProviderConfig):
        self.config = config
        self.resolution = config.resolution or RESOLUTION
        if not config.api_token:
            raise ValueError("API token is required for ElectricityMapsHomeAssistantProvider.")

        self.headers = {"auth-token": config.api_token}

    def _get(self, params: dict) -> dict:
        """Perform a GET request with shared error handling."""
        try:
            response = requests.get(URL, params=params, timeout=5.0, headers=self.headers)
            response.raise_for_status()
            return response.json()

        except (HTTPError, RequestException, ValueError) as exc:
            logger.error("ElectricityMaps Home Assistant request error: %s", exc)
            raise HTTPException(
                status_code=503, detail="ElectricityMaps Home Assistant service temporarily unavailable"
            ) from exc

    def get_current(self, region: str) -> List[dict]:
        """Get current carbon intensity for a region."""
        payload = self._get(params={"zone": region})

        status = payload.get("status")
        if status == "no-data":
            logger.warning("ElectricityMaps Home Assistant has no data for zone %s", region)
            return []
        if status != "ok":
            logger.error("ElectricityMaps Home Assistant returned status %r for zone %s", status, region)
            raise HTTPException(status_code=503, detail=f"ElectricityMaps Home Assistant returned status {status!r}")

        data = payload.get("data") or {}
        if data.get("carbonIntensity") is None or not data.get("datetime"):
            logger.warning("ElectricityMaps Home Assistant returned no carbon intensity for zone %s", region)
            return []

        return [
            {
                "region": region,
                "time": datetime.fromisoformat(data["datetime"].replace("Z", "+00:00")),
                "carbon_intensity": data["carbonIntensity"],
                "provider": PROVIDER_NAME,
                "resolution": self.resolution,
                # Grid carbon intensity cannot be measured in real time, so it is always an estimate
                "estimation": True,
            }
        ]

    def get_historical(self, region: str, start_time: datetime = None, end_time: datetime = None) -> List[dict]:
        """Return the latest value, as the endpoint has no history. The time range is ignored."""
        return self.get_current(region)

    def get_future(self, region: str) -> List[dict]:
        """Return nothing, as the endpoint has no forecast."""
        return []
