"""
Tuya RAW Explorer v2
====================
A read-only helper to find out what is hidden inside a Tuya device's
"raw" data points (large blocks of bytes that some heat pumps use for
their real status), and to send the result to the developer.

What it does
------------
* Connects through the Tuya cloud (Access ID / Access Secret) or directly
  over your local network (IP + local key), or opens saved files.
* Shows every data point; for raw data points every single byte, read in
  all common ways (byte, bits, 16-bit, 32-bit, both byte orders), and
  highlights what changed.
* Snapshots: save the state with a label ("Heating ON", "Hot water OFF")
  and the values the app shows at that moment, then compare two of them.
* Find a value: type a number you see in the app (for example 48 degrees)
  and it lists every place in the data that holds it; with values typed
  in several snapshots it keeps only the places that match all of them.
* Change log of every change while it runs.
* "Create file for developer": one zip with the snapshots and the change
  log, ready to attach to a GitHub issue. No keys or passwords are saved.

It never sends anything to the device: it only reads.

Run:   python raw_explorer_v2.py
Files: python raw_explorer_v2.py --diff A.txt B.txt
       python raw_explorer_v2.py --find 48 A.txt [B.txt ...]

Dependencies are installed on first use: requests (cloud), tinytuya (local).
"""

from __future__ import annotations

import ast
import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime

TOOL_VERSION = "2.0.0"
APP_TITLE = f"Tuya RAW Explorer v2 ({TOOL_VERSION})"

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = os.getcwd()

LOG_PATH = os.path.join(SCRIPT_DIR, "raw_explorer_v2.log")
SETTINGS_PATH = os.path.join(SCRIPT_DIR, "raw_explorer_v2_settings.json")
_LOG_LOCK = threading.Lock()
_HAS_CONSOLE = sys.stdout is not None and hasattr(sys.stdout, "write")


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] {msg}"
    with _LOG_LOCK:
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        if _HAS_CONSOLE:
            try:
                print(line, flush=True)
            except Exception:
                pass


def log_exception(prefix: str = "") -> None:
    buf = io.StringIO()
    traceback.print_exc(file=buf)
    log(f"{prefix}\n{buf.getvalue()}")


def ensure_package(pkg: str, imp: str | None = None) -> None:
    """Install a package with pip if it cannot be imported."""
    imp = imp or pkg
    try:
        __import__(imp)
        return
    except ImportError:
        pass
    log(f"Installing {pkg} ...")
    base = [sys.executable, "-m", "pip", "install", "--quiet", pkg]
    for extra in ([], ["--user"], ["--break-system-packages"]):
        try:
            subprocess.check_call(base + extra)
            __import__(imp)
            return
        except Exception:
            continue
    raise RuntimeError(
        f"Could not install '{pkg}'. Please run:\n\n    {sys.executable} -m pip install {pkg}"
    )


# =================================================================== #
# Core: decoding                                                       #
# =================================================================== #

# name, size, struct format, encoding name used by the integration (or None)
VIEWS = [
    ("u8", 1, "B", "uint8"),
    ("s8", 1, "b", None),
    ("u16 BE", 2, ">H", None),
    ("s16 BE", 2, ">h", "int16_be"),
    ("u16 LE", 2, "<H", None),
    ("s16 LE", 2, "<h", None),
    ("u32 BE", 4, ">I", None),
    ("s32 BE", 4, ">i", "int32_be"),
    ("u32 LE", 4, "<I", None),
    ("s32 LE", 4, "<i", None),
]
VIEW_BY_NAME = {v[0]: v for v in VIEWS}

# label, function, conversion expression for a model file
SCALES = [
    ("x1", lambda v: v, "value"),
    ("/10", lambda v: v / 10, "value / 10"),
    ("/100", lambda v: v / 100, "value / 100"),
    ("/2", lambda v: v / 2, "value / 2"),
    ("-40", lambda v: v - 40, "value - 40"),
    ("/10 -40", lambda v: v / 10 - 40, "value / 10 - 40"),
    ("F->C", lambda v: (v - 32) * 5 / 9, "(value - 32) * 5 / 9"),
    ("/10 F->C", lambda v: (v / 10 - 32) * 5 / 9, "(value / 10 - 32) * 5 / 9"),
    ("/100 F->C", lambda v: (v / 100 - 32) * 5 / 9, "(value / 100 - 32) * 5 / 9"),
]
SCALE_BY_NAME = {s[0]: s for s in SCALES}

_B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


def raw_bytes(value, dp_type: str | None = None) -> bytes | None:
    """The bytes of a raw data point, or None if the value is not raw."""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if not isinstance(value, str):
        return None
    s = value.strip()
    if dp_type == "raw" or (len(s) >= 8 and len(s) % 4 == 0 and _B64_RE.match(s)):
        try:
            data = base64.b64decode(s, validate=True)
        except (binascii.Error, ValueError):
            data = None
        if data is not None and (dp_type == "raw" or len(data) >= 4):
            return data
    if dp_type == "raw" and re.fullmatch(r"(?:[0-9a-fA-F]{2})+", s):
        return bytes.fromhex(s)
    return None


def read_view(data: bytes, offset: int, view: str) -> int | None:
    _name, size, fmt, _enc = VIEW_BY_NAME[view]
    if offset < 0 or offset + size > len(data):
        return None
    return struct.unpack_from(fmt, data, offset)[0]


def bits(byte: int) -> str:
    b = f"{byte:08b}"
    return b[:4] + " " + b[4:]


def bit_names(mask: int) -> str:
    """'bit 5 (0x20)' style list of the set bits of a mask."""
    return ", ".join(f"bit {i} (0x{1 << i:02X})" for i in range(8) if mask & (1 << i))


def ascii_char(byte: int) -> str:
    return chr(byte) if 32 <= byte < 127 else "."


def short_value(value, dp_type: str | None = None, limit: int = 48) -> str:
    data = raw_bytes(value, dp_type)
    if data is not None:
        return f"raw, {len(data)} bytes"
    s = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return s if len(s) <= limit else s[: limit - 3] + "..."


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# =================================================================== #
# Core: snapshots                                                      #
# =================================================================== #

def make_snapshot(label: str, dps: dict, codes: dict | None = None, types: dict | None = None,
                  source: str = "live", when: str | None = None, known: dict | None = None) -> dict:
    return {
        "label": label,
        "time": when or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": source,
        "dps": {str(k): v for k, v in dps.items()},
        "codes": {str(k): v for k, v in (codes or {}).items()},
        "types": {str(k): v for k, v in (types or {}).items()},
        "known": dict(known or {}),
    }


def dp_sort_key(dp: str):
    try:
        return (0, int(dp))
    except ValueError:
        return (1, dp)


def diff_states(old: dict, new: dict, types: dict | None = None) -> list[dict]:
    """Every change between two {dp: value} states.

    Raw data points are compared byte by byte; each change row carries
    the byte offset, old/new byte and the mask of the bits that flipped.
    """
    types = types or {}
    rows = []
    for dp in sorted(set(old) | set(new), key=dp_sort_key):
        a, b = old.get(dp), new.get(dp)
        if a == b:
            continue
        ra, rb = raw_bytes(a, types.get(dp)), raw_bytes(b, types.get(dp))
        if ra is not None and rb is not None:
            for i in range(max(len(ra), len(rb))):
                x = ra[i] if i < len(ra) else None
                y = rb[i] if i < len(rb) else None
                if x != y:
                    mask = (x ^ y) if x is not None and y is not None else 0
                    rows.append({"dp": dp, "offset": i, "old": x, "new": y, "mask": mask})
            if len(ra) != len(rb):
                rows.append({"dp": dp, "offset": None, "old": f"{len(ra)} bytes", "new": f"{len(rb)} bytes", "mask": 0})
        else:
            rows.append({"dp": dp, "offset": None, "old": a, "new": b, "mask": 0})
    return rows


def describe_change(row: dict) -> str:
    if row["offset"] is None:
        return f"{short_value(row['old'])} -> {short_value(row['new'])}"
    o, n = row["old"], row["new"]
    fmt = lambda v: "-" if v is None else f"{v} (0x{v:02X})"
    text = f"{fmt(o)} -> {fmt(n)}"
    if row["mask"] and bin(row["mask"]).count("1") <= 2:
        text += "   " + bit_names(row["mask"])
    return text


# =================================================================== #
# Core: finding a value                                                #
# =================================================================== #

def candidates(snapshot: dict, target: float, tol: float,
               views: list[str] | None = None, scales: list[str] | None = None) -> dict:
    """{(dp, offset, view, scale): (raw, result)} for every place holding target."""
    views = views or [v[0] for v in VIEWS]
    scales = scales or [s[0] for s in SCALES]
    found = {}
    types = snapshot.get("types", {})
    for dp, value in snapshot["dps"].items():
        data = raw_bytes(value, types.get(dp))
        if data is not None:
            for view in views:
                size = VIEW_BY_NAME[view][1]
                for off in range(0, len(data) - size + 1):
                    raw = read_view(data, off, view)
                    for sc in scales:
                        res = SCALE_BY_NAME[sc][1](raw)
                        if abs(res - target) <= tol:
                            found[(dp, off, view, sc)] = (raw, res)
        elif is_number(value):
            for sc in scales:
                res = SCALE_BY_NAME[sc][1](value)
                if abs(res - target) <= tol:
                    found[(dp, None, "plain", sc)] = (value, res)
    # The same byte read in several ways with the same result (48 as u8,
    # s8, u16 LE ...) is one place: keep only the simplest reading.
    order = {v[0]: i for i, v in enumerate(VIEWS)}
    best = {}
    for key, (raw, res) in found.items():
        dp, off, view, sc = key
        if off is None:
            continue
        group = (dp, off, sc, raw)
        if group not in best or order[view] < order[best[group][2]]:
            best[group] = key
    keep = set(best.values())
    # A 16/32-bit reading whose other bytes are 0 is that single byte again.
    for key in list(keep):
        dp, off, view, sc = key
        size = VIEW_BY_NAME[view][1]
        if size > 1 and 0 <= found[key][0] < 256:
            low = off if "LE" in view else off + size - 1
            if (dp, low, "u8", sc) in keep:
                keep.discard(key)
    return {k: v for k, v in found.items() if k[1] is None or k in keep}


def _rank(key, err, matched, varies):
    dp, off, view, sc = key
    simple_view = {"plain": 0, "u8": 0, "s16 BE": 1, "s32 BE": 1}.get(view, 2)
    simple_scale = [s[0] for s in SCALES].index(sc)
    return (-matched, 0 if varies else 1, round(err, 3), simple_view, simple_scale, dp_sort_key(dp), off or 0)


def find_value(snapshot: dict, target: float, tol: float = 0.5, limit: int = 500) -> list[dict]:
    found = candidates(snapshot, target, tol)
    rows = []
    for key, (raw, res) in found.items():
        rows.append({"key": key, "raw": raw, "result": res, "err": abs(res - target),
                     "matched": 1, "of": 1, "varies": False})
    rows.sort(key=lambda r: _rank(r["key"], r["err"], 1, False))
    return rows[:limit]


def find_across(snapshots: list[dict], name: str, tol: float = 0.5, limit: int = 500) -> list[dict]:
    """Places that hold the value typed as `name` in every snapshot that has one.

    Rows that also change between those snapshots (while the typed value
    changes) are ranked first: they follow the app, not just match once.
    """
    use = [s for s in snapshots if name in s.get("known", {})]
    if not use:
        return []
    per = [candidates(s, float(s["known"][name]), tol) for s in use]
    keys = set(per[0])
    for p in per[1:]:
        keys &= set(p)
    targets_vary = len({float(s["known"][name]) for s in use}) > 1
    rows = []
    for key in keys:
        raws = [p[key][0] for p in per]
        err = max(abs(p[key][1] - float(s["known"][name])) for p, s in zip(per, use))
        varies = targets_vary and len(set(raws)) > 1
        rows.append({"key": key, "raw": raws[-1], "result": per[-1][key][1], "err": err,
                     "matched": len(use), "of": len(use), "varies": varies})
    rows.sort(key=lambda r: _rank(r["key"], r["err"], r["matched"], r["varies"]))
    return rows[:limit]


def known_names(snapshots: list[dict]) -> list[str]:
    names = []
    for s in snapshots:
        for n in s.get("known", {}):
            if n not in names:
                names.append(n)
    return names


def parse_known(text: str) -> dict:
    """'Heating target = 50' lines -> {'Heating target': 50.0}."""
    out = {}
    for line in text.replace(";", "\n").splitlines():
        if "=" not in line and ":" not in line:
            continue
        name, _, val = line.replace(":", "=", 1).partition("=")
        name = name.strip()
        m = re.search(r"-?\d+(?:[.,]\d+)?", val)
        if name and m:
            out[name] = float(m.group(0).replace(",", "."))
    return out


def model_entry(key: tuple, codes: dict, name: str = "", unit: str = "") -> str:
    """A model-file entry (sensor) for a found place."""
    dp, off, view, sc = key
    conv = SCALE_BY_NAME[sc][2]
    slug = re.sub(r"[^a-z0-9]+", "_", (name or "value").lower()).strip("_") or "value"
    lines = [f'    "{slug}": {{', f'        "dp_id": {dp},', f'        "code": "{slug}",']
    if off is not None:
        enc = VIEW_BY_NAME[view][3]
        if enc is None:
            return (f"# {view} is not supported by the integration yet "
                    f"(supported: uint8, int16_be, int32_be).\n# Place: dp {dp}, byte {off}, {view}, {conv}")
        size = VIEW_BY_NAME[view][1]
        lines.append(f'        "raw_source": "{codes.get(dp, "dp_" + str(dp))}",')
        if off % size == 0:
            lines.append(f'        "field_index": {off // size},')
        else:
            lines.append(f'        "byte_offset": {off},')
        lines.append(f'        "encoding": "{enc}",')
    lines.append(f'        "name": "{name or "Value"}",')
    if unit:
        lines.append(f'        "unit": "{unit}",')
    if conv != "value":
        lines.append(f'        "conversion": "{conv}",')
    lines.append("    },")
    return "\n".join(lines)


# =================================================================== #
# Core: files                                                          #
# =================================================================== #

def _json_after(text: str, marker: str):
    i = text.find(marker)
    if i < 0:
        return None
    j = text.find("{", i)
    if j < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[j:])
        return obj
    except ValueError:
        return None


def _schema_from_model(model: dict | None) -> tuple[dict, dict, str | None]:
    codes, types, model_id = {}, {}, None
    if not model:
        return codes, types, model_id
    model_id = model.get("modelId")
    for svc in model.get("services", []):
        for p in svc.get("properties", []):
            if p.get("abilityId") is None:
                continue
            dp = str(p["abilityId"])
            codes[dp] = p.get("code")
            t = (p.get("typeSpec") or {}).get("type")
            if t:
                types[dp] = t
    return codes, types, model_id


def parse_text(text: str, name: str = "file") -> tuple[list[dict], dict]:
    """Snapshots from the text of a supported file, plus info (model id ...)."""
    info = {}
    stripped = text.lstrip()
    # this tool's own export
    if stripped.startswith("{") and '"snapshots"' in text[:2000]:
        obj = json.loads(text)
        info.update(obj.get("info", {}))
        return [dict(s, source=s.get("source", "file")) for s in obj["snapshots"]], info
    # tuya_api_test.py dump
    if "=== DEVICE PROPERTIES ===" in text:
        props = _json_after(text, "=== DEVICE PROPERTIES ===") or {}
        model = _json_after(text, "=== PARSED MODEL DATA ===")
        codes, types, model_id = _schema_from_model(model)
        if model_id:
            info["model_id"] = model_id
        dps = {}
        for p in (props.get("result") or {}).get("properties", []):
            dp = str(p["dp_id"])
            dps[dp] = p.get("value")
            codes.setdefault(dp, p.get("code"))
            if p.get("type"):
                types.setdefault(dp, p.get("type"))
        m = re.search(r"Generated:\s*(.+)", text)
        when = m.group(1).strip() if m else None
        return [make_snapshot(name, dps, codes, types, "file", when)], info
    # Home Assistant log with the integration's debug lines
    if "Instant update received" in text or "tuya_heat_pump" in text:
        state, snaps = {}, []
        for line in text.splitlines():
            m = re.search(r"Instant update received: (\{.*\})", line)
            if not m:
                continue
            try:
                dps = ast.literal_eval(m.group(1))
            except Exception:
                continue
            new = dict(state)
            new.update({str(k): v for k, v in dps.items()})
            if new != state:
                tm = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", line)
                when = tm.group(1) if tm else None
                snaps.append(make_snapshot(f"{name} {when[11:] if when else len(snaps) + 1}", new,
                                           source="log", when=when))
                state = new
        if snaps:
            if len(snaps) > 500:
                step = len(snaps) / 500
                snaps = [snaps[int(i * step)] for i in range(500)] + [snaps[-1]]
            return snaps, info
    # plain JSON: {"dps": {...}} or {"1": ..., "2": ...}
    if stripped.startswith("{"):
        obj = json.loads(text)
        dps = obj.get("dps", obj) if isinstance(obj, dict) else {}
        return [make_snapshot(name, dps, source="file")], info
    raise ValueError("unknown file format")


def load_file(path: str) -> tuple[list[dict], dict]:
    base = os.path.splitext(os.path.basename(path))[0]
    if zipfile.is_zipfile(path):
        snaps, info = [], {}
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.lower().endswith((".json", ".txt", ".log")) and not n.endswith("info.txt"):
                    try:
                        s, i = parse_text(z.read(n).decode("utf-8", "replace"), os.path.splitext(os.path.basename(n))[0])
                        snaps += s
                        info.update(i)
                    except ValueError:
                        continue
        if not snaps:
            raise ValueError("no data found in the zip file")
        return snaps, info
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_text(f.read(), base)


def events_between(snaps: list[dict]) -> list[dict]:
    """Change-log rows between consecutive snapshots."""
    out = []
    for a, b in zip(snaps, snaps[1:]):
        types = {**a.get("types", {}), **b.get("types", {})}
        for row in diff_states(a["dps"], b["dps"], types):
            out.append(dict(row, time=b["time"], code=b.get("codes", {}).get(row["dp"]) or a.get("codes", {}).get(row["dp"])))
    return out


def pick_key_snapshots(snaps: list[dict], limit: int = 60) -> list[dict]:
    """From a long log keep the first, the last and the moments where a
    rarely changing byte changed (a switch, a mode) - not every small
    temperature step."""
    if len(snaps) <= 30:
        return snaps
    counts = {}
    per_step = []
    for a, b in zip(snaps, snaps[1:]):
        keys = {(r["dp"], r["offset"]) for r in diff_states(a["dps"], b["dps"])}
        per_step.append(keys)
        for k in keys:
            counts[k] = counts.get(k, 0) + 1
    rare = {k for k, n in counts.items() if n <= 6}
    picked = [0] + [i + 1 for i, keys in enumerate(per_step) if keys & rare] + [len(snaps) - 1]
    picked = sorted(set(picked))[:limit]
    return [snaps[i] for i in picked]


def events_csv(events: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "dp", "code", "byte", "old", "new", "changed bits"])
    for e in events:
        w.writerow([e["time"], e["dp"], e.get("code") or "", "" if e["offset"] is None else e["offset"],
                    e["old"], e["new"], bit_names(e["mask"]) if e["mask"] else ""])
    return buf.getvalue()


def build_bundle(path: str, snapshots: list[dict], events: list[dict], info: dict) -> str:
    """Zip for the developer. Holds no keys, passwords or IP addresses."""
    meta = {"tool": APP_TITLE, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "python": sys.version.split()[0], **{k: v for k, v in info.items() if k in ("model_id", "product_id", "mode", "protocol")}}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("snapshots.json", json.dumps({"info": meta, "snapshots": snapshots}, indent=1, ensure_ascii=False))
        z.writestr("changes.csv", events_csv(events))
        lines = [f"{k}: {v}" for k, v in meta.items()]
        lines.append(f"snapshots: {len(snapshots)}")
        for s in snapshots:
            k = "; ".join(f"{n} = {v:g}" for n, v in s.get("known", {}).items())
            lines.append(f"  - {s['time']}  {s['label']}" + (f"  [{k}]" if k else ""))
        z.writestr("info.txt", "\n".join(lines) + "\n")
    return path


def default_export_dir() -> str:
    for d in (os.path.join(os.path.expanduser("~"), "Desktop"), os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop")):
        if os.path.isdir(d):
            return d
    return SCRIPT_DIR


# =================================================================== #
# Connections (read only)                                              #
# =================================================================== #

REGIONS = {
    "eu": "https://openapi.tuyaeu.com",
    "us": "https://openapi.tuyaus.com",
    "cn": "https://openapi.tuyacn.com",
    "in": "https://openapi.tuyain.com",
}


class CloudReader(threading.Thread):
    """Polls the cloud shadow properties (read only)."""

    def __init__(self, q, access_id, access_secret, region, device_id, interval):
        super().__init__(daemon=True)
        self.q, self.aid, self.secret = q, access_id, access_secret
        self.endpoint = REGIONS.get(region.strip().lower(), region.strip())
        self.device_id, self.interval = device_id, max(5.0, interval)
        self._halt = threading.Event()
        self.token, self.token_until = None, 0

    def stop(self):
        self._halt.set()

    def _sign(self, method, path, t, token=""):
        body_hash = hashlib.sha256(b"").hexdigest()
        msg = self.aid + token + t + f"{method}\n{body_hash}\n\n{path}"
        return hmac.new(self.secret.encode(), msg.encode(), hashlib.sha256).hexdigest().upper()

    def _get(self, path, with_token=True):
        import requests
        t = str(int(time.time() * 1000))
        token = self.token if with_token else ""
        hdrs = {"client_id": self.aid, "sign": self._sign("GET", path, t, token or ""), "t": t,
                "sign_method": "HMAC-SHA256"}
        if with_token:
            hdrs["access_token"] = token
        r = requests.get(self.endpoint + path, headers=hdrs, timeout=15)
        r.raise_for_status()
        d = r.json()
        if not d.get("success", True):
            raise RuntimeError(f"{d.get('code')}: {d.get('msg')}")
        return d

    def _token(self):
        if self.token and time.time() < self.token_until - 60:
            return
        d = self._get("/v1.0/token?grant_type=1", with_token=False)
        self.token = d["result"]["access_token"]
        self.token_until = time.time() + int(d["result"].get("expire_time", 3600))

    def run(self):
        try:
            ensure_package("requests")
            self._token()
            info = {"mode": "cloud"}
            codes, types = {}, {}
            try:
                d = self._get(f"/v2.0/cloud/thing/{self.device_id}/model")
                codes, types, model_id = _schema_from_model(json.loads(d["result"]["model"]))
                if model_id:
                    info["model_id"] = model_id
            except Exception as err:
                log(f"model request failed: {err}")
            try:
                d = self._get(f"/v1.0/devices/{self.device_id}")
                if d.get("result", {}).get("product_id"):
                    info["product_id"] = d["result"]["product_id"]
            except Exception as err:
                log(f"device info request failed: {err}")
            self.q.put(("info", info))
            self.q.put(("status", "Connected to the cloud"))
            while not self._halt.is_set():
                try:
                    self._token()
                    d = self._get(f"/v2.0/cloud/thing/{self.device_id}/shadow/properties")
                    dps = {}
                    for p in d["result"]["properties"]:
                        dp = str(p["dp_id"])
                        dps[dp] = p.get("value")
                        codes.setdefault(dp, p.get("code"))
                        if p.get("type"):
                            types.setdefault(dp, p["type"])
                    self.q.put(("data", dps, dict(codes), dict(types), True))
                except Exception as err:
                    self.q.put(("status", f"Cloud read failed: {err}"))
                    log(f"cloud poll failed: {err}")
                self._halt.wait(self.interval)
        except Exception as err:
            log_exception("cloud reader stopped")
            self.q.put(("error", f"Cloud connection failed:\n{err}"))


class LocalReader(threading.Thread):
    """Reads the device over the local network (read only)."""

    def __init__(self, q, ip, device_id, local_key, version, interval):
        super().__init__(daemon=True)
        self.q, self.ip, self.device_id, self.key = q, ip, device_id, local_key
        self.version, self.interval = version, max(2.0, interval)
        self._halt = threading.Event()

    def stop(self):
        self._halt.set()

    def _open(self, tinytuya, version):
        dev = tinytuya.Device(self.device_id, address=self.ip, local_key=self.key, version=version)
        dev.set_socketPersistent(True)
        dev.set_socketTimeout(5)
        st = dev.status()
        if not isinstance(st, dict) or "dps" not in st:
            raise RuntimeError(f"no data (protocol {version}): {st}")
        return dev, st

    def run(self):
        try:
            ensure_package("tinytuya")
            import tinytuya
            versions = [3.5, 3.4, 3.3, 3.2, 3.1] if self.version == "auto" else [float(self.version)]
            dev, st, last_err = None, None, None
            for v in versions:
                if self._halt.is_set():
                    return
                self.q.put(("status", f"Trying protocol {v} ..."))
                try:
                    dev, st = self._open(tinytuya, v)
                    self.version = v
                    break
                except Exception as err:
                    last_err = err
                    log(f"local open {v} failed: {err}")
            if dev is None:
                raise RuntimeError(f"{last_err}\n\nCheck the IP address, the local key and that the "
                                   "computer is in the same network as the device.")
            self.q.put(("info", {"mode": "local", "protocol": str(self.version)}))
            self.q.put(("status", f"Connected locally (protocol {self.version})"))
            self.q.put(("data", {str(k): v for k, v in st["dps"].items()}, {}, {}, False))
            dev.set_socketTimeout(1)
            next_poll = time.time() + self.interval
            asked_raw = False
            while not self._halt.is_set():
                try:
                    msg = dev.receive()
                    if isinstance(msg, dict) and isinstance(msg.get("dps"), dict):
                        self.q.put(("data", {str(k): v for k, v in msg["dps"].items()}, {}, {}, False))
                    if time.time() >= next_poll:
                        next_poll = time.time() + self.interval
                        dev.set_socketTimeout(5)
                        st = dev.status()
                        dev.set_socketTimeout(1)
                        if isinstance(st, dict) and isinstance(st.get("dps"), dict):
                            self.q.put(("data", {str(k): v for k, v in st["dps"].items()}, {}, {}, False))
                            if not asked_raw:
                                # some devices push large raw data points only on request
                                asked_raw = True
                                try:
                                    dev.updatedps([int(k) for k in st["dps"] if str(k).isdigit()])
                                except Exception:
                                    pass
                        elif isinstance(st, dict) and st.get("Error"):
                            self.q.put(("status", f"Local read failed: {st.get('Error')}"))
                        dev.heartbeat(nowait=True)
                except Exception as err:
                    self.q.put(("status", f"Local read failed: {err}"))
                    log(f"local poll failed: {err}")
                    self._halt.wait(2)
            try:
                dev.close()
            except Exception:
                pass
        except Exception as err:
            log_exception("local reader stopped")
            self.q.put(("error", f"Local connection failed:\n{err}"))


def normalize_scan(found: dict) -> list[dict]:
    """Rows (ip, id, version, product key) from a network scan result."""
    rows = []
    for ip, d in (found or {}).items():
        if not isinstance(d, dict):
            continue
        rows.append({
            "ip": d.get("ip") or ip,
            "id": d.get("gwId") or d.get("id") or "",
            "version": str(d.get("version") or ""),
            "product_key": d.get("productKey") or "",
        })
    rows.sort(key=lambda r: tuple(int(p) if p.isdigit() else 0 for p in r["ip"].split(".")))
    return rows


def scan_local(scantime: int = 10) -> list[dict]:
    """Listens for the broadcasts Tuya devices send on the local network.

    Passive: nothing is sent to the devices and no ports are probed.
    """
    ensure_package("tinytuya")
    import contextlib
    import tinytuya.scanner as scanner
    with contextlib.redirect_stdout(io.StringIO()):
        found = scanner.devices(verbose=False, scantime=scantime, color=False, poll=False, forcescan=False,
                                byID=False, show_timer=False, discover=True, assume_yes=True)
    return normalize_scan(found)


def cloud_local_key(access_id: str, access_secret: str, region: str, device_id: str) -> tuple[str, str]:
    """(local key, device name) of a device from the cloud."""
    ensure_package("requests")
    api = CloudReader(None, access_id, access_secret, region, device_id, 5)
    api._token()
    res = api._get(f"/v1.0/devices/{device_id}").get("result") or {}
    return res.get("local_key") or "", res.get("name") or ""


def load_settings() -> dict:
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(values: dict) -> None:
    """Saves only non-secret fields (never keys or passwords)."""
    safe = {k: v for k, v in values.items() if k in ("mode", "region", "device_id", "ip", "version", "interval")}
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(safe, f, indent=1)
    except Exception:
        pass


# =================================================================== #
# GUI                                                                  #
# =================================================================== #

HELP_TEXT = """How to use

1. Connect
   Click "Connect" and fill in the cloud details (Access ID, Access Secret,
   region, Device ID; the same as for the integration).
   For the local network choose "Local network" (or click "Switch to
   local"): with the cloud details filled in, the tool gets the local key
   from the cloud and finds the device in your network by itself; you
   only click Connect. You can also open saved files:
   a tuya_api_test.py dump, a Home Assistant log with debug logging of the
   integration, or a file made by this tool.

2. Look at the data
   "Live data" lists every data point. Click a raw data point to see all
   its bytes. Yellow = changed in the last seconds, light yellow = changed
   since you started. "Only changed bytes" hides the bytes that never move.

3. Save snapshots (the most useful part)
   Put the unit in a known state in the app (for example heating ON),
   wait until the values settle, click "Save snapshot", give it a name and
   type what the app shows, one per line, for example:
       Heating target = 50
       Water outlet = 48
   Repeat for other states (heating OFF, hot water ON, other target ...).
   Changing only one thing between two snapshots makes the comparison clear.

4. Compare and find
   "Snapshots": select two and click "Compare" to see exactly which bytes
   and bits changed.
   "Find a value": type a number from the app, or pick a name you typed in
   the snapshots to find the place that matches all of them.

5. Send it
   Click "Create file for developer". A zip is saved on your Desktop.
   Attach it to the GitHub issue. It holds no keys, passwords or IP address.

This tool only reads. It never changes anything on the device.
"""

SUGGESTED_LABELS = [
    "Unit OFF", "Unit ON", "Heating ON", "Heating OFF", "Hot water ON", "Hot water OFF",
    "Cooling ON", "Target changed", "Defrosting", "Error shown",
]


def run_gui(hook=None):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    class ConnectDialog(tk.Toplevel):
        CLOUD_KEYS = ("access_id", "access_secret", "region", "device_id")

        def __init__(self, master, settings, secrets=None):
            super().__init__(master)
            self.title("Connect")
            self.transient(master)
            self.resizable(False, False)
            self.result = None
            s = {**settings, **(secrets or {})}
            self.mode = tk.StringVar(value=s.get("mode", "cloud"))
            frm = ttk.Frame(self, padding=12)
            frm.pack(fill="both", expand=True)
            top = ttk.Frame(frm)
            top.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            ttk.Radiobutton(top, text="Cloud", variable=self.mode, value="cloud", command=self._mode).pack(side="left")
            ttk.Radiobutton(top, text="Local network", variable=self.mode, value="local", command=self._mode).pack(side="left", padx=12)
            self.vars, self.rows = {}, {}
            fields = [
                ("access_id", "Access ID", "cloud", False), ("access_secret", "Access Secret", "cloud", True),
                ("region", "Region (eu / us / cn / in)", "cloud", False),
                ("device_id", "Device ID", "both", False),
                ("ip", "IP address", "local", False), ("local_key", "Local key", "local", True),
                ("version", "Protocol (auto / 3.3 / 3.4 / 3.5)", "local", False),
                ("interval", "Read every (seconds)", "both", False),
            ]
            defaults = {"region": "eu", "version": "auto", "interval": "5"}
            for i, (key, text, mode, secret) in enumerate(fields, start=1):
                lab = ttk.Label(frm, text=text)
                var = tk.StringVar(value=str(s.get(key, defaults.get(key, ""))))
                ent = ttk.Entry(frm, textvariable=var, width=42, show="*" if secret else "")
                lab.grid(row=i, column=0, sticky="w", pady=2)
                ent.grid(row=i, column=1, sticky="we", pady=2)
                self.vars[key], self.rows[key] = var, (lab, ent, mode)

            # Local network: fill in IP, protocol and local key by itself
            # (local key from the cloud, IP and protocol from a scan).
            self.local_box = ttk.LabelFrame(frm, text="Local network", padding=8)
            self.local_box.grid(row=15, column=0, columnspan=2, sticky="we", pady=(10, 0))
            hb = ttk.Frame(self.local_box)
            hb.pack(fill="x")
            self.auto_btn = ttk.Button(hb, text="Find my device automatically", command=self._auto)
            self.auto_btn.pack(side="left")
            self.scan_btn = ttk.Button(hb, text="Scan network only", command=self._scan)
            self.scan_btn.pack(side="left", padx=6)
            self.help_var = tk.StringVar(value="Fill in the cloud details above (same as for the integration) and "
                                              "click 'Find my device automatically': the tool gets the local key "
                                              "from the cloud and finds the device in your network.")
            ttk.Label(self.local_box, textvariable=self.help_var, foreground="#555", wraplength=470,
                      justify="left").pack(anchor="w", pady=(6, 4))
            lf = ttk.Frame(self.local_box)
            lf.pack(fill="both", expand=True)
            self.scan_tree = ttk.Treeview(lf, columns=("IP", "Device ID", "Protocol", "Product"), show="headings", height=4)
            for c, w in (("IP", 110), ("Device ID", 190), ("Protocol", 60), ("Product", 120)):
                self.scan_tree.heading(c, text=c)
                self.scan_tree.column(c, width=w, anchor="w")
            self.scan_tree.pack(fill="both", expand=True)
            self.scan_tree.tag_configure("match", background="#d8f5d0")
            self.scan_tree.bind("<<TreeviewSelect>>", self._pick)
            self.scan_rows = []
            self._jobs = queue.Queue()
            self._pending = set()
            self._key_result = None
            self._scan_result = None
            self._auto_tried = False

            ttk.Label(frm, text="Keys are not saved. Only the device ID, IP, region and protocol are remembered.",
                      foreground="#666").grid(row=20, column=0, columnspan=2, sticky="w", pady=(8, 0))
            btns = ttk.Frame(frm)
            btns.grid(row=21, column=0, columnspan=2, sticky="e", pady=(10, 0))
            self.ok_btn = ttk.Button(btns, text="Connect", command=self._ok)
            self.ok_btn.pack(side="right")
            ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=6)
            self._mode()
            self.bind("<Return>", lambda e: self._ok())
            self.after(200, self._poll_jobs)
            self.grab_set()

        def _v(self, key):
            return self.vars[key].get().strip()

        def _cloud_ready(self):
            return all(self._v(k) for k in ("access_id", "access_secret", "region"))

        def _mode(self):
            if self.mode.get() == "local":
                self.local_box.grid()
                # switching to local with the cloud details at hand:
                # look the device up right away
                if not self._auto_tried and self._cloud_ready() and not (self._v("ip") and self._v("local_key")):
                    self.after(100, self._auto)
            else:
                self.local_box.grid_remove()

        # background jobs report back through a queue (Tk is not thread safe)
        def _poll_jobs(self):
            try:
                while True:
                    kind, payload = self._jobs.get_nowait()
                    if kind == "scan":
                        self._scan_done(payload)
                    elif kind == "key":
                        self._key_done(payload)
            except queue.Empty:
                pass
            try:
                self.after(200, self._poll_jobs)
            except tk.TclError:
                pass  # dialog closed

        def _busy(self, busy):
            for b in (self.auto_btn, self.scan_btn):
                b.configure(state="disabled" if busy else "normal")

        def _auto(self):
            if self._pending:
                return
            self._auto_tried = True
            self._key_result = self._scan_result = None
            if not self._cloud_ready():
                self.help_var.set("Cloud details missing: the local key cannot be fetched. Searching the network "
                                  "only; enter the local key by hand.")
                self._scan(auto=True)
                return
            self.help_var.set("Getting the local key from the cloud and looking for the device in your "
                              "network ... (about 10 seconds)")
            self._scan(auto=True)
            if self._v("device_id"):
                self._fetch_key()

        def _scan(self, auto=False):
            self._busy(True)
            self._pending.add("scan")
            if not auto:
                self._scan_result = None
                self.help_var.set("Listening for devices ... (about 10 seconds)")
            self.scan_tree.delete(*self.scan_tree.get_children())

            def job():
                try:
                    self._jobs.put(("scan", scan_local(10)))
                except Exception as err:
                    log_exception("scan failed")
                    self._jobs.put(("scan", err))
            threading.Thread(target=job, daemon=True).start()

        def _fetch_key(self):
            v = {k: self._v(k) for k in self.CLOUD_KEYS}
            self._pending.add("key")
            self._busy(True)

            def job():
                try:
                    self._jobs.put(("key", cloud_local_key(v["access_id"], v["access_secret"], v["region"], v["device_id"])))
                except Exception as err:
                    log(f"local key request failed: {err}")
                    self._jobs.put(("key", err))
            threading.Thread(target=job, daemon=True).start()

        def _scan_done(self, rows):
            self._pending.discard("scan")
            self._scan_result = rows
            if isinstance(rows, Exception):
                rows = []
            self.scan_rows = rows
            want = self._v("device_id")
            match = [i for i, r in enumerate(rows) if want and r["id"] == want]
            for i, r in enumerate(rows):
                self.scan_tree.insert("", "end", iid=str(i), tags=("match",) if i in match else (),
                                      values=(r["ip"], r["id"], r["version"], r["product_key"]))
            if match or (not want and len(rows) == 1):
                i = match[0] if match else 0
                self._fill_from(rows[i])
                self.scan_tree.selection_set(str(i))
                # Device ID was empty and only one device answered: now the
                # key can be fetched for it
                if not want and self._auto_tried and self._cloud_ready():
                    self._fetch_key()
            self._finish()

        def _key_done(self, res):
            self._pending.discard("key")
            self._key_result = res
            if not isinstance(res, Exception) and res[0]:
                self.vars["local_key"].set(res[0])
            self._finish()

        def _fill_from(self, r):
            self.vars["ip"].set(r["ip"])
            if r["id"]:
                self.vars["device_id"].set(r["id"])
            if r["version"]:
                self.vars["version"].set(r["version"])

        def _pick(self, _e=None):
            sel = self.scan_tree.selection()
            if not sel or self._pending:
                return
            r = self.scan_rows[int(sel[0])]
            changed = r["id"] and r["id"] != self._v("device_id")
            self._fill_from(r)
            if changed:
                self.vars["local_key"].set("")
                if self._cloud_ready():
                    self.help_var.set("Getting the local key of this device from the cloud ...")
                    self._fetch_key()
                    return
            self._finish()

        def _finish(self):
            """One plain message once the running lookups are done."""
            if self._pending:
                return
            self._busy(False)
            scan, key = self._scan_result, self._key_result
            have_ip, have_key = bool(self._v("ip")), bool(self._v("local_key"))
            name = key[1] if isinstance(key, tuple) and key[1] else "the device"
            parts = []
            if isinstance(scan, Exception):
                parts.append(f"The network scan failed ({scan}).")
            elif scan is not None and not have_ip:
                if scan:
                    parts.append(f"{len(scan)} device(s) answered, but not this Device ID. Click your device in "
                                 "the list, or check that the computer is in the same network.")
                else:
                    parts.append("No device answered the scan. The computer must be in the same network as "
                                 "the device (not a guest network or VPN). You can type the IP address.")
            if isinstance(key, Exception):
                parts.append(f"The local key could not be read from the cloud ({key}). Enter it by hand.")
            elif isinstance(key, tuple) and not key[0]:
                parts.append("The cloud did not return a local key for this device. Enter it by hand.")
            if have_ip and have_key:
                self.help_var.set(f"Ready: {name} found at {self._v('ip')} (protocol {self._v('version')}), "
                                  "local key filled in. Click Connect." + (" " + " ".join(parts) if parts else ""))
                self.ok_btn.focus_set()
            elif parts:
                self.help_var.set(" ".join(parts))
            elif scan is not None and have_ip:
                self.help_var.set("Device found. Enter the local key (or fill in the cloud details and click "
                                  "'Find my device automatically').")

        def _ok(self):
            v = {k: var.get().strip() for k, var in self.vars.items()}
            v["mode"] = self.mode.get()
            need = ["device_id"] + (["access_id", "access_secret", "region"] if v["mode"] == "cloud" else ["ip", "local_key"])
            missing = [k for k in need if not v[k]]
            if missing:
                messagebox.showerror("Missing", "Please fill in: " + ", ".join(missing), parent=self)
                return
            try:
                v["interval"] = str(max(1.0, float(v["interval"] or 5)))
            except ValueError:
                v["interval"] = "5"
            self.result = v
            self.destroy()

    class SnapshotDialog(tk.Toplevel):
        def __init__(self, master, label="", known=""):
            super().__init__(master)
            self.title("Save snapshot")
            self.transient(master)
            self.result = None
            frm = ttk.Frame(self, padding=12)
            frm.pack(fill="both", expand=True)
            ttk.Label(frm, text="Name of this state:").pack(anchor="w")
            self.label = ttk.Combobox(frm, values=SUGGESTED_LABELS, width=40)
            self.label.set(label)
            self.label.pack(anchor="w", fill="x")
            ttk.Label(frm, text="What does the app show now? One per line, e.g.  Heating target = 50\n"
                                "(optional, but it lets the tool find these values for you)").pack(anchor="w", pady=(10, 2))
            self.text = tk.Text(frm, width=48, height=7)
            self.text.insert("1.0", known)
            self.text.pack(fill="both", expand=True)
            btns = ttk.Frame(frm)
            btns.pack(anchor="e", pady=(10, 0))
            ttk.Button(btns, text="Save", command=self._ok).pack(side="right")
            ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=6)
            self.label.focus_set()
            self.grab_set()

        def _ok(self):
            label = self.label.get().strip() or datetime.now().strftime("Snapshot %H:%M:%S")
            self.result = (label, parse_known(self.text.get("1.0", "end")))
            self.destroy()

    class App:
        def __init__(self, root):
            self.root = root
            self.q = queue.Queue()
            self.reader = None
            self.paused = False
            self.state, self.codes, self.types = {}, {}, {}
            self.info = {}
            self.secrets = {}
            self.snapshots, self.events = [], []
            self.byte_changed = {}   # (dp, offset) -> last change time
            self.byte_bits = {}      # (dp, offset) -> OR of all flipped bits
            self.selected_dp = None
            self.search_rows = []
            root.title(APP_TITLE)
            root.geometry("1180x720")
            self._build()
            root.after(200, self._drain)
            root.after(1500, self._tick)
            root.protocol("WM_DELETE_WINDOW", self._close)

        # ------------------------------------------------------------ UI
        def _build(self):
            bar = ttk.Frame(self.root, padding=(8, 6))
            bar.pack(fill="x")
            ttk.Button(bar, text="Connect", command=self.connect).pack(side="left")
            ttk.Button(bar, text="Switch to local", command=lambda: self.connect("local")).pack(side="left", padx=4)
            ttk.Button(bar, text="Open file(s)", command=self.open_files).pack(side="left", padx=4)
            self.pause_btn = ttk.Button(bar, text="Pause", command=self.toggle_pause)
            self.pause_btn.pack(side="left", padx=4)
            ttk.Button(bar, text="Save snapshot", command=self.save_snapshot).pack(side="left", padx=(16, 4))
            ttk.Button(bar, text="Create file for developer", command=self.export_bundle).pack(side="left", padx=4)
            self.status = tk.StringVar(value="Not connected. Click Connect, or open a file.")
            ttk.Label(bar, textvariable=self.status, foreground="#555").pack(side="left", padx=16)

            self.nb = ttk.Notebook(self.root)
            self.nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self._build_live()
            self._build_snapshots()
            self._build_find()
            self._build_changes()
            help_frame = ttk.Frame(self.nb, padding=10)
            txt = tk.Text(help_frame, wrap="word", font=("TkDefaultFont", 10))
            txt.insert("1.0", HELP_TEXT)
            txt.configure(state="disabled")
            txt.pack(fill="both", expand=True)
            self.nb.add(help_frame, text="Help")

            style = ttk.Style()
            style.map("Treeview", background=[("selected", "#3874d8")])

        def _tree(self, parent, cols, widths, height=10):
            frame = ttk.Frame(parent)
            tree = ttk.Treeview(frame, columns=cols, show="headings", height=height)
            for c, w in zip(cols, widths):
                tree.heading(c, text=c)
                tree.column(c, width=w, anchor="w", stretch=c == cols[-1])
            sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=sb.set)
            tree.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            tree.tag_configure("hot", background="#ffe066")
            tree.tag_configure("warm", background="#fff6cc")
            tree.tag_configure("good", background="#d8f5d0")
            return frame, tree

        def _build_live(self):
            page = ttk.Frame(self.nb)
            self.nb.add(page, text="Live data")
            pw = ttk.PanedWindow(page, orient="horizontal")
            pw.pack(fill="both", expand=True)
            left = ttk.Frame(pw)
            right = ttk.Frame(pw)
            pw.add(left, weight=2)
            pw.add(right, weight=5)
            f, self.dp_tree = self._tree(left, ("DP", "Code", "Value", "Changed"), (45, 150, 170, 70), 25)
            f.pack(fill="both", expand=True)
            self.dp_tree.bind("<<TreeviewSelect>>", self._on_dp)

            opts = ttk.Frame(right)
            opts.pack(fill="x")
            self.only_changed = tk.BooleanVar(value=False)
            self.hide_zero = tk.BooleanVar(value=False)
            ttk.Checkbutton(opts, text="Only changed bytes", variable=self.only_changed, command=self._fill_bytes).pack(side="left")
            ttk.Checkbutton(opts, text="Hide bytes that are 0", variable=self.hide_zero, command=self._fill_bytes).pack(side="left", padx=10)
            self.raw_title = tk.StringVar(value="Select a raw data point on the left")
            ttk.Label(opts, textvariable=self.raw_title).pack(side="left", padx=10)
            cols = ("Byte", "Hex", "u8", "s8", "Bits", "ASCII", "u16 BE", "s16 BE", "u16 LE", "s32 BE", "Bits changed")
            f, self.byte_tree = self._tree(right, cols, (45, 40, 45, 45, 85, 45, 60, 60, 60, 90, 150), 22)
            f.pack(fill="both", expand=True)
            self.byte_tree.bind("<<TreeviewSelect>>", self._on_byte)
            self.byte_detail = tk.StringVar(value="")
            ttk.Label(right, textvariable=self.byte_detail, font=("Consolas", 10), justify="left").pack(anchor="w", pady=4)

        def _build_snapshots(self):
            page = ttk.Frame(self.nb, padding=4)
            self.nb.add(page, text="Snapshots")
            btns = ttk.Frame(page)
            btns.pack(fill="x", pady=(0, 4))
            ttk.Button(btns, text="Compare the 2 selected", command=self.compare).pack(side="left")
            ttk.Button(btns, text="Edit name / values", command=self.edit_snapshot).pack(side="left", padx=4)
            ttk.Button(btns, text="Show in Live data", command=self.show_snapshot).pack(side="left", padx=4)
            ttk.Button(btns, text="Delete", command=self.delete_snapshots).pack(side="left", padx=4)
            ttk.Label(btns, text="Tip: select two with Ctrl+click.", foreground="#666").pack(side="left", padx=12)
            f, self.snap_tree = self._tree(page, ("#", "Time", "Name", "Source", "Values from the app"), (35, 140, 200, 60, 500), 9)
            self.snap_tree.configure(selectmode="extended")
            f.pack(fill="x")
            self.cmp_title = tk.StringVar(value="")
            ttk.Label(page, textvariable=self.cmp_title, font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(8, 2))
            f, self.cmp_tree = self._tree(page, ("DP", "Code", "Byte", "Before", "After", "Bits that changed"), (45, 150, 50, 120, 120, 300), 14)
            f.pack(fill="both", expand=True)

        def _build_find(self):
            page = ttk.Frame(self.nb, padding=4)
            self.nb.add(page, text="Find a value")
            row = ttk.Frame(page)
            row.pack(fill="x")
            ttk.Label(row, text="Value from the app:").pack(side="left")
            self.find_value = tk.StringVar()
            e = ttk.Entry(row, textvariable=self.find_value, width=10)
            e.pack(side="left", padx=4)
            e.bind("<Return>", lambda ev: self.search_one())
            ttk.Label(row, text="tolerance").pack(side="left", padx=(8, 2))
            self.find_tol = tk.StringVar(value="0.5")
            ttk.Entry(row, textvariable=self.find_tol, width=5).pack(side="left")
            ttk.Button(row, text="Search current data", command=self.search_one).pack(side="left", padx=8)
            ttk.Separator(row, orient="vertical").pack(side="left", fill="y", padx=8)
            ttk.Label(row, text="or a value typed in snapshots:").pack(side="left")
            self.find_name = ttk.Combobox(row, width=24, state="readonly")
            self.find_name.pack(side="left", padx=4)
            ttk.Button(row, text="Search all snapshots", command=self.search_many).pack(side="left")
            self.find_title = tk.StringVar(value="Type a number shown in the app, e.g. a temperature.")
            ttk.Label(page, textvariable=self.find_title, foreground="#555").pack(anchor="w", pady=4)
            cols = ("DP", "Code", "Byte", "Read as", "Scale", "Raw", "Result", "Matches", "Follows the app")
            f, self.find_tree = self._tree(page, cols, (45, 140, 50, 70, 80, 80, 80, 70, 120), 20)
            f.pack(fill="both", expand=True)
            self.find_tree.bind("<Double-1>", lambda e: self.jump_to_found())
            btns = ttk.Frame(page)
            btns.pack(fill="x", pady=4)
            ttk.Button(btns, text="Show in Live data", command=self.jump_to_found).pack(side="left")
            ttk.Button(btns, text="Model entry for the selected row", command=self.show_entry).pack(side="left", padx=6)

        def _build_changes(self):
            page = ttk.Frame(self.nb, padding=4)
            self.nb.add(page, text="Change log")
            btns = ttk.Frame(page)
            btns.pack(fill="x", pady=(0, 4))
            ttk.Button(btns, text="Save as CSV", command=self.save_csv).pack(side="left")
            ttk.Button(btns, text="Clear", command=self.clear_events).pack(side="left", padx=4)
            f, self.ev_tree = self._tree(page, ("Time", "DP", "Code", "Byte", "Change"), (140, 45, 150, 50, 500), 25)
            f.pack(fill="both", expand=True)

        # ------------------------------------------------------- connection
        def connect(self, mode=None):
            settings = load_settings()
            if mode:
                settings["mode"] = mode
            dlg = ConnectDialog(self.root, settings, self.secrets)
            self.root.wait_window(dlg)
            v = dlg.result
            if not v:
                return
            save_settings(v)
            # kept in memory while the tool runs (so switching between cloud
            # and local needs no retyping); never written to disk
            self.secrets = {k: v[k] for k in ("access_id", "access_secret", "local_key") if v.get(k)}
            self.stop_reader()
            interval = float(v["interval"])
            if v["mode"] == "cloud":
                self.reader = CloudReader(self.q, v["access_id"], v["access_secret"], v["region"], v["device_id"], interval)
            else:
                self.reader = LocalReader(self.q, v["ip"], v["device_id"], v["local_key"], v["version"] or "auto", interval)
            self.status.set("Connecting ...")
            log(f"connecting ({v['mode']})")
            self.reader.start()

        def stop_reader(self):
            if self.reader is not None:
                self.reader.stop()
                self.reader = None

        def toggle_pause(self):
            self.paused = not self.paused
            self.pause_btn.configure(text="Resume" if self.paused else "Pause")

        def _drain(self):
            try:
                while True:
                    item = self.q.get_nowait()
                    kind = item[0]
                    if kind == "status":
                        self.status.set(item[1])
                    elif kind == "error":
                        self.status.set("Not connected")
                        messagebox.showerror("Connection", item[1])
                    elif kind == "info":
                        self.info.update(item[1])
                    elif kind == "data" and not self.paused:
                        _k, dps, codes, types, full = item
                        self.ingest(dps, codes, types, full)
            except queue.Empty:
                pass
            self.root.after(200, self._drain)

        def _tick(self):
            if self.selected_dp is not None and self.byte_changed:
                self._fill_bytes(keep_view=True)
            self.root.after(1500, self._tick)

        # ------------------------------------------------------------- data
        def ingest(self, dps, codes=None, types=None, full=False, when=None):
            self.codes.update({k: v for k, v in (codes or {}).items() if v})
            self.types.update(types or {})
            new = dict(dps) if full else {**self.state, **dps}
            if self.state:
                now = time.time()
                stamp = when or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                rows = diff_states(self.state, new, self.types)
                for r in rows:
                    if r["offset"] is not None:
                        self.byte_changed[(r["dp"], r["offset"])] = now
                        self.byte_bits[(r["dp"], r["offset"])] = self.byte_bits.get((r["dp"], r["offset"]), 0) | r["mask"]
                    else:
                        self.byte_changed[(r["dp"], None)] = now
                    ev = dict(r, time=stamp, code=self.codes.get(r["dp"]))
                    self.events.append(ev)
                    self._add_event_row(ev)
            self.state = new
            self._fill_dps()
            if self.selected_dp is not None:
                self._fill_bytes(keep_view=True)

        def _fill_dps(self):
            sel = self.selected_dp
            self.dp_tree.delete(*self.dp_tree.get_children())
            now = time.time()
            for dp in sorted(self.state, key=dp_sort_key):
                last = max([t for (d, _o), t in self.byte_changed.items() if d == dp] or [0])
                age = "" if not last else f"{int(now - last)} s ago"
                tag = "hot" if last and now - last < 10 else ("warm" if last else "")
                self.dp_tree.insert("", "end", iid=dp, values=(dp, self.codes.get(dp, ""), short_value(self.state[dp], self.types.get(dp)), age), tags=(tag,))
            if sel and self.dp_tree.exists(sel):
                self.dp_tree.selection_set(sel)

        def _on_dp(self, _e=None):
            sel = self.dp_tree.selection()
            if not sel:
                return
            self.selected_dp = sel[0]
            self._fill_bytes()

        def _fill_bytes(self, keep_view=False):
            dp = self.selected_dp
            if dp is None or dp not in self.state:
                return
            data = raw_bytes(self.state[dp], self.types.get(dp))
            top = self.byte_tree.yview()[0] if keep_view else 0
            sel = self.byte_tree.selection()
            self.byte_tree.delete(*self.byte_tree.get_children())
            if data is None:
                self.raw_title.set(f"DP {dp} is not a raw data point: {short_value(self.state[dp], limit=200)}")
                return
            self.raw_title.set(f"DP {dp} ({self.codes.get(dp, '?')}): {len(data)} bytes")
            now = time.time()
            for i, byte in enumerate(data):
                last = self.byte_changed.get((dp, i))
                if self.only_changed.get() and not last:
                    continue
                if self.hide_zero.get() and byte == 0 and not last:
                    continue
                tag = "hot" if last and now - last < 10 else ("warm" if last else "")
                fmt = lambda v: "" if v is None else str(v)
                mask = self.byte_bits.get((dp, i), 0)
                self.byte_tree.insert("", "end", iid=f"b{i}", tags=(tag,), values=(
                    i, f"{byte:02X}", byte, read_view(data, i, "s8"), bits(byte), ascii_char(byte),
                    fmt(read_view(data, i, "u16 BE")), fmt(read_view(data, i, "s16 BE")),
                    fmt(read_view(data, i, "u16 LE")), fmt(read_view(data, i, "s32 BE")),
                    bit_names(mask) if mask else ""))
            for s in sel:
                if self.byte_tree.exists(s):
                    self.byte_tree.selection_set(s)
            if keep_view:
                self.byte_tree.yview_moveto(top)

        def _on_byte(self, _e=None):
            sel = self.byte_tree.selection()
            dp = self.selected_dp
            if not sel or dp is None:
                return
            i = int(sel[0][1:])
            data = raw_bytes(self.state[dp], self.types.get(dp))
            if data is None or i >= len(data):
                return
            parts = []
            for name, _size, _fmt, enc in VIEWS:
                v = read_view(data, i, name)
                if v is not None:
                    parts.append(f"{name}={v}")
            hints = [f"uint8 field_index {i}"]
            if i % 2 == 0:
                hints.append(f"int16_be field_index {i // 2}")
            if i % 4 == 0:
                hints.append(f"int32_be field_index {i // 4}")
            self.byte_detail.set(f"Byte {i}: {bits(data[i])}\n  " + "  ".join(parts[:5]) + "\n  " +
                                 "  ".join(parts[5:]) + "\n  In a model file: " + ", ".join(hints))

        def _add_event_row(self, ev):
            off = "" if ev["offset"] is None else ev["offset"]
            self.ev_tree.insert("", 0, values=(ev["time"], ev["dp"], ev.get("code") or "", off, describe_change(ev)))

        # -------------------------------------------------------- snapshots
        def save_snapshot(self):
            if not self.state:
                messagebox.showinfo("Snapshot", "There is no data yet. Connect or open a file first.")
                return
            dlg = SnapshotDialog(self.root)
            self.root.wait_window(dlg)
            if not dlg.result:
                return
            label, known = dlg.result
            self.snapshots.append(make_snapshot(label, self.state, self.codes, self.types, self.info.get("mode", "live"), known=known))
            self._fill_snapshots()
            self.status.set(f"Snapshot '{label}' saved ({len(self.snapshots)} in total)")

        def _fill_snapshots(self):
            self.snap_tree.delete(*self.snap_tree.get_children())
            for i, s in enumerate(self.snapshots):
                k = "; ".join(f"{n} = {v:g}" for n, v in s.get("known", {}).items())
                self.snap_tree.insert("", "end", iid=str(i), values=(i + 1, s["time"], s["label"], s.get("source", ""), k))
            names = known_names(self.snapshots)
            self.find_name.configure(values=names)
            if names and not self.find_name.get():
                self.find_name.set(names[0])

        def _selected_snaps(self):
            return [int(x) for x in self.snap_tree.selection()]

        def compare(self):
            sel = self._selected_snaps()
            if len(sel) != 2:
                messagebox.showinfo("Compare", "Select exactly two snapshots (Ctrl+click).")
                return
            a, b = self.snapshots[min(sel)], self.snapshots[max(sel)]
            types = {**a.get("types", {}), **b.get("types", {}), **self.types}
            codes = {**a.get("codes", {}), **b.get("codes", {}), **self.codes}
            rows = diff_states(a["dps"], b["dps"], types)
            self.cmp_tree.delete(*self.cmp_tree.get_children())
            self.cmp_title.set(f"'{a['label']}'  ->  '{b['label']}':  {len(rows)} change(s)")
            fmt = lambda v: "-" if v is None else (f"{v} (0x{v:02X})" if isinstance(v, int) and not isinstance(v, bool) else short_value(v))
            for r in rows:
                off = "" if r["offset"] is None else r["offset"]
                self.cmp_tree.insert("", "end", values=(r["dp"], codes.get(r["dp"], ""), off, fmt(r["old"]), fmt(r["new"]),
                                                        bit_names(r["mask"]) if r["mask"] else ""))

        def edit_snapshot(self):
            sel = self._selected_snaps()
            if len(sel) != 1:
                messagebox.showinfo("Edit", "Select one snapshot.")
                return
            s = self.snapshots[sel[0]]
            known = "\n".join(f"{n} = {v:g}" for n, v in s.get("known", {}).items())
            dlg = SnapshotDialog(self.root, s["label"], known)
            self.root.wait_window(dlg)
            if dlg.result:
                s["label"], s["known"] = dlg.result
                self._fill_snapshots()

        def show_snapshot(self):
            sel = self._selected_snaps()
            if len(sel) != 1:
                messagebox.showinfo("Show", "Select one snapshot.")
                return
            s = self.snapshots[sel[0]]
            if self.reader is not None and not self.paused:
                self.toggle_pause()
            self.codes.update({k: v for k, v in s.get("codes", {}).items() if v})
            self.types.update(s.get("types", {}))
            self.state = dict(s["dps"])
            self._fill_dps()
            self._fill_bytes(keep_view=True)
            self.status.set(f"Showing snapshot '{s['label']}'" + (" (live reading paused)" if self.reader else ""))
            self.nb.select(0)

        def delete_snapshots(self):
            sel = self._selected_snaps()
            if not sel or not messagebox.askyesno("Delete", f"Delete {len(sel)} snapshot(s)?"):
                return
            for i in sorted(sel, reverse=True):
                del self.snapshots[i]
            self._fill_snapshots()

        # ------------------------------------------------------------ files
        def open_files(self):
            paths = filedialog.askopenfilenames(title="Open data files", filetypes=[
                ("Data files", "*.txt *.log *.json *.zip"), ("All files", "*.*")])
            if not paths:
                return
            added, errors = 0, []
            for p in paths:
                try:
                    snaps, info = load_file(p)
                except Exception as err:
                    errors.append(f"{os.path.basename(p)}: {err}")
                    continue
                self.info.update(info)
                for s in snaps:
                    self.codes.update({k: v for k, v in s.get("codes", {}).items() if v})
                    self.types.update(s.get("types", {}))
                if len(snaps) > 1:
                    for ev in events_between(snaps):
                        self.events.append(ev)
                        self._add_event_row(ev)
                    snaps = pick_key_snapshots(snaps)
                self.snapshots += snaps
                added += len(snaps)
            self._fill_snapshots()
            if added and self.reader is None:
                last = self.snapshots[-1]
                self.state = dict(last["dps"])
                self._fill_dps()
            self.status.set(f"{added} snapshot(s) loaded")
            if errors:
                messagebox.showwarning("Open", "Some files could not be read:\n\n" + "\n".join(errors))

        def save_csv(self):
            p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="changes.csv", filetypes=[("CSV", "*.csv")])
            if p:
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(events_csv(self.events))

        def clear_events(self):
            self.events.clear()
            self.ev_tree.delete(*self.ev_tree.get_children())
            self.byte_changed.clear()
            self.byte_bits.clear()
            self._fill_dps()
            self._fill_bytes(keep_view=True)

        def export_bundle(self):
            snaps = list(self.snapshots)
            if self.state and (not snaps or snaps[-1]["dps"] != self.state):
                snaps.append(make_snapshot("current", self.state, self.codes, self.types, self.info.get("mode", "live")))
            if not snaps:
                messagebox.showinfo("Export", "There is no data yet. Connect or open a file first.")
                return
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            name = f"raw_explorer_{self.info.get('model_id', 'device')}_{stamp}.zip"
            path = os.path.join(default_export_dir(), name)
            try:
                build_bundle(path, snaps, self.events, self.info)
            except Exception as err:
                messagebox.showerror("Export", f"Could not save the file:\n{err}")
                return
            log(f"bundle saved: {path}")
            messagebox.showinfo("Export", f"Saved:\n{path}\n\nAttach this zip file to the GitHub issue.\n"
                                          "It holds no keys, passwords or IP address.")

        # ------------------------------------------------------------- find
        def _tol(self):
            try:
                return abs(float(self.find_tol.get().replace(",", ".")))
            except ValueError:
                return 0.5

        def search_one(self):
            try:
                target = float(self.find_value.get().replace(",", "."))
            except ValueError:
                messagebox.showinfo("Find", "Type a number, e.g. 48 or 4.5")
                return
            if not self.state:
                messagebox.showinfo("Find", "There is no data yet.")
                return
            snap = make_snapshot("current", self.state, self.codes, self.types)
            rows = find_value(snap, target, self._tol())
            self.find_title.set(f"{len(rows)} place(s) hold {target:g} right now. Many will be chance; "
                                "save snapshots with this value at different settings and use 'Search all snapshots'.")
            self._fill_found(rows)

        def search_many(self):
            name = self.find_name.get()
            if not name:
                messagebox.showinfo("Find", "Type values in the snapshots first (Snapshots > Edit name / values).")
                return
            rows = find_across(self.snapshots, name, self._tol())
            n = sum(1 for s in self.snapshots if name in s.get("known", {}))
            good = sum(1 for r in rows if r["varies"])
            self.find_title.set(f"'{name}': {len(rows)} place(s) match all {n} snapshot(s); "
                                f"{good} of them also change together with the app (green, best).")
            self._fill_found(rows)

        def _fill_found(self, rows):
            self.search_rows = rows
            self.find_tree.delete(*self.find_tree.get_children())
            for i, r in enumerate(rows):
                dp, off, view, sc = r["key"]
                self.find_tree.insert("", "end", iid=str(i), tags=("good",) if r["varies"] else (), values=(
                    dp, self.codes.get(dp, ""), "" if off is None else off, view, SCALE_BY_NAME[sc][2],
                    r["raw"], f"{r['result']:g}", f"{r['matched']}/{r['of']}", "yes" if r["varies"] else ""))

        def _found_selected(self):
            sel = self.find_tree.selection()
            return self.search_rows[int(sel[0])] if sel else None

        def jump_to_found(self):
            r = self._found_selected()
            if not r:
                return
            dp, off, _v, _s = r["key"]
            if dp not in self.state:
                return
            self.nb.select(0)
            self.dp_tree.selection_set(dp)
            self.dp_tree.see(dp)
            self.selected_dp = dp
            self.only_changed.set(False)
            self.hide_zero.set(False)
            self._fill_bytes()
            if off is not None and self.byte_tree.exists(f"b{off}"):
                self.byte_tree.selection_set(f"b{off}")
                self.byte_tree.see(f"b{off}")

        def show_entry(self):
            r = self._found_selected()
            if not r:
                messagebox.showinfo("Model entry", "Select a row first.")
                return
            name = self.find_name.get() if r["of"] > 1 else ""
            text = model_entry(r["key"], self.codes, name=name)
            win = tk.Toplevel(self.root)
            win.title("Model entry")
            t = tk.Text(win, width=70, height=14, font=("Consolas", 10))
            t.insert("1.0", text)
            t.pack(fill="both", expand=True, padx=8, pady=8)
            def copy():
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
            ttk.Button(win, text="Copy", command=copy).pack(pady=(0, 8))

        def _close(self):
            self.stop_reader()
            self.root.destroy()

    root = tk.Tk()
    app = App(root)
    log(f"{APP_TITLE} started")
    if hook is not None:
        hook(root, app, {"SnapshotDialog": SnapshotDialog, "ConnectDialog": ConnectDialog})
    root.mainloop()
    return app


# =================================================================== #
# Command line                                                         #
# =================================================================== #

def _cli(argv: list[str]) -> int:
    if argv[0] == "--diff" and len(argv) == 3:
        a = load_file(argv[1])[0][-1]
        b = load_file(argv[2])[0][-1]
        types = {**a.get("types", {}), **b.get("types", {})}
        codes = {**a.get("codes", {}), **b.get("codes", {})}
        rows = diff_states(a["dps"], b["dps"], types)
        print(f"{a['label']} -> {b['label']}: {len(rows)} change(s)")
        for r in rows:
            where = f"dp {r['dp']} ({codes.get(r['dp'], '?')})" + ("" if r["offset"] is None else f" byte {r['offset']}")
            print(f"  {where}: {describe_change(r)}")
        return 0
    if argv[0] == "--find" and len(argv) >= 3:
        target = float(argv[1])
        for path in argv[2:]:
            snap = load_file(path)[0][-1]
            rows = find_value(snap, target, 0.5, limit=40)
            print(f"{snap['label']}: {len(rows)} place(s) shown for {target:g}")
            for r in rows:
                dp, off, view, sc = r["key"]
                where = f"dp {dp}" + ("" if off is None else f" byte {off}")
                print(f"  {where:16} {view:7} {SCALE_BY_NAME[sc][2]:28} raw={r['raw']} -> {r['result']:g}")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(_cli(sys.argv[1:]))
    try:
        run_gui()
    except Exception:
        log_exception("fatal")
        try:
            import tkinter.messagebox as mb
            mb.showerror("Tuya RAW Explorer v2", f"Unexpected error. Details are in:\n{LOG_PATH}")
        except Exception:
            pass
        raise
