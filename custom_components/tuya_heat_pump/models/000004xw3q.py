# ====================================================
# U-Energy FLM-GH geothermal heat pump (FLM-GH003-HC32, 13 kW)
# @Allu500, issue #124
# Tuya modelId: 000004xw3q (product b3eg4ulpagdwpynh, category znrb)
# Ground source heat pump with heating, cooling and hot water. All values
# are plain data points with scale 0 (whole degrees), no raw blocks, so
# it works the same on the cloud and on a local connection.
#
# The other FLM-GH sizes (11 to 36 kW) most likely use the same control
# board, but only the FLM-GH003-HC32 has been checked.
#
# Names follow the cloud schema. Which of "Coil Temperature" (dp 23) and
# "Outlet Water Temperature" (dp 25) is which on this unit is not yet
# confirmed by the reporter.
#
# Not exposed on purpose:
#   - temp_unit_convert (dp 6): display unit of the unit itself.
#   - temp_set_f / temp_current_f (dp 34 / 35): Fahrenheit copies.
# ====================================================
"""Model mapping for U-Energy FLM-GH geothermal heat pump (000004xw3q)."""

MODEL_NAME = "U-Energy FLM-GH Geothermal Heat Pump (000004xw3q)"

# Sensor Types - read-only
SENSOR_TYPES = {
    "temp_current": {
        "dp_id": 16,
        "code": "temp_current",
        "name": "Current Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer-water",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "coiler_temp": {
        "dp_id": 23,
        "code": "coiler_temp",
        "name": "Coil Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "venting_temp": {
        "dp_id": 24,
        "code": "venting_temp",
        "name": "Discharge Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer-high",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "effluent_temp": {
        "dp_id": 25,
        "code": "effluent_temp",
        "name": "Outlet Water Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer-water",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "around_temp": {
        "dp_id": 26,
        "code": "around_temp",
        "name": "Ambient Temperature",
        "unit": "°C",
        "icon": "mdi:home-thermometer-outline",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "fault_description": {
        # Bitmap; the active faults are listed by name, 'OK' if none.
        "dp_id": 15,
        "code": "fault",
        "name": "Fault Codes",
        "icon": "mdi:alert-circle",
        "conversion": "', '.join(n for b, n in [(1,'High pressure'),(2,'Low pressure'),(4,'Water flow'),(8,'Power supply'),(16,'Cooling'),(32,'Heating'),(64,'Temperature difference'),(128,'Inlet temperature sensor'),(256,'Outlet temperature sensor'),(512,'Coil temperature sensor'),(1024,'Return temperature sensor'),(2048,'Communication'),(4096,'Ambient temperature sensor')] if int(value) & b) or 'OK'",
    },
}

# Binary Sensor Types - read-only
BINARY_SENSOR_TYPES = {
    "fault": {
        "dp_id": 15,
        "code": "fault",
        "name": "Fault",
        "device_class": "problem",
        "conversion": "int(value) != 0",
    },
    "compressor_state": {
        "dp_id": 27,
        "code": "compressor_state",
        "name": "Compressor",
        "icon": "mdi:heat-pump",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "four_valve_state": {
        "dp_id": 28,
        "code": "four_valve_state",
        "name": "4-Way Valve",
        "icon": "mdi:valve",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "draught_fan_state": {
        "dp_id": 29,
        "code": "draught_fan_state",
        "name": "Fan",
        "icon": "mdi:fan",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "pump_state": {
        "dp_id": 30,
        "code": "pump_state",
        "name": "Water Pump",
        "icon": "mdi:pump",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "ele_heating_state": {
        "dp_id": 32,
        "code": "ele_heating_state",
        "name": "Electric Heating",
        "icon": "mdi:radiator",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "defrost_state": {
        "dp_id": 33,
        "code": "defrost_state",
        "name": "Defrosting",
        "icon": "mdi:snowflake-melt",
        "device_class": "running",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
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
    "disinfection": {
        "dp_id": 9,
        "code": "disinfection",
        "name": "Disinfection",
        "icon": "mdi:bacteria",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "heater": {
        # Allows the backup electric heater (dp 32 shows when it runs).
        "dp_id": 101,
        "code": "heater",
        "name": "Electric Heater",
        "icon": "mdi:radiator",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
    "defrost": {
        "dp_id": 7,
        "code": "defrost",
        "name": "Manual Defrost",
        "icon": "mdi:snowflake-melt",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
}

# Number Types - read-write values (whole degrees)
NUMBER_TYPES = {
    "temp_set": {
        "dp_id": 4,
        "code": "temp_set",
        "name": "Target Temperature",
        "icon": "mdi:thermometer",
        "unit": "°C",
        "min_value": 10.0,
        "max_value": 75.0,
        "step": 1.0,
        "api_conversion": "int(value)",
    },
}

# Select Types - read-write enums
SELECT_TYPES = {
    "mode": {
        # "auto" is hot water only, cd / hd add hot water to cooling / heating
        # (as described by the reporter).
        "dp_id": 2,
        "code": "mode",
        "name": "Mode",
        "icon": "mdi:hvac",
        "options": {
            "cold": "Cooling",
            "heating": "Heating",
            "auto": "Hot Water",
            "cd": "Cooling + Hot Water",
            "hd": "Heating + Hot Water",
        },
    },
}

# Thermostat card (optional, Options > thermostat): power, current
# temperature and target. For the mode in the card choose "Mode" with
# heat = heating and cool = cold.
CLIMATE_HINTS = {
    "defaults": {
        "power": "switch",
        "current": "temp_current",
        "target": "temp_set",
    },
}
