"""Single source of truth for the IR blaster board: parts, footprints, nets.

Both gen_sch.py (schematic) and gen_pcb.py (board) are generated from this file,
so the schematic and the PCB always carry the same netlist.
"""
import math

PROJECT = "ir_blaster"
TITLE = "ESP-01 IR Blaster"
REV = "1.0"

BOARD_D = 60.0          # round board diameter, mm
CX, CY = 100.0, 100.0   # board centre in KiCad coordinates

# part fields: ref, value, symbol lib_id, footprint, {pin: net}, mpn, sch block, sch (x, y)
P = []


def part(ref, value, sym, fp, pins, mpn="", block="", at=(0, 0), lcsc=""):
    P.append(dict(ref=ref, value=value, sym=sym, fp=fp, pins=pins, mpn=mpn,
                  block=block, at=at, lcsc=lcsc))


R0603 = "Resistor_SMD:R_0603_1608Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"

# ---------------- Power ----------------
usb = {p: "VBUS" for p in ("A4", "A9", "B4", "B9")}
usb.update({p: "GND" for p in ("A1", "A12", "B1", "B12", "S1")})
usb.update({"A5": "CC1", "B5": "CC2"})
usb.update({p: None for p in ("A6", "A7", "B6", "B7", "A8", "B8")})  # USB data unused
part("J1", "USB-C power", "Connector:USB_C_Receptacle_USB2.0_16P",
     "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", usb,
     "HRO TYPE-C-31-M-12", "power", (30.48, 78.74))
part("R1", "5.1k", "Device:R", R0603, {"1": "CC1", "2": "GND"}, "0603 1%", "power", (66.04, 66.04))
part("R2", "5.1k", "Device:R", R0603, {"1": "CC2", "2": "GND"}, "0603 1%", "power", (76.2, 66.04))
part("F1", "1.5A", "Device:Polyfuse", "Fuse:Fuse_1206_3216Metric", {"1": "VBUS", "2": "+5V"},
     "Littelfuse 1206L150 / SMD1206P150TF", "power", (88.9, 66.04))
part("D1", "SMAJ5.0CA", "Device:D_TVS", "Diode_SMD:D_SMA", {"1": "+5V", "2": "GND"},
     "SMAJ5.0CA", "power", (101.6, 76.2))
part("C1", "220uF 10V", "Device:C_Polarized", "Capacitor_SMD:CP_Elec_6.3x7.7",
     {"1": "+5V", "2": "GND"}, "Low-ESR alu 6.3x7.7", "power", (116.84, 66.04))
part("C2", "10uF", "Device:C", C0805, {"1": "+5V", "2": "GND"}, "X5R 16V", "power", (129.54, 66.04))
part("U1", "AP2112K-3.3", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5",
     {"1": "+5V", "2": "GND", "3": "+5V", "4": None, "5": "+3V3"},
     "Diodes AP2112K-3.3TRG1", "power", (152.4, 66.04))
part("C3", "10uF", "Device:C", C0805, {"1": "+3V3", "2": "GND"}, "X5R 10V", "power", (175.26, 66.04))
part("C4", "100uF 6.3V", "Device:C_Polarized", "Capacitor_SMD:CP_Elec_6.3x5.4",
     {"1": "+3V3", "2": "GND"}, "Low-ESR alu 6.3x5.4", "power", (187.96, 66.04))

# ---------------- ESP-01 socket ----------------
# ESP-01 header numbering (jdunmire/kicad-ESP8266): 1 TXD, 2 GND, 3 CH_PD, 4 GPIO2,
# 5 RST, 6 GPIO0, 7 VCC, 8 RXD
part("J2", "ESP-01", "ir_blaster:ESP-01", "ir_blaster:ESP-01_Socket",
     {"1": "IR_RX", "2": "GND", "3": "EN", "4": "SCL", "5": "RST", "6": "SDA", "7": "+3V3", "8": "IR_TX"},
     "2x4 female header 2.54mm, 8.5mm", "esp", (66.04, 142.24))
part("C5", "100nF", "Device:C", C0603, {"1": "+3V3", "2": "GND"}, "X7R", "esp", (25.4, 142.24))
part("R3", "10k", "Device:R", R0603, {"1": "+3V3", "2": "EN"}, "", "esp", (38.1, 127.0))
part("R4", "10k", "Device:R", R0603, {"1": "+3V3", "2": "RST"}, "", "esp", (38.1, 157.48))
part("SW1", "RESET", "Switch:SW_Push", "Button_Switch_SMD:SW_Push_1P1T_NO_CK_KMR2",
     {"1": "RST", "2": "GND"}, "C&K KMR221G 4.2x2.8 tactile", "esp", (40.64, 175.26))

# ---------------- IR transmitter: 8 LEDs, 4 strings of 2 ----------------
part("Q1", "AO3400A", "Transistor_FET:AO3400A", "Package_TO_SOT_SMD:SOT-23",
     {"1": "GATE", "2": "GND", "3": "IR_K"}, "AOS AO3400A", "irtx", (160.02, 182.88))
part("R5", "100", "Device:R", R0603, {"1": "IR_TX", "2": "GATE"}, "", "irtx", (127.0, 182.88))
part("R6", "10k", "Device:R", R0603, {"1": "GATE", "2": "GND"}, "", "irtx", (142.24, 195.58))
LED_FP = "LED_THT:LED_D5.0mm_Horizontal_O1.27mm_Z3.0mm_IRBlack"
LED_ANG = [22.5, 63.0, 117.0, 157.5, 202.5, 247.5, 292.5, 337.5]  # outward angles; wider gap at the USB-C
for s in range(4):
    a, b = 2 * s, 2 * s + 1
    part(f"R{7+s}", "10", "Device:R", R1206, {"1": "+5V", "2": f"S{s+1}A"},
         "1206 0.25W 1%", "irtx", (104.14 + s * 40.64, 129.54))
    part(f"D{2+a}", "TSAL6400", "Device:LED", LED_FP, {"2": f"S{s+1}A", "1": f"S{s+1}M"},
         "Vishay TSAL6400 940nm", "irtx", (104.14 + s * 40.64, 147.32))
    part(f"D{2+b}", "TSAL6400", "Device:LED", LED_FP, {"2": f"S{s+1}M", "1": "IR_K"},
         "Vishay TSAL6400 940nm", "irtx", (104.14 + s * 40.64, 160.02))

# ---------------- IR receiver ----------------
part("U2", "TSOP38238", "Interface_Optical:TSOP382xx", "OptoDevice:Vishay_MINICAST-3Pin",
     {"1": "IR_OUT", "2": "GND", "3": "VS_F"}, "Vishay TSOP38238", "irrx", (60.96, 223.52))
part("R11", "100", "Device:R", R0603, {"1": "+3V3", "2": "VS_F"}, "", "irrx", (96.52, 208.28))
part("C6", "4.7uF", "Device:C", C0603, {"1": "VS_F", "2": "GND"}, "X5R 10V", "irrx", (106.68, 220.98))
part("R12", "1k", "Device:R", R0603, {"1": "IR_OUT", "2": "IR_RX"}, "", "irrx", (96.52, 233.68))

# ---------------- Temperature / humidity ----------------
part("U3", "SHT40-AD1B", "Sensor_Humidity:SHT4x",
     "Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad",
     {"1": "SDA", "2": "SCL", "3": "+3V3", "4": "GND"}, "Sensirion SHT40-AD1B", "sens", (185.42, 223.52))
part("C7", "100nF", "Device:C", C0603, {"1": "+3V3", "2": "GND"}, "X7R", "sens", (205.74, 223.52))
part("R13", "4.7k", "Device:R", R0603, {"1": "+3V3", "2": "SDA"}, "", "sens", (149.86, 213.36))
part("R14", "4.7k", "Device:R", R0603, {"1": "+3V3", "2": "SCL"}, "", "sens", (160.02, 213.36))

# ---------------- Mechanical ----------------
for i in range(3):
    part(f"H{i+1}", "M2.5", "Mechanical:MountingHole", "MountingHole:MountingHole_2.7mm_M2.5",
         {}, "", "mech", (228.6 + i * 10.16, 223.52))
for i in range(2):
    part(f"FID{i+1}", "Fiducial", "Mechanical:Fiducial", "Fiducial:Fiducial_1mm_Mask2mm",
         {}, "", "mech", (228.6 + i * 10.16, 238.76))

# LCSC part numbers (checked in stock Dec 2026). Blank = choose/stock by hand before ordering:
# C1 (no 220uF/10V 6.3x7.7 SMD in stock), J2 (2x4 female header), SW1 (KMR221G out of stock),
# U3 (only SHT40 clones listed; source genuine Sensirion SHT40-AD1B).
LCSC = {
    "J1": "C165948", "R1": "C23186", "R2": "C23186", "F1": "C20802", "D1": "C19077524",
    "C2": "C15850", "C3": "C15850", "U1": "C23380830", "C4": "C970682", "C5": "C14663", "C7": "C14663",
    "R3": "C25804", "R4": "C25804", "R6": "C25804", "Q1": "C347475", "R5": "C22775", "R11": "C22775",
    "R7": "C17903", "R8": "C17903", "R9": "C17903", "R10": "C17903", "U2": "C141632", "C6": "C19666",
    "R12": "C21190", "R13": "C23162", "R14": "C23162",
    **{f"D{i}": "C94857" for i in range(2, 10)},
}
for _p in P:
    _p["lcsc"] = _p["lcsc"] or LCSC.get(_p["ref"], "")

POWER_NETS = {"+5V", "+3V3", "GND"}


def nets():
    out = {}
    for p in P:
        for pin, n in p["pins"].items():
            if n:
                out.setdefault(n, []).append((p["ref"], pin))
    return out


def polar(r, deg):
    a = math.radians(deg)
    return CX + r * math.cos(a), CY + r * math.sin(a)
