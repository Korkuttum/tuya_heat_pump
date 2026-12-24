"""Model mapping for Macon/Arctic Heat Pump (e1kt0dis)."""

MODEL_NAME = "Macon/Arctic Heat Pump (e1kt0dis)"
# ====================================================
# Macon/Arctic Heat Pump @superman22x
# ====================================================
# Plain DPs (switch/mode/fault/temp_unit_convert/setpoints/fre_mode/
# sample_fre_set) taken directly from this device's own typeSpec.
#
# DPs 116/117: 20 signed big-endian int32 fields per 80-byte status block.
# Mapping checked against three MK60192 captures (idle, 50 Hz and 80 Hz).
# Temperatures assume the observed Celsius configuration. Flow units and
# limit flag semantics remain unverified; expose those as raw diagnostics.
# Compressor power is not whole-system power; operation includes defrost.
#
# user_group_1-3, factory_group_1-6, tempset_group, timer_set_group and
# timer_en_group are raw config/schedule blocks, not live sensors —
# skipped.

SENSOR_TYPES = {
    "temp_current": {
        "dp_id": 3,
        "code": "temp_current",
        "name": "Current Temperature",
        "unit": "°C",
        "icon": "mdi:thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    "temp_current_f": {
        "dp_id": 26,
        "code": "temp_current_f",
        "name": "Hot Water Temperature (Hybrid Mode)",
        "unit": "°C",
        "icon": "mdi:water-thermometer",
        "device_class": "temperature",
        "state_class": "measurement",
    },
    # Fault Description (dp_id: 9) — decodes Tuya's 30-label bitmap into
    # readable fault codes, listing every active fault if more than one
    # bit is set at once.
    "fault": {
        "dp_id": 9,
        "code": "fault",
        "name": "Fault Description",
        "icon": "mdi:alert-circle",
        "conversion": (
            "', '.join(n for b, n in [(1,'E28_1'),(2,'E19'),(4,'E18'),"
            "(8,'E28_2'),(16,'E27'),(32,'r13'),(64,'E01'),(128,'E09'),"
            "(256,'E05'),(512,'E22'),(1024,'FA'),(2048,'P19'),(4096,'r06'),"
            "(8192,'r10'),(16384,'r11'),(32768,'r01'),(65536,'P11'),"
            "(131072,'P02'),(262144,'P06'),(524288,'P27'),(1048576,'PC'),"
            "(2097152,'P30'),(4194304,'P01'),(8388608,'E20'),(16777216,'E33'),"
            "(33554432,'E34'),(67108864,'EB'),(134217728,'EC'),"
            "(268435456,'P15'),(536870912,'P16')"
            "] if value & b) or 'OK'"
        ),
    },
}

# ====================================================
# BINARY SENSOR TYPES (read-only bool/bitmap - accessMode: "ro")
# ====================================================
BINARY_SENSOR_TYPES = {
    "fault": {
        "dp_id": 9,
        "code": "fault",
        "name": "Fault Status",
        "device_class": "problem",
        "conversion": "value != 0",
    },
}

# ====================================================
# SWITCH TYPES (read-write bool - accessMode: "rw")
# ====================================================
SWITCH_TYPES = {
    "switch": {
        "dp_id": 1,
        "code": "switch",
        "name": "Power",
        "icon": "mdi:power",
        "conversion": "value in [1, True, '1', 'true', 'on', 'yes', 'enable', 'open']",
    },
}

# ====================================================
# NUMBER TYPES (read-write value - accessMode: "rw")
# ====================================================
NUMBER_TYPES = {
    "temp_set_1": {
        "dp_id": 101,
        "code": "temp_set_1",
        "name": "Temperature Setpoint",
        "icon": "mdi:thermostat",
        "unit": "°C",
        "min_value": 0.0,
        "max_value": 194.0,
        "step": 1.0,
        "api_conversion": "value",
    },
    "temp_set_wth": {
        "dp_id": 102,
        "code": "temp_set_wth",
        "name": "Hot Water Setpoint (Hybrid Mode)",
        "icon": "mdi:water-thermometer",
        "unit": "°C",
        "min_value": 0.0,
        "max_value": 194.0,
        "step": 1.0,
        "api_conversion": "value",
    },
}

# ====================================================
# SELECT TYPES (read-write enum - accessMode: "rw")
# ====================================================
SELECT_TYPES = {
    # Mode (dp_id: 4) - ACC=Cooling, GW=Floor Heating, ACH=Fan Coil
    # Heating, WTH=Hot Water, AUTO=Auto, WTH_GW=Hot Water + Floor
    # Heating, WTH_ACC=Hot Water + Cooling
    "mode": {
        "dp_id": 4,
        "code": "mode",
        "name": "Mode",
        "icon": "mdi:hvac",
        "options": {
            "ACC": "Cooling",
            "GW": "Floor Heating",
            "ACH": "Fan Coil Heating",
            "WTH": "Hot Water",
            "AUTO": "Auto",
            "WTH_GW": "Hot Water + Floor Heating",
            "WTH_ACC": "Hot Water + Cooling",
        },
    },
    # Temperature Unit (dp_id: 17) - c, f
    "temp_unit_convert": {
        "dp_id": 17,
        "code": "temp_unit_convert",
        "name": "Temperature Unit",
        "icon": "mdi:thermometer",
        "options": {
            "c": "Celsius",
            "f": "Fahrenheit",
        },
    },
    # Frequency Mode (dp_id: 131) - 0=Eco, 1=Silent, 2=Strong
    "fre_mode": {
        "dp_id": 131,
        "code": "fre_mode",
        "name": "Frequency Mode",
        "icon": "mdi:speedometer",
        "options": {
            "0": "Eco",
            "1": "Silent",
            "2": "Strong",
        },
    },
    # Sample Frequency (dp_id: 130) — Tuya's own description marks this
    # "not shown in the app"; it only controls how often the device
    # reports its state, not device behavior. Exposed for completeness.
    "sample_fre_set": {
        "dp_id": 130,
        "code": "sample_fre_set",
        "name": "Sample Frequency",
        "icon": "mdi:timer-sync-outline",
        "options": {
            "0": "30s",
            "1": "60s",
            "2": "120s",
            "3": "180s",
            "4": "300s",
        },
    },
}

# Native read-only telemetry. Preserve the former wrapper's unique-ID suffixes
# so installations that already registered its children do not get duplicates.
# raw_source also enrolls these DPs in the coordinator's existing local read
# requests; no extra transport/session or configuration writes are needed.
_STATUS_FIELDS = (
    (116, 0, 'Indoor temperature', '°C'),
    (116, 1, 'Compressor frequency', 'Hz'),
    (116, 2, 'Compressor current', 'A'),
    (116, 3, 'DC voltage', 'V'),
    (116, 4, 'IPM temperature', '°C'),
    (116, 5, 'AC voltage', 'V'),
    (116, 6, 'AC current', 'A'),
    (116, 7, 'Compressor power', 'W'),
    (116, 8, 'Fan speed', 'rpm'),
    (116, 9, 'Main EEV', 'steps'),
    (116, 10, 'EVI EEV', 'steps'),
    (116, 11, 'High pressure', 'bar'),
    (116, 12, 'High pressure temperature', '°C'),
    (116, 13, 'Low pressure', 'bar'),
    (116, 14, 'Low pressure temperature', '°C'),
    (116, 16, 'EVI inlet temperature', '°C'),
    (116, 17, 'EVI outlet temperature', '°C'),
    (116, 18, 'Discharge temperature', '°C'),
    (116, 19, 'Coil temperature', '°C'),
    (117, 0, 'Ambient temperature', '°C'),
    (117, 2, 'Cold coil temperature', '°C'),
    (117, 3, 'Inlet water temperature', '°C'),
    (117, 4, 'Outlet water temperature', '°C'),
    (117, 5, 'Suction temperature', '°C'),
    (117, 6, 'Water tank temperature', '°C'),
    (117, 7, 'Main EE code', None),
    (117, 8, 'Main control verification code', None),
    (117, 9, 'Drive EE code', None),
    (117, 10, 'Flow feedback raw', None),
    (117, 11, 'AC current limit raw', None),
    (117, 12, 'AC voltage limit raw', None),
    (117, 13, 'Ambient limit raw', None),
    (117, 14, 'Discharge limit raw', None),
    (117, 15, 'Phase current limit raw', None),
    (117, 16, 'Evaporator limit raw', None),
    (117, 17, 'Condenser limit raw', None),
    (117, 18, 'High pressure limit raw', None),
)
_DEVICE_CLASSES = {
    "°C": "temperature", "Hz": "frequency", "A": "current",
    "V": "voltage", "W": "power", "bar": "pressure",
}

for _dp in (116, 117):
    _source = f"status_group_{_dp - 115}"
    SENSOR_TYPES[_source] = {
        "dp_id": _dp, "code": _source, "raw_source": _source,
        "payload_size": 80, "name": f"Macon Raw {_dp - 115}",
        "icon": "mdi:code-tags", "entity_category": "diagnostic",
    }

for _dp, _index, _name, _unit in _STATUS_FIELDS:
    _source = f"status_group_{_dp - 115}"
    _config = {
        "dp_id": _dp, "raw_source": _source, "payload_size": 80,
        "field_index": _index, "encoding": "int32_be", "name": _name,
    }
    if _unit is not None:
        _config.update(unit=_unit, state_class="measurement")
    if _unit in _DEVICE_CLASSES:
        _config["device_class"] = _DEVICE_CLASSES[_unit]
    if (_dp == 117 and 7 <= _index <= 18) or (
        _dp == 116 and _index in (3, 4, 9, 10, 12, 14, 16, 17)
    ):
        _config["entity_category"] = "diagnostic"
    SENSOR_TYPES[f"{_source}_mk60192_{_dp}_{_index}"] = _config

SENSOR_TYPES["status_group_1_mk60192_116_20"] = {
    "dp_id": 116, "raw_source": "status_group_1", "payload_size": 80,
    "field_index": 1, "encoding": "int32_be",
    "name": "Compressor operation", "icon": "mdi:heat-pump",
    "conversion": "'Running' if value > 0 else 'Idle'",
}
SENSOR_TYPES["status_group_2_mk60192_117_20"] = {
    "dp_id": 117, "raw_source": "status_group_2", "payload_size": 80,
    "field_index": (4, 3), "encoding": "int32_be",
    "name": "Water delta T", "icon": "mdi:delta",
    "unit": "°C", "state_class": "measurement",
    "conversion": "value[0] - value[1]",
}
