"""Tests with made-up sessions."""

import json
from datetime import timedelta

from google_health_api.exceptions import HealthApiForbiddenException
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.google_health_seances.diagnostics import (
    async_get_config_entry_diagnostics,
)

DOMAIN = "google_health_seances"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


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


async def setup(hass, options=None):
    """Set up our entry."""
    entry = MockConfigEntry(domain=DOMAIN, options=options or {})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def value(hass, entry, key, platform="sensor"):
    """Return the state of a sensor."""
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{entry.entry_id}_{key}"
    )
    return hass.states.get(entity_id) if entity_id else None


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


GOALS = dict.fromkeys(DAYS, 0) | {"tuesday": 10, "thursday": 8}


async def test_goals(hass, google_health, pages, freezer):
    """Follow the goal over a training day, the next day and a rest day."""
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to("2027-01-07 19:00:00+00:00")  # Thursday
    entry = await setup(hass, GOALS)

    def check(goal, done, remaining, reached, missed):
        assert float(value(hass, entry, "goal_today").state) == goal
        assert float(value(hass, entry, "goal_done_today").state) == done
        assert float(value(hass, entry, "goal_remaining_today").state) == remaining
        for key, state in (
            ("goal_reached_today", reached),
            ("goal_missed_yesterday", missed),
        ):
            assert value(hass, entry, key, "binary_sensor").state == state

    async def go_to(when):
        freezer.move_to(when)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

    check(8, 0, 8, "off", "off")
    # Two sessions add up, the second one in the peak zone.
    pages[:] = [
        {
            "dataPoints": [
                point("SPINNING", "Vélo", 0.1, 20, zones={"vigorousTime": "180s"}),
                point("SPINNING", "Vélo", 0.05, 20, zones={"peakTime": "120s"}),
            ]
        }
    ]
    await go_to("2027-01-07 19:20:00+00:00")
    check(8, 5, 3, "off", "off")
    # Friday, 00:30 in Paris but still Thursday in UTC: rest day, goal missed.
    await go_to("2027-01-07 23:30:00+00:00")
    check(0, 0, 0, "on", "on")
    await go_to("2027-01-09 08:00:00+00:00")
    check(0, 0, 0, "on", "off")


async def test_options_flow(hass, google_health):
    """Entities appear with a goal and go away without."""
    entry = await setup(hass)
    assert value(hass, entry, "goal_today") is None
    for goals, present in ((GOALS, True), (dict.fromkeys(DAYS, 0), False)):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == "form"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], goals
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        assert (value(hass, entry, "goal_today") is not None) is present
        reached = value(hass, entry, "goal_reached_today", "binary_sensor")
        assert (reached is not None) is present
        assert value(hass, entry, "week_count") is not None


async def test_overlapping_sessions(hass, google_health, pages):
    """The last session is the one that finished last, not that started last."""
    ride = point("BIKING", "Vélo", 1, 60)
    short = point("WALKING", "Marche", 1, 15)
    same_end = point("RUNNING", "Course", 1, 30)
    for item, start, end in (
        (ride, "18:00", "19:00"),
        (short, "18:15", "18:30"),
        (same_end, "17:45", "19:00"),
    ):
        day = item["exercise"]["interval"]["startTime"][:10]
        item["exercise"]["interval"] |= {
            "startTime": f"{day}T{start}:00Z",
            "endTime": f"{day}T{end}:00Z",
        }
    pages[:] = [
        {"dataPoints": [short], "nextPageToken": "1"},
        {"dataPoints": [same_end, ride]},
    ]
    entry = await setup(hass)
    assert value(hass, entry, "last_sport").state == "Vélo"
    sessions = value(hass, entry, "week_count").attributes["sessions"]
    assert [item["sport"] for item in sessions] == ["Vélo", "Course", "Marche"]


async def test_details(hass, google_health, pages, others):
    """Elevation, splits and heart rate of the last session, and the diagnostics."""
    ride = point("BIKING", "Vélo", 1, 30, elevationGainMillimeters=42000)
    interval = ride["exercise"]["interval"]
    start = dt_util.parse_datetime(interval["startTime"]).replace(second=0)
    ride["exercise"]["notes"] = "secret"
    ride["exercise"]["splitSummaries"] = [
        {
            "splitType": "DISTANCE",
            "startTime": interval["startTime"],
            "endTime": interval["endTime"],
            "startUtcOffset": "3600s",
            "endUtcOffset": "3600s",
            "metricsSummary": {
                "distanceMillimeters": 1000000,
                "averageSpeedMillimetersPerSecond": 5000,
            },
        }
    ]
    pages[:] = [{"dataPoints": [ride]}]
    others["heart-rate"] = [
        {
            "heartRate": {
                "beatsPerMinute": str(rate),
                "sampleTime": {"physicalTime": (start + when).isoformat()},
            }
        }
        for rate, when in (
            (150, timedelta(minutes=2)),
            (100, timedelta(minutes=1)),
            (111, timedelta(minutes=1, seconds=30)),
        )
    ]
    others["altitude"] = [
        {
            "altitude": {
                "interval": {
                    "startTime": interval["startTime"],
                    "endTime": interval["endTime"],
                },
                "gainMillimeters": "3000",
            }
        }
    ]
    entry = await setup(hass)
    assert float(value(hass, entry, "last_elevation_gain").state) == 42
    splits = value(hass, entry, "last_distance").attributes["splits"]
    assert splits[0]["kilometers"] == 1
    assert splits[0]["kilometers_per_hour"] == 18
    assert splits[0]["average_heart_rate"] == 128
    curve = value(hass, entry, "last_max_heart_rate")
    assert curve.state == "150"
    assert [rate for _, rate in curve.attributes["heart_rate"]] == [106, 150]

    details = await async_get_config_entry_diagnostics(hass, entry)
    assert "secret" not in json.dumps(details, default=str)
    assert details["sessions"][0]["altitude_gain"][0][1] == 3
    assert "error" not in details["sessions"][0]
