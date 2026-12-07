"""Import a Freerouting session (.ses) into ir_blaster.kicad_pcb, add GND stitching, refill zones.

    java -jar freerouting.jar -de routing/ir_blaster.dsn -do routing/ir_blaster.ses -mp 30
    /usr/bin/python3 tools/route.py

KiCad 7's ImportSpecctraSES needs the GUI, so the session file is parsed here.
"""
import math, os, re, sys
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from design import CX, CY, BOARD_D

PRJ = os.path.dirname(HERE)
PCB = os.path.join(PRJ, "ir_blaster.kicad_pcb")
SES = os.path.join(PRJ, "routing", "ir_blaster.ses")


def parse(text):
    toks = re.findall(r'\(|\)|"[^"]*"|[^\s()]+', text)
    stack = [[]]
    for t in toks:
        if t == "(":
            stack.append([])
        elif t == ")":
            x = stack.pop(); stack[-1].append(x)
        else:
            stack[-1].append(t.strip('"'))
    return stack[0][0]


def find(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def main():
    ses = parse(open(SES).read())
    routes = find(ses, "routes")[0]
    res = find(routes, "resolution")[0]
    per_um = float(res[2])                       # units per resolution unit
    unit_mm = {"um": 0.001, "mm": 1.0, "mil": 0.0254, "inch": 25.4}[res[1]] / per_um

    def P(x, y):
        return pcbnew.VECTOR2I(pcbnew.FromMM(float(x) * unit_mm), pcbnew.FromMM(-float(y) * unit_mm))

    board = pcbnew.LoadBoard(PCB)
    for t in list(board.GetTracks()):
        board.Remove(t)
    layers = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}
    vias = {}
    for ps in find(find(routes, "library_out")[0], "padstack") if find(routes, "library_out") else []:
        name = ps[1]
        m = re.search(r"(\d+):(\d+)_um", name)
        shape = find(ps, "shape")[0][1]
        dia = float(shape[2]) * unit_mm
        drill = float(m.group(2)) / 1000 if m else dia / 2
        vias[name] = (dia, drill)
    n_tr = n_via = 0
    for net in find(find(routes, "network_out")[0], "net"):
        ni = board.FindNet(net[1])
        for w in find(net, "wire"):
            path = find(w, "path")[0]
            layer, width = layers[path[1]], float(path[2]) * unit_mm
            pts = path[3:]
            pts = [pts[i:i + 2] for i in range(0, len(pts) - 1, 2)]
            for a, b in zip(pts, pts[1:]):
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(P(*a)); t.SetEnd(P(*b)); t.SetWidth(pcbnew.FromMM(width))
                t.SetLayer(layer); t.SetNet(ni); board.Add(t); n_tr += 1
        for v in find(net, "via"):
            dia, drill = vias.get(v[1], (0.6, 0.3))
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(P(v[2], v[3])); via.SetWidth(pcbnew.FromMM(dia)); via.SetDrill(pcbnew.FromMM(drill))
            via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); via.SetNet(ni); board.Add(via); n_via += 1

    # GND stitching vias on a ring, skipped where they would hit anything
    gnd = board.FindNet("GND")
    added = 0
    for r, n in ((28.0, 36), (17.0, 24)):
        for i in range(n):
            a = 2 * math.pi * (i + 0.5) / n
            if 160 <= math.degrees(a) <= 200:   # keep the sensor island thermally isolated
                continue
            pos = pcbnew.VECTOR2I(pcbnew.FromMM(CX + r * math.cos(a)), pcbnew.FromMM(CY + r * math.sin(a)))
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pos); via.SetWidth(pcbnew.FromMM(0.6)); via.SetDrill(pcbnew.FromMM(0.3))
            via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); via.SetNet(gnd)
            bb = via.GetBoundingBox(); bb.Inflate(pcbnew.FromMM(0.35))
            clash = any(f.GetBoundingBox(False, False).Intersects(bb) for f in board.GetFootprints()
                        if any(p.GetBoundingBox().Intersects(bb) for p in f.Pads())) or \
                any(t.GetBoundingBox().Intersects(bb) for t in board.GetTracks()) or \
                any(z.GetIsRuleArea() and z.HitTestFilledArea(pcbnew.F_Cu, pos) for z in board.Zones()) or \
                any(z.GetIsRuleArea() and z.Outline().Contains(pos) for z in board.Zones())
            if not clash:
                board.Add(via); added += 1

    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    print(f"imported {n_tr} track segments, {n_via} vias, {added} GND stitching vias")


if __name__ == "__main__":
    main()
