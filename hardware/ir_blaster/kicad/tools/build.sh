#!/bin/sh
# Full rebuild: schematic -> placement -> autoroute -> DRC.  FREEROUTING=/path/to/freerouting-1.9.0.jar
set -e
cd "$(dirname "$0")/.."
PY=/usr/bin/python3
$PY tools/gen_sch.py
$PY tools/gen_pcb.py
$PY tools/export_dsn.py
(cd routing && rm -f ir_blaster.ses && xvfb-run -a java -jar "${FREEROUTING:?set FREEROUTING}" -de ir_blaster.dsn -do ir_blaster.ses -mp 100 >/dev/null 2>&1; rm -rf logs)
$PY tools/route.py
$PY tools/drc.py
$PY tools/export_fab.py
