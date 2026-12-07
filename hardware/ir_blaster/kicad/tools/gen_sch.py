"""Generate ir_blaster.kicad_sch from design.py (run with the system python that has kiutils)."""
import copy, os, sys, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from design import P, PROJECT, TITLE, REV, POWER_NETS
from kiutils.schematic import Schematic
from kiutils.symbol import SymbolLib
from kiutils.items.common import Position, Property, Effects, Font, Justify, Stroke, PageSettings, TitleBlock
from kiutils.items.schitems import (SchematicSymbol, LocalLabel, NoConnect, Connection, Text,
                                    SymbolProjectInstance, SymbolProjectPath, HierarchicalSheetInstance)

PRJ = os.path.dirname(HERE)
SYSLIB = "/usr/share/kicad/symbols/"
U = lambda: str(uuid.uuid4())
_libs = {}


def lib(nick):
    if nick not in _libs:
        path = os.path.join(PRJ, "ir_blaster.kicad_sym") if nick == "ir_blaster" else SYSLIB + nick + ".kicad_sym"
        _libs[nick] = {s.entryName: s for s in SymbolLib.from_file(path).symbols}
    return _libs[nick]


def flat(libid):
    nick, name = libid.split(":")
    s = lib(nick)[name]
    if s.extends:
        base = flat(f"{nick}:{s.extends}")
        new = copy.deepcopy(base)
        new.entryName = name
        new.properties = copy.deepcopy(s.properties)
        for u in new.units:
            u.entryName = name
    else:
        new = copy.deepcopy(s)
    new.extends = None
    new.libraryNickname = nick
    return new


def snap(v):
    return round(round(v / 1.27) * 1.27, 4)


sch = Schematic.create_new()
sch.uuid = U()
sch.version = 20230121
sch.generator = "eeschema"
sch.paper = PageSettings(paperSize="A3")
sch.titleBlock = TitleBlock(title=TITLE, date="2026-12-07", revision=REV,
                            comments={1: "ESP-01 IR blaster, 8x TSAL6400, TSOP38238, SHT40",
                                      2: "Generated from tools/design.py"})
sch.sheetInstances = [HierarchicalSheetInstance(instancePath="/", page="1")]
ROOT = "/" + sch.uuid
used = {}
pwr_count = [0]


def add_symbol(libid, ref, value, x, y, rot=0, fp="", fields=(), hidden_ref=False):
    if libid not in used:
        used[libid] = flat(libid)
    ls = used[libid]
    nick, name = libid.split(":")
    s = SchematicSymbol(libraryNickname=nick, entryName=name, position=Position(x, y, rot), unit=1,
                        inBom=not ref.startswith("#"), onBoard=not ref.startswith("#"), uuid=U())
    s.fieldsAutoplaced = True
    props = {p.key: p for p in ls.properties}
    for i, key in enumerate(["Reference", "Value", "Footprint", "Datasheet"]):
        lp = props.get(key)
        px, py, pa = (lp.position.X, lp.position.Y, lp.position.angle or 0) if lp else (0, 0, 0)
        if rot in (90, 270):
            px, py = (py, -px) if rot == 90 else (-py, px)
            pa = (pa + 90) % 180
        if rot == 180:
            px, py = -px, -py
        eff = copy.deepcopy(lp.effects) if lp else Effects(font=Font(height=1.27, width=1.27))
        val = {"Reference": ref, "Value": value, "Footprint": fp,
               "Datasheet": lp.value if lp else "~"}[key]
        if key in ("Footprint", "Datasheet") or (key == "Reference" and hidden_ref):
            eff.hide = True
        s.properties.append(Property(key=key, value=val, id=i, position=Position(x + px, y - py, pa), effects=eff))
    for j, (k, v) in enumerate(fields):
        s.properties.append(Property(key=k, value=v, id=4 + j, position=Position(x, y, 0),
                                     effects=Effects(font=Font(height=1.27, width=1.27), hide=True)))
    pins = []
    for u in ls.units:
        for p in u.pins:
            pins.append(p)
            s.pins[p.number] = U()
    s.instances = [SymbolProjectInstance(name=PROJECT, paths=[SymbolProjectPath(sheetInstancePath=ROOT, reference=ref, unit=1)])]
    sch.schematicSymbols.append(s)
    return pins


DIRS = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}   # lib pin angle -> outward direction (sch, y down)


def wire(a, b):
    sch.graphicalItems.append(Connection(type="wire", points=[Position(*a), Position(*b)],
                                         stroke=Stroke(width=0, type="default"), uuid=U()))


def power(net, x, y, d):
    """Power symbol whose pin is at (x, y), body pointing along d."""
    pwr_count[0] += 1
    if net == "GND":
        rot = {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[d]
    else:
        rot = {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[d]
    add_symbol(f"power:{net}", f"#PWR{pwr_count[0]:03d}", net, x, y, rot, hidden_ref=True)


def label(net, x, y, d):
    ang = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}[d]
    just = "left" if ang in (0, 90) else "right"
    sch.labels.append(LocalLabel(text=net, position=Position(x, y, ang),
                                 effects=Effects(font=Font(height=1.27, width=1.27), justify=Justify(horizontally=just)),
                                 uuid=U()))


for p in P:
    x, y = p["at"]
    fields = [("MPN", p["mpn"])] if p["mpn"] else []
    pins = add_symbol(p["sym"], p["ref"], p["value"], x, y, 0, p["fp"], fields)
    seen = {}
    for pin in pins:
        cx, cy = snap(x + pin.position.X), snap(y - pin.position.Y)
        net = p["pins"].get(pin.number, "MISSING")
        if (cx, cy) in seen:
            assert seen[(cx, cy)] == net, (p["ref"], pin.number)
            continue
        seen[(cx, cy)] = net
        if net == "MISSING":
            raise SystemExit(f"{p['ref']} pin {pin.number} not in design")
        if net is None:
            sch.noConnects.append(NoConnect(position=Position(cx, cy), uuid=U()))
            continue
        d = DIRS[int(pin.position.angle or 0)]
        L = 7.62 if d[1] == 0 else 2.54
        ex, ey = snap(cx + d[0] * L), snap(cy + d[1] * L)
        wire((cx, cy), (ex, ey))
        if net in POWER_NETS:
            power(net, ex, ey, d)
        else:
            label(net, ex, ey, d)

# power flags: +5V and GND are only fed by passive pins
for i, net in enumerate(["+5V", "GND"]):
    fx, fy = 200.66 + i * 12.7, 45.72
    power(net, fx, fy, (0, -1) if net != "GND" else (0, 1))
    pwr_count[0] += 1
    add_symbol("power:PWR_FLAG", f"#FLG{i+1:02d}", "PWR_FLAG", fx, fy, 180 if net != "GND" else 0, hidden_ref=True)

titles = {"power": (17.78, 45.72, "Güç: USB-C 5V, sigorta, TVS, 3.3V LDO"),
          "esp": (17.78, 116.84, "ESP-01 soketi"),
          "irtx": (99.06, 116.84, "IR verici: 8x TSAL6400, 4 dizi x 2 LED, ~190 mA/dizi"),
          "irrx": (17.78, 198.12, "IR alıcı (kod öğrenme)"),
          "sens": (139.7, 198.12, "Sıcaklık / nem (I2C, GPIO0=SDA, GPIO2=SCL)"),
          "mech": (220.98, 208.28, "Mekanik")}
for k, (tx, ty, t) in titles.items():
    sch.texts.append(Text(text=t, position=Position(tx, ty, 0),
                          effects=Effects(font=Font(height=2.0, width=2.0, bold=True), justify=Justify(horizontally="left")),
                          uuid=U()))
notes = ["Notlar:",
         "1. GPIO0/GPIO2 açılışta HIGH olmalı: I2C pull-up'ları (R13, R14) bunu sağlar.",
         "2. GPIO3(RX)=IR_TX, GPIO1(TX)=IR_RX: ESPHome'da logger baud_rate: 0. İlk yükleme modül çıkarılarak yapılır.",
         "3. LED dizisi: (5V - 2x1.5V - 0.1V) / 10R = ~190 mA tepe, 38 kHz %50 doluluk.",
         "4. U3 ısıl yalıtım yarığı ile ayrılmış adacıkta; üzerine konformal kaplama yapılmaz."]
for i, line in enumerate(notes):
    sch.texts.append(Text(text=line, position=Position(266.7, 116.84 + i * 3.81, 0),
                          effects=Effects(font=Font(height=1.5, width=1.5), justify=Justify(horizontally="left")), uuid=U()))

for libid, s in used.items():
    sch.libSymbols.append(s)
out = os.path.join(PRJ, PROJECT + ".kicad_sch")
sch.filePath = out
sch.to_file()
print("wrote", out, len(sch.schematicSymbols), "symbols")
