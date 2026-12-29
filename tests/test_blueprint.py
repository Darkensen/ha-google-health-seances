"""Tests of the alert blueprint."""

import shutil
from pathlib import Path

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

NAME = "google_health_seances/alerte_objectif.yaml"
SOURCE = Path(__file__).parent.parent / "blueprints/automation" / NAME


async def test_alerts(hass, freezer, tmp_path):
    """One reminder in the evening, one report in the morning, else nothing."""
    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints/automation" / NAME
    target.parent.mkdir(parents=True)
    shutil.copy(SOURCE, target)
    calls = async_mock_service(hass, "test", "send")
    freezer.move_to("2027-01-07 12:00:00+00:00")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "use_blueprint": {
                    "path": NAME,
                    "input": {
                        "reste": "sensor.reste",
                        "manque": "binary_sensor.manque",
                        "actions_alerte": [
                            {"action": "test.send", "data": {"text": "{{ message }}"}}
                        ],
                    },
                }
            }
        },
    )
    await hass.async_block_till_done()

    async def at(hour, remaining, missed):
        calls.clear()
        hass.states.async_set("sensor.reste", remaining)
        hass.states.async_set("binary_sensor.manque", missed)
        now = dt_util.now()
        when = dt_util.find_next_time_expression_time(now, [0], [0], [hour])
        freezer.move_to(when)
        async_fire_time_changed(hass, when)
        await hass.async_block_till_done()
        return [call.data["text"] for call in calls]

    assert await at(19, "4.5", "off") == [
        "Objectif du jour : il reste 5 min d'effort intense à faire."
    ]
    assert await at(10, "0", "on") == [
        "L'objectif d'effort intense d'hier n'a pas été atteint."
    ]
    assert await at(19, "0", "on") == []
    assert await at(10, "8", "off") == []
    assert await at(19, "unavailable", "unavailable") == []

    # Leave no timer behind.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )
