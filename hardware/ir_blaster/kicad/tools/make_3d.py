"""Build hardware/ir_blaster/index.html: interactive 3D view of the routed board + BOM + schematic.

    /usr/bin/python3 tools/make_3d.py
The board artwork (copper, mask, silk) is exported by kicad-cli and used as textures, so the
3D view shows the real routed layout; parts are modelled from their footprint dimensions.
"""
import base64, json, math, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pcbnew
from design import P, CX, CY, BOARD_D, REV
import gen_pcb

PRJ = os.path.dirname(HERE)
OUT = os.path.join(os.path.dirname(PRJ), "index.html")
TPL = os.path.join(HERE, "page_template.html")

COLORS = {  # layer: (ink, hole)
    "F.Cu": ("#176238", "#0b0f0d"), "F.Mask": ("#d9ad55", "#0b0f0d"), "F.SilkS": ("#f3f3ee", "#f3f3ee"),
    "B.Cu": ("#176238", "#0b0f0d"), "B.Mask": ("#d9ad55", "#0b0f0d"), "B.SilkS": ("#f3f3ee", "#f3f3ee"),
}


def layer_svgs():
    out, size = {}, None
    with tempfile.TemporaryDirectory() as td:
        for layer, (ink, hole) in COLORS.items():
            f = os.path.join(td, layer + ".svg")
            subprocess.run(["kicad-cli", "pcb", "export", "svg", "--layers", layer, "--black-and-white",
                            "--page-size-mode", "2", "--exclude-drawing-sheet", "-o", f,
                            os.path.join(PRJ, "ir_blaster.kicad_pcb")], check=True, capture_output=True)
            s = open(f).read()
            m = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', s)
            size = (float(m.group(1)), float(m.group(2)))
            s = s.replace("#000000", ink).replace("#FFFFFF", hole)
            s = re.sub(r"<title>.*?</title>", "", s, flags=re.S)
            out[layer] = "data:image/svg+xml;base64," + base64.b64encode(s.encode()).decode()
    return out, size


def schematic_svg():
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["kicad-cli", "sch", "export", "svg", "--exclude-drawing-sheet", "-o", td,
                        os.path.join(PRJ, "ir_blaster.kicad_sch")], check=True, capture_output=True)
        s = open(os.path.join(td, "ir_blaster.svg")).read()
    return "data:image/svg+xml;base64," + base64.b64encode(s.encode()).decode()


def board_data():
    b = pcbnew.LoadBoard(os.path.join(PRJ, "ir_blaster.kicad_pcb"))
    bb = b.GetBoundingBox()
    mpn = {p["ref"]: p["mpn"] for p in P}
    fps = []
    for f in b.GetFootprints():
        pos = f.GetPosition()
        fps.append(dict(ref=f.GetReference(), val=f.GetValue(), fp=str(f.GetFPID().GetLibItemName()),
                        x=round(pcbnew.ToMM(pos.x) - CX, 4), y=round(pcbnew.ToMM(pos.y) - CY, 4),
                        rot=round(f.GetOrientationDegrees(), 3), mpn=mpn.get(f.GetReference(), "")))
    tracks = sum(1 for t in b.GetTracks() if t.GetClass() == "PCB_TRACK")
    vias = sum(1 for t in b.GetTracks() if t.GetClass() == "PCB_VIA")
    return dict(r=BOARD_D / 2, x0=round(pcbnew.ToMM(bb.GetX()), 4), y0=round(pcbnew.ToMM(bb.GetY()), 4),
                cx=CX, cy=CY, slot=list(gen_pcb.SLOT), fps=fps, tracks=tracks, vias=vias)


def main():
    layers, size = layer_svgs()
    data = board_data()
    data["w"], data["h"] = size
    data["layers"] = layers
    data["rev"] = REV
    bom = {}
    for p in P:
        if p["ref"].startswith(("H", "FID")):
            continue
        key = (p["value"], p["fp"].split(":")[1], p["mpn"])
        bom.setdefault(key, []).append(p["ref"])
    data["bom"] = [dict(refs=", ".join(v), value=k[0], fp=k[1], mpn=k[2], qty=len(v)) for k, v in bom.items()]
    drc = open(os.path.join(PRJ, "drc_report.txt")).read()
    data["drc"] = {k: len(re.findall(rf"^\[{k}\]", drc, re.M)) for k in ("unconnected_items", "clearance", "courtyards_overlap")}
    html = open(TPL).read()
    html = html.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    html = html.replace("__SCHEMATIC__", schematic_svg())
    open(OUT, "w").write(html)
    print("wrote", OUT, f"{len(html)/1024:.0f} KiB")


if __name__ == "__main__":
    main()
