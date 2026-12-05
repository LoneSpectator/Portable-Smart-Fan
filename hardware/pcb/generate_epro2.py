#!/usr/bin/env python3
"""Generate an EasyEDA Pro V3+ (.epro2) project archive for the Portable Smart Fan carrier PCB.

Implements the audit-hardened 80.0 x 25.0 x 1.6 mm dual-sided narrow carrier design:
- Dual short-edge 1.5 mm card-slot clamping margins (X_front 0..1.5 and 78.5..80.0)
- 3-point backup M2 NPTH holes: left (3.0, 2.5)/(3.0, 22.5) + right-center (72.0, 15.5)
- Dual-layer BLE antenna copper keepout around RP2040-BLE RF tail (X_back 63.0..73.55)
- Input PTC overcurrent fuse F1 (2.6A), AO4407A reverse-polarity protection Q_RPP + Z1
- 150k/100k EN current-limiting voltage divider (12V -> ~4.8V) for green MP2315 buck module
- AO4407A high-side fan switch Q2 with C_gs soft-start and SS34 flyback D2
- Pure open-drain SN74LVC1G07 PWM buffer (R4=DNP, 22R R_pwm, GP2 100k pull-down)
- Low-pass TACH protection (2.2k -> 3V3, 4.7k series R6, 10nF C_tach)
- Onboard I2C0/INT 10k pull-ups + RC ESD/contact-safe button debounce
- Single 1x14P 2.54 mm SMD female header J_MOD (7P RTC + 3 empty NC + 4P Buck)

Usage:
    python3 hardware/pcb/generate_epro2.py
"""

from __future__ import annotations

import hashlib
import json
import math
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MM_TO_MIL = 1000.0 / 25.4
TIMESTAMP_MS = 1764892800000
CLIENT_ID = "a1b2c3d4e5f60718"
USER_UUID = "9900aabbccddeeff1122334455667788"


def uid(seed: str) -> str:
    """Return a deterministic 16-char lowercase hex ID for EasyEDA Pro V3/V4 records."""
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def m(val_mm: float) -> float:
    """Convert millimeters to EasyEDA Pro PCB mil (rounded to 4 decimals)."""
    return round(val_mm * MM_TO_MIL, 4)


def mil_round(val_mil: float) -> float:
    return round(val_mil, 4)


def pt(x_mm: float, y_mm: float) -> tuple[float, float]:
    return (m(x_mm), m(y_mm))


def transform_pad(comp_x_mm: float, comp_y_mm: float, angle_deg: float, layer_id: int,
                  px_mil: float, py_mil: float) -> tuple[float, float]:
    """Compute exact PCB (mil) coordinate of a footprint pad.

    Matches EasyEDA Pro V3/V4 & KiCad pcb_io_easyedapro_parser.cpp:
    - Top (layerId == 1): R(+angle) * [px, py]
    - Bottom (layerId == 2): Flip TOP_BOTTOM [px, -py], then R(+angle)
    """
    lx = px_mil
    ly = -py_mil if layer_id == 2 else py_mil
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    rx = lx * c - ly * s
    ry = lx * s + ly * c
    return (round(m(comp_x_mm) + rx, 4), round(m(comp_y_mm) + ry, 4))


class DocWriter:
    """Builds a single EasyEDA Pro document log starting with DOCHEAD."""

    def __init__(self, doc_type: str, doc_uuid: str, extra_head: dict | None = None):
        self.doc_type = doc_type
        self.doc_uuid = doc_uuid
        self.ticket = 1
        self.lines: list[str] = []
        head = {
            "docType": doc_type,
            "client": CLIENT_ID,
            "uuid": doc_uuid,
            "updateTime": TIMESTAMP_MS,
            "version": str(TIMESTAMP_MS),
            "user": {"uuid": doc_uuid},
        }
        if extra_head:
            head.update(extra_head)
        self.lines.append(f'{json.dumps({"type": "DOCHEAD", "ticket": 1}, separators=(",", ":"))}||{json.dumps(head, ensure_ascii=False, separators=(",", ":"))}')

    def add(self, rec_type: str, rec_id: str, data: dict, ticket: int | None = None) -> str:
        self.ticket += 1
        tk = ticket if ticket is not None else self.ticket
        hdr = json.dumps({"type": rec_type, "ticket": tk, "id": rec_id}, separators=(",", ":"))
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self.lines.append(f"{hdr}||{body}")
        return rec_id


def standard_layers(doc: DocWriter, is_pcb: bool = True) -> None:
    """Emit standard 2-layer EasyEDA Pro LAYER stack + LAYER_PHYS."""
    layers = [
        (1, "TOP", "Top Layer", True, True, "#ff0000", "#7f0000", 1.0),
        (2, "BOTTOM", "Bottom Layer", True, True, "#0000ff", "#00007f", 1.0),
        (3, "TOP_SILK", "Top Silkscreen Layer", True, True, "#ffcc00", "#7f6600", 1.0),
        (4, "BOT_SILK", "Bottom Silkscreen Layer", True, True, "#66cc33", "#336619", 1.0),
        (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", True, True, "#800080", "#400040", 0.7),
        (6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", True, True, "#aa00ff", "#55007f", 0.7),
        (7, "TOP_PASTE_MASK", "Top Paste Mask Layer", True, True, "#808080", "#404040", 1.0),
        (8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", True, True, "#800000", "#400000", 1.0),
        (9, "TOP_ASSEMBLY", "Top Assembly Layer", True, True, "#33cc99", "#19664c", 1.0),
        (10, "BOT_ASSEMBLY", "Bottom Assembly Layer", True, True, "#5555ff", "#2a2a7f", 1.0),
        (11, "OUTLINE", "Board Outline Layer", True, True, "#ff00ff", "#7f007f", 1.0),
        (12, "MULTI", "Multi-Layer", True, True, "#c0c0c0", "#606060", 1.0),
        (13, "DOCUMENT", "Document Layer", True, True, "#ffffff", "#7f7f7f", 1.0),
        (14, "MECHANICAL", "Mechanical Layer", True, True, "#f022f0", "#781178", 1.0),
        (47, "HOLE", "Hole Layer", True, True, "#999999", "#4c4c4c", 1.0),
        (48, "COMPONENT_SHAPE", "Component Shape", True, True, "#33cccc", "#196666", 1.0),
        (49, "COMPONENT_MARKING", "Component Marking", True, True, "#cccc33", "#666619", 1.0),
    ]
    for lid, ltype, lname, use, show, acol, icol, atrans in layers:
        doc.add("LAYER", json.dumps(["LAYER", lid], separators=(",", ":")), {
            "layerType": ltype,
            "layerName": lname,
            "use": use,
            "show": show,
            "locked": False,
            "activeColor": acol,
            "activateTransparency": atrans,
            "inactiveColor": icol,
            "inactiveTransparency": 0.5,
        })
    if is_pcb:
        for lid, mat, thick in [(1, "COPPER", 1.378), (2, "COPPER", 1.378), (361, "FR-4", 60.236)]:
            doc.add("LAYER_PHYS", json.dumps(["LAYER_PHYS", lid], separators=(",", ":")), {
                "material": mat,
                "thickness": thick,
                "permittivity": 4.4,
                "lossTangent": 0.02,
                "isKeepIsland": False,
                "zIndex": lid,
            })


# ---------------------------------------------------------------------------
# Symbol Library Builder
# ---------------------------------------------------------------------------

def build_symbol(sym_uuid: str, title: str, designator_prefix: str, pins: list[dict],
                 rects: list[tuple[float, float, float, float]], polys: list[list[tuple[float, float]]] | None = None,
                 desc: str = "") -> DocWriter:
    """Create a clean EasyEDA Pro SYMBOL document (units: 0.01 inch = 10 mil)."""
    doc = DocWriter("SYMBOL", sym_uuid)
    doc.add("CANVAS", "CANVAS", {"originX": 0, "originY": 0})
    part_id = f"{title}.1"
    xs = [p["x"] for p in pins] + [r[0] for r in rects] + [r[2] for r in rects]
    ys = [p["y"] for p in pins] + [r[1] for r in rects] + [r[3] for r in rects]
    bbox = [min(xs) - 5, min(ys) - 5, max(xs) + 5, max(ys) + 5] if xs else [-20, -20, 20, 20]
    doc.add("PART", part_id, {"BBOX": bbox, "title": part_id})

    z = 1
    doc.add("ATTR", uid(f"sym:{sym_uuid}:sym"), {
        "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": "",
        "key": "Symbol", "value": title, "keyVisible": False, "valueVisible": False,
        "x": None, "y": None, "rotation": 0, "color": None, "fillColor": None,
        "fontFamily": None, "fontSize": None, "strikeout": None, "underline": None,
        "italic": None, "fontWeight": None, "align": "LEFT_BOTTOM",
    })
    z += 1
    doc.add("ATTR", uid(f"sym:{sym_uuid}:des"), {
        "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": "",
        "key": "Designator", "value": designator_prefix, "keyVisible": False, "valueVisible": False,
        "x": None, "y": None, "rotation": 0, "color": None, "fillColor": None,
        "fontFamily": None, "fontSize": None, "strikeout": None, "underline": None,
        "italic": None, "fontWeight": None, "align": "LEFT_BOTTOM",
    })
    for idx, (x1, y1, x2, y2) in enumerate(rects):
        z += 1
        doc.add("RECT", uid(f"sym:{sym_uuid}:rect:{idx}"), {
            "partId": part_id, "groupId": "", "locked": False, "zIndex": z,
            "dotX1": x1, "dotY1": y1, "dotX2": x2, "dotY2": y2,
            "radiusX": 0, "radiusY": 0, "rotation": 0,
            "strokeColor": None, "strokeStyle": None, "fillColor": None,
            "strokeWidth": None, "fillStyle": None,
        })
    for idx, pts in enumerate(polys or []):
        z += 1
        doc.add("POLY", uid(f"sym:{sym_uuid}:poly:{idx}"), {
            "partId": part_id, "groupId": "", "locked": False, "zIndex": z,
            "points": [{"x": px, "y": py} for px, py in pts],
            "closed": True, "strokeColor": None, "strokeStyle": None,
            "fillColor": None, "strokeWidth": None, "fillStyle": None,
        })
    for idx, p in enumerate(pins):
        z += 1
        pid = uid(f"sym:{sym_uuid}:pin:{p['num']}:{idx}")
        doc.add("PIN", pid, {
            "partId": part_id, "groupId": "", "locked": False, "zIndex": z,
            "display": True, "x": p["x"], "y": p["y"], "length": p.get("len", 10),
            "rotation": p.get("rot", 0), "color": None, "pinShape": "NONE",
        })
        for key, val, kv in [
            ("Pin Name", p["name"], bool(p.get("show_name", False))),
            ("Pin Number", str(p["num"]), bool(p.get("show_num", False))),
            ("Pin Type", p.get("ptype", "IN"), False),
        ]:
            z += 1
            doc.add("ATTR", uid(f"sym:{sym_uuid}:pin:{p['num']}:{key}:{idx}"), {
                "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": pid,
                "key": key, "value": val, "keyVisible": False, "valueVisible": kv,
                "x": None, "y": None, "rotation": 0, "color": None, "fillColor": None,
                "fontFamily": None, "fontSize": None, "strikeout": False, "underline": False,
                "italic": False, "fontWeight": False, "align": "LEFT_BOTTOM",
            })
    doc.add("META", "META", {
        "title": title, "description": desc, "tags": [], "source": "", "docType": 2,
    })
    return doc


# ---------------------------------------------------------------------------
# Footprint Library Builder
# ---------------------------------------------------------------------------

@dataclass
class PadSpec:
    local_id: str
    num: str
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float
    shape: str = "RECT"  # RECT | ELLIPSE
    layer_id: int = 1
    drill_mm: float = 0.0
    plated: bool = True
    paste: bool = True


def build_footprint(fp_uuid: str, title: str, pads: list[PadSpec],
                    silk_polys: list[list[float]], desc: str = "",
                    des_prefix: str = "U?", des_y_mm: float = -2.0) -> tuple[DocWriter, dict[str, tuple[str, float, float]]]:
    """Create a FOOTPRINT doc and return pad map {num: (local_id, centerX_mil, centerY_mil)}."""
    doc = DocWriter("FOOTPRINT", fp_uuid)
    doc.add("CANVAS", "CANVAS", {
        "originX": 0, "originY": 0, "unit": "mm",
        "gridXSize": 1, "gridYSize": 1, "snapXSize": 0.1, "snapYSize": 0.1,
        "altSnapXSize": 0.05, "altSnapYSize": 0.05,
        "gridType": "DOTS", "multiGridType": "NONE", "multiGridRatio": 5, "highlightValue": 0.5,
        "layerBrightness": "NORMAL",
    })
    standard_layers(doc, is_pcb=False)
    doc.add("ACTIVE_LAYER", "ACTIVE_LAYER", {"layerId": 1})
    doc.add("NET", json.dumps(["NET", ""], separators=(",", ":")), {
        "netType": None, "specialColor": None, "retLine": True,
        "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None,
    })

    pad_map: dict[str, tuple[str, float, float]] = {}
    z = 1
    for p in pads:
        z += 1
        cx = m(p.x_mm)
        cy = m(p.y_mm)
        pad_map[str(p.num)] = (p.local_id, cx, cy)
        hole = {"holeType": "ROUND", "width": m(p.drill_mm), "height": m(p.drill_mm)} if p.drill_mm > 0 else None
        paste_exp = 0 if (p.paste and p.drill_mm == 0) else -3937.008
        doc.add("PAD", p.local_id, {
            "groupId": "0", "netName": "", "layerId": p.layer_id, "num": str(p.num),
            "centerX": cx, "centerY": cy, "padAngle": 0,
            "hole": hole,
            "defaultPad": {"padType": p.shape, "width": m(p.w_mm), "height": m(p.h_mm), "radius": 0},
            "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
            "plated": p.plated, "padType": "NORMAL",
            "topSolderExpansion": 2.0, "bottomSolderExpansion": 2.0,
            "topPasteExpansion": paste_exp, "bottomPasteExpansion": paste_exp,
            "locked": False, "zIndex": z,
            "connectMode": None, "spokeSpace": None, "spokeWidth": None, "spokeAngle": None,
            "unusedInnerLayers": [], "padLen": 0,
        })

    for idx, poly_mm in enumerate(silk_polys):
        z += 1
        # poly_mm is [x0, y0, "L", x1, y1, x2, y2, ...]
        path: list = []
        for tok in poly_mm:
            path.append(tok if isinstance(tok, str) else m(tok))
        doc.add("POLY", uid(f"fp:{fp_uuid}:silk:{idx}"), {
            "groupId": "0", "netName": "", "layerId": 3, "width": 5.9055,
            "path": path, "locked": False, "zIndex": z, "polyType": "NORMAL",
        })

    # Standard local ATTRs matching e0-e0 / e0-e15 / e0-e16 on PCB COMPONENT
    for aid, key, val, vv, y_pos in [
        ("e0", "Device", title, False, None),
        ("e15", "Footprint", title, False, None),
        ("e16", "Designator", des_prefix, True, m(des_y_mm)),
    ]:
        z += 1
        doc.add("ATTR", aid, {
            "groupId": "0", "parentId": "", "layerId": 3,
            "x": 0 if y_pos is not None else None, "y": y_pos,
            "key": key, "value": val, "keyVisible": False, "valueVisible": vv,
            "fontFamily": "default", "fontSize": 36, "strokeWidth": 6,
            "bold": False, "italic": False, "origin": "CENTER_TOP" if y_pos is not None else "LEFT_BOTTOM",
            "angle": 0, "reverse": False, "expansion": 0, "mirror": False,
            "locked": False, "zIndex": z,
        })

    doc.add("META", "META", {"title": title, "description": desc, "tags": [], "source": ""})
    return doc, pad_map


def rect_silk(x1: float, y1: float, x2: float, y2: float) -> list:
    return [x1, y1, "L", x2, y1, x2, y2, x1, y2, x1, y1]


# ---------------------------------------------------------------------------
# Project Assembly (All Parts, Schematic & Routed 2-Layer PCB)
# ---------------------------------------------------------------------------

def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    out_path = repo_root / "hardware" / "pcb" / "Portable-Smart-Fan-Carrier.epro2"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    board_uuid = uid("doc:board1")
    sch_uuid = uid("doc:sch1")
    sheet_uuid = uid("doc:sheet1")
    pcb_uuid = uid("doc:pcb1")

    docs: list[DocWriter] = []

    # --- 1. Build Symbols ---
    sym_uuids: dict[str, str] = {}
    sym_pins: dict[str, dict[str, tuple[int, int]]] = {}

    def reg_sym(name: str, prefix: str, pins: list[dict], rects: list[tuple[float, float, float, float]],
                polys: list[list[tuple[float, float]]] | None = None, desc: str = "") -> str:
        su = uid(f"doc:sym:{name}")
        sym_uuids[name] = su
        sym_pins[name] = {str(p["num"]): (p["x"], p["y"]) for p in pins}
        docs.append(build_symbol(su, name, prefix, pins, rects, polys, desc))
        return su

    reg_sym("R_0805", "R?", [
        {"num": "1", "name": "1", "x": -20, "y": 0, "rot": 0, "len": 10, "ptype": "PASSIVE"},
        {"num": "2", "name": "2", "x": 20, "y": 0, "rot": 180, "len": 10, "ptype": "PASSIVE"},
    ], [(-10, -4, 10, 4)], desc="0805 Resistor")

    reg_sym("C_0805", "C?", [
        {"num": "1", "name": "1", "x": -20, "y": 0, "rot": 0, "len": 10, "ptype": "PASSIVE"},
        {"num": "2", "name": "2", "x": 20, "y": 0, "rot": 180, "len": 10, "ptype": "PASSIVE"},
    ], [(-4, -8, -1, 8), (1, -8, 4, 8)], desc="0805 Capacitor")

    reg_sym("PTC_1812", "F?", [
        {"num": "1", "name": "1", "x": -20, "y": 0, "rot": 0, "len": 10, "ptype": "PASSIVE"},
        {"num": "2", "name": "2", "x": 20, "y": 0, "rot": 180, "len": 10, "ptype": "PASSIVE"},
    ], [(-10, -5, 10, 5)], desc="1812 PTC Resettable Fuse 2.6A/16V")

    reg_sym("D_Schottky", "D?", [
        {"num": "1", "name": "K", "x": -20, "y": 0, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "A", "x": 20, "y": 0, "rot": 180, "len": 10, "show_name": True, "ptype": "PASSIVE"},
    ], [(-8, -8, -5, 8)], polys=[[(-5, 0), (8, -7), (8, 7)]], desc="Schottky Diode (1=K, 2=A)")

    reg_sym("D_Zener", "Z?", [
        {"num": "1", "name": "K", "x": -20, "y": 0, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "A", "x": 20, "y": 0, "rot": 180, "len": 10, "show_name": True, "ptype": "PASSIVE"},
    ], [(-8, -8, -5, 8)], polys=[[(-5, 0), (8, -7), (8, 7)]], desc="Zener Diode 12V (1=K, 2=A)")

    reg_sym("NMOS_SOT23", "Q?", [
        {"num": "1", "name": "G", "x": -25, "y": -5, "rot": 0, "len": 12, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "S", "x": 25, "y": -15, "rot": 180, "len": 12, "show_name": True, "ptype": "PASSIVE"},
        {"num": "3", "name": "D", "x": 25, "y": 15, "rot": 180, "len": 12, "show_name": True, "ptype": "PASSIVE"},
    ], [(-13, -18, 13, 18)], desc="N-Channel MOSFET 2N7002 (1:G, 2:S, 3:D)")

    reg_sym("PMOS_SOP8", "Q?", [
        {"num": "1", "name": "S1", "x": -35, "y": -20, "rot": 0, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "S2", "x": -35, "y": -10, "rot": 0, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "3", "name": "S3", "x": -35, "y": 0, "rot": 0, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "4", "name": "G", "x": -35, "y": 20, "rot": 0, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "5", "name": "D1", "x": 35, "y": -20, "rot": 180, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "6", "name": "D2", "x": 35, "y": -10, "rot": 180, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "7", "name": "D3", "x": 35, "y": 0, "rot": 180, "len": 15, "show_name": True, "ptype": "PASSIVE"},
        {"num": "8", "name": "D4", "x": 35, "y": 20, "rot": 180, "len": 15, "show_name": True, "ptype": "PASSIVE"},
    ], [(-20, -25, 20, 25)], desc="P-Channel MOSFET AO4407A SOP-8")

    reg_sym("SN74LVC1G07", "U?", [
        {"num": "1", "name": "NC", "x": -35, "y": -15, "rot": 0, "len": 15, "show_name": True, "ptype": "UNDEFINED"},
        {"num": "2", "name": "A", "x": -35, "y": 0, "rot": 0, "len": 15, "show_name": True, "ptype": "IN"},
        {"num": "3", "name": "GND", "x": -35, "y": 15, "rot": 0, "len": 15, "show_name": True, "ptype": "GROUND"},
        {"num": "4", "name": "Y", "x": 35, "y": 10, "rot": 180, "len": 15, "show_name": True, "ptype": "OPEN_COLLECTOR"},
        {"num": "5", "name": "VCC", "x": 35, "y": -10, "rot": 180, "len": 15, "show_name": True, "ptype": "POWER"},
    ], [(-20, -22, 20, 22)], desc="SN74LVC1G07DBVR Open-Drain Buffer")

    reg_sym("SW_B3F_1060", "SW?", [
        {"num": "1", "name": "A1", "x": -25, "y": -10, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "A2", "x": -25, "y": 10, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "3", "name": "B1", "x": 25, "y": -10, "rot": 180, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "4", "name": "B2", "x": 25, "y": 10, "rot": 180, "len": 10, "show_name": True, "ptype": "PASSIVE"},
    ], [(-15, -16, 15, 16)], desc="Omron B3F-1060 Tactile Switch")

    reg_sym("Conn_2P", "J?", [
        {"num": "1", "name": "GND", "x": -25, "y": -10, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "+12V", "x": -25, "y": 10, "rot": 0, "len": 10, "show_name": True, "ptype": "PASSIVE"},
    ], [(-15, -18, 10, 18)], desc="CJT A2543WR-2P-2 (Type 2, top wall +Z, 1:GND Low-Y, 2:+12V High-Y) Keyed 90deg 12V Input")

    reg_sym("Conn_4P_Fan", "J?", [
        {"num": "1", "name": "GND", "x": -30, "y": -15, "rot": 0, "len": 12, "show_name": True, "ptype": "PASSIVE"},
        {"num": "2", "name": "+12V", "x": -30, "y": -5, "rot": 0, "len": 12, "show_name": True, "ptype": "PASSIVE"},
        {"num": "3", "name": "TACH", "x": -30, "y": 5, "rot": 0, "len": 12, "show_name": True, "ptype": "PASSIVE"},
        {"num": "4", "name": "PWM", "x": -30, "y": 15, "rot": 0, "len": 12, "show_name": True, "ptype": "PASSIVE"},
    ], [(-18, -22, 12, 22)], desc="CJT A2543WR-4P-2 (Type 2, top wall +Z, Pin-4 wall notched 3+1) 90deg PWM Fan Header")

    reg_sym("Conn_1x14_Mod", "J_MOD?", [
        {"num": str(i + 1), "name": nm, "x": 45, "y": -65 + i * 10, "rot": 180, "len": 15, "show_name": True, "ptype": "PASSIVE"}
        for i, nm in enumerate([
            "RTC_VCC", "RTC_GND", "RTC_SCL", "RTC_SDA", "RTC_INT", "RTC_RST", "RTC_32K",
            "NC8", "NC9", "NC10", "BUCK_VO+", "BUCK_GND", "BUCK_IN+", "BUCK_EN",
        ])
    ], [(-15, -72, 30, 72)], desc="J_MOD 1x14P 2.54mm SMD Header (RTC 1-7, NC 8-10, Buck 11-14)")

    rp_left = ["GP0", "GP1", "GND1", "GP2", "GP3", "GP4", "GP5", "GND2", "GP6", "GP7", "GP8", "GP9"]
    rp_right = ["VBUS", "VSYS", "GND4", "EN", "3V3", "VREF", "GP28", "GND3", "GP27", "GP26", "RUN", "GP22"]
    rp_ptype = {
        "GND1": "GROUND", "GND2": "GROUND", "GND3": "GROUND", "GND4": "GROUND",
        "VBUS": "POWER", "VSYS": "POWER", "3V3": "POWER", "VREF": "POWER",
        "EN": "IN", "RUN": "IN", "GP3": "IN",
        "GP1": "OUT", "GP2": "OUT", "GP4": "OUT",
    }
    rp_pins = [
        {"num": str(i + 1), "name": nm, "x": -50, "y": -55 + i * 10, "rot": 0, "len": 15, "show_name": True, "ptype": rp_ptype.get(nm, "BI")}
        for i, nm in enumerate(rp_left)
    ] + [
        {"num": str(24 - i), "name": nm, "x": 50, "y": -55 + i * 10, "rot": 180, "len": 15, "show_name": True, "ptype": rp_ptype.get(nm, "BI")}
        for i, nm in enumerate(rp_right)
    ]
    reg_sym("RP2040_BLE", "U?", rp_pins, [(-35, -62, 35, 62)], desc="Waveshare RP2040-BLE Castellated Module")

    reg_sym("Hole_M2", "H?", [
        {"num": "1", "name": "NPTH", "x": -15, "y": 0, "rot": 0, "len": 8, "ptype": "PASSIVE"},
    ], [(-7, -7, 7, 7)], desc="M2 Non-Plated Mounting Hole")

    # --- 2. Build Footprints ---
    fp_uuids: dict[str, str] = {}
    fp_pads: dict[str, dict[str, tuple[str, float, float]]] = {}

    def reg_fp(name: str, pads: list[PadSpec], silk: list[list], desc: str = "", des_p: str = "U?", des_y: float = -2.0):
        fu = uid(f"doc:fp:{name}")
        fp_uuids[name] = fu
        doc, pmap = build_footprint(fu, name, pads, silk, desc, des_p, des_y)
        fp_pads[name] = pmap
        docs.append(doc)

    # 0805 passive (2 pads at +-0.95mm, 1.15 x 1.35 mm): silk bars stay >=0.15mm outside pads
    reg_fp("R0805", [
        PadSpec("pad1", "1", -0.95, 0.0, 1.15, 1.35, "RECT"),
        PadSpec("pad2", "2", 0.95, 0.0, 1.15, 1.35, "RECT"),
    ], [
        [-0.15, -0.85, "L", 0.15, -0.85],
        [-0.15, 0.85, "L", 0.15, 0.85],
    ], "0805 Resistor", "R?", -1.8)

    reg_fp("C0805", [
        PadSpec("pad1", "1", -0.95, 0.0, 1.15, 1.35, "RECT"),
        PadSpec("pad2", "2", 0.95, 0.0, 1.15, 1.35, "RECT"),
    ], [
        [-0.15, -0.85, "L", 0.15, -0.85],
        [-0.15, 0.85, "L", 0.15, 0.85],
    ], "0805 Capacitor", "C?", -1.8)

    reg_fp("PTC1812", [
        PadSpec("pad1", "1", -2.0, 0.0, 1.6, 3.1, "RECT"),
        PadSpec("pad2", "2", 2.0, 0.0, 1.6, 3.1, "RECT"),
    ], [
        [-0.95, -1.80, "L", 0.95, -1.80],
        [-0.95, 1.80, "L", 0.95, 1.80],
    ], "1812 PTC Resettable Fuse", "F?", -2.8)

    # SMA DO-214AC Diode (Pin 1 Cathode Left with cathode band, Pin 2 Anode Right)
    reg_fp("SMA_DO214AC", [
        PadSpec("pad1", "1", -2.0, 0.0, 1.7, 2.2, "RECT"),
        PadSpec("pad2", "2", 2.0, 0.0, 1.7, 2.2, "RECT"),
    ], [
        rect_silk(-3.15, -1.45, 3.15, 1.45),
        [-3.35, -1.45, "L", -3.35, 1.45],
    ], "SMA Schottky Diode (Pin1=K)", "D?", -2.5)

    # SOD-123 Diode (Pin 1 Cathode Left, Pin 2 Anode Right)
    reg_fp("SOD123", [
        PadSpec("pad1", "1", -1.65, 0.0, 1.1, 1.4, "RECT"),
        PadSpec("pad2", "2", 1.65, 0.0, 1.1, 1.4, "RECT"),
    ], [
        rect_silk(-2.45, -0.95, 2.45, 0.95),
        [-2.70, -0.95, "L", -2.70, 0.95],
    ], "SOD-123 Zener Diode (Pin1=K)", "Z?", -1.9)

    # SOT-23 (1:Gate bottom-left, 2:Source bottom-right, 3:Drain top-center)
    reg_fp("SOT23", [
        PadSpec("pad1", "1", -0.95, -1.1, 0.8, 1.0, "RECT"),
        PadSpec("pad2", "2", 0.95, -1.1, 0.8, 1.0, "RECT"),
        PadSpec("pad3", "3", 0.0, 1.1, 0.8, 1.0, "RECT"),
    ], [
        [-1.60, -0.35, "L", -1.60, 0.35],
        [1.60, -0.35, "L", 1.60, 0.35],
        [-1.05, -0.30, "L", -0.85, -0.30],
    ], "SOT-23 2N7002", "Q?", -2.4)

    # SOT-23-5 (1..3 bottom L->R, 4 top-right, 5 top-left)
    reg_fp("SOT23_5", [
        PadSpec("pad1", "1", -0.95, -1.3, 0.65, 1.0, "RECT"),
        PadSpec("pad2", "2", 0.0, -1.3, 0.65, 1.0, "RECT"),
        PadSpec("pad3", "3", 0.95, -1.3, 0.65, 1.0, "RECT"),
        PadSpec("pad4", "4", 0.95, 1.3, 0.65, 1.0, "RECT"),
        PadSpec("pad5", "5", -0.95, 1.3, 0.65, 1.0, "RECT"),
    ], [
        rect_silk(-1.60, -0.55, 1.60, 0.55),
        [-1.10, -0.35, "L", -0.80, -0.35],
    ], "SOT-23-5 SN74LVC1G07DBVR", "U?", -2.6)

    # SOP-8 (pitch 1.27mm, rows at +-2.7mm: 1..4 bottom L->R, 5..8 top R->L)
    sop8_pads = [
        PadSpec("pad1", "1", -1.905, -2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad2", "2", -0.635, -2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad3", "3", 0.635, -2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad4", "4", 1.905, -2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad5", "5", 1.905, 2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad6", "6", 0.635, 2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad7", "7", -0.635, 2.7, 0.7, 1.6, "RECT"),
        PadSpec("pad8", "8", -1.905, 2.7, 0.7, 1.6, "RECT"),
    ]
    reg_fp("SOP8_AO4407A", sop8_pads, [
        rect_silk(-2.60, -1.65, 2.60, 1.65),
        [-2.20, -1.30, "L", -1.60, -1.30],
    ], "SOP-8 P-MOSFET AO4407A", "Q?", -4.0)

    # J_MOD 1x14P 2.54mm SMD Female Header (staggered gull-wing pads +-1.45mm, 1.15x2.2mm; end brackets clear pads >=0.24mm)
    jmod_pads = []
    for idx in range(14):
        pin_num = 14 - idx  # L->R in F.Cu Top view: 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1
        px_mm = -16.51 + idx * 2.54
        py_mm = -1.45 if (idx % 2 == 0) else 1.45
        jmod_pads.append(PadSpec(f"pad{pin_num}", str(pin_num), px_mm, py_mm, 1.15, 2.2, "RECT"))
    reg_fp("HDR_SMD_1x14_P2.54", jmod_pads, [
        [-17.40, -1.30, "L", -17.85, -1.30, -17.85, 1.30, -17.40, 1.30],
        [17.40, -1.30, "L", 17.85, -1.30, 17.85, 1.30, 17.40, 1.30],
    ], "1x14P 2.54mm SMD Female Header", "J_MOD", -3.4)

    # RP2040-BLE Castellated 2x12P (Top view: FPC on left -16.745, C3 on right +16.745)
    # Waveshare 33.49x21.0mm drawing: first castellation (Pin 1/24) 1.60mm from FPC edge (-16.745+1.60=-15.145);
    # last castellation (Pin 12/13) 3.95mm from C3 edge (+12.795). y=+-9.80, h=2.90 -> 0.75mm exposed toe outside +-10.50mm.
    rp_pads = []
    for i in range(12):
        px = -15.145 + i * 2.54
        rp_pads.append(PadSpec(f"pad{i+1}", str(i + 1), px, -9.80, 1.45, 2.90, "RECT"))
    for i in range(12):
        px = 12.795 - i * 2.54
        rp_pads.append(PadSpec(f"pad{i+13}", str(i + 13), px, 9.80, 1.45, 2.90, "RECT"))
    reg_fp("RP2040_BLE_Castellated", rp_pads, [
        [-16.15, -10.50, "L", -16.745, -10.50, -16.745, 10.50, -16.15, 10.50],
        [14.45, -10.50, "L", 16.745, -10.50, 16.745, 10.50, 14.45, 10.50],
        rect_silk(-16.745, -3.50, -14.50, 3.50),  # FPC outline
        rect_silk(14.50, -2.00, 16.50, 2.00),     # C3 antenna marker
    ], "Waveshare RP2040-BLE 33.49x21.0mm (1.60mm FPC datum, 0.75mm exposed castellations)", "U?", -12.0)

    # Omron B3F-1060 Tactile Switch (6.5 x 4.5 mm pitch: {1,2} internally shorted, {3,4} internally shorted)
    reg_fp("SW_B3F_1060", [
        PadSpec("pad1", "1", -3.25, 2.25, 1.6, 1.6, "ELLIPSE", layer_id=12, drill_mm=1.0, paste=False),
        PadSpec("pad2", "2", 3.25, 2.25, 1.6, 1.6, "ELLIPSE", layer_id=12, drill_mm=1.0, paste=False),
        PadSpec("pad3", "3", -3.25, -2.25, 1.6, 1.6, "ELLIPSE", layer_id=12, drill_mm=1.0, paste=False),
        PadSpec("pad4", "4", 3.25, -2.25, 1.6, 1.6, "ELLIPSE", layer_id=12, drill_mm=1.0, paste=False),
    ], [
        [-2.20, -3.00, "L", 2.20, -3.00],
        [-2.20, 3.00, "L", 2.20, 3.00],
        [-3.00, -1.20, "L", -3.00, 1.20],
        [3.00, -1.20, "L", 3.00, 1.20],
    ], "Omron B3F-1060 6x6mm", "SW?", -4.2)

    # J1 CJT A2543WR-2P-2 (Type 2, top wall +Z) 90deg Keyed
    # Placed at (3.50, 20.00): Pin 1 (CJT Circuit 1) GND at Low-Y 20.00, Pin 2 (CJT Circuit 2) +12V_RAW at High-Y 22.54
    reg_fp("CONN_A2543WR_2P_RA", [
        PadSpec("pad1", "1", 0.0, 0.0, 1.80, 1.80, "RECT", layer_id=12, drill_mm=1.20, paste=False),
        PadSpec("pad2", "2", 0.0, 2.54, 1.80, 1.80, "ELLIPSE", layer_id=12, drill_mm=1.20, paste=False),
    ], [rect_silk(-2.8, -1.80, 2.0, 4.34)],
        "CJT A2543WR-2P-2 Type 2 90deg Keyed 12V Input (1:GND Low-Y, 2:+12V High-Y, top wall +Z, drill=1.20mm)", "J1", 1.24)

    # J3 CJT A2543WR-4P-2 (Type 2, top wall +Z) 90deg PWM Fan Header
    # Placed at (3.50, 3.50): Pin 1 GND (Low-Y 3.50), Pin 2 +12V_FAN (6.04), Pin 3 TACH (8.58), Pin 4 PWM (High-Y 11.12)
    reg_fp("CONN_A2543WR_4P_2_RA", [
        PadSpec("pad1", "1", 0.0, 0.0, 1.80, 1.80, "RECT", layer_id=12, drill_mm=1.20, paste=False),
        PadSpec("pad2", "2", 0.0, 2.54, 1.80, 1.80, "ELLIPSE", layer_id=12, drill_mm=1.20, paste=False),
        PadSpec("pad3", "3", 0.0, 5.08, 1.80, 1.80, "ELLIPSE", layer_id=12, drill_mm=1.20, paste=False),
        PadSpec("pad4", "4", 0.0, 7.62, 1.80, 1.80, "ELLIPSE", layer_id=12, drill_mm=1.20, paste=False),
    ], [rect_silk(-2.8, -1.60, 2.0, 9.22)],
        "CJT A2543WR-4P-2 Type 2 90deg Fan Header (1:GND Low-Y..4:PWM High-Y, top wall +Z, drill=1.20mm)", "J3", 5.30)

    # Hole M2 NPTH (2.2mm drill, 2.2mm pad unplated, R=1.45mm octagon silk ring)
    reg_fp("HOLE_M2_NPTH", [
        PadSpec("pad1", "1", 0.0, 0.0, 2.2, 2.2, "ELLIPSE", layer_id=12, drill_mm=2.2, plated=False, paste=False),
    ], [[1.45, 0.0, "L", 1.03, 1.03, 0.0, 1.45, -1.03, 1.03, -1.45, 0.0, -1.03, -1.03, 0.0, -1.45, 1.03, -1.03, 1.45, 0.0]],
        "M2 Non-Plated Hole (2.2mm drill)", "H?", -3.0)

    # --- 3. Define BOM / Components & Devices ---
    @dataclass
    class PartDef:
        ref: str
        val: str
        sym: str
        fp: str
        lcsc: str
        bom: str  # "yes" | "no"
        x_mm: float
        y_mm: float
        layer_id: int
        angle: float
        pin_nets: dict[str, str]
        sch_x: int = 0
        sch_y: int = 0
        sch_rot: int = 0
        sch_mirror: bool = False
        des_dx: float = 0.0
        des_dy: float = -1.6
        des_ang: float = 0.0

    PARTS: list[PartDef] = [
        # Block A/D/B Connectors, Core, Switches & Mounting Holes (wide non-overlapping schematic coordinates)
        PartDef("J1", "A2543WR-2P-2", "Conn_2P", "CONN_A2543WR_2P_RA", "Hand-Solder", "no",
                3.5, 20.00, 1, 0, {"1": "GND", "2": "+12V_RAW"}, 120, -120, des_dx=3.2, des_dy=1.24),
        PartDef("J3", "A2543WR-4P-2", "Conn_4P_Fan", "CONN_A2543WR_4P_2_RA", "Hand-Solder", "no",
                3.5, 3.50, 1, 0, {"1": "GND", "2": "+12V_FAN", "3": "FAN_TACH_RAW", "4": "FAN_PWM_OUT"}, 940, -820, des_dx=3.2, des_dy=5.30),
        PartDef("J_MOD", "1x14P-2.54-SMD", "Conn_1x14_Mod", "HDR_SMD_1x14_P2.54", "Hand-Solder/1x14P-SMD", "no",
                54.09, 21.20, 1, 0, {
                    "1": "3V3", "2": "GND", "3": "RTC_SCL", "4": "RTC_SDA", "5": "RTC_INT",
                    "6": "", "7": "", "8": "", "9": "", "10": "",
                    "11": "+5V_IN", "12": "GND", "13": "+12V_IN", "14": "BUCK_EN",
                }, 180, -350, des_dx=-1.4, des_dy=-3.40),
        PartDef("U1", "RP2040-BLE", "RP2040_BLE", "RP2040_BLE_Castellated", "Hand-Solder", "no",
                28.255, 12.80, 2, 180, {
                    "1": "RTC_SDA", "2": "RTC_SCL", "3": "GND", "4": "FAN_PWM",
                    "5": "FAN_TACH", "6": "FAN_PWR_EN", "7": "RTC_INT", "8": "GND",
                    "9": "", "10": "BTN_PWR_MODE", "11": "BTN_GEAR", "12": "",
                    "13": "", "14": "", "15": "", "16": "",
                    "17": "GND", "18": "", "19": "", "20": "3V3",
                    "21": "", "22": "GND", "23": "VSYS", "24": "",
                }, 180, -680, des_dx=-18.545, des_dy=6.0),
        PartDef("SW1", "B3F-1060", "SW_B3F_1060", "SW_B3F_1060", "Hand-Solder", "no",
                72.0, 7.80, 2, 0, {"1": "GND", "2": "GND", "3": "SW1_RAW", "4": "SW1_RAW"}, 620, -980, des_dx=0.0, des_dy=-4.5),
        PartDef("SW2", "B3F-1060", "SW_B3F_1060", "SW_B3F_1060", "Hand-Solder", "no",
                59.0, 7.80, 2, 0, {"1": "GND", "2": "GND", "3": "SW2_RAW", "4": "SW2_RAW"}, 620, -1120, des_dx=0.0, des_dy=-4.5),
        PartDef("H1", "M2-NPTH", "Hole_M2", "HOLE_M2_NPTH", "NPTH", "no",
                77.0, 2.50, 1, 0, {"1": ""}, 1200, -250, des_dx=-2.70, des_dy=0.0),
        PartDef("H2", "M2-NPTH", "Hole_M2", "HOLE_M2_NPTH", "NPTH", "no",
                77.0, 22.50, 1, 0, {"1": ""}, 1320, -250, des_dx=-2.70, des_dy=0.0),
        PartDef("H3", "M2-Nylon-RF", "Hole_M2", "HOLE_M2_NPTH", "NPTH", "no",
                8.0, 15.50, 1, 0, {"1": ""}, 1440, -250, des_dx=0.0, des_dy=-2.30),

        # Block A/B: Input PTC & RPP + Buck EN Divider + Power Decoupling (All verified LCSC C-codes)
        PartDef("F1", "2.6A/16V", "PTC_1812", "PTC1812", "C438899", "yes",
                19.8, 21.6, 1, 0, {"1": "+12V_RAW", "2": "+12V_FUSED"}, 280, -120, des_dx=0.0, des_dy=-2.65),
        PartDef("Q_RPP", "AO4407A", "PMOS_SOP8", "SOP8_AO4407A", "C16072", "yes",
                26.5, 20.5, 1, 90, {
                    "1": "+12V_IN", "2": "+12V_IN", "3": "+12V_IN", "4": "RPP_G",
                    "5": "+12V_FUSED", "6": "+12V_FUSED", "7": "+12V_FUSED", "8": "+12V_FUSED",
                }, 450, -120, des_dx=0.0, des_dy=3.5),
        PartDef("Z1", "BZT52C12", "D_Zener", "SOD123", "C43491", "yes",
                31.2, 20.1, 1, 90, {"1": "+12V_IN", "2": "RPP_G"}, 610, -120, des_dx=1.9, des_dy=0.0, des_ang=90),
        PartDef("R_rpp", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                32.6, 23.8, 1, 0, {"1": "RPP_G", "2": "GND"}, 760, -120, des_dx=3.5, des_dy=0.0),
        PartDef("C_12V", "10uF/25V", "C_0805", "C0805", "C15850", "yes",
                32.0, 15.6, 1, 270, {"1": "+12V_IN", "2": "GND"}, 910, -120, des_dx=-1.90, des_dy=-0.15, des_ang=90),
        PartDef("R_en1", "150kΩ", "R_0805", "R0805", "C17470", "yes",
                36.0, 16.6, 1, 0, {"1": "+12V_IN", "2": "BUCK_EN"}, 1060, -120, des_dx=-1.30, des_dy=1.65),
        PartDef("R_en2", "100kΩ", "R_0805", "R0805", "C149504", "yes",
                35.6, 13.8, 1, 0, {"1": "BUCK_EN", "2": "GND"}, 1210, -120, des_dx=0.0, des_dy=-1.65),
        PartDef("D1", "SS34", "D_Schottky", "SMA_DO214AC", "C8678", "yes",
                43.2, 15.6, 1, 0, {"1": "VSYS", "2": "+5V_IN"}, 450, -280, des_dx=0.0, des_dy=-2.20),
        PartDef("C1", "100nF", "C_0805", "C0805", "C49678", "yes",
                48.0, 15.6, 1, 270, {"1": "+5V_IN", "2": "GND"}, 600, -280, des_dx=0.0, des_dy=-2.35),
        PartDef("C2", "100nF", "C_0805", "C0805", "C49678", "yes",
                43.2, 9.2, 1, 0, {"1": "VSYS", "2": "GND"}, 900, -280, des_dx=0.0, des_dy=-1.65),
        PartDef("C_VSYS", "10uF/25V", "C_0805", "C0805", "C15850", "yes",
                43.2, 11.8, 1, 0, {"1": "VSYS", "2": "GND"}, 750, -280, des_dx=4.10, des_dy=0.0),
        PartDef("C3", "100nF", "C_0805", "C0805", "C49678", "yes",
                38.0, 10.2, 1, 0, {"1": "3V3", "2": "GND"}, 1050, -280, des_dx=2.55, des_dy=0.0),

        # Block C: High-side 12V Fan MOSFET Switch + Soft-start + Flyback
        PartDef("Q2", "AO4407A", "PMOS_SOP8", "SOP8_AO4407A", "C16072", "yes",
                21.4, 12.2, 1, 180, {
                    "1": "+12V_IN", "2": "+12V_IN", "3": "+12V_IN", "4": "Q2_G",
                    "5": "+12V_FAN", "6": "+12V_FAN", "7": "+12V_FAN", "8": "+12V_FAN",
                }, 450, -450, des_dx=-4.00, des_dy=0.50),
        PartDef("C_gs", "47nF", "C_0805", "C0805", "C53134", "yes",
                25.6, 14.4, 1, 270, {"1": "+12V_IN", "2": "Q2_G"}, 610, -420, des_dx=0.0, des_dy=2.5),
        PartDef("R3", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                28.2, 14.4, 1, 270, {"1": "+12V_IN", "2": "Q2_G"}, 760, -420, des_dx=0.0, des_dy=2.5),
        PartDef("R2", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                30.8, 12.6, 1, 0, {"1": "Q2_G", "2": "Q1_D"}, 910, -420, des_dx=-0.55, des_dy=-1.65),
        PartDef("Q1", "2N7002", "NMOS_SOT23", "SOT23", "C8545", "yes",
                27.5, 10.8, 1, 0, {"1": "FAN_PWR_EN", "2": "GND", "3": "Q1_D"}, 610, -550, des_dx=-2.5, des_dy=0.0),
        PartDef("R1", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                32.8, 10.0, 1, 0, {"1": "FAN_PWR_EN", "2": "GND"}, 760, -550, des_dx=0.0, des_dy=-1.65),
        PartDef("D2", "SS34", "D_Schottky", "SMA_DO214AC", "C8678", "yes",
                20.6, 6.8, 1, 0, {"1": "+12V_FAN", "2": "GND"}, 910, -550, des_dx=0.0, des_dy=-2.25),

        # Block E: 4-Pin Fan PWM Buffer (R_pwm=22R) & TACH Filtering
        PartDef("U2", "SN74LVC1G07DBVR", "SN74LVC1G07", "SOT23_5", "C7829", "yes",
                28.2, 5.6, 1, 180, {"1": "", "2": "FAN_PWM", "3": "GND", "4": "PWM_OD", "5": "3V3"}, 450, -680, des_dx=0.0, des_dy=2.7),
        PartDef("C4", "100nF", "C_0805", "C0805", "C49678", "yes",
                31.2, 5.6, 1, 90, {"1": "3V3", "2": "GND"}, 620, -680, des_dx=1.8, des_dy=0.0, des_ang=90),
        PartDef("R_gp2", "100kΩ", "R_0805", "R0805", "C149504", "yes",
                36.0, 7.0, 1, 0, {"1": "FAN_PWM", "2": "GND"}, 770, -680, des_dx=0.0, des_dy=-1.65),
        PartDef("R_pwm", "22Ω", "R_0805", "R0805", "C17561", "yes",
                25.2, 2.45, 1, 0, {"1": "FAN_PWM_OUT", "2": "PWM_OD"}, 920, -680, des_dx=0.0, des_dy=-1.65),
        PartDef("R4", "4.7kΩ(DNP)", "R_0805", "R0805", "C17673", "no",
                25.4, 5.2, 1, 270, {"1": "+5V_IN", "2": "FAN_PWM_OUT"}, 1070, -680, des_dx=0.0, des_dy=2.35),
        PartDef("R5", "2.2kΩ", "R_0805", "R0805", "C17520", "yes",
                28.9, 2.45, 1, 0, {"1": "FAN_TACH_RAW", "2": "3V3"}, 450, -820, des_dx=0.0, des_dy=-1.65),
        PartDef("R6", "4.7kΩ", "R_0805", "R0805", "C17673", "yes",
                32.3, 2.45, 1, 0, {"1": "FAN_TACH_RAW", "2": "FAN_TACH"}, 610, -820, des_dx=0.0, des_dy=-1.65),
        PartDef("C_tach", "10nF", "C_0805", "C0805", "C1710", "yes",
                36.5, 2.45, 1, 0, {"1": "FAN_TACH", "2": "GND"}, 760, -820, des_dx=0.0, des_dy=-1.65),

        # Block F: RTC Pull-ups + Switch RC Debounce (MOD_RTC shadow)
        PartDef("R9", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                59.6, 15.4, 1, 270, {"1": "RTC_INT", "2": "3V3"}, 150, -980, des_dx=-1.65, des_dy=0.0, des_ang=90),
        PartDef("R7", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                63.0, 15.4, 1, 270, {"1": "RTC_SDA", "2": "3V3"}, 300, -980, des_dx=-1.65, des_dy=0.0, des_ang=90),
        PartDef("R8", "10kΩ", "R_0805", "R0805", "C17414", "yes",
                66.4, 15.4, 1, 270, {"1": "RTC_SCL", "2": "3V3"}, 450, -980, des_dx=-1.65, des_dy=0.0, des_ang=90),
        PartDef("R_sw2", "1kΩ", "R_0805", "R0805", "C17513", "yes",
                56.4, 12.8, 1, 0, {"1": "SW2_RAW", "2": "BTN_GEAR"}, 790, -1120, des_dx=-1.40, des_dy=1.65),
        PartDef("C6", "10nF", "C_0805", "C0805", "C1710", "yes",
                61.0, 12.8, 1, 0, {"1": "BTN_GEAR", "2": "GND"}, 940, -1120, des_dx=2.6, des_dy=0.0),
        PartDef("R_sw1", "1kΩ", "R_0805", "R0805", "C17513", "yes",
                70.2, 12.8, 1, 0, {"1": "SW1_RAW", "2": "BTN_PWR_MODE"}, 790, -980, des_dx=0.0, des_dy=1.65),
        PartDef("C5", "10nF", "C_0805", "C0805", "C1710", "yes",
                74.2, 12.8, 1, 0, {"1": "BTN_PWR_MODE", "2": "GND"}, 940, -980, des_dx=0.0, des_dy=1.65),
    ]

    dev_uuids: dict[str, str] = {}
    for p in PARTS:
        du = uid(f"doc:dev:{p.ref}")
        dev_uuids[p.ref] = du
        dd = DocWriter("DEVICE", du)
        dd.add("META", "META", {
            "title": f"{p.ref}_{p.val}",
            "description": f"{p.val} ({p.fp})",
            "tags": [],
            "source": "",
            "images": [],
            "attributes": {
                "Name": p.val,
                "Value": p.val,
                "Designator": p.ref[0] + "?",
                "Symbol": sym_uuids[p.sym],
                "Footprint": fp_uuids[p.fp],
                "Supplier": "LCSC",
                "Supplier Part": p.lcsc,
                "Add into BOM": p.bom,
                "Convert to PCB": "yes",
            },
        })
        docs.append(dd)

    # --- 4. Board, Sch, Config, SchPage ---
    cfg_doc = DocWriter("CONFIG", "CONFIG")
    cfg_doc.add("UNIVERSAL", "UNIVERSAL", {
        "allowLibRename": True,
        "defaultNetName": True,
        "wireMultipleNet": True,
        "netFlagCrossLayerConnection": True,
        "netLabelCrossPageConnection": True,
        "busGenerateNetClass": True,
        "relevanceDisplayRow": "SINGLE",
        "relevanceBelongSchPage": "ALL",
        "relevanceLocation": "CENTER",
        "multipartCrossLayer": False,
    })
    cfg_doc.add("META", "META", {"defaultSheet": sheet_uuid})

    brd_doc = DocWriter("BOARD", board_uuid)
    brd_doc.add("META", "META", {"title": "Board1", "zIndex": -1})

    sch_doc = DocWriter("SCH", sch_uuid)
    sch_doc.add("META", "META", {"board": board_uuid, "title": "Schematic1", "source": "", "zIndex": None})

    sheet_doc = DocWriter("SCH_PAGE", sheet_uuid)
    sheet_doc.add("CANVAS", "CANVAS", {"originX": 0, "originY": 0})
    sz = 1
    for p in PARTS:
        cid = uid(f"sch:comp:{p.ref}")
        sz += 1
        sheet_doc.add("COMPONENT", cid, {
            "partId": f"{p.sym}.1",
            "groupId": "",
            "locked": False,
            "zIndex": sz,
            "x": p.sch_x,
            "y": p.sch_y,
            "rotation": p.sch_rot,
            "isMirror": p.sch_mirror,
            "attrs": {},
        })
        for key, val, vv, ay in [
            ("Symbol", sym_uuids[p.sym], False, None),
            ("Device", dev_uuids[p.ref], False, None),
            ("Footprint", fp_uuids[p.fp], False, None),
            ("Designator", p.ref, True, p.sch_y - 18),
            ("Name", p.val, True, p.sch_y + 18),
            ("Unique ID", p.ref, False, None),
        ]:
            sz += 1
            sheet_doc.add("ATTR", uid(f"sch:attr:{p.ref}:{key}"), {
                "groupId": "", "locked": False, "zIndex": sz, "parentId": cid,
                "key": key, "value": val, "keyVisible": False, "valueVisible": vv,
                "x": p.sch_x if ay is not None else None, "y": ay,
                "rotation": 0, "color": None, "fillColor": None,
                "fontFamily": None, "fontSize": None, "strikeout": None,
                "underline": None, "italic": None, "fontWeight": None, "align": "LEFT_BOTTOM",
            })
        # Wire stub + NET label on every connected pin
        for pnum, net in p.pin_nets.items():
            if not net:
                continue
            px, py = sym_pins[p.sym][pnum]
            wx1, wy1 = p.sch_x + px, p.sch_y + py
            stub_dx = -15 if px < 0 else 15
            wx2, wy2 = wx1 + stub_dx, wy1
            wid = uid(f"sch:wire:{p.ref}:{pnum}")
            lid = uid(f"sch:wline:{p.ref}:{pnum}")
            aid = uid(f"sch:wnet:{p.ref}:{pnum}")
            sz += 1
            sheet_doc.add("WIRE", wid, {"groupId": "", "locked": False, "zIndex": sz})
            sheet_doc.add("LINE", lid, {
                "lineGroup": wid, "startX": wx1, "startY": wy1, "endX": wx2, "endY": wy2,
                "strokeColor": None, "strokeStyle": None, "fillColor": None,
                "strokeWidth": None, "fillStyle": None,
            })
            sz += 1
            sheet_doc.add("ATTR", aid, {
                "groupId": "", "locked": False, "zIndex": sz, "parentId": wid,
                "key": "NET", "value": net, "keyVisible": False, "valueVisible": True,
                "x": (wx1 + wx2) / 2, "y": wy1 - 2, "rotation": 0,
                "color": None, "fillColor": None, "fontFamily": None, "fontSize": None,
                "strikeout": None, "underline": None, "italic": None, "fontWeight": None,
                "align": "LEFT_BOTTOM",
            })
    sheet_doc.add("META", "META", {"title": "Carrier_Main", "schematic": sch_uuid, "source": "", "zIndex": 0})

    # --- 5. Build PCB Document ---
    pcb_doc = DocWriter("PCB", pcb_uuid)
    pcb_doc.add("CANVAS", "CANVAS", {
        "originX": 0, "originY": 0, "unit": "mm",
        "gridXSize": 5, "gridYSize": 5, "snapXSize": 0.5, "snapYSize": 0.5,
        "altSnapXSize": 0.1, "altSnapYSize": 0.1,
        "gridType": "OUTLETS", "multiGridType": "NONE", "multiGridRatio": 5,
        "highlightValue": 0.5, "layerBrightness": "NORMAL",
    })
    standard_layers(pcb_doc, is_pcb=True)
    pcb_doc.add("ACTIVE_LAYER", "ACTIVE_LAYER", {"layerId": 1})
    pcb_doc.add("RULE_TEMPLATE", "RULE_TEMPLATE", {"name": ""})
    pcb_doc.add("SILK_OPTS", json.dumps(["SILK_OPTS", 3], separators=(",", ":")), {
        "defaultColor": "#000000", "baseColor": "#FFFFFF",
    })
    pcb_doc.add("PREFERENCE", "PREFERENCE", {
        "startTrackWidthFollowLast": True, "lastTrackWidth": 10.0,
        "startViaSizeFollowLast": False, "lastViaInnerDiameter": m(0.3), "lastViaDiameter": m(0.6),
        "snap": True, "routingMode": "OBSTRUCT", "routingCorner": "R90",
        "removeLoop": False, "rotatingObject": False, "trackFollow": False,
        "stretchTrackMinCorner": 1, "preferenceConfig": "",
        "realTimeUpdateUnusedLayers": False, "unusedPadRange": "VIA",
        "pushVia": "OPTIMIZA_OPEN", "pathOptimization4BePushed": "SINGLE",
    })

    # 80.0 x 25.0 mm R1.5mm Board outline
    bw, bh, cr = m(80.0), m(25.0), m(1.5)
    pcb_doc.add("BOARD", "BOARD", {"path": [["R", 0, bh, bw, bh, 0, cr]]})
    pz = 1
    pcb_doc.add("POLY", uid("pcb:outline"), {
        "groupId": "0", "netName": "", "layerId": 11, "width": 8.0,
        "path": ["R", 0, bh, bw, bh, 0, cr], "locked": True, "zIndex": pz, "polyType": "BOARD_OUTLINE",
    })

    # Nets
    all_nets = sorted({n for p in PARTS for n in p.pin_nets.values() if n})
    for nname in [""] + all_nets:
        pcb_doc.add("NET", json.dumps(["NET", nname], separators=(",", ":")), {
            "netType": None, "specialColor": None, "retLine": True,
            "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None,
        })

    # Place PCB Components & Compute Exact Pad Positions
    comp_ids: dict[str, str] = {}
    pad_world: dict[tuple[str, str], tuple[float, float, int, str]] = {}  # (ref, num) -> (x_mil, y_mil, layer_id, net)

    for p in PARTS:
        pz += 1
        cid = uid(f"pcb:comp:{p.ref}")
        comp_ids[p.ref] = cid
        pcb_doc.add("COMPONENT", cid, {
            "partitionId": "", "groupId": "0", "layerId": p.layer_id,
            "x": m(p.x_mm), "y": m(p.y_mm), "angle": p.angle,
            "attrs": {
                "Unique ID": p.ref,
                "Supplier Part": p.lcsc,
                "Add into BOM": p.bom,
            },
            "locked": False, "zIndex": pz, "footprintPrimitives": True,
        })
        attr_layer = 3 if p.layer_id == 1 else 4
        for aid_suf, key, val, vv, ax, ay in [
            ("e0", "Device", dev_uuids[p.ref], False, None, None),
            ("e15", "Footprint", fp_uuids[p.fp], False, None, None),
            ("e16", "Designator", p.ref, True, m(p.x_mm + p.des_dx), m(p.y_mm + p.des_dy)),
        ]:
            pz += 1
            pcb_doc.add("ATTR", f"{cid}-{aid_suf}", {
                "partitionId": "", "groupId": "0", "parentId": cid, "layerId": attr_layer,
                "x": ax, "y": ay,
                "key": key, "value": val, "keyVisible": False, "valueVisible": vv,
                "fontFamily": "default", "fontSize": 40, "strokeWidth": 6,
                "bold": False, "italic": False, "origin": "CENTER_MIDDLE" if ay is not None else "LEFT_BOTTOM",
                "angle": p.des_ang, "reverse": False, "expansion": 0, "mirror": (p.layer_id == 2),
                "locked": False, "zIndex": pz,
            })

        # PAD_NET bindings + compute exact transformed world pad coordinates
        for pnum, (plocal, px_mil, py_mil) in fp_pads[p.fp].items():
            net = p.pin_nets.get(pnum, "")
            pz += 1
            pcb_doc.add("PAD_NET", json.dumps(["PAD_NET", cid, str(pnum), plocal], separators=(",", ":")), {
                "partitionId": "", "padNet": net, "padLen": 0,
            })
            wx_mil, wy_mil = transform_pad(p.x_mm, p.y_mm, p.angle, p.layer_id, px_mil, py_mil)
            pad_world[(p.ref, str(pnum))] = (wx_mil, wy_mil, p.layer_id, net)

    # Dual-Layer BLE Antenna Copper Keepout (X_front 6.45..17.0, Y 5.3..19.0 — clears U1 pads by >=0.29mm & J1/J3 necks by >=0.25mm)
    for lid in (1, 2):
        pz += 1
        pcb_doc.add("REGION", uid(f"pcb:rfkeep:{lid}"), {
            "partitionId": "", "groupId": "0", "layerId": lid, "width": 0.2,
            "prohibitType": ["COPPER"],
            "path": [["R", m(6.45), m(19.0), m(10.55), m(13.7), 0, 0]],
            "locked": True, "zIndex": pz, "name": f"BLE_RF_KEEPOUT_L{lid}", "regionType": "PROHIBIT",
        })

    # Dual-Layer Short-Edge 1.5mm Card-Slot Copper Keepouts
    # Left board edge (X_front 0..1.5) & Right board edge (X_front 78.5..80.0)
    for xk, wk, tag in [(0.0, 1.5, "RIGHT_SLOT"), (78.5, 1.5, "LEFT_SLOT")]:
        for lid in (1, 2):
            pz += 1
            pcb_doc.add("REGION", uid(f"pcb:slotkeep:{tag}:{lid}"), {
                "partitionId": "", "groupId": "0", "layerId": lid, "width": 0.2,
                "prohibitType": ["COPPER"],
                "path": [["R", m(xk), m(25.0), m(wk), m(25.0), 0, 0]],
                "locked": True, "zIndex": pz, "name": f"{tag}_L{lid}", "regionType": "PROHIBIT",
            })

    # --- 6. Routing Helper (Tracks + Vias directly anchored to pad_world) ---
    trk_idx = 0

    def trk_pts(net: str, layer: int, width_mm: float, points_mil: list[tuple[float, float]]) -> None:
        nonlocal pz, trk_idx
        w_mil = m(width_mm)
        for i in range(len(points_mil) - 1):
            x1, y1 = points_mil[i]
            x2, y2 = points_mil[i + 1]
            if math.hypot(x2 - x1, y2 - y1) < 0.05:
                continue
            pz += 1
            trk_idx += 1
            pcb_doc.add("LINE", uid(f"pcb:line:{net}:{trk_idx}"), {
                "partitionId": "", "groupId": "0", "netName": net, "layerId": layer,
                "startX": round(x1, 4), "startY": round(y1, 4),
                "endX": round(x2, 4), "endY": round(y2, 4),
                "width": w_mil, "locked": False, "zIndex": pz,
            })

    def pad_xy(ref: str, num: str) -> tuple[float, float]:
        x, y, _, _ = pad_world[(ref, str(num))]
        return (x, y)

    def trk_mm(net: str, layer: int, width_mm: float, pts_mm: list[tuple[float, float]]) -> None:
        trk_pts(net, layer, width_mm, [pt(x, y) for x, y in pts_mm])

    def via(net: str, x_mm: float, y_mm: float, hole_mm: float = 0.3, dia_mm: float = 0.6) -> tuple[float, float]:
        nonlocal pz, trk_idx
        pz += 1
        trk_idx += 1
        xm, ym = m(x_mm), m(y_mm)
        pcb_doc.add("VIA", uid(f"pcb:via:{net}:{trk_idx}"), {
            "partitionId": "", "groupId": "0", "netName": net, "ruleName": "",
            "centerX": xm, "centerY": ym,
            "holeDiameter": m(hole_mm), "viaDiameter": m(dia_mm),
            "viaType": "NORMAL", "topSolderExpansion": -3937.008, "bottomSolderExpansion": -3937.008,
            "locked": False, "unusedInnerLayers": [], "propagationDelay": 0,
        })
        return (xm, ym)

    # --- Power Tracks (Top F.Cu, >= 1.5 - 2.0 mm width for 12V rails) ---
    # +12V_RAW: J1.2 (3.5, 22.54) -> F1.1 (17.8, 21.6) strictly above BLE_RF_KEEPOUT (Y<=19.0, clr >= 1.60mm)
    trk_pts("+12V_RAW", 1, 2.0, [pad_xy("J1", "2"), pt(14.0, 22.54), pt(15.5, 21.60), pad_xy("F1", "1")])

    # +12V_FUSED: F1.2 (21.8, 21.6) -> Q_RPP.5..8 (X=23.80, Y=18.60..22.41)
    f1_2 = pad_xy("F1", "2")
    trk_pts("+12V_FUSED", 1, 2.0, [f1_2, pt(23.80, 21.4)])
    trk_pts("+12V_FUSED", 1, 1.5, [pad_xy("Q_RPP", "5"), pt(23.80, 18.85)])

    # RPP_G: Q_RPP.4 (29.20, 22.41) -> R_rpp.1 (31.65, 23.8) & Z1.2 (31.2, 21.75)
    trk_pts("RPP_G", 1, 0.35, [pad_xy("Q_RPP", "4"), pt(30.3, 22.41), pt(30.3, 23.8), pad_xy("R_rpp", "1")])
    trk_pts("RPP_G", 1, 0.35, [pt(30.3, 22.41), pad_xy("Z1", "2")])

    # +12V_IN: Q_RPP.1..3 -> Q2.1..3, C_12V.1, Z1.1, R_en1.1, J_MOD.13, C_gs.1, R3.1 (1.50mm source strapping bars)
    qr1 = pad_xy("Q_RPP", "1")
    trk_pts("+12V_IN", 1, 1.5, [pt(29.20, 18.70), pt(29.20, 21.05)])
    trk_pts("+12V_IN", 1, 1.5, [pt(23.305, 14.90), pt(20.85, 14.90)])
    trk_pts("+12V_IN", 1, 1.8, [pt(29.20, 19.2), pt(29.20, 16.9), pt(22.60, 16.9), pt(22.60, 14.90)])
    trk_pts("+12V_IN", 1, 0.5, [pt(25.6, 16.9), pad_xy("C_gs", "1")])
    trk_pts("+12V_IN", 1, 0.5, [pt(28.2, 16.9), pad_xy("R3", "1")])
    trk_pts("+12V_IN", 1, 1.6, [qr1, pt(31.2, 18.45), pt(32.0, 18.45), pad_xy("C_12V", "1")])
    trk_pts("+12V_IN", 1, 1.0, [pt(31.2, 18.45), pad_xy("Z1", "1"), pt(35.4, 18.45), pt(35.4, 24.0), pt(40.12, 24.0), pad_xy("J_MOD", "13")])
    trk_pts("+12V_IN", 1, 0.5, [pt(35.05, 18.45), pad_xy("R_en1", "1")])

    # Q2_G: Q2.4 (19.50, 14.90) -> via (18.0, 16.0) -> B.Cu -> via (26.8, 13.45) -> C_gs.2, R3.2, R2.1
    v_q2g_a = via("Q2_G", 18.0, 16.0)
    v_q2g_b = via("Q2_G", 26.8, 13.45)
    trk_pts("Q2_G", 1, 0.35, [pad_xy("Q2", "4"), v_q2g_a])
    trk_pts("Q2_G", 2, 0.35, [v_q2g_a, pt(26.8, 16.0), v_q2g_b])
    trk_pts("Q2_G", 1, 0.35, [pad_xy("C_gs", "2"), pt(26.8, 13.45), v_q2g_b, pad_xy("R3", "2"), pt(29.85, 13.45), pad_xy("R2", "1")])

    # Q1_D: R2.2 (31.75, 12.6) -> (31.75, 11.2) -> Q1.3 (27.5, 11.9)
    trk_pts("Q1_D", 1, 0.35, [pad_xy("R2", "2"), pt(31.75, 11.2), pt(28.5, 11.2), pad_xy("Q1", "3")])

    # FAN_PWR_EN (GP4): U1.6 (30.00, 3.91, B.Cu) -> v_gp4 (30.0, 8.75) -> Q1.1 (26.55, 9.7) & R1.1 (31.85, 10.0)
    v_gp4 = via("FAN_PWR_EN", 30.0, 8.75)
    trk_pts("FAN_PWR_EN", 2, 0.3, [pad_xy("U1", "6"), v_gp4])
    trk_pts("FAN_PWR_EN", 1, 0.3, [v_gp4, pt(26.55, 8.75), pad_xy("Q1", "1")])
    trk_pts("FAN_PWR_EN", 1, 0.3, [v_gp4, pt(31.85, 8.75), pad_xy("R1", "1")])

    # +12V_FAN: J3.2 (3.5, 6.04) continuous 1.50mm single-layer F.Cu trunk -> Y=4.15 -> D2.1 -> Q2.5..8
    trk_pts("+12V_FAN", 1, 1.5, [pad_xy("J3", "2"), pt(5.45, 6.04), pt(5.45, 4.15), pt(18.6, 4.15), pad_xy("D2", "1"), pad_xy("Q2", "5"), pad_xy("Q2", "8")])

    # BUCK_EN: R_en1.2 (36.95, 16.6) -> R_en2.1 (34.65, 13.8) & J_MOD.14 (37.58, 19.75)
    trk_pts("BUCK_EN", 1, 0.35, [pad_xy("R_en2", "1"), pt(34.65, 15.2), pt(36.95, 15.2), pad_xy("R_en1", "2"), pt(37.58, 17.5), pad_xy("J_MOD", "14")])

    # +5V_IN: J_MOD.11 (45.20, 22.65) -> D1.2 (45.2, 15.6) -> C1.1 (48.0, 16.55) -> B.Cu Y=11.4 -> v_5v_r4 (26.10, 8.20) -> R4.1 (25.4, 6.15)
    v_5v_a = via("+5V_IN", 49.6, 16.55)
    v_5v_r4 = via("+5V_IN", 26.10, 8.20)
    trk_pts("+5V_IN", 1, 0.8, [pad_xy("J_MOD", "11"), pad_xy("D1", "2")])
    trk_pts("+5V_IN", 1, 0.8, [pad_xy("D1", "2"), pt(45.2, 16.55), pad_xy("C1", "1"), v_5v_a])
    trk_pts("+5V_IN", 2, 0.5, [v_5v_a, pt(50.8, 16.55), pt(50.8, 11.4), pt(26.10, 11.4), v_5v_r4])
    trk_pts("+5V_IN", 1, 0.5, [v_5v_r4, pt(25.40, 8.20), pad_xy("R4", "1")])

    # VSYS: D1.1 (41.2, 15.6) -> C_VSYS.1 (42.25, 11.8) -> C2.1 (42.25, 9.2) & dual spaced vias -> U1.23 (40.16, 21.69)
    v_vsys1 = via("VSYS", 40.16, 19.0)
    v_vsys2 = via("VSYS", 41.10, 19.0)
    trk_pts("VSYS", 1, 0.8, [pad_xy("D1", "1"), pt(41.2, 11.8), pad_xy("C_VSYS", "1"), pad_xy("C2", "1")])
    trk_pts("VSYS", 1, 0.8, [pad_xy("D1", "1"), pt(40.16, 15.6), v_vsys1, v_vsys2])
    trk_pts("VSYS", 2, 0.8, [v_vsys2, pt(40.86, 19.0), pad_xy("U1", "23")])

    # 3V3: U1.20 (33.24, 22.60, B.Cu) -> Y=17.7 bus -> v_3v3 (38.8, 17.6) -> F.Cu X=38.8 -> C3, C4, R5, U2 & v_3v3_j (70.60, 17.7) -> R9, R7, R8, J_MOD.1
    v_3v3 = via("3V3", 38.8, 17.6)
    v_3v3_j = via("3V3", 70.60, 17.7)
    trk_pts("3V3", 2, 0.6, [pad_xy("U1", "20"), pt(33.24, 17.7), pt(38.8, 17.7), pt(70.60, 17.7), v_3v3_j])
    trk_pts("3V3", 2, 0.6, [pt(38.8, 17.7), v_3v3])
    trk_pts("3V3", 1, 0.5, [v_3v3, pt(38.8, 11.6), pt(37.05, 11.6), pad_xy("C3", "1")])
    trk_pts("3V3", 1, 0.5, [pad_xy("C3", "1"), pt(36.8, 8.4), pt(38.8, 8.4), pt(38.8, 4.60), pt(31.2, 4.60), pad_xy("C4", "1")])
    trk_pts("3V3", 1, 0.5, [pad_xy("C4", "1"), pad_xy("U2", "5"), pt(29.85, 4.30), pad_xy("R5", "2")])
    trk_pts("3V3", 1, 0.5, [v_3v3_j, pad_xy("J_MOD", "1")])
    trk_pts("3V3", 1, 0.5, [v_3v3_j, pt(70.60, 14.45), pad_xy("R8", "2"), pad_xy("R7", "2"), pad_xy("R9", "2")])

    # PWM Path: U1.4 -> v_gp2 -> R_gp2.1 & U2.2; U2.4 -> R_pwm (22R) -> B.Cu L2 bridge (v_pwm2..v_pwm1) over L1 1.5mm GND -> J3.4 (High-Y 11.12)
    v_gp2 = via("FAN_PWM", 33.8, 8.0)
    v_pwm1 = via("FAN_PWM_OUT", 21.32, 4.97)
    v_pwm2 = via("FAN_PWM_OUT", 23.95, 4.95)
    trk_pts("FAN_PWM", 2, 0.25, [pad_xy("U1", "4"), pt(35.78, 8.0), v_gp2])
    trk_pts("FAN_PWM", 1, 0.25, [v_gp2, pt(35.05, 8.0), pad_xy("R_gp2", "1")])
    trk_pts("FAN_PWM", 1, 0.25, [v_gp2, pt(28.20, 8.0), pad_xy("U2", "2")])
    trk_pts("PWM_OD", 1, 0.25, [pad_xy("U2", "4"), pt(26.60, 3.30), pt(26.15, 3.30), pad_xy("R_pwm", "2")])
    trk_pts("FAN_PWM_OUT", 1, 0.25, [pad_xy("R_pwm", "1"), pt(24.25, 4.25), pad_xy("R4", "2")])
    trk_pts("FAN_PWM_OUT", 1, 0.25, [pt(24.25, 4.25), v_pwm2])
    trk_pts("FAN_PWM_OUT", 2, 0.25, [v_pwm2, pt(23.95, 4.97), v_pwm1])
    trk_pts("FAN_PWM_OUT", 1, 0.25, [v_pwm1, pt(21.32, 2.95), pt(7.50, 2.95), pt(7.50, 1.95), pt(2.20, 1.95), pt(2.20, 11.12), pad_xy("J3", "4")])

    # TACH Path: J3.3 (3.5, 8.58) -> B.Cu X=1.88, Y=0.45 -> v_tach_in (25.45, 0.55) -> F.Cu R5.1 & R6.1 -> R6.2..C_tach.1 -> v_tach (34.51, 3.75) -> U1.5
    v_tach_in = via("FAN_TACH_RAW", 25.45, 0.55)
    v_tach = via("FAN_TACH", 34.51, 3.75)
    trk_pts("FAN_TACH_RAW", 2, 0.25, [pad_xy("J3", "3"), pt(1.88, 8.58), pt(1.88, 0.45), pt(25.45, 0.45), v_tach_in])
    trk_pts("FAN_TACH_RAW", 1, 0.25, [v_tach_in, pt(27.95, 0.55), pad_xy("R5", "1")])
    trk_pts("FAN_TACH_RAW", 1, 0.25, [pt(27.95, 0.55), pt(31.35, 0.55), pad_xy("R6", "1")])
    trk_pts("FAN_TACH", 1, 0.25, [pad_xy("R6", "2"), pt(34.51, 2.45), pad_xy("C_tach", "1")])
    trk_pts("FAN_TACH", 1, 0.25, [pt(34.51, 2.45), pt(34.51, 3.75), v_tach])
    trk_pts("FAN_TACH", 2, 0.25, [v_tach, pt(34.51, 5.40), pt(33.24, 5.40), pad_xy("U1", "5")])

    # I2C0 & RTC_INT (strictly non-crossing nested B.Cu buses around extended U1 bottom pads Y=1.55..4.45)
    v_sda = via("RTC_SDA", 61.5, 16.10)
    v_scl = via("RTC_SCL", 64.8, 16.80)
    v_int = via("RTC_INT", 58.0, 15.40)
    trk_pts("RTC_SCL", 2, 0.25, [pad_xy("U1", "2"), pt(40.86, 5.40), pt(51.8, 5.40), pt(51.8, 16.80), v_scl])
    trk_pts("RTC_SCL", 1, 0.25, [v_scl, pt(64.8, 16.35), pad_xy("R8", "1"), pt(65.52, 18.0), pad_xy("J_MOD", "3")])
    trk_pts("RTC_SDA", 2, 0.25, [pad_xy("U1", "1"), pt(52.4, 3.00), pt(52.4, 16.10), v_sda])
    trk_pts("RTC_SDA", 1, 0.25, [v_sda, pt(61.5, 16.35), pad_xy("R7", "1"), pt(62.98, 18.0), pad_xy("J_MOD", "4")])
    trk_pts("RTC_INT", 2, 0.25, [pad_xy("U1", "7"), pt(28.16, 1.15), pt(53.10, 1.15), pt(53.10, 15.40), v_int])
    trk_pts("RTC_INT", 1, 0.25, [v_int, pt(58.0, 16.35), pad_xy("R9", "1"), pt(60.44, 18.0), pad_xy("J_MOD", "5")])

    # Switches & RC Debounce (Omron B3F-1060 {1,2}=GND@Y=5.55, {3,4}=SWx_RAW@Y=10.05)
    v_sw2r = via("SW2_RAW", 55.45, 11.40)
    v_sw2 = via("BTN_GEAR", 58.7, 12.10)
    trk_pts("SW2_RAW", 2, 0.3, [pad_xy("SW2", "3"), pad_xy("SW2", "4")])
    trk_pts("SW2_RAW", 2, 0.3, [pad_xy("SW2", "3"), v_sw2r])
    trk_pts("SW2_RAW", 1, 0.3, [v_sw2r, pad_xy("R_sw2", "1")])
    trk_pts("BTN_GEAR", 1, 0.25, [pad_xy("R_sw2", "2"), pt(58.7, 12.8), pad_xy("C6", "1")])
    trk_pts("BTN_GEAR", 1, 0.25, [pt(58.7, 12.8), v_sw2])
    trk_pts("BTN_GEAR", 2, 0.25, [v_sw2, pt(53.80, 12.10), pt(53.80, 0.55), pt(26.35, 0.55), pt(26.35, 1.20), pt(18.00, 1.20), pad_xy("U1", "11")])

    v_sw1r = via("SW1_RAW", 70.2, 11.3)
    v_pwr_hop = via("BTN_PWR_MODE", 49.6, 13.4)
    trk_pts("SW1_RAW", 2, 0.3, [pad_xy("SW1", "3"), pad_xy("SW1", "4")])
    trk_pts("SW1_RAW", 2, 0.3, [pad_xy("SW1", "3"), v_sw1r])
    trk_pts("SW1_RAW", 1, 0.3, [v_sw1r, pad_xy("R_sw1", "1")])
    trk_pts("BTN_PWR_MODE", 2, 0.25, [pad_xy("U1", "10"), pt(20.54, 12.6), pt(49.6, 12.6), v_pwr_hop])
    trk_pts("BTN_PWR_MODE", 1, 0.25, [v_pwr_hop, pt(52.4, 13.4), pt(52.4, 7.80), pt(72.2, 7.80), pt(72.2, 12.8), pad_xy("R_sw1", "2"), pad_xy("C5", "1")])

    # --- Explicit High-Current GND Return Tracks + Open-Space Stitching Vias + GND Pour ---
    # Open RF aperture at right end (NO vertical GND bridge connecting Y>19 to Y<5 for X<17!)
    # Top GND return: J1.1 (3.5, 20.00) -> B.Cu Y=20.05 (below U1 top pads Y=21.15, clears RF keepout Y=19.0 by 0.30mm) -> U1.17 (25.62) & GND_POUR_L2 + via(20.60, 18.80)
    trk_pts("GND", 2, 1.5, [pad_xy("J1", "1"), pt(5.45, 20.05), pt(25.62, 20.05)])
    trk_pts("GND", 2, 0.8, [pt(25.62, 20.05), pad_xy("U1", "17")])
    trk_pts("GND", 2, 0.8, [pt(20.60, 20.05), pt(20.60, 18.80)])
    # U1.22 (GND @ 38.32) & J1 top return stitched robustly into GND_POUR_L2 + L1 via stitching vias (no cross over U1.20 3V3 at 33.24)

    # Bottom GND return: J3.1 (3.5, 3.50) -> continuous 1.50mm L2 -> 3x parallel Ø0.40/0.80mm vias -> continuous 1.50mm L1 to D2.2 (22.60, 6.80) -> dual Ø0.40/0.80mm stitching vias to L2/U1.8
    v_gnd_j3a = via("GND", 10.10, 1.65, 0.4, 0.8)
    v_gnd_j3b = via("GND", 11.20, 1.65, 0.4, 0.8)
    v_gnd_j3c = via("GND", 12.30, 1.65, 0.4, 0.8)
    v_gnd_d2a = via("GND", 24.15, 7.20, 0.4, 0.8)
    v_gnd_d2b = via("GND", 24.50, 11.20, 0.4, 0.8)
    trk_pts("GND", 2, 1.5, [pad_xy("J3", "1"), pt(3.50, 1.65), v_gnd_j3a, v_gnd_j3b, v_gnd_j3c])
    trk_pts("GND", 1, 1.5, [v_gnd_j3a, v_gnd_j3b, v_gnd_j3c, pt(22.60, 1.65), pad_xy("D2", "2")])
    trk_pts("GND", 1, 0.8, [pad_xy("D2", "2"), v_gnd_d2a])
    trk_pts("GND", 2, 0.8, [pad_xy("U1", "8"), pt(25.62, 7.20), v_gnd_d2a])
    trk_pts("GND", 2, 0.8, [v_gnd_d2a, v_gnd_d2b])

    # Explicit L1 GND return for R_rpp.2 so it never depends on trapped upper pour pockets
    trk_pts("GND", 1, 0.5, [pad_xy("R_rpp", "2"), pt(33.55, 22.40), pt(34.20, 22.40), pt(34.20, 19.85)])

    # Connect B.Cu switches GND pads {1, 2} cleanly within each switch (keeps SW2..SW1 alley free for BTN_PWR_MODE)
    for swref in ("SW1", "SW2"):
        trk_pts("GND", 2, 0.8, [pad_xy(swref, "1"), pad_xy(swref, "2")])

    # Clean open-space GND stitching vias (all verified >=0.25mm from neighboring pads/traces; includes top & left pour entry)
    for sx, sy in [
        (20.60, 18.80),
        (34.20, 19.85), (30.40, 14.25), (37.80, 13.80), (35.60, 9.50),
        (40.60, 10.20), (45.80, 10.20), (45.80, 8.60), (49.40, 14.65),
        (33.00, 6.40), (40.60, 6.40), (63.40, 12.80), (76.60, 12.80),
        (59.00, 5.55), (72.00, 5.55),
        (46.80, 7.00), (49.00, 7.00), (50.80, 7.00),
        (46.80, 9.60), (49.00, 9.60), (50.80, 9.60),
    ]:
        via("GND", sx, sy, 0.35, 0.7)

    # Dual-Layer GND Copper Pour (main body X_front 17.5..78.3 -> clears RF keepout AND short-edge 1.5mm slots)
    for lid in (1, 2):
        pz += 1
        pcb_doc.add("POUR", uid(f"pcb:pour:gnd:{lid}"), {
            "partitionId": "", "groupId": "0", "netName": "GND", "layerId": lid, "width": 8.0,
            "name": f"GND_POUR_L{lid}", "order": lid,
            "path": [["R", m(17.5), m(24.5), m(60.8), m(24.0), 0, 0]],
            "pourType": {"pourType": "SOLID", "fineness": 8}, "keepIsland": False,
            "locked": False, "zIndex": pz,
        })

    # Silkscreen Legends (Top layerId=3, Bottom layerId=4) — JLCPCB compliant: fontSize=40 mil (1.016mm), strokeWidth=6 mil (0.152mm)
    silk_items = [
        (3, 53.0, 16.3, "PIN 1..14", False, 40, 0),
        (3, 42.5, 17.8, "BUCK 5V UP", False, 40, 0),
        (3, 64.5, 17.8, "RTC CR1220 UP", False, 40, 0),
        (3, 11.3, 10.6, "BLE RF KEEPOUT", False, 40, 0),
        (3, 12.6, 15.5, "NYLON M2", False, 40, 0),
        (3, 11.0, 23.6, "J1 1:GND 2:+12V", False, 40, 0),
        (3, 11.4, 6.8, "J3 1G->4P UP", False, 40, 0),
        (3, 79.15, 12.5, "1.5mm SLOT", False, 40, 90),
        (3, 0.85, 15.0, "SLOT", False, 40, 90),
        (4, 49.5, 12.8, "FPC FLAT 9.95mm", True, 40, 90),
        (4, 72.0, 13.5, "SW1 PWR/MODE", True, 40, 0),
        (4, 59.0, 13.5, "SW2 GEAR/PAIR", True, 40, 0),
        (4, 40.1, 7.8, "LED GP16", True, 40, 0),
    ]
    for slid, sx, sy, stext, smir, sfs, sang in silk_items:
        pz += 1
        pcb_doc.add("STRING", uid(f"pcb:str:{slid}:{stext}"), {
            "groupId": "0", "layerId": slid, "locked": False, "zIndex": pz,
            "x": m(sx), "y": m(sy), "text": stext, "fontFamily": "default",
            "fontSize": sfs, "strokeWidth": 6, "bold": False, "italic": False,
            "origin": "CENTER_MIDDLE", "angle": sang, "reverse": False,
            "expansion": 0, "mirror": smir,
        })

    pcb_doc.add("META", "META", {
        "title": "Carrier_80x25mm", "board": board_uuid, "parent": "", "source": "", "zIndex": None,
    })

    docs.extend([cfg_doc, brd_doc, sch_doc, sheet_doc, pcb_doc])

    # Assemble .epru and package into .epro2 ZIP
    all_lines = []
    for d in docs:
        all_lines.extend(d.lines)
    epru_text = "|\n".join(all_lines) + "\n"

    project2 = {
        "title": "Portable-Smart-Fan-Carrier",
        "cbb_project": False,
        "editorVersion": "3.0.0",
        "introduction": "RP2040-BLE 80x25mm dual-sided smart fan carrier board (audit-hardened)",
        "description": "Waveshare RP2040-BLE + 4-pin PWM fan driver + F1 PTC + Q_RPP + 150k/100k BUCK EN + DS3232 RTC.",
        "tags": "[]",
    }

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, fdata in [
            ("project2.json", json.dumps(project2, ensure_ascii=False, indent=2).encode("utf-8")),
            ("Portable-Smart-Fan-Carrier.epru", epru_text.encode("utf-8")),
        ]:
            zi = zipfile.ZipInfo(filename=fname, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fdata)

    print(f"Generated: {out_path} ({out_path.stat().st_size} bytes, {len(all_lines)} records)")


if __name__ == "__main__":
    main()
