"""Run KiCad DRC on the board and print a summary (system python with pcbnew)."""
import collections, os, re, sys
import pcbnew
PRJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(PRJ, "drc_report.txt")
b = pcbnew.LoadBoard(os.path.join(PRJ, "ir_blaster.kicad_pcb"))
pcbnew.WriteDRCReport(b, out, pcbnew.EDA_UNITS_MILLIMETRES, True)
t = open(out).read()
print(dict(collections.Counter(re.findall(r"^\[(\w+)\]", t, re.M))))
