"""Fixtures: a loaded Google Health entry with a fake API answering made-up JSON."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google_health_api.api import DataPointSubApi
from google_health_api.model import (
    ALTITUDE,
    DAILY_HEART_RATE_VARIABILITY,
    DAILY_HEART_RATE_ZONES,
    DAILY_SLEEP_TEMPERATURE_DERIVATIONS,
    EXERCISE,
    HEART_RATE,
    RESPIRATORY_RATE_SLEEP_SUMMARY,
    SLEEP,
)
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant.common import MockConfigEntry


@pytest.fixture
def pages():
    """Raw API pages, to be filled by the tests."""
    return [{"dataPoints": []}]


@pytest.fixture
def others():
    """Raw data points of the other data types, by the key of the type."""
    return {}


@pytest.fixture
def session(pages, others):
    """Fake HTTP session serving the pages in order."""

    async def get(url, params=None):
        kind = url.split("/dataTypes/")[1].split("/")[0]
        if kind == "exercise":
            answer = pages[int((params or {}).get("pageToken", 0))]
        elif isinstance(points := others.get(kind, []), Exception):
            raise points
        else:
            answer = {"dataPoints": points}
        return SimpleNamespace(json=AsyncMock(return_value=answer))

    return SimpleNamespace(get=AsyncMock(side_effect=get))


@pytest.fixture
def google_health(hass, session):
    """Loaded Google Health entry."""
    entry = MockConfigEntry(domain="google_health")
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    api = SimpleNamespace(
        **{
            name: DataPointSubApi(session, data_type)
            for name, data_type in {
                "altitude": ALTITUDE,
                "exercise": EXERCISE,
                "heart_rate": HEART_RATE,
                "daily_heart_rate_zones": DAILY_HEART_RATE_ZONES,
                "daily_heart_rate_variability": DAILY_HEART_RATE_VARIABILITY,
                "daily_sleep_temperature_derivations": DAILY_SLEEP_TEMPERATURE_DERIVATIONS,
                "respiratory_rate_sleep_summary": RESPIRATORY_RATE_SLEEP_SUMMARY,
                "sleep": SLEEP,
            }.items()
        }
    )
    entry.runtime_data = SimpleNamespace(activity_coordinator=SimpleNamespace(api=api))
    return entry
