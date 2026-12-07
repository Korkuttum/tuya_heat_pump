"""Export routing/ir_blaster.dsn (run in its own process so the project's net classes are read fresh).

Footprint-level keepouts (SHT4x "no tracks under the sensor") make Freerouting treat those pads as
unreachable, so they are dropped from the routing copy only. The saved board keeps them and DRC checks them.
"""
import os
import pcbnew
PRJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
b = pcbnew.LoadBoard(os.path.join(PRJ, "ir_blaster.kicad_pcb"))
for fp in b.GetFootprints():
    for z in list(fp.Zones()):
        fp.Remove(z)
for z in list(b.Zones()):            # route GND with real tracks; the pours are added on top afterwards
    if not z.GetIsRuleArea():
        b.Remove(z)
assert pcbnew.ExportSpecctraDSN(b, os.path.join(PRJ, "routing", "ir_blaster.dsn"))
print("dsn exported")
