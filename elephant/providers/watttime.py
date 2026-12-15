"""WattTime provider for carbon intensity data.

This provider returns the WattTime signal index: a 0-100 percentile of the current marginal operating
emissions rate (MOER) relative to the forecast for the next 24 hours (0 = cleanest, 100 = dirtiest).
It is not a carbon intensity in gCO2eq/kWh. We use it because it is free for all regions, while the
MOER values from /v3/historical and /v3/forecast need a subscription outside of CAISO_NORTH.
"""

import logging
import time
from datetime import datetime
from typing import List, Optional

import requests
from fastapi import HTTPException
from requests import HTTPError, RequestException, Response

from elephant.config import ProviderConfig

from .base import CarbonIntensityProvider


logger = logging.getLogger(__name__)

BASE_URL = "https://api.watttime.org"
PROVIDER_NAME = "watttime"
SIGNAL_TYPE = "co2_moer"
# Tokens expire after 30 minutes. We renew a bit earlier so a request never starts with a stale token.
TOKEN_LIFETIME_SECONDS = 25 * 60
# Units we accept from WattTime and the factor applied to the values
UNIT_FACTORS = {
    "percentile": 1.0,
}


class WattTimeProvider(CarbonIntensityProvider):
    """Provider for WattTime marginal carbon intensity data."""

    def __init__(self, config: ProviderConfig):
        self.config = config
        if not config.username or not config.password:
            raise ValueError("username and password are required for WattTimeProvider.")

        self._token: Optional[str] = None
        self._token_time = 0.0

    def _login(self) -> str:
        """Fetch a new bearer token, or return the cached one if it is still valid."""
        if self._token and time.monotonic() - self._token_time < TOKEN_LIFETIME_SECONDS:
            return self._token

        try:
            response = requests.get(
                f"{BASE_URL}/login", auth=(self.config.username, self.config.password), timeout=10.0
            )
            response.raise_for_status()
            self._token = response.json()["token"]
            self._token_time = time.monotonic()
            return self._token

        except (HTTPError, RequestException, KeyError, ValueError) as exc:
            logger.error("WattTime login error: %s", exc)
            raise HTTPException(status_code=503, detail="WattTime login failed") from exc

    def _get(self, path: str, params: dict) -> Response:
        """Perform an authenticated GET request and log in again once if the token was rejected."""
        try:
            for attempt in range(2):
                headers = {"Authorization": f"Bearer {self._login()}"}
                response = requests.get(f"{BASE_URL}{path}", params=params, timeout=10.0, headers=headers)
                if response.status_code == 401 and attempt == 0:
                    self._token = None
                    continue
                response.raise_for_status()
                logger.info("WattTime raw response for %s %s: %s", path, params, response.text)
                return response

        except (HTTPError, RequestException) as exc:
            logger.error("WattTime request error: %s", exc)
            raise HTTPException(status_code=503, detail="WattTime service temporarily unavailable") from exc

        raise HTTPException(status_code=503, detail="WattTime service temporarily unavailable")  # pragma: no cover

    def _parse(self, region: str, payload: dict, estimation: Optional[bool] = None) -> List[dict]:
        """Convert a WattTime response into carbon rows."""
        meta = payload.get("meta", {})
        units = meta.get("units")
        factor = UNIT_FACTORS.get(units)
        if factor is None:
            logger.error("WattTime returned unsupported units '%s'", units)
            raise HTTPException(status_code=503, detail=f"WattTime returned unsupported units '{units}'")

        period = meta.get("data_point_period_seconds") or 300
        resolution = self.config.resolution or f"{int(period) // 60}_minutes"

        rows = []
        for item in payload.get("data", []):
            if item.get("value") is None:
                continue
            rows.append(
                {
                    "region": region,
                    "time": datetime.fromisoformat(item["point_time"].replace("Z", "+00:00")),
                    "carbon_intensity": item["value"] * factor,
                    "provider": PROVIDER_NAME,
                    "resolution": resolution,
                    "estimation": bool(item.get("imputed_data_used")) if estimation is None else estimation,
                }
            )
        return rows

    def get_current(self, region: str) -> List[dict]:
        """Get the current signal index (0-100 percentile) for a region."""
        response = self._get("/v3/signal-index", params={"region": region, "signal_type": SIGNAL_TYPE})
        return self._parse(region, response.json(), estimation=False)

    def get_historical(self, region: str, start_time: datetime = None, end_time: datetime = None) -> List[dict]:
        """The signal index has no history, so this returns the current value and cron builds up the history."""
        del start_time, end_time
        return self.get_current(region)

    def get_future(self, region: str) -> List[dict]:
        """The signal index has no forecast."""
        return []
