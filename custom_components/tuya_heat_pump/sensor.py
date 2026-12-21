"""Sensor platform for Tuya Heatpump."""
from __future__ import annotations
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .conversion import Conversion
from .coordinator import TuyaScaleDataUpdateCoordinator
from .raw_codec import decode_raw_field as _decode_raw_field
from .raw_codec import resolve_raw_source as _resolve_raw_source
from .raw_codec import watch_pending_raw_entities
from .raw_codec import normalize_raw_payload

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tuya Heatpump sensors from a config entry."""
    coordinator: TuyaScaleDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]
    
    sensors = []
    pending = []

    # Diagnostic: when we last got a real signal from the device
    sensors.append(TuyaHeatpumpLastSeenSensor(coordinator))
    
    sensor_configs = coordinator.model_mapping.get("sensors", {})
    
    for sensor_code, sensor_config in sensor_configs.items():
        # A model with a known, fixed-size raw source can register immediately.
        # Values stay unavailable until a complete block arrives. This also
        # exposes raw diagnostics when the first local poll omits the block.
        if sensor_config.get("raw_source") and "payload_size" in sensor_config:
            sensors.append(TuyaHeatpumpSensor(coordinator, sensor_code, sensor_config))
            continue

        # Raw-field sensor: value comes from decoding a raw payload DP
        if "field_index" in sensor_config or "byte_offset" in sensor_config:
            raw_source = _resolve_raw_source(coordinator, sensor_config)
            if raw_source and coordinator.data and raw_source in coordinator.data:
                # Stash the resolved source on the config so the entity
                # doesn't have to resolve it again.
                sensor_config = {**sensor_config, "raw_source": raw_source}
                sensors.append(TuyaHeatpumpSensor(coordinator, sensor_code, sensor_config))
                _LOGGER.info(
                    "Adding raw-field sensor: %s (from %s[%s])",
                    sensor_config.get('name', sensor_code),
                    raw_source,
                    sensor_config.get('field_index', sensor_config.get('byte_offset')),
                )
            else:
                # Not in the first poll yet — common on local/LAN
                # connections for large raw DPs. Keep retrying on future
                # updates instead of skipping this entity forever.
                pending.append((sensor_code, sensor_config))
                _LOGGER.debug(
                    "Raw source for dp %s (sensor %s) not resolvable yet, will retry",
                    sensor_config.get('dp_id'), sensor_code,
                )
            continue

        lookup_code = sensor_config.get("code", sensor_code)
        if coordinator.data and lookup_code in coordinator.data:
            sensors.append(TuyaHeatpumpSensor(coordinator, sensor_code, sensor_config))
            _LOGGER.info("Adding sensor: %s (%s)", sensor_config.get('name', sensor_code), sensor_code)
        elif sensor_code == "calculated_power":
            sensors.append(TuyaHeatpumpSensor(coordinator, sensor_code, sensor_config))
            _LOGGER.info("Adding calculated sensor: %s", sensor_config.get('name', sensor_code))
        elif sensor_code == "total_energy":
            sensors.append(TuyaEnergySensor(coordinator, sensor_config))
            _LOGGER.info("Adding energy sensor: %s", sensor_config.get('name', sensor_code))
        else:
            _LOGGER.debug("Sensor %s not found in device data, skipping", sensor_code)
    
    async_add_entities(sensors)
    watch_pending_raw_entities(
        config_entry, coordinator, async_add_entities,
        pending, TuyaHeatpumpSensor, _LOGGER,
    )


class TuyaHeatpumpSensor(SensorEntity):
    """Representation of a Tuya Heatpump Sensor."""

    def __init__(
        self,
        coordinator: TuyaScaleDataUpdateCoordinator,
        sensor_code: str,
        config: dict
    ) -> None:
        """Initialize the sensor."""
        self.coordinator = coordinator
        self._sensor_code = sensor_code
        self._config = config
        
        device_name_slug = coordinator.device_name.lower().replace(" ", "_").replace("-", "_")
        self._attr_unique_id = f"{device_name_slug}_{sensor_code}"
        
        self._attr_name = config.get('name', sensor_code)
        self._attr_native_unit_of_measurement = config.get('unit')
        self._attr_icon = config.get('icon')
        if category := config.get('entity_category'):
            self._attr_entity_category = EntityCategory(category)
        if 'payload_size' in config:
            self._attr_should_poll = False
        self._attr_device_class = config.get('device_class')
        self._attr_state_class = config.get('state_class')
        self._attr_has_entity_name = True
        self._attr_device_info = coordinator.device_info

        # Opt-in ("ignore_drops" in the model file) for counters whose
        # device now and then reports a far too low value for one update.
        self._last_good = None
        self._low_streak = 0

    def _status_payload(self) -> str | None:
        """Read and validate an opt-in fixed-size raw status block."""
        source = _resolve_raw_source(self.coordinator, self._config)
        item = (self.coordinator.data or {}).get(source)
        if not isinstance(item, dict):
            return None
        return normalize_raw_payload(item.get("value"), self._config["payload_size"])

    def _lookup_code(self) -> str:
        """The real Tuya DP code to use for coordinator.data lookups.
        Normally identical to the dict key (sensor_code), but a model
        file can set an explicit "code" to decouple the two (see
        binary_sensor.py's identical helper)."""
        return self._config.get("code", self._sensor_code)

    def _filter_drops(self, value):
        """Keep the last good value while a counter briefly drops far below it.

        A value below half of the last good one is held back; if it stays
        that low for 3 updates in a row it is accepted (a real reset)."""
        if not self._config.get("ignore_drops") or not isinstance(value, (int, float)):
            return value
        last = self._last_good
        if last is not None and last > 0 and value < last * 0.5:
            self._low_streak += 1
            if self._low_streak < 3:
                return last
        self._low_streak = 0
        self._last_good = value
        return value

    @property
    def device_info(self):
        """Return device info."""
        return self.coordinator.device_info

    @property
    def native_value(self) -> str | float | None:
        """Return the state of the sensor."""
        if self._sensor_code == "calculated_power":
            return self._calculate_power()

        payload = None
        if "payload_size" in self._config:
            payload = self._status_payload()
            if payload is None:
                return None
            if "field_index" not in self._config and "byte_offset" not in self._config:
                return payload

        # Raw-field sensor: decode from the raw payload DP
        if "field_index" in self._config or "byte_offset" in self._config:
            raw_source = _resolve_raw_source(self.coordinator, self._config)
            if raw_source is None:
                return None
            if not self.coordinator.data or raw_source not in self.coordinator.data:
                return None
            b64_value = payload or self.coordinator.data[raw_source].get('value')
            field_index = self._config.get('field_index', 0)
            if isinstance(field_index, (tuple, list)):
                # Derived readings use fields from the same status snapshot,
                # e.g. conversion "value[0] - value[1]" for water delta T.
                raw_value = tuple(
                    _decode_raw_field(b64_value, index, self._config.get('encoding', 'int32_be'))
                    for index in field_index
                )
                if not raw_value or any(value is None for value in raw_value):
                    return None
            else:
                raw_value = _decode_raw_field(
                    b64_value, field_index,
                    self._config.get('encoding', 'int32_be'),
                    byte_offset=self._config.get('byte_offset'),
                )
                if raw_value is None:
                    return None
            # Optional guard: another field in the SAME raw block that must
            # be non-zero for this value to mean anything. Needed when a
            # register carries (selector, value) pairs -- e.g. a fault
            # register whose code slot reads 0 both when error 0 is active
            # and when no error is, with a module slot telling them apart.
            guard_index = self._config.get('guard_field_index')
            if guard_index is not None:
                guard_value = _decode_raw_field(
                    b64_value,
                    guard_index,
                    self._config.get('encoding', 'int32_be'),
                )
                if not guard_value:
                    # `guard_inactive_value` distinguishes "the guard says
                    # this field carries nothing right now" from "there is
                    # no data at all". Without it both collapse to None ->
                    # `unknown`, and a healthy device reads the same as an
                    # unreachable one. Defaults to None, so models that do
                    # not set it keep the previous behaviour.
                    return self._config.get('guard_inactive_value')
            # Optional conversion (scale/offset etc.)
            conversion = Conversion(self._config.get('conversion', 'value'))
            try:
                result = conversion.convert(raw_value)
            except Exception as err:
                _LOGGER.warning("Conversion failed for raw %s: %s", self._sensor_code, err)
                result = raw_value
            # Optional lookup table, so a model file can turn a numeric
            # code into the manufacturer's own label without every consumer
            # having to carry a copy of the table.
            value_map = self._config.get('value_map')
            if value_map is not None:
                return value_map.get(result, self._config.get('value_map_default'))
            return float(result) if isinstance(result, (int, float)) else result

        lookup_code = self._lookup_code()
        if not self.coordinator.data or lookup_code not in self.coordinator.data:
            return None

        raw_value = self.coordinator.data[lookup_code]['value']

        conversion = Conversion(self._config.get('conversion', 'value'))
        try:
            result = conversion.convert(raw_value)
            result = float(result) if isinstance(result, (int, float)) else result
            return self._filter_drops(result)
        except Exception as err:
            _LOGGER.warning("Conversion failed for %s: %s", self._sensor_code, err)
            return raw_value

    def _calculate_power(self) -> float | None:
        """Güç hesaplama: P = V × I"""
        if not self.coordinator.data:
            return None
            
        voltage = None
        current = None
        
        sensor_configs = self.coordinator.model_mapping.get("sensors", {})
        
        if 'ac_vol' in sensor_configs and 'ac_vol' in self.coordinator.data:
            config = sensor_configs['ac_vol']
            raw_voltage = self.coordinator.data['ac_vol']['value']
            conversion = Conversion(config.get('conversion', 'value'))
            try:
                voltage = conversion.convert(raw_voltage)
            except:
                voltage = raw_voltage
        
        if 'ac_curr' in sensor_configs and 'ac_curr' in self.coordinator.data:
            config = sensor_configs['ac_curr']
            raw_current = self.coordinator.data['ac_curr']['value']
            conversion = Conversion(config.get('conversion', 'value'))
            try:
                current = conversion.convert(raw_current)
            except:
                current = raw_current
        
        if voltage is not None and current is not None:
            power = voltage * current
            return round(power, 2)
            
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Tuya DP ID ve Code bilgilerini attributes'a ekle."""
        attrs: dict[str, Any] = {}

        if "field_index" in self._config or "byte_offset" in self._config:
            raw_source = _resolve_raw_source(self.coordinator, self._config)
            attrs["tuya_code"] = raw_source or "<unknown>"
            attrs["tuya_dp_id"] = self._config.get("dp_id")
            attrs["raw_field_index"] = self._config.get("field_index")
            if "byte_offset" in self._config:
                attrs["raw_byte_offset"] = self._config.get("byte_offset")
            attrs["raw_encoding"] = self._config.get("encoding", "int32_be")
        else:
            attrs["tuya_code"] = self._config.get("code", self._sensor_code)
            attrs["tuya_dp_id"] = self._config.get("dp_id")

        if self.coordinator.model_id:
            attrs["tuya_model_id"] = self.coordinator.model_id

        return attrs

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        if "payload_size" in self._config:
            return (
                self.coordinator.last_update_success
                and self.coordinator.is_online
                and self.native_value is not None
            )

        if self._sensor_code in ["calculated_power", "total_energy"]:
            return self.coordinator.last_update_success

        if "field_index" in self._config or "byte_offset" in self._config:
            raw_source = _resolve_raw_source(self.coordinator, self._config)
            return (
                self.coordinator.last_update_success and
                self.coordinator.data is not None and
                raw_source is not None and
                raw_source in self.coordinator.data
            )

        return (
            self.coordinator.last_update_success and
            self.coordinator.data is not None and
            self._lookup_code() in self.coordinator.data
        )

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(self.async_write_ha_state)
        )


class TuyaEnergySensor(SensorEntity, RestoreEntity):
    """Total Energy Sensor for Tuya Heatpump."""
    
    _attr_device_class = "energy"
    _attr_state_class = "total_increasing"
    _attr_has_entity_name = True

    def __init__(self, coordinator: TuyaScaleDataUpdateCoordinator, config: dict) -> None:
        """Initialize energy sensor."""
        self.coordinator = coordinator
        self._config = config
        self._total_energy = 0.0
        self._last_update = None
        self._last_power = 0.0
        
        device_name_slug = coordinator.device_name.lower().replace(" ", "_").replace("-", "_")
        self._attr_unique_id = f"{device_name_slug}_total_energy"
        self._attr_name = config.get('name', 'AC Total Energy')
        self._attr_native_unit_of_measurement = config.get('unit', 'Wh')
        self._attr_icon = config.get('icon', 'mdi:lightning-bolt')
        self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        
        if (last_state := await self.async_get_last_state()) is not None:
            try:
                self._total_energy = float(last_state.state)
                _LOGGER.info("Energy sensor state restored: %s Wh", self._total_energy)
            except (ValueError, TypeError):
                self._total_energy = 0.0
        
        self._last_power = self._get_current_power() or 0.0
        self._last_update = dt_util.utcnow()
        
        self.async_on_remove(
            self.coordinator.async_add_listener(self._handle_coordinator_update)
        )

    def _handle_coordinator_update(self) -> None:
        """Handle coordinator update."""
        current_power = self._get_current_power() or 0.0
        current_time = dt_util.utcnow()
        
        if self._last_update is not None:
            time_diff = (current_time - self._last_update).total_seconds() / 3600.0
            
            if time_diff > 0 and self._last_power > 0:
                energy_increment = self._last_power * time_diff
                self._total_energy += energy_increment
                _LOGGER.debug("Energy added: %.6f Wh, Total: %.3f Wh", energy_increment, self._total_energy)
        
        self._last_power = current_power
        self._last_update = current_time
        self.async_write_ha_state()

    def _get_current_power(self) -> float | None:
        """Get current power in watts."""
        if not self.coordinator.data:
            return None
            
        voltage = None
        current = None
        sensor_configs = self.coordinator.model_mapping.get("sensors", {})
        
        if 'ac_vol' in sensor_configs and 'ac_vol' in self.coordinator.data:
            config = sensor_configs['ac_vol']
            raw_voltage = self.coordinator.data['ac_vol']['value']
            conversion = Conversion(config.get('conversion', 'value'))
            try:
                voltage = conversion.convert(raw_voltage)
                if isinstance(voltage, (int, float)) and voltage > 0:
                    voltage = float(voltage)
            except:
                voltage = None
        
        if 'ac_curr' in sensor_configs and 'ac_curr' in self.coordinator.data:
            config = sensor_configs['ac_curr']
            raw_current = self.coordinator.data['ac_curr']['value']
            conversion = Conversion(config.get('conversion', 'value'))
            try:
                current = conversion.convert(raw_current)
                if isinstance(current, (int, float)) and current > 0:
                    current = float(current)
            except:
                current = None
        
        if voltage is not None and current is not None:
            return voltage * current
        return None

    @property
    def native_value(self) -> float:
        """Return the total energy in Wh."""
        return round(self._total_energy, 3)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success

    @property
    def device_info(self):
        """Return device info."""
        return self.coordinator.device_info

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Tuya info for total_energy sensor."""
        attrs: dict[str, Any] = {}
        attrs["tuya_code"] = "total_energy"
        attrs["tuya_dp_id"] = None
        if self.coordinator.model_id:
            attrs["tuya_model_id"] = self.coordinator.model_id
        return attrs


class TuyaHeatpumpLastSeenSensor(SensorEntity):
    """When did we last get a real signal from the device (cloud poll, MQTT
    push or local answer)? Rounded to the minute so a 1 Hz MQTT stream does
    not rewrite the state every second. Handy for automations such as
    "the thermostat has not been seen for 24 hours"."""

    _attr_has_entity_name = True
    _attr_name = "Last Seen"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:eye-check-outline"

    def __init__(self, coordinator: TuyaScaleDataUpdateCoordinator) -> None:
        self.coordinator = coordinator
        slug = coordinator.device_name.lower().replace(" ", "_").replace("-", "_")
        self._attr_unique_id = f"{slug}_last_seen"
        self._attr_device_info = coordinator.device_info

    @property
    def device_info(self):
        return self.coordinator.device_info

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self):
        from datetime import datetime, timezone

        last_seen = self.coordinator.online.last_seen
        if last_seen is None:
            return None
        return datetime.fromtimestamp(int(last_seen // 60) * 60, timezone.utc)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(self.async_write_ha_state)
        )
