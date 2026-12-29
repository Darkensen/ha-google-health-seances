"""Tests with made-up sessions."""

from datetime import timedelta

from google_health_api.exceptions import HealthApiForbiddenException
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

DOMAIN = "google_health_seances"


def point(kind, name, days_ago, minutes=30, end=True, zones=None, **metrics):
    """Build a raw data point."""
    start = dt_util.utcnow() - timedelta(days=days_ago)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    interval = {"startTime": start.strftime(fmt), "startUtcOffset": "3600s"}
    if end:
        interval["endTime"] = (start + timedelta(minutes=minutes)).strftime(fmt)
    if zones is not None:
        metrics["heartRateZoneDurations"] = zones
    return {
        "name": f"users/me/dataTypes/exercise/dataPoints/{kind}{days_ago}",
        "exercise": {
            "interval": interval,
            "exerciseType": kind,
            "displayName": name,
            "metricsSummary": metrics,
        },
    }


async def setup(hass):
    """Set up our entry."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def value(hass, entry, key):
    """Return the state of a sensor."""
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{key}"
    )
    return hass.states.get(entity_id)


async def test_sessions(hass, google_health, pages, session):
    """Sort, paginate, skip unfinished sessions, add up the week."""
    pages[:] = [
        {
            "dataPoints": [
                point("TABLE_TENNIS", "Ping", 3, 60, zones={"vigorousTime": "360s"}),
                point("BIKING", "En cours", 0.01, end=False),
                point("WALKING", "Marche", 12, 20),
            ],
            "nextPageToken": "1",
        },
        {
            "dataPoints": [
                point(
                    "BIKING",
                    "Vélo",
                    1,
                    25,
                    zones={
                        "moderateTime": "1200s",
                        "vigorousTime": "240s",
                        "peakTime": "60s",
                    },
                    averageHeartRateBeatsPerMinute="120",
                    distanceMillimeters=5000000,
                    averageSpeedMillimetersPerSecond=2500,
                    caloriesKcal=200,
                )
            ]
        },
    ]
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert value(hass, entry, "last_sport").state == "Vélo"
    expected = {
        "last_duration": 25,
        "last_average_heart_rate": 120,
        "last_distance": 5,
        "last_average_speed": 9,
        "last_calories": 200,
        "last_light": 0,
        "last_moderate": 20,
        "last_vigorous": 4,
        "last_peak": 1,
        "week_count": 2,
        "week_intense": 11,
        "week_table_tennis": 60,
        "week_cycling": 25,
    }
    for key, number in expected.items():
        assert float(value(hass, entry, key).state) == number, key
    assert [
        s["sport"] for s in value(hass, entry, "week_count").attributes["sessions"]
    ] == [
        "Vélo",
        "Ping",
        "Marche",
    ]
    assert session.get.call_args_list[0].kwargs["params"]["pageSize"] == 25


async def test_empty(hass, google_health):
    """No session at all."""
    entry = await setup(hass)
    assert value(hass, entry, "last_sport").state == "unknown"
    assert value(hass, entry, "week_count").state == "0"


async def test_missing_metrics(hass, google_health, pages):
    """A session without heart rate or distance."""
    pages[:] = [{"dataPoints": [point("YOGA", "Yoga", 1)]}]
    entry = await setup(hass)
    for key in ("last_average_heart_rate", "last_distance", "last_vigorous"):
        assert value(hass, entry, key).state == "unknown"


async def test_error_then_recovery(hass, google_health, session):
    """An API error makes the sensors unavailable, without re-authentication."""
    entry = await setup(hass)
    normal = session.get.side_effect
    session.get.side_effect = HealthApiForbiddenException("no")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, entry, "week_count").state == "unavailable"
    assert not hass.config_entries.flow.async_progress()
    session.get.side_effect = normal
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=40))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, entry, "week_count").state == "0"


async def test_source_not_loaded(hass, google_health):
    """Retry later when Google Health is not ready."""
    google_health.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_flow_and_unload(hass, google_health):
    """Create the entry from the UI, then unload it."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)


async def test_flow_without_source(hass):
    """Refuse when Google Health is missing."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["reason"] == "google_health_not_loaded"


async def test_implausible_sessions_and_types(hass, google_health, pages):
    """Leave out false starts and forgotten sessions, match the recorded types."""
    pages[:] = [
        {
            "dataPoints": [
                point("SPINNING", "Faux départ", 0.5, 0.1),
                point("TENNIS", "Tennis", 1, 40),
                point("ELLIPTICAL", "Vélo ellipt.", 2, 30),
                point("TABLE_TENNIS", "Montre oubliée", 4, 3000),
            ]
        }
    ]
    entry = await setup(hass)
    assert value(hass, entry, "last_sport").state == "Tennis"
    assert value(hass, entry, "week_count").state == "2"
    assert float(value(hass, entry, "week_table_tennis").state) == 40
    assert float(value(hass, entry, "week_cycling").state) == 30
