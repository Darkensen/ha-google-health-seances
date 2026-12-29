"""Fixtures: a loaded Google Health entry with a fake API answering made-up JSON."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google_health_api.api import DataPointSubApi
from google_health_api.model import EXERCISE
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant.common import MockConfigEntry


@pytest.fixture
def pages():
    """Raw API pages, to be filled by the tests."""
    return [{"dataPoints": []}]


@pytest.fixture
def session(pages):
    """Fake HTTP session serving the pages in order."""

    async def get(url, params=None):
        index = int((params or {}).get("pageToken", 0))
        return SimpleNamespace(json=AsyncMock(return_value=pages[index]))

    return SimpleNamespace(get=AsyncMock(side_effect=get))


@pytest.fixture
def google_health(hass, session):
    """Loaded Google Health entry."""
    entry = MockConfigEntry(domain="google_health")
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    api = SimpleNamespace(exercise=DataPointSubApi(session, EXERCISE))
    entry.runtime_data = SimpleNamespace(activity_coordinator=SimpleNamespace(api=api))
    return entry
