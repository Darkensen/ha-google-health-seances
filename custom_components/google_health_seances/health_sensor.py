"""Descriptions and entities for the sleep and heart sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from google_health_api.model import Sleep
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature, UnitOfTime
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .entity import HeartEntity, SleepEntity
from .health import HealthData

BPM = "bpm"
BREATHS = "br/min"


@dataclass(frozen=True, kw_only=True)
class HealthSensorDescription(SensorEntityDescription):
    """Describe a sensor computed from the health data."""

    state_class: SensorStateClass | None = SensorStateClass.MEASUREMENT
    value_fn: Callable[[HealthData], StateType]
    attributes_fn: Callable[[HealthData], dict[str, Any]] | None = None


def _efficiency(night: Sleep | None) -> float | None:
    """Return the share of the time in bed spent asleep."""
    if night is None or night.summary is None:
        return None
    asleep, in_bed = night.summary.minutes_asleep, night.summary.minutes_in_sleep_period
    return round(100 * asleep / in_bed, 1) if asleep is not None and in_bed else None


def _awakenings(night: Sleep | None) -> int | None:
    """Return the number of times awake."""
    if night is None or night.summary is None or not night.summary.stages_summary:
        return None
    return next(
        (
            item.count or 0
            for item in night.summary.stages_summary
            if item.type == "AWAKE"
        ),
        0,
    )


def _asleep(sleep: Sleep) -> int:
    """Return the minutes asleep."""
    return (sleep.summary.minutes_asleep or 0) if sleep.summary else 0


def _average_asleep(data: HealthData) -> float | None:
    """Return the average hours asleep over the nights of the week."""
    nights = data.week_nights
    return round(sum(map(_asleep, nights)) / len(nights) / 60, 2) if nights else None


def _bedtime_spread(data: HealthData) -> float | None:
    """Return the standard deviation of the bedtimes of the week, in minutes."""
    # Counted from noon, for bedtimes around midnight to be next to each other.
    times = [
        ((start.hour - 12) % 24) * 60 + start.minute
        for night in data.week_nights
        if night.start_time and (start := dt_util.as_local(night.start_time))
    ]
    if len(times) < 3:
        return None
    mean = sum(times) / len(times)
    return round((sum((item - mean) ** 2 for item in times) / len(times)) ** 0.5)


def _stages(data: HealthData) -> dict[str, Any]:
    """Return the course of the last night."""
    if (night := data.night) is None:
        return {}
    return {
        "stages": [
            {
                "type": item.type,
                "start": item.start_time.isoformat(),
                "end": item.end_time.isoformat() if item.end_time else None,
            }
            for item in night.stages or []
        ]
    }


def _temperature_change(data: HealthData) -> float | None:
    """Return the difference between the last night and the usual temperature."""
    if (item := data.temperature) is None or item.baseline_temperature_celsius is None:
        return None
    return round(
        item.nightly_temperature_celsius - item.baseline_temperature_celsius, 2
    )


def _breathing(data: HealthData, stage: str) -> float | None:
    """Return the respiratory rate in a sleep stage."""
    if data.breathing is None:
        return None
    stats = getattr(data.breathing, f"{stage}_sleep_stats")
    # The API sends zero for a stage it could not measure.
    return round(stats.breaths_per_minute, 1) or None if stats else None


def _threshold(data: HealthData, zone: str) -> int | None:
    """Return the heart rate from which a zone starts."""
    return next(
        (
            item.min_beats_per_minute
            for item in data.zones
            if item.heart_rate_zone_type == zone
        ),
        None,
    )


SLEEP_SENSORS: tuple[HealthSensorDescription, ...] = (
    HealthSensorDescription(
        key="sleep_efficiency",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda data: _efficiency(data.night),
        attributes_fn=_stages,
    ),
    HealthSensorDescription(
        key="sleep_awakenings",
        value_fn=lambda data: _awakenings(data.night),
    ),
    HealthSensorDescription(
        key="sleep_week_average",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        value_fn=_average_asleep,
    ),
    HealthSensorDescription(
        key="sleep_bedtime_spread",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=_bedtime_spread,
    ),
    HealthSensorDescription(
        key="sleep_week_naps",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda data: sum(map(_asleep, data.week_naps)),
    ),
    HealthSensorDescription(
        key="sleep_temperature_change",
        # Not a temperature: a difference must not be converted with an offset.
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=_temperature_change,
    ),
    HealthSensorDescription(
        key="sleep_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda data: (
            data.temperature.nightly_temperature_celsius if data.temperature else None
        ),
    ),
    HealthSensorDescription(
        key="sleep_heart_rate",
        native_unit_of_measurement=BPM,
        value_fn=lambda data: (
            data.variability.non_rem_heart_rate_beats_per_minute
            if data.variability
            else None
        ),
    ),
    HealthSensorDescription(
        key="sleep_deep_variability",
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        suggested_display_precision=0,
        value_fn=lambda data: (
            data.variability.deep_sleep_root_mean_square_of_successive_differences_milliseconds
            if data.variability
            else None
        ),
    ),
    *(
        HealthSensorDescription(
            key=f"sleep_breathing_{stage}",
            native_unit_of_measurement=BREATHS,
            value_fn=lambda data, stage=stage: _breathing(data, stage),
        )
        for stage in ("deep", "light", "rem")
    ),
)

HEART_SENSORS: tuple[HealthSensorDescription, ...] = tuple(
    HealthSensorDescription(
        key=f"threshold_{zone.lower()}",
        native_unit_of_measurement=BPM,
        value_fn=lambda data, zone=zone: _threshold(data, zone),
    )
    for zone in ("MODERATE", "VIGOROUS", "PEAK")
)


class _HealthSensor(SensorEntity):
    """Shared by the sleep and heart sensors."""

    entity_description: HealthSensorDescription
    _unrecorded_attributes = frozenset({"stages"})

    @property
    def native_value(self) -> StateType:
        """Return the state of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the course of the night."""
        if (attributes_fn := self.entity_description.attributes_fn) is None:
            return None
        return attributes_fn(self.coordinator.data)


class SleepSensor(SleepEntity, _HealthSensor):
    """Sensor about sleep."""


class HeartSensor(HeartEntity, _HealthSensor):
    """Sensor about the heart."""
