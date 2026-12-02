# ====================================================
# Effecta Air-IQ R290 (PW58384-4), current firmware
# @Markus8510, issue #126
# Tuya modelId: e1nde5j4 (product code PW58384-4)
# Same Power World OEM family as e1nde5gc (PW58382-4) and f3w5t8, but a
# newer firmware with a shifted data layout (it replaced f3w5t8 on this
# unit after a software update from the installer).
#
# Mapped by @Markus8510 with the raw explorer and checked against a
# 10 minute recording (heating, defrost and stop). pg120_status (dp 101)
# is int16_be, pg60_user_1 (dp 120) is int32_be. Temperatures are whole
# degrees, not tenths.
#
# Checked against the recording: all temperatures, expansion valve,
# compressor target / actual frequency and current, fan, water flow,
# power, low pressure, DC bus voltage, pump speed and the capacity.
#
# Estimates, not confirmed by the manufacturer (please compare with the
# app and report):
#   - Heating Capacity: |flow x delta-T| in kW. It also shows a value
#     while the unit defrosts (reverse cycle), so it is not a signed
#     heating output.
#   - Heating Curve Target (field 32) follows the water temperature the
#     unit is aiming for; the meaning is a guess.
#   - Standby (field 30) is 0 while the compressor runs and 1 when the
#     unit has stopped.
#   - Electricity Price (display) (field 33) stays at 46, probably 0.46.
#
# Not mapped on purpose:
#   - dp 101 fields 6, 17, 20-23, 26, 29, 31: constant 0 / 1 / 40 or not
#     understood yet (field 26 changes between 0 and 107 and still has
#     to be identified).
#   - dp 140 (pg_es) holds a clock (year, month, day, hour, minute,
#     second), no energy values.
#   - dp 190 (pg80_fault) is all zero so far; dp 15 only knows Er09.
#   - reset (dp 125) and manual defrost (dp 130): not exposed.
# ====================================================
"""Model mapping for Effecta Air-IQ R290 (e1nde5j4)."""

MODEL_NAME = "Effecta Air-IQ R290 Heat Pump (e1nde5j4)"

# Sensor Types - read-only
SENSOR_TYPES = {
    "water_inlet_temperature": {
        "dp_id": 101,
        "code": "water_inlet_temperature",
        "raw_source": "pg120_status",
        "field_index": 0,
        "encoding": "int16_be",
        "name": "Water Inlet Temperature",
        "unit": "°C",
        "icon": "mdi:water-thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "water_outlet_temperature": {
        "dp_id": 101,
        "code": "water_outlet_temperature",
        "raw_source": "pg120_status",
        "field_index": 1,
        "encoding": "int16_be",
        "name": "Water Outlet Temperature",
        "unit": "°C",
        "icon": "mdi:water-thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "ambient_temperature": {
        "dp_id": 101,
        "code": "ambient_temperature",
        "raw_source": "pg120_status",
        "field_index": 12,
        "encoding": "int16_be",
        "name": "Ambient Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "exhaust_gas_temperature": {
        "dp_id": 101,
        "code": "exhaust_gas_temperature",
        "raw_source": "pg120_status",
        "field_index": 2,
        "encoding": "int16_be",
        "name": "Exhaust Gas Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "return_gas_temperature": {
        "dp_id": 101,
        "code": "return_gas_temperature",
        "raw_source": "pg120_status",
        "field_index": 3,
        "encoding": "int16_be",
        "name": "Return Gas Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "evaporator_coil_temperature": {
        "dp_id": 101,
        "code": "evaporator_coil_temperature",
        "raw_source": "pg120_status",
        "field_index": 4,
        "encoding": "int16_be",
        "name": "Evaporator Coil Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "cooling_coil_temperature": {
        "dp_id": 101,
        "code": "cooling_coil_temperature",
        "raw_source": "pg120_status",
        "field_index": 14,
        "encoding": "int16_be",
        "name": "Cooling Coil Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "water_tank_temperature": {
        "dp_id": 101,
        "code": "water_tank_temperature",
        "raw_source": "pg120_status",
        "field_index": 15,
        "encoding": "int16_be",
        "name": "Water Tank Temperature",
        "unit": "°C",
        "icon": "mdi:water-thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "total_effluent_temperature": {
        "dp_id": 101,
        "code": "total_effluent_temperature",
        "raw_source": "pg120_status",
        "field_index": 13,
        "encoding": "int16_be",
        "name": "Total Effluent Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "low_pressure_conversion_temperature": {
        "dp_id": 101,
        "code": "low_pressure_conversion_temperature",
        "raw_source": "pg120_status",
        "field_index": 8,
        "encoding": "int16_be",
        "name": "Low Pressure Conversion Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "main_expansion_valve_opening": {
        "dp_id": 101,
        "code": "main_expansion_valve_opening",
        "raw_source": "pg120_status",
        "field_index": 5,
        "encoding": "int16_be",
        "name": "Main Expansion Valve Opening",
        "unit": "steps",
        "icon": "mdi:valve",
        "state_class": "measurement",
    },
    "compressor_current": {
        "dp_id": 101,
        "code": "compressor_current",
        "raw_source": "pg120_status",
        "field_index": 16,
        "encoding": "int16_be",
        "name": "Compressor Current",
        "unit": "A",
        "icon": "mdi:current-ac",
        "device_class": "current",
        "state_class": "measurement",
    },
    "compressor_frequency": {
        "dp_id": 101,
        "code": "compressor_frequency",
        "raw_source": "pg120_status",
        "field_index": 18,
        "encoding": "int16_be",
        "name": "Compressor Frequency",
        "unit": "Hz",
        "icon": "mdi:sine-wave",
        "device_class": "frequency",
        "state_class": "measurement",
    },
    "compressor_target_frequency": {
        "dp_id": 101,
        "code": "compressor_target_frequency",
        "raw_source": "pg120_status",
        "field_index": 7,
        "encoding": "int16_be",
        "name": "Compressor Target Frequency",
        "unit": "Hz",
        "icon": "mdi:cosine-wave",
        "device_class": "frequency",
        "state_class": "measurement",
    },
    "dc_bus_voltage": {
        "dp_id": 101,
        "code": "dc_bus_voltage",
        "raw_source": "pg120_status",
        "field_index": 24,
        "encoding": "int16_be",
        "name": "DC Bus Voltage",
        "unit": "V",
        "icon": "mdi:flash",
        "device_class": "voltage",
        "state_class": "measurement",
    },
    "dc_fan_1_speed": {
        "dp_id": 101,
        "code": "dc_fan_1_speed",
        "raw_source": "pg120_status",
        "field_index": 9,
        "encoding": "int16_be",
        "name": "DC Fan 1 Speed",
        "unit": "rpm",
        "icon": "mdi:fan",
        "state_class": "measurement",
    },
    "low_pressure_sensor": {
        "dp_id": 101,
        "code": "low_pressure_sensor",
        "raw_source": "pg120_status",
        "field_index": 19,
        "encoding": "int16_be",
        "conversion": "value / 100",
        "name": "Low Pressure Sensor",
        "unit": "bar",
        "icon": "mdi:gauge",
        "device_class": "pressure",
        "state_class": "measurement",
    },
    "water_flow_rate": {
        "dp_id": 101,
        "code": "water_flow_rate",
        "raw_source": "pg120_status",
        "field_index": 10,
        "encoding": "int16_be",
        "conversion": "value / 100",
        "name": "Water Flow Rate",
        "unit": "m³/h",
        "icon": "mdi:water-pump",
        "state_class": "measurement",
    },
    "machine_power": {
        "dp_id": 101,
        "code": "machine_power",
        "raw_source": "pg120_status",
        "field_index": 11,
        "encoding": "int16_be",
        "name": "Machine Power",
        "unit": "W",
        "icon": "mdi:flash",
        "device_class": "power",
        "state_class": "measurement",
    },
    "heating_cooling_capacity": {
        # Estimate: |flow x delta-T|. Also shows a value during defrost / pump-only operation.
        "dp_id": 101,
        "code": "heating_cooling_capacity",
        "raw_source": "pg120_status",
        "field_index": 25,
        "encoding": "int16_be",
        "conversion": "value / 10",
        "name": "Heating/Cooling Capacity",
        "unit": "kW",
        "icon": "mdi:heat-pump",
        "device_class": "power",
        "state_class": "measurement",
    },
    "circulation_pump_target_speed": {
        "dp_id": 101,
        "code": "circulation_pump_target_speed",
        "raw_source": "pg120_status",
        "field_index": 27,
        "encoding": "int16_be",
        "name": "Circulation Pump Max Target Speed",
        "unit": "%",
        "icon": "mdi:pump",
        "state_class": "measurement",
    },
    "circulation_pump_speed": {
        "dp_id": 101,
        "code": "circulation_pump_speed",
        "raw_source": "pg120_status",
        "field_index": 28,
        "encoding": "int16_be",
        "conversion": "value / 10",
        "name": "Circulation Pump Current Speed",
        "unit": "%",
        "icon": "mdi:pump",
        "state_class": "measurement",
    },
    "heating_curve_target": {
        # Estimate, see the file header. Whole degrees.
        "dp_id": 101,
        "code": "heating_curve_target",
        "raw_source": "pg120_status",
        "field_index": 32,
        "encoding": "int16_be",
        "name": "Heating Curve Target",
        "unit": "°C",
        "icon": "mdi:chart-line",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "electricity_price_display": {
        # Estimate, see the file header.
        "dp_id": 101,
        "code": "electricity_price_display",
        "raw_source": "pg120_status",
        "field_index": 33,
        "encoding": "int16_be",
        "conversion": "value / 100",
        "name": "Electricity Price (Display)",
        "icon": "mdi:cash",
    },
    "p22_condensation_mode": {
        # P22. Same position as in the old f3w5t8 layout shifted by 8 fields.
        "dp_id": 120,
        "code": "p22_condensation_mode",
        "raw_source": "pg60_user_1",
        "field_index": 19,
        "encoding": "int32_be",
        "name": "Condensation Mode",
        "icon": "mdi:heat-wave",
        "value_map": {
            0: "Fixed",
            1: "Weather-compensated",
        },
    },
    "fixed_heating_setpoint": {
        # Setpoint used in fixed condensation mode (read-only).
        "dp_id": 120,
        "code": "fixed_heating_setpoint",
        "raw_source": "pg60_user_1",
        "field_index": 4,
        "encoding": "int32_be",
        "name": "Fixed Heating Setpoint (P05)",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
    },
    "fault_description": {
        # Tuya's schema knows one bitmap label: Er09 (communication fault).
        "dp_id": 15,
        "code": "fault",
        "name": "Fault Description",
        "icon": "mdi:alert-circle",
        "conversion": "', '.join(n for b, n in [(1,'Er09')] if value & b) or 'OK'",
    },
    "products_id": {
        "dp_id": 180,
        "code": "products_id",
        "name": "Product ID",
        "icon": "mdi:identifier",
    },
}

# Binary Sensor Types - read-only
BINARY_SENSOR_TYPES = {
    "fault": {
        "dp_id": 15,
        "code": "fault",
        "name": "Fault Status",
        "device_class": "problem",
        "conversion": "value != 0",
    },
    "standby": {
        # Estimate: 1 once the compressor has stopped, 0 while it runs.
        "dp_id": 101,
        "code": "standby",
        "raw_source": "pg120_status",
        "field_index": 30,
        "encoding": "int16_be",
        "name": "Standby",
        "icon": "mdi:sleep",
        "conversion": "value != 0",
    },
}

# Switch Types - read-write booleans
SWITCH_TYPES = {
    "switch": {
        "dp_id": 1,
        "code": "switch",
        "name": "Power",
        "icon": "mdi:power",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
}

# Number Types - read-write values (whole degrees)
NUMBER_TYPES = {
    "wth_set": {
        # Range as on the sibling model (e1nde5gc), not checked at its limits on this unit.
        "dp_id": 110,
        "code": "wth_set",
        "name": "Hot Water Temperature",
        "icon": "mdi:water-thermometer",
        "unit": "°C",
        "min_value": 28.0,
        "max_value": 65.0,
        "step": 1.0,
        "api_conversion": "value",
    },
    "heating_set": {
        "dp_id": 111,
        "code": "heating_set",
        "name": "Heating Temperature",
        "icon": "mdi:thermostat",
        "unit": "°C",
        "min_value": 15.0,
        "max_value": 70.0,
        "step": 1.0,
        "api_conversion": "value",
    },
    "cooling_set": {
        # Upper limit kept at 30 °C (the schema's 86 is the Fahrenheit range).
        "dp_id": 112,
        "code": "cooling_set",
        "name": "Cooling Temperature",
        "icon": "mdi:snowflake",
        "unit": "°C",
        "min_value": 7.0,
        "max_value": 30.0,
        "step": 1.0,
        "api_conversion": "value",
    },
}

# Select Types - read-write enums
SELECT_TYPES = {
    "mode": {
        "dp_id": 2,
        "code": "mode",
        "name": "Operation Mode",
        "icon": "mdi:hvac",
        "options": {
            "smart": "Smart",
            "strong": "Strong",
            "mute": "Mute",
        },
    },
    "work_mode": {
        "dp_id": 5,
        "code": "work_mode",
        "name": "Work Mode",
        "icon": "mdi:cog",
        "options": {
            "wth": "Hot Water",
            "heat": "Heating",
            "cool": "Cooling",
            "wth_heat": "Hot Water + Heating",
            "wth_cool": "Hot Water + Cooling",
        },
    },
    "temp_unit_convert": {
        "dp_id": 6,
        "code": "temp_unit_convert",
        "name": "Temperature Unit",
        "icon": "mdi:thermometer",
        "options": {
            "c": "Celsius",
            "f": "Fahrenheit",
        },
    },
}
