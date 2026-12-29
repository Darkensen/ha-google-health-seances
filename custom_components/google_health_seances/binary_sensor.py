"""Binary sensors for the optional daily goal."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import ExerciseConfigEntry, goal_for, has_goals
from .entity import ExerciseEntity, async_remove_goal_entities

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class GoalBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a binary sensor computed from a goal and what was done."""

    days_ago: int
    is_on_fn: Callable[[int, float], bool]


GOAL_SENSORS: tuple[GoalBinarySensorDescription, ...] = (
    GoalBinarySensorDescription(
        key="goal_reached_today",
        days_ago=0,
        is_on_fn=lambda goal, done: done >= goal,
    ),
    # The watch can sync late: a goal is only known to be missed the day after.
    GoalBinarySensorDescription(
        key="goal_missed_yesterday",
        device_class=BinarySensorDeviceClass.PROBLEM,
        days_ago=1,
        is_on_fn=lambda goal, done: done < goal,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ExerciseConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors when a goal is set."""
    if has_goals(entry):
        async_add_entities(
            GoalBinarySensor(entry.runtime_data.exercise, item) for item in GOAL_SENSORS
        )
    else:
        async_remove_goal_entities(hass, entry, "binary_sensor", GOAL_SENSORS)


class GoalBinarySensor(ExerciseEntity, BinarySensorEntity):
    """Binary sensor about the goal of a day."""

    entity_description: GoalBinarySensorDescription

    @property
    def is_on(self) -> bool:
        """Return the state of the sensor."""
        day = dt_util.now().date() - timedelta(days=self.entity_description.days_ago)
        return self.entity_description.is_on_fn(
            goal_for(self.coordinator.config_entry, day),
            self.coordinator.data.intense_on(day),
        )
