"""Switch platform for Tuya Heatpump."""
from __future__ import annotations
import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .conversion import Conversion
from .coordinator import TuyaScaleDataUpdateCoordinator
from .raw_codec import decode_raw_field, resolve_raw_source, watch_pending_raw_entities

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tuya Heatpump switches from a config entry."""
    coordinator: TuyaScaleDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]
    
    switches = []
    pending = []
    
    # Model mapping'den switch'leri al
    switch_configs = coordinator.model_mapping.get("switches", {})
    
    for switch_code, switch_config in switch_configs.items():
        # Raw-field switch: on/off comes from a single byte/int packed
        # inside a raw payload DP, not a plain bool DP.
        if "field_index" in switch_config:
            raw_source = resolve_raw_source(coordinator, switch_config)
            if raw_source and coordinator.data and raw_source in coordinator.data:
                switch_config = {**switch_config, "raw_source": raw_source}
                switches.append(TuyaHeatpumpSwitch(coordinator, switch_code, switch_config))
                _LOGGER.info(
                    "Adding raw-field switch: %s (from %s[%s])",
                    switch_config.get('name', switch_code),
                    raw_source,
                    switch_config.get('field_index'),
                )
            else:
                # Not in the first poll yet — common on local/LAN
                # connections for large raw DPs. Keep retrying on future
                # updates instead of skipping this entity forever.
                pending.append((switch_code, switch_config))
                _LOGGER.debug(
                    "Raw source for dp %s (switch %s) not resolvable yet, will retry",
                    switch_config.get('dp_id'), switch_code,
                )
            continue

        switches.append(
            TuyaHeatpumpSwitch(coordinator, switch_code, switch_config)
        )
        _LOGGER.info(
            "Adding switch: %s (%s)",
            switch_config.get('name', switch_code),
            switch_code
        )
    
    async_add_entities(switches)
    watch_pending_raw_entities(
        config_entry, coordinator, async_add_entities,
        pending, TuyaHeatpumpSwitch, _LOGGER,
    )


class TuyaHeatpumpSwitch(SwitchEntity):
    """Representation of a Tuya Heatpump Switch."""

    def __init__(
        self,
        coordinator: TuyaScaleDataUpdateCoordinator,
        switch_code: str,
        config: dict
    ) -> None:
        """Initialize the switch."""
        self.coordinator = coordinator
        self._switch_code = switch_code
        self._config = config
        
        # Device name ile unique_id oluştur
        device_name_slug = coordinator.device_name.lower().replace(" ", "_").replace("-", "_")
        self._attr_unique_id = f"{device_name_slug}_{switch_code}"
        
        self._attr_name = config.get('name', switch_code)
        self._attr_icon = config.get('icon')
        self._attr_has_entity_name = True
        
        # Device info
        self._attr_device_info = coordinator.device_info

    def _lookup_code(self) -> str:
        """The real Tuya DP code to use for coordinator.data lookups and
        for send_command (normally identical to the dict key, but a
        model file can set an explicit "code" to decouple the two --
        see binary_sensor.py's identical helper)."""
        return self._config.get("code", self._switch_code)

    @property
    def device_info(self):
        """Return device info."""
        return self.coordinator.device_info

    @property
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        # Optional: the unit does not report the plain on/off DP reliably,
        # so the state is read from a field inside a raw DP instead, while
        # commands still go to the plain DP (see "state_raw" in a model).
        if (state_raw := self._config.get("state_raw")) is not None:
            raw_source = resolve_raw_source(self.coordinator, state_raw)
            if raw_source and self.coordinator.data and raw_source in self.coordinator.data:
                raw_value = decode_raw_field(
                    self.coordinator.data[raw_source].get('value'),
                    state_raw['field_index'],
                    state_raw.get('encoding', 'uint8'),
                )
                if raw_value is not None:
                    try:
                        return bool(Conversion(
                            state_raw.get('conversion', 'bool(value)')
                        ).convert(raw_value))
                    except Exception as err:
                        _LOGGER.warning("State conversion failed for %s: %s", self._switch_code, err)
            # Raw state not available (yet): fall through to the plain DP.

        if "field_index" in self._config:
            raw_source = resolve_raw_source(self.coordinator, self._config)
            if raw_source is None or not self.coordinator.data or raw_source not in self.coordinator.data:
                return None
            b64_value = self.coordinator.data[raw_source].get('value')
            raw_value = decode_raw_field(
                b64_value,
                self._config['field_index'],
                self._config.get('encoding', 'uint8'),
            )
            if raw_value is None:
                return None
            return bool(raw_value)

        lookup_code = self._lookup_code()
        if not self.coordinator.data or lookup_code not in self.coordinator.data:
            return None

        raw_value = self.coordinator.data[lookup_code]['value']

        conversion = Conversion(self._config.get('conversion', 'bool(value)'))
        try:
            result = conversion.convert(raw_value)
            return bool(result)
        except Exception as err:
            _LOGGER.warning("Conversion failed for %s: %s", self._switch_code, err)
            
            # Fallback conversion
            if isinstance(raw_value, bool):
                return raw_value
            elif isinstance(raw_value, (int, float)):
                return bool(raw_value)
            elif isinstance(raw_value, str):
                return raw_value.lower() in ['true', '1', 'on', 'yes', 'enable', 'open']
            
            return False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Tuya DP ID ve Code bilgilerini attributes'a ekle."""
        attrs: dict[str, Any] = {}

        if "field_index" in self._config:
            raw_source = resolve_raw_source(self.coordinator, self._config)
            attrs["tuya_code"] = raw_source or "<unknown>"
            attrs["tuya_dp_id"] = self._config.get("dp_id")
            attrs["raw_field_index"] = self._config.get("field_index")
            attrs["raw_encoding"] = self._config.get("encoding", "uint8")
        else:
            dp_info = self.coordinator.get_tuya_dp_info(self._lookup_code())
            attrs["tuya_code"] = dp_info["code"]
            attrs["tuya_dp_id"] = dp_info["dp_id"]

        if self.coordinator.model_id:
            attrs["tuya_model_id"] = self.coordinator.model_id

        return attrs

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        _LOGGER.info("Turning ON %s", self._switch_code)

        if "field_index" in self._config:
            raw_source = resolve_raw_source(self.coordinator, self._config)
            if raw_source is None:
                raise HomeAssistantError(
                    f"{self._config.get('name', self._switch_code)}: raw source not resolved yet"
                )
            success = await self.coordinator.send_raw_field_command(
                raw_source,
                self._config['field_index'],
                self._config.get('encoding', 'uint8'),
                1,
            )
        else:
            api_value = True
            if (api_conversion := self._config.get('api_conversion')) is not None:
                conversion = Conversion(api_conversion)
                try:
                    api_value = conversion.convert(api_value)
                    _LOGGER.debug("Converted ON → API value %s", api_value)
                except Exception as err:
                    _LOGGER.warning("API conversion failed: %s", err)

            success = await self.coordinator.send_command(self._lookup_code(), api_value)

        if success:
            _LOGGER.info("✅ Successfully turned ON %s", self._switch_code)
            await self.coordinator.async_request_refresh()
        else:
            _LOGGER.warning("❌ Failed to turn ON %s", self._switch_code)
            raise HomeAssistantError(
                f"{self._config.get('name', self._switch_code)} cannot be turned on."
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        _LOGGER.info("Turning OFF %s", self._switch_code)

        if "field_index" in self._config:
            raw_source = resolve_raw_source(self.coordinator, self._config)
            if raw_source is None:
                raise HomeAssistantError(
                    f"{self._config.get('name', self._switch_code)}: raw source not resolved yet"
                )
            success = await self.coordinator.send_raw_field_command(
                raw_source,
                self._config['field_index'],
                self._config.get('encoding', 'uint8'),
                0,
            )
        else:
            api_value = False
            if (api_conversion := self._config.get('api_conversion')) is not None:
                conversion = Conversion(api_conversion)
                try:
                    api_value = conversion.convert(api_value)
                    _LOGGER.debug("Converted OFF → API value %s", api_value)
                except Exception as err:
                    _LOGGER.warning("API conversion failed: %s", err)

            success = await self.coordinator.send_command(self._lookup_code(), api_value)

        if success:
            _LOGGER.info("✅ Successfully turned OFF %s", self._switch_code)
            await self.coordinator.async_request_refresh()
        else:
            _LOGGER.warning("❌ Failed to turn OFF %s", self._switch_code)
            raise HomeAssistantError(
                f"{self._config.get('name', self._switch_code)} cannot be turned off."
            )

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        if "field_index" in self._config:
            raw_source = resolve_raw_source(self.coordinator, self._config)
            return (
                self.coordinator.last_update_success and
                self.coordinator.data is not None and
                raw_source is not None and
                raw_source in self.coordinator.data
            )

        # A switch that reads its state from a raw status block (state_raw)
        # is usable while that block is there, even if the device never
        # reports the plain DP itself (some units do not on a local
        # connection); commands still go to the plain DP.
        if (state_raw := self._config.get("state_raw")) is not None:
            raw_source = resolve_raw_source(self.coordinator, state_raw)
            if (
                self.coordinator.last_update_success and
                self.coordinator.data is not None and
                raw_source is not None and
                raw_source in self.coordinator.data
            ):
                return True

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
