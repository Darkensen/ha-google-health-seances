"""Diagnostics: what Google Health provides for the latest sessions."""

from typing import Any

from google_health_api import GoogleHealthApi
from google_health_api.exceptions import GoogleHealthApiError
from google_health_api.model import Exercise
from homeassistant.core import HomeAssistant

from .coordinator import ExerciseConfigEntry, async_get_api, async_heart_rate

SESSIONS = 5


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ExerciseConfigEntry
) -> dict[str, Any]:
    """Return the details of the latest sessions, without notes nor identifiers."""
    if (api := async_get_api(hass)) is None:
        return {"error": "The Google Health integration is not loaded"}
    return {
        "sessions": [
            await _async_session(api, item)
            for item in entry.runtime_data.exercise.data.sessions[:SESSIONS]
        ]
    }


async def _async_session(api: GoogleHealthApi, exercise: Exercise) -> dict[str, Any]:
    """Return the details of a session."""
    details: dict[str, Any] = {
        "type": exercise.exercise_type,
        "start": exercise.start_time.isoformat(),
        "end": exercise.end_time.isoformat() if exercise.end_time else None,
        "metrics": exercise.metrics_summary.to_dict(),
        "splits": [item.to_dict() for item in exercise.splits],
        "split_summaries": [item.to_dict() for item in exercise.split_summaries],
        "events": [
            [item.event_time.isoformat(), item.exercise_event_type]
            for item in exercise.exercise_events
        ],
        "has_gps": (
            exercise.exercise_metadata.has_gps if exercise.exercise_metadata else None
        ),
    }
    try:
        altitude = await api.altitude.list(
            start_time=exercise.start_time, end_time=exercise.end_time
        )
        details["altitude_gain"] = [
            [point.data.start_time.isoformat(), point.data.gain_millimeters / 1000]
            async for page in altitude
            for point in page.data_points
        ]
        curve = await async_heart_rate(api, exercise)
        details["heart_rate"] = (
            [[minute.isoformat(), rate] for minute, rate in curve.minutes]
            if curve
            else []
        )
    except GoogleHealthApiError as err:
        details["error"] = str(err)
    return details
