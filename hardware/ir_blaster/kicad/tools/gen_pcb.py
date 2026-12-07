"""Generate ir_blaster.kicad_pcb (placement, outline, keepouts, zones) from design.py.

Run with the system python that has the KiCad `pcbnew` module:
    /usr/bin/python3 tools/gen_pcb.py
Routing is done afterwards (tools/route.py imports a Freerouting session).
"""
import json, math, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pcbnew
from design import P, PROJECT, TITLE, REV, CX, CY, BOARD_D, LED_ANG

PRJ = os.path.dirname(HERE)
PCB = os.path.join(PRJ, PROJECT + ".kicad_pcb")
FPLIB = "/usr/share/kicad/footprints/"
mm = pcbnew.FromMM
R = BOARD_D / 2


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def rot_vec(x, y, phi):
    """KiCad footprint rotation (CCW on screen, y down) applied to a local vector."""
    a = math.radians(phi)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def radial(fp_axis_x, r, theta):
    """Place a footprint whose body points along local +y so that it points outward at theta.
    fp_axis_x is the local x of the body axis (between the pads)."""
    phi = (90 - theta) % 360
    cx, cy = r * math.cos(math.radians(theta)), r * math.sin(math.radians(theta))
    ox, oy = rot_vec(fp_axis_x, 0, phi)
    return cx - ox, cy - oy, phi


# ---------------- placement (board-local mm, y down, centre = 0,0) ----------------
PL = {
    "J1": (0, 26.2, 0), "F1": (-2.6, 19.4, 0), "R1": (1.4, 19.8, 90), "R2": (3.2, 19.8, 90),
    "D1": (-1.0, 15.8, 0), "C1": (7.2, 12.6, 0),
    "U1": (-4.2, 10.6, 0), "C2": (-7.4, 10.6, 90), "C3": (-0.8, 10.6, 90),
    "C4": (-1.4, -0.4, 0), "C5": (-10.5, 7.0, 0),
    "J2": (-10.541, -3.81, 0),
    "R3": (-13.8, -1.6, 90), "R4": (-13.8, 1.6, 90), "SW1": (-11.0, -11.5, 0),
    "Q1": (1.0, -11.2, 0), "R5": (-2.2, -11.2, 90), "R6": (1.0, -14.0, 0),
    "R11": (-2.2, -20.4, 0), "C6": (2.2, -20.4, 0), "R12": (0.0, -17.6, 0),
    "U3": (-25.6, -1.2, 0), "C7": (-25.6, 1.6, 0),
    "R13": (-17.4, -1.6, 90), "R14": (-17.4, 1.6, 90),
}
for i, th in enumerate(LED_ANG):                       # D2..D9 on the rim
    PL[f"D{2+i}"] = radial(1.27, 19.8, th)
for s in range(4):                                     # string resistors next to the first LED
    th = LED_ANG[2 * s] - 6
    r = 16.6
    PL[f"R{7+s}"] = (r * math.cos(math.radians(th)), r * math.sin(math.radians(th)), (-th) % 180)
PL["R8"] = (-11.6, 11.6, 45)
PL["U2"] = radial(2.54, 25.0, 270)
for name, th, r in (("H1", 0, 25.3), ("H2", 135, 25.3), ("H3", 225, 25.3), ("FID1", 45, 26.0), ("FID2", 315, 26.0)):
    PL[name] = (r * math.cos(math.radians(th)), r * math.sin(math.radians(th)), 0)

ANT_KEEPOUT = (5.4, -7.6, 13.4, 7.6)      # under the ESP-01 PCB antenna (module elevated on header)
SLOT = (-21.6, -5.0, 5.0, 0.6)           # thermal slot: x, y from, y to, half width


FIXED = {"J1", "J2", "U2", "U3", "C7", "H1", "H2", "H3", "FID1", "FID2"} | {f"D{i}" for i in range(2, 10)}


def courtyard(fp):
    fp.BuildCourtyardCaches()
    return fp.GetCourtyard(pcbnew.F_Cu if False else pcbnew.F_CrtYd)


def collides(a, b):
    x = pcbnew.SHAPE_POLY_SET(a)
    x.BooleanIntersection(b, pcbnew.SHAPE_POLY_SET.PM_FAST)
    return x.OutlineCount() > 0 and x.Area() > mm(0.01) * mm(0.01)


def legal(fp, others):
    cy = courtyard(fp)
    bb = cy.BBox()
    for px, py in ((bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()), (bb.GetLeft(), bb.GetBottom()), (bb.GetRight(), bb.GetBottom())):
        x, y = pcbnew.ToMM(px) - CX, pcbnew.ToMM(py) - CY
        r = math.hypot(x, y)
        if r > R - 0.6:
            return False
        if abs(x - SLOT[0]) < SLOT[3] + 0.8 and SLOT[1] - 1.2 < y < SLOT[2] + 1.2:
            return False
    x1, y1, x2, y2 = ANT_KEEPOUT
    for pad in fp.Pads():
        p = pad.GetPosition(); x, y = pcbnew.ToMM(p.x) - CX, pcbnew.ToMM(p.y) - CY
        if x1 - 0.6 <= x <= x2 + 0.6 and y1 - 0.6 <= y <= y2 + 0.6:
            return False
    return not any(collides(cy, o) for o in others)


def legalize(board):
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    order = [p["ref"] for p in P if p["ref"] not in FIXED]
    done = [courtyard(fps[r]) for r in FIXED if r in fps]
    for ref in order:
        fp = fps[ref]
        x0, y0, rot0 = PL[ref]
        found = False
        for rad in [0] + [0.25 * k for k in range(1, 40)]:
            n = max(1, int(2 * math.pi * rad / 0.25)) if rad else 1
            for i in range(n):
                ang = 2 * math.pi * i / n
                for rot in (rot0, (rot0 + 90) % 360):
                    fp.SetPosition(V(CX + x0 + rad * math.cos(ang), CY + y0 + rad * math.sin(ang)))
                    fp.SetOrientationDegrees(rot)
                    if legal(fp, done):
                        found = True
                        break
                if found: break
            if found: break
        if not found:
            print("WARN: no legal spot for", ref)
            fp.SetPosition(V(CX + x0, CY + y0)); fp.SetOrientationDegrees(rot0)
        elif rad:
            print(f"  moved {ref} by {rad:.2f} mm")
        done.append(courtyard(fp))


def sch_uuids():
    txt = open(os.path.join(PRJ, PROJECT + ".kicad_sch")).read()
    out = {}
    for m in re.finditer(r'\(symbol \(lib_id "[^"]+"\).*?\(uuid ([0-9a-f-]+)\).*?\(reference "([^"]+)"\)', txt, re.S):
        out[m.group(2)] = m.group(1)
    return out


def main():
    board = pcbnew.NewBoard(PCB)
    ds = board.GetDesignSettings()
    board.SetCopperLayerCount(2)
    tb = board.GetTitleBlock()
    tb.SetTitle(TITLE); tb.SetRevision(REV); tb.SetDate("2026-12-07")
    uu = sch_uuids()

    nets = {}

    def net(n):
        if n not in nets:
            ni = pcbnew.NETINFO_ITEM(board, n)
            board.Add(ni)
            nets[n] = ni
        return nets[n]

    for p in P:
        nick, name = p["fp"].split(":")
        path = os.path.join(PRJ, "ir_blaster.pretty") if nick == "ir_blaster" else FPLIB + nick + ".pretty"
        fp = pcbnew.FootprintLoad(path, name)
        fp.SetFPID(pcbnew.LIB_ID(nick, name))
        fp.SetReference(p["ref"]); fp.SetValue(p["value"])
        if p["ref"] in uu:
            fp.SetPath(pcbnew.KIID_PATH("/" + uu[p["ref"]]))
        x, y, rot = PL[p["ref"]]
        board.Add(fp)
        fp.SetPosition(V(CX + x, CY + y))
        fp.SetOrientationDegrees(rot)
        if p["ref"] == "U3":
            # replace the footprint's track keepout with a pour keepout under the sensor (thermal isolation)
            for zz in list(fp.Zones()):
                fp.Remove(zz)
        for pad in fp.Pads():
            n = p["pins"].get(pad.GetNumber())
            if n:
                pad.SetNet(net(n))
        # reference designators go to the assembly (Fab) layer; silk stays clean for a product board
        ref_t = fp.Reference()
        ref_t.SetLayer(pcbnew.F_Fab); ref_t.SetTextSize(V(0.7, 0.7)); ref_t.SetTextThickness(mm(0.1))
        ref_t.SetPosition(fp.GetPosition())
        fp.Value().SetVisible(False)

    legalize(board)

    # outline
    c = pcbnew.PCB_SHAPE(board); c.SetShape(pcbnew.SHAPE_T_CIRCLE); c.SetLayer(pcbnew.Edge_Cuts)
    c.SetCenter(V(CX, CY)); c.SetEnd(V(CX + R, CY)); c.SetWidth(mm(0.1)); board.Add(c)
    # thermal slot: straight 1.2 mm stadium between the sensor island and the rest of the board
    sx, sy0, sy1, hw = SLOT
    pts = []
    for i in range(13):                                    # top cap
        a = math.pi + math.pi * i / 12
        pts.append((sx + hw * math.cos(a), sy0 + hw * math.sin(a)))
    for i in range(13):                                    # bottom cap
        a = math.pi * i / 12
        pts.append((sx + hw * math.cos(a), sy1 + hw * math.sin(a)))
    sl = pcbnew.PCB_SHAPE(board); sl.SetShape(pcbnew.SHAPE_T_POLY); sl.SetLayer(pcbnew.Edge_Cuts); sl.SetWidth(mm(0.1))
    sl.SetPolyPoints([V(CX + x, CY + y) for x, y in pts]); sl.SetFilled(False); board.Add(sl)
    kz = pcbnew.ZONE(board); kz.SetIsRuleArea(True)
    kls = pcbnew.LSET(); kls.AddLayer(pcbnew.F_Cu); kls.AddLayer(pcbnew.B_Cu); kz.SetLayerSet(kls)
    kz.SetDoNotAllowCopperPour(False); kz.SetDoNotAllowTracks(True); kz.SetDoNotAllowVias(True)
    kz.SetDoNotAllowPads(False); kz.SetDoNotAllowFootprints(False); kz.SetZoneName("SLOT_CLEARANCE")
    ko = kz.Outline(); ko.NewOutline()
    m = hw + 0.5
    for x, y in ((sx - m, sy0 - m), (sx + m, sy0 - m), (sx + m, sy1 + m), (sx - m, sy1 + m)):
        ko.Append(mm(CX + x), mm(CY + y))
    board.Add(kz)

    # no copper pour under / around the humidity sensor
    ux, uy, _ = PL["U3"]
    pz = pcbnew.ZONE(board); pz.SetIsRuleArea(True)
    pls = pcbnew.LSET(); pls.AddLayer(pcbnew.F_Cu); pls.AddLayer(pcbnew.B_Cu); pz.SetLayerSet(pls)
    pz.SetDoNotAllowCopperPour(True); pz.SetDoNotAllowTracks(False); pz.SetDoNotAllowVias(True)
    pz.SetDoNotAllowPads(False); pz.SetDoNotAllowFootprints(False); pz.SetZoneName("SENSOR_NO_POUR")
    po = pz.Outline(); po.NewOutline()
    for x, y in ((ux - 1.6, uy - 1.4), (ux + 1.6, uy - 1.4), (ux + 1.6, uy + 1.4), (ux - 1.6, uy + 1.4)):
        po.Append(mm(CX + x), mm(CY + y))
    board.Add(pz)

    # antenna keepout (both copper layers)
    z = pcbnew.ZONE(board); z.SetIsRuleArea(True)
    ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); ls.AddLayer(pcbnew.B_Cu); z.SetLayerSet(ls)
    z.SetDoNotAllowCopperPour(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
    z.SetDoNotAllowPads(True); z.SetDoNotAllowFootprints(False); z.SetZoneName("ESP01_ANTENNA")
    x1, y1, x2, y2 = ANT_KEEPOUT
    o = z.Outline(); o.NewOutline()
    for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
        o.Append(mm(CX + x), mm(CY + y))
    board.Add(z)

    # GND pours, both layers
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        g = pcbnew.ZONE(board); g.SetLayer(layer); g.SetNet(net("GND"))
        g.SetLocalClearance(mm(0.3)); g.SetMinThickness(mm(0.25))
        g.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        g.SetThermalReliefGap(mm(0.3)); g.SetThermalReliefSpokeWidth(mm(0.4))
        g.SetAssignedPriority(0)
        g.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = g.Outline(); o.NewOutline()
        for i in range(72):
            a = 2 * math.pi * i / 72
            o.Append(mm(CX + (R - 0.4) * math.cos(a)), mm(CY + (R - 0.4) * math.sin(a)))
        board.Add(g)

    # silkscreen
    def text(s, x, y, size, layer=pcbnew.F_SilkS, rot=0, bold=False):
        t = pcbnew.PCB_TEXT(board); t.SetText(s); t.SetLayer(layer)
        t.SetPosition(V(CX + x, CY + y)); t.SetTextSize(V(size, size)); t.SetTextThickness(mm(size * 0.15))
        t.SetTextAngleDegrees(rot); t.SetBold(bold)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        board.Add(t)
    text("RESET", PL["SW1"][0], PL["SW1"][1] - 2.6, 0.8)
    text("SHT40", -26.6, -4.3, 0.8)
    text("IR BLASTER", 0, -4.0, 2.0, pcbnew.B_SilkS, bold=True)
    text(f"ESP-01  rev {REV}  2026-12", 0, -0.8, 1.0, pcbnew.B_SilkS)
    text("8x 940nm  38kHz  5V 1A", 0, 1.6, 1.0, pcbnew.B_SilkS)
    text("IO0=SDA IO2=SCL RX=IR_TX TX=IR_RX", 0, 4.0, 0.8, pcbnew.B_SilkS)

    pcbnew.SaveBoard(PCB, board)

    # net classes + design rules in the project file (JLCPCB 2-layer capabilities, with margin)
    pro = os.path.join(PRJ, PROJECT + ".kicad_pro")
    j = json.load(open(pro))
    base = {"bus_width": 12, "clearance": 0.15, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6}
    classes = [dict(base, name="Default"),
               dict(base, name="Power", track_width=0.4, via_diameter=0.8, via_drill=0.4),
               dict(base, name="Supply", track_width=0.4),
               dict(base, name="Rail", track_width=0.3)]
    j.setdefault("net_settings", {})
    j["net_settings"].update({"classes": classes, "meta": {"version": 3},
                              "netclass_patterns": [
                                  {"netclass": "Power", "pattern": p} for p in ("+5V", "GND", "IR_K", "VBUS")] +
                              [{"netclass": "Supply", "pattern": p} for p in [f"S{i}{k}" for i in range(1, 5) for k in "AM"]] +
                              [{"netclass": "Rail", "pattern": "+3V3"}]})
    json.dump(j, open(pro, "w"), indent=2)
    print("placed", len(P), "footprints;", len(nets), "nets ->", PCB)


if __name__ == "__main__":
    main()
