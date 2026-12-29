"""Tests of the sleep and heart sensors, with made-up data."""

import pytest
from google_health_api.exceptions import (
    HealthApiConnectionException,
    HealthApiForbiddenException,
)

from .test_seances import point, setup, value


@pytest.fixture(autouse=True)
async def _clock(hass, freezer):
    """Fix the date and the time zone."""
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to("2027-01-08 09:00:00+00:00")


def night(start, end, asleep, in_bed, nap=False, awake=2):
    """Build a raw sleep."""
    return {
        "sleep": {
            "interval": {"startTime": start, "endTime": end},
            "metadata": {"nap": nap},
            "summary": {
                "minutesAsleep": str(asleep),
                "minutesInSleepPeriod": str(in_bed),
                "stagesSummary": [
                    {"type": "AWAKE", "minutes": "9", "count": str(awake)}
                ],
            },
            "stages": [
                {
                    "type": "LIGHT",
                    "startTime": start,
                    "endTime": end,
                    "startUtcOffset": "3600s",
                    "endUtcOffset": "3600s",
                }
            ],
        }
    }


def day(number):
    """Build a raw date."""
    return {"year": 2027, "month": 1, "day": number}


async def test_health(hass, google_health, pages, others):
    """Read every kind of data, the newest one first."""
    pages[:] = [{"dataPoints": [point("SPINNING", "Vélo", 0.5, 30)]}]
    others["heart-rate"] = [
        {
            "heartRate": {
                "beatsPerMinute": str(rate),
                "sampleTime": {"physicalTime": "2027-01-07T21:05:00Z"},
            }
        }
        for rate in (110, 163, 140)
    ]
    others["daily-heart-rate-zones"] = [
        {
            "dailyHeartRateZones": {
                "date": day(number),
                "heartRateZones": [
                    {
                        "heartRateZoneType": kind,
                        "minBeatsPerMinute": str(low + number),
                        "maxBeatsPerMinute": "200",
                    }
                    for kind, low in (
                        ("LIGHT", 30),
                        ("MODERATE", 100),
                        ("VIGOROUS", 130),
                        ("PEAK", 160),
                    )
                ],
            }
        }
        for number in (6, 7)
    ]
    others["daily-sleep-temperature-derivations"] = [
        {
            "dailySleepTemperatureDerivations": {
                "date": day(8),
                "nightlyTemperatureCelsius": 34.5,
                "baselineTemperatureCelsius": 34.1,
            }
        }
    ]
    others["daily-heart-rate-variability"] = [
        {
            "dailyHeartRateVariability": {
                "date": day(8),
                "nonRemHeartRateBeatsPerMinute": "51",
                "deepSleepRootMeanSquareOfSuccessiveDifferencesMilliseconds": 70.4,
            }
        }
    ]
    others["respiratory-rate-sleep-summary"] = [
        {
            "respiratoryRateSleepSummary": {
                "sampleTime": {"physicalTime": "2027-01-08T06:00:00Z"},
                "fullSleepStats": {"breathsPerMinute": 14},
                "deepSleepStats": {"breathsPerMinute": 13.26},
                "remSleepStats": {"breathsPerMinute": 0},
            }
        }
    ]
    others["sleep"] = [
        night("2027-01-05T23:00:00Z", "2027-01-06T07:00:00Z", 420, 480),
        # 23:30, 00:00 and 00:30 in Paris
        night("2027-01-07T22:30:00Z", "2027-01-08T06:30:00Z", 450, 500, awake=5),
        night("2027-01-06T23:30:00Z", "2027-01-07T07:00:00Z", 390, 450),
        night("2027-01-08T08:00:00Z", "2027-01-08T08:30:00Z", 25, 30, nap=True),
        night("2026-12-20T23:00:00Z", "2026-12-21T07:00:00Z", 100, 480),
    ]
    entry = await setup(hass)
    expected = {
        "last_max_heart_rate": 163,
        "threshold_moderate": 107,
        "threshold_vigorous": 137,
        "threshold_peak": 167,
        "sleep_efficiency": 90,
        "sleep_awakenings": 5,
        "sleep_week_average": 7,
        "sleep_bedtime_spread": 24,
        "sleep_week_naps": 25,
        "sleep_temperature_change": 0.4,
        "sleep_temperature": 34.5,
        "sleep_heart_rate": 51,
        "sleep_deep_variability": 70.4,
        "sleep_breathing_deep": 13.3,
    }
    for key, number in expected.items():
        assert float(value(hass, entry, key).state) == number, key
    for key in ("sleep_breathing_rem", "sleep_breathing_light"):
        assert value(hass, entry, key).state == "unknown"
    stages = value(hass, entry, "sleep_efficiency").attributes["stages"]
    assert stages[0]["start"].startswith("2027-01-07T22:30:00")


async def test_nothing(hass, google_health):
    """An account without any of these data."""
    entry = await setup(hass)
    for key in (
        "threshold_peak",
        "sleep_efficiency",
        "sleep_bedtime_spread",
        "sleep_temperature_change",
        "last_max_heart_rate",
    ):
        assert value(hass, entry, key).state == "unknown", key


async def test_partial_access(hass, google_health, pages, others):
    """A permission that was not granted only empties its own sensors."""
    pages[:] = [{"dataPoints": [point("SPINNING", "Vélo", 0.5, 30)]}]
    others["daily-heart-rate-zones"] = HealthApiForbiddenException("no")
    others["heart-rate"] = HealthApiForbiddenException("no")
    others["sleep"] = [night("2027-01-07T22:30:00Z", "2027-01-08T06:30:00Z", 450, 500)]
    entry = await setup(hass)
    assert value(hass, entry, "threshold_peak").state == "unknown"
    assert value(hass, entry, "last_max_heart_rate").state == "unknown"
    assert value(hass, entry, "sleep_efficiency").state == "90.0"
    assert value(hass, entry, "last_sport").state == "Vélo"


async def test_health_error_keeps_sessions(hass, google_health, pages, others):
    """An error on these data leaves the sessions available."""
    pages[:] = [{"dataPoints": [point("SPINNING", "Vélo", 0.5, 30)]}]
    others["sleep"] = HealthApiConnectionException("down")
    entry = await setup(hass)
    assert value(hass, entry, "sleep_efficiency").state == "unavailable"
    assert value(hass, entry, "last_sport").state == "Vélo"
