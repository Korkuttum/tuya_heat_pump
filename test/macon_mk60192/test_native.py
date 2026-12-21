"""Offline tests using real HA classes; no coordinator constructor or network.

MACON_COMPONENT points at the component directory under test.
Run with the Python environment of the installed Home Assistant container.
"""
import asyncio
import base64
import csv
import importlib
import json
import logging
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent
COMPONENT = Path(os.environ['MACON_COMPONENT'])
pkg = types.ModuleType('macon_test_integration')
pkg.__path__ = [str(COMPONENT)]
sys.modules[pkg.__name__] = pkg
sensor = importlib.import_module(f'{pkg.__name__}.sensor')
codec = importlib.import_module(f'{pkg.__name__}.raw_codec')
model = importlib.import_module(f'{pkg.__name__}.models.e1kt0dis')
coordinator_module = importlib.import_module(f'{pkg.__name__}.coordinator')
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_component import EntityComponent
from homeassistant.helpers import entity_registry, device_registry

SAMPLES = json.loads((ROOT / 'samples.json').read_text())
ROWS = list(csv.reader((ROOT / 'map.csv').read_text().splitlines()))[1:]


class FakeCoordinator:
    """Only the data/update boundary is fake; no transport is instantiated."""
    device_name = 'Test Heat Pump'
    device_info = {'identifiers': {('tuya_heat_pump', 'test-only')}}
    model_id = 'e1kt0dis'
    last_update_success = True
    is_online = True
    online = types.SimpleNamespace(last_seen=None)

    def __init__(self):
        self.data = {}
        self.listeners = []
        self.raw_code_by_dp_id = {}
        self.model_mapping = {
            key: getattr(model, attr, {}) for key, attr in (
                ('sensors', 'SENSOR_TYPES'), ('binary_sensors', 'BINARY_SENSOR_TYPES'),
                ('switches', 'SWITCH_TYPES'), ('numbers', 'NUMBER_TYPES'),
                ('selects', 'SELECT_TYPES'), ('texts', 'TEXT_TYPES'),
            )
        }
        self._build_dp_mapping()

    _build_dp_mapping = coordinator_module.TuyaScaleDataUpdateCoordinator._build_dp_mapping
    _pending_raw_dp_ids = coordinator_module.TuyaScaleDataUpdateCoordinator._pending_raw_dp_ids
    _process_local_dps = coordinator_module.TuyaScaleDataUpdateCoordinator._process_local_dps

    def async_add_listener(self, callback):
        self.listeners.append(callback)
        return lambda: self.listeners.remove(callback)

    def push(self, raw):
        self.data = self._process_local_dps(raw)
        for callback in tuple(self.listeners):
            callback()


def entities(coordinator):
    return {
        code: sensor.TuyaHeatpumpSensor(coordinator, code, config)
        for code, config in model.SENSOR_TYPES.items()
        if config.get('payload_size')
    }


class NativeTests(unittest.TestCase):
    def test_samples_and_metadata(self):
        c = FakeCoordinator()
        es = entities(c)
        self.assertEqual(len(es), 41)
        self.assertEqual(len({e.unique_id for e in es.values()}), 41)
        for sample, col in zip(SAMPLES, (4, 5, 7), strict=True):
            c.push(sample['raw'])
            for row in ROWS:
                dp, index = map(int, row[:2])
                if (dp, index) in ((116, 15), (117, 1), (117, 19)):
                    continue
                code = f'status_group_{dp-115}_mk60192_{dp}_{index}'
                e = es[code]
                self.assertEqual(e.native_value, int(row[col]), (sample['label'], code))
                self.assertTrue(e.available)
                self.assertEqual(e.unique_id, f'test_heat_pump_{code}')
                self.assertEqual(e.device_info, c.device_info)
            self.assertEqual(es['status_group_2_mk60192_117_20'].native_value, sample['delta_K'])
            self.assertEqual(es['status_group_1_mk60192_116_20'].native_value, sample['operation'])
            for dp in (116, 117):
                self.assertEqual(es[f'status_group_{dp-115}'].native_value, sample['raw'][str(dp)])
        delta = es['status_group_2_mk60192_117_20']
        self.assertEqual(delta.native_unit_of_measurement, '°C')
        self.assertIsNone(delta.device_class)  # temperature differences must not get absolute offsets
        self.assertEqual(es['status_group_2_mk60192_117_10'].entity_category, 'diagnostic')

    def test_raw_read_requests_and_partial_updates(self):
        c = FakeCoordinator()
        self.assertEqual(c.raw_code_by_dp_id, {116: 'status_group_1', 117: 'status_group_2'})
        self.assertEqual(c._pending_raw_dp_ids(), [116, 117])
        c.push({'116': SAMPLES[1]['raw']['116']})
        self.assertEqual(c._pending_raw_dp_ids(), [117])
        c.push({117: SAMPLES[1]['raw']['117']})
        self.assertEqual(c._pending_raw_dp_ids(), [])
        self.assertIn('status_group_1', c.data)
        self.assertEqual(c.dp_mapping[1], 'switch')
        self.assertEqual(c.dp_mapping[101], 'temp_set_1')

    def test_missing_malformed_and_offline(self):
        c = FakeCoordinator()
        es = entities(c)
        self.assertTrue(all(not e.available for e in es.values()))
        raw = SAMPLES[1]['raw']['116']
        malformed = [None, '', 'unknown', 'unavailable', '!' * 108, 'A' * 108,
                     raw[:-4], raw + 'AAAA', raw[:20] + '\n' + raw[20:], 123, {}, []]
        for value in malformed:
            c.push({'116': value})
            for e in es.values():
                if e._config['dp_id'] == 116:
                    self.assertFalse(e.available, value)
                    self.assertIsNone(e.native_value)
        c.push(SAMPLES[1]['raw'])
        c.is_online = False
        self.assertTrue(all(not e.available for e in es.values()))
        c.is_online = True
        c.last_update_success = False
        self.assertTrue(all(not e.available for e in es.values()))
        c.last_update_success = True
        self.assertTrue(all(e.available for e in es.values()))
        # An invalid group must not suppress valid data from the other group.
        c.push({'116': None})
        self.assertTrue(es['status_group_2_mk60192_117_20'].available)

    def test_local_representations_and_legacy_codec(self):
        raw = SAMPLES[1]['raw']['117']
        binary = base64.b64decode(raw)
        for value in (raw, raw.encode(), binary, bytearray(binary), binary.hex()):
            self.assertEqual(codec.normalize_raw_payload(value, 80), raw)
        self.assertEqual(codec.decode_raw_field(raw, 5), -1)
        self.assertEqual(codec.decode_raw_field('AAE=', 0, 'int16_be'), 1)
        self.assertEqual(codec.decode_raw_field('AQ==', 0, 'uint8'), 1)
        self.assertEqual(codec.decode_raw_field('AAE=', 0, 'uint8', byte_offset=1), 1)

    def test_existing_sensor_behavior(self):
        c = FakeCoordinator()
        c.push({'3': 26, '9': 0})
        temp = sensor.TuyaHeatpumpSensor(c, 'temp_current', model.SENSOR_TYPES['temp_current'])
        self.assertEqual(temp.native_value, 26)
        self.assertEqual(temp.unique_id, 'test_heat_pump_temp_current')
        fault = sensor.TuyaHeatpumpSensor(c, 'fault', model.SENSOR_TYPES['fault'])
        self.assertEqual(fault.native_value, 'OK')
        config = {'dp_id': 117, 'raw_source': 'status_group_2', 'field_index': 5}
        old_raw = sensor.TuyaHeatpumpSensor(c, 'legacy_raw', config)
        c.push(SAMPLES[1]['raw'])
        self.assertEqual(old_raw.native_value, -1)
        self.assertTrue(old_raw.available)


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_registration_updates_removal_and_reload(self):
        c = FakeCoordinator()
        hass = HomeAssistant('/tmp/macon-offline-ha')
        hass.data[sensor.DOMAIN] = {'test-entry': c}
        entry = types.SimpleNamespace(entry_id='test-entry', async_on_unload=Mock())
        added = []
        await sensor.async_setup_entry(hass, entry, added.extend)
        self.assertEqual(len(added), 42)  # 41 additions and last seen, before any DP arrives
        telemetry = [e for e in added if getattr(e, '_config', {}).get('payload_size')]
        before = {e.unique_id for e in telemetry}
        device_registry.async_setup(hass)
        await device_registry.async_load(hass)
        await entity_registry.async_load(hass)
        component = EntityComponent(logging.getLogger(__name__), 'sensor', hass)
        platform_entry = ConfigEntry(
            domain='tuya_heat_pump', title='Test pump', version=1, minor_version=1,
            data={}, options={}, source='user', unique_id='test-pump',
            discovery_keys=types.MappingProxyType({}), subentries_data=None,
        )
        hass.config_entries = Mock()
        hass.config_entries.async_get_entry.return_value = platform_entry
        component._platforms['sensor'].config_entry = platform_entry
        await component.async_add_entities(telemetry)
        for e in telemetry:
            self.assertEqual(hass.states.get(e.entity_id).state, 'unavailable')
        self.assertEqual(len(c.listeners), 41)
        self.assertEqual(len({e.registry_entry.device_id for e in telemetry}), 1)
        self.assertIsNotNone(telemetry[0].registry_entry.device_id)
        for sample in SAMPLES:
            c.push(sample['raw'])
            for e in telemetry:
                self.assertNotEqual(hass.states.get(e.entity_id).state, 'unavailable')
            operation = next(e for e in telemetry if e.unique_id.endswith('116_20'))
            self.assertEqual(hass.states.get(operation.entity_id).state, sample['operation'])
        self.assertEqual(len(added), 42)  # no duplicate registration on updates
        c.is_online = False
        c.push({})
        self.assertTrue(all(hass.states.get(e.entity_id).state == 'unavailable' for e in telemetry))
        for e in telemetry:
            await e.async_remove(force_remove=True)
        self.assertEqual(c.listeners, [])
        added.clear()
        await sensor.async_setup_entry(hass, entry, added.extend)
        reloaded = [e for e in added if getattr(e, '_config', {}).get('payload_size')]
        self.assertEqual({e.unique_id for e in reloaded}, before)
        await component.async_add_entities(reloaded)
        self.assertEqual(len(entity_registry.async_get(hass).entities), 41)
        for e in reloaded:
            await e.async_remove(force_remove=True)

    async def test_legacy_delayed_registration(self):
        c = FakeCoordinator()
        c.model_mapping = {'sensors': {'legacy': {'dp_id': 116, 'raw_source': 'status_group_1', 'field_index': 1}}}
        hass = types.SimpleNamespace(data={sensor.DOMAIN: {'test-entry': c}})
        unload = []
        entry = types.SimpleNamespace(entry_id='test-entry', async_on_unload=unload.append)
        added = []
        await sensor.async_setup_entry(hass, entry, added.extend)
        self.assertEqual(len(added), 1)
        c.push(SAMPLES[1]['raw'])
        self.assertEqual(len(added), 2)
        self.assertEqual(added[-1].native_value, 50)
        c.push(SAMPLES[2]['raw'])
        self.assertEqual(len(added), 2)
        self.assertEqual(added[-1].native_value, 80)
        for callback in unload:
            callback()
        self.assertEqual(c.listeners, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
