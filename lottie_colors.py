#!/usr/bin/env python3
"""
lottie_colors.py
Extract a color palette from a Lottie (Bodymovin) JSON.
- Finds fills ('fl'), strokes ('st'), and gradients ('gf'/'gs')
- Handles static and keyframed colors/stops
- Reports counts, types, and sample layer names

Usage:
  python lottie_colors.py input.json
  python lottie_colors.py input.json --csv palette.csv --json palette.json

Outputs:
  - Console table
  - Optional CSV and JSON files with detailed stats
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Any, Dict, List, Tuple, Set

def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x

def f_to_255(x: float) -> int:
    return int(round(clamp01(float(x)) * 255))

def rgb_to_hex(r:int,g:int,b:int) -> str:
    return f"#{r:02X}{g:02X}{b:02X}"

class Palette:
    def __init__(self):
        self.counts: Dict[str,int] = {}
        self.types: Dict[str,Set[str]] = {}
        self.layers: Dict[str,Set[str]] = {}

    def add(self, hex_color: str, typ: str, layer: str|None):
        self.counts[hex_color] = self.counts.get(hex_color, 0) + 1
        self.types.setdefault(hex_color, set()).add(typ)
        if layer:
            self.layers.setdefault(hex_color, set()).add(layer)

    def to_rows(self):
        rows = []
        for h, c in sorted(self.counts.items(), key=lambda kv: (-kv[1], kv[0])):
            rows.append({
                "hex": h,
                "count": c,
                "types": ",".join(sorted(self.types.get(h, []))),
                "sample_layers": ", ".join(sorted(list(self.layers.get(h, [])))[:6])
            })
        return rows

def _float_triplet_to_rgb(k: list[float]) -> tuple[int,int,int]:
    return (f_to_255(k[0]), f_to_255(k[1]), f_to_255(k[2]))

def scan_color_prop(pal: Palette, obj: Any, layer_name: str|None, typ_label: str):
    # obj is expected to be a dict with key 'k'
    if not isinstance(obj, dict) or 'k' not in obj:
        return
    k = obj['k']
    # keyframed: list of dicts with 's' arrays
    if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
        for keyframe in k:
            s = keyframe.get('s')
            if isinstance(s, list) and len(s) >= 3:
                r,g,b = _float_triplet_to_rgb(s)
                pal.add(rgb_to_hex(r,g,b), typ_label, layer_name)
    # static: list of floats [r,g,b,(a)]
    elif isinstance(k, list) and len(k) >= 3:
        r,g,b = _float_triplet_to_rgb(k)
        pal.add(rgb_to_hex(r,g,b), typ_label, layer_name)

def scan_gradient_prop(pal: Palette, gobj: Any, layer_name: str|None, typ_label: str):
    if not isinstance(gobj, dict) or 'k' not in gobj:
        return
    p = gobj.get('p')
    k = gobj['k']
    def add_stops(stops: list[float]):
        limit = 4*int(p) if isinstance(p,int) and p>0 else len(stops)
        for i in range(0, limit-3, 4):
            r = f_to_255(stops[i+1]); g = f_to_255(stops[i+2]); b = f_to_255(stops[i+3])
            pal.add(rgb_to_hex(r,g,b), typ_label, layer_name)
    if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
        for keyframe in k:
            s = keyframe.get('s')
            if isinstance(s, list):
                add_stops(s)
    elif isinstance(k, list):
        add_stops(k)

def walk(node: Any, pal: Palette, layer_name: str|None):
    if isinstance(node, dict):
        ty = node.get('ty')
        nm = node.get('nm')
        # Update layer name if this is a top or group with a name
        # We treat 'nm' on layers and groups as helpful context.
        if nm and ty in (0,1,2,3,4,5,13,'gr'):  # Lottie layer types or group
            layer_name = nm if isinstance(nm, str) else layer_name
        # Shape colors
        if ty in ('fl','st'):
            if 'c' in node:
                scan_color_prop(pal, node['c'], layer_name, 'fill' if ty=='fl' else 'stroke')
        if ty in ('gf','gs'):
            if 'g' in node:
                scan_gradient_prop(pal, node['g'], layer_name, 'gradient')
        # Generic color properties occasionally appear directly
        if 'c' in node and isinstance(node['c'], dict):
            scan_color_prop(pal, node['c'], layer_name, 'color')
        if 'g' in node and isinstance(node['g'], dict):
            scan_gradient_prop(pal, node['g'], layer_name, 'gradient')
        for k,v in node.items():
            walk(v, pal, layer_name)
    elif isinstance(node, list):
        for v in node:
            walk(v, pal, layer_name)

def extract_palette(path: Path) -> list[dict]:
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    pal = Palette()
    walk(data, pal, None)
    return pal.to_rows()

def main():
    import argparse, csv
    ap = argparse.ArgumentParser(description="Extract a color palette from a Lottie JSON.")
    ap.add_argument("input", type=Path, help="Path to Lottie JSON")
    ap.add_argument("--csv", type=Path, help="Write palette to CSV")
    ap.add_argument("--json", type=Path, help="Write palette to JSON")
    args = ap.parse_args()
    rows = extract_palette(args.input)
    # Console output
    if not rows:
        print("No colors detected.")
    else:
        # simple fixed-width output
        print(f"{'HEX':<10} {'COUNT':>5}  TYPES         SAMPLE_LAYERS")
        print("-"*80)
        for r in rows:
            print(f"{r['hex']:<10} {r['count']:>5}  {r['types']:<12} {r['sample_layers']}")
    # Optional files
    if args.csv:
        import csv
        with open(args.csv, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=["hex","count","types","sample_layers"])
            w.writeheader()
            w.writerows(rows)
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
