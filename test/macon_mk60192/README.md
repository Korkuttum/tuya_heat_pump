# Macon MK60192 native telemetry regression tests

Run in a Home Assistant Python environment (verified with HA 2026.8.3):

```sh
MACON_COMPONENT="$PWD/custom_components/tuya_heat_pump" python test/macon_mk60192/test_native.py
```

The suite imports real Home Assistant sensor/entity/platform classes and the
integration's DP-mapping methods. It uses fake telemetry and an isolated HA
instance under `/tmp`; it does not construct the Tuya transport, contact a
heat pump, or use credentials. Run in a separate Python process.

`map.csv` and `samples.json` contain three sanitized 80-byte status-block
pairs: idle, 50 Hz and 80 Hz. `delta_K` is the original fixture name; the
native difference sensor displays °C, which is numerically equal for a
temperature difference. Reserved slots are not exposed as entities.

Tests cover all 37 mapped fields plus both derived values and raw entities,
strict payload validation, delayed data, partial updates, offline behavior,
legacy sensor behavior, device attachment, listener cleanup and duplicate-free
re-registration. Tuple field indices derive a difference from a single payload.

Physical labels/scaling of inferred fields still need independent manufacturer
confirmation. Live tests confirmed receipt, decoding and updates on MK60192;
they do not establish equivalent behavior on every e1kt0dis variant.
