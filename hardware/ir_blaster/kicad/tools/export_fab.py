"""Write manufacturing files to fab/: Gerber + drill (zipped), BOM and CPL (JLCPCB/LCSC column format).

    /usr/bin/python3 tools/export_fab.py
"""
import csv, glob, os, subprocess, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from design import P

PRJ = os.path.dirname(HERE)
PCB = os.path.join(PRJ, "ir_blaster.kicad_pcb")
FAB = os.path.join(PRJ, "fab")
GER = os.path.join(FAB, "gerber")
SKIP = ("H", "FID")          # mounting holes and fiducials are not placed parts


def run(*a):
    subprocess.run(["kicad-cli", "pcb", "export", *a, PCB], check=True, capture_output=True)


def main():
    os.makedirs(GER, exist_ok=True)
    for f in glob.glob(os.path.join(GER, "*")):
        os.remove(f)
    run("gerbers", "--layers", "F.Cu,B.Cu,F.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
        "--subtract-soldermask", "--no-x2", "-o", GER + "/")
    run("drill", "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", "-o", GER + "/")
    with zipfile.ZipFile(os.path.join(FAB, "ir_blaster_gerber.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(os.path.join(GER, "*"))):
            z.write(f, os.path.basename(f))

    groups = {}
    for p in P:
        if p["ref"].startswith(SKIP):
            continue
        key = (p["value"], p["fp"].split(":")[1], p["mpn"], p["lcsc"])
        groups.setdefault(key, []).append(p["ref"])
    with open(os.path.join(FAB, "bom.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "Manufacturer Part", "Quantity", "LCSC Part #"])
        for (val, fp, mpn, lcsc), refs in groups.items():
            w.writerow([val, ",".join(refs), fp, mpn, len(refs), lcsc])

    pos = os.path.join(FAB, "pos.csv")
    run("pos", "--format", "csv", "--units", "mm", "--side", "both", "-o", pos)
    with open(pos) as f, open(os.path.join(FAB, "cpl.csv"), "w", newline="") as g:
        w = csv.writer(g)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for r in csv.DictReader(f):
            if not r["Ref"].startswith(SKIP):
                w.writerow([r["Ref"], r["PosX"] + "mm", r["PosY"] + "mm",
                            "Top" if r["Side"] == "top" else "Bottom", r["Rot"]])
    os.remove(pos)
    print("wrote", FAB)


if __name__ == "__main__":
    main()
