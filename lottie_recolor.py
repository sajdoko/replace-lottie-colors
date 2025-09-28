#!/usr/bin/env python3
"""
lottie_recolor.py
Recolor Lottie (Bodymovin) JSONs by replacing exact or near-matching colors.

Usage examples:
  python lottie_recolor.py input.json --map "#3366FF:#FF4D4F" --map "#000066:#1F2937"
  python lottie_recolor.py input.json -m "#3366FF:#0EA5E9" -o output.json --tolerance 3
  python lottie_recolor.py input.json --mapfile palette.json
Where palette.json is a JSON object of {"#FROM":"#TO", ...}.

Notes:
- Handles fills ('fl'), strokes ('st'), and gradients ('gf'/'gs'); static and keyframed.
- Color arrays are expected in RGB floats 0..1 (Lottie standard).
- Tolerance is applied per channel in 0..255 space.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Dict, Tuple, Any, List

Hex = str
RGB = Tuple[int,int,int]

def normalize_hex(h: str) -> Hex:
    h = h.strip()
    if not h.startswith('#'):
        h = '#' + h
    h = h.upper()
    if len(h) == 4:  # #RGB -> #RRGGBB
        h = '#' + ''.join(c*2 for c in h[1:])
    if len(h) != 7 or any(c not in '0123456789ABCDEF#' for c in h):
        raise ValueError(f"Invalid hex color: {h}")
    return h

def hex_to_rgb(h: Hex) -> RGB:
    h = normalize_hex(h)
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))

def rgb_to_hex(rgb: RGB) -> Hex:
    r,g,b = rgb
    return f"#{r:02X}{g:02X}{b:02X}"

def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x

def f_to_255(x: float) -> int:
    return int(round(clamp01(float(x)) * 255))

def _match_rgb(a: RGB, b: RGB, tol: int) -> bool:
    return all(abs(a[i]-b[i]) <= tol for i in range(3))

def _float_triplet_to_rgb(k: List[float]) -> RGB:
    return (f_to_255(k[0]), f_to_255(k[1]), f_to_255(k[2]))

def _rgb_to_float_quad(rgb: RGB, a: float) -> List[float]:
    r,g,b = rgb
    return [r/255.0, g/255.0, b/255.0, float(a)]

def build_map(pairs: List[str], mapfile: str|None) -> Dict[Hex, Hex]:
    mapping: Dict[Hex, Hex] = {}
    if mapfile:
        with open(mapfile, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("--mapfile must contain a JSON object {\"#FROM\":\"#TO\"}")
            for k,v in data.items():
                mapping[normalize_hex(k)] = normalize_hex(v)
    for p in pairs or []:
        if ':' not in p:
            raise ValueError(f"--map pair must be FROM:TO, got {p}")
        a,b = p.split(':',1)
        mapping[normalize_hex(a)] = normalize_hex(b)
    if not mapping:
        raise ValueError("No mappings provided. Use --map ... or --mapfile ...")
    return mapping

class RecolorStats:
    def __init__(self):
        self.color_hits: Dict[Hex, int] = {}
        self.gradient_hits: Dict[Hex, int] = {}
    def bump_c(self, h: Hex):
        self.color_hits[h] = self.color_hits.get(h,0)+1
    def bump_g(self, h: Hex):
        self.gradient_hits[h] = self.gradient_hits.get(h,0)+1
    def summary(self) -> str:
        lines = ["Replacements (fills/strokes):"]
        if not self.color_hits:
            lines.append("  none")
        else:
            for k,v in sorted(self.color_hits.items()):
                lines.append(f"  {k} -> {v} occurrence(s)")
        lines.append("Replacements (gradients):")
        if not self.gradient_hits:
            lines.append("  none")
        else:
            for k,v in sorted(self.gradient_hits.items()):
                lines.append(f"  {k} -> {v} stop(s)")
        return "\n".join(lines)

def recolor_file(src_path: Path, out_path: Path, mapping: Dict[Hex, Hex], tol: int, verbose: bool) -> RecolorStats:
    with open(src_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Precompute numeric maps
    numeric_map: Dict[RGB, RGB] = {hex_to_rgb(k): hex_to_rgb(v) for k,v in mapping.items()}
    stats = RecolorStats()

    def replace_rgb(rgb: RGB) -> Tuple[RGB, Hex|None]:
        # exact first
        if rgb in numeric_map:
            return numeric_map[rgb], rgb_to_hex(rgb)
        # near match by tolerance
        for src_rgb, dst_rgb in numeric_map.items():
            if _match_rgb(rgb, src_rgb, tol):
                return dst_rgb, rgb_to_hex(src_rgb)
        return rgb, None

    def recolor_color_prop(obj: Any):
        # Lottie color property is typically dict with 'k' (static or keyframed).
        if isinstance(obj, dict) and 'k' in obj:
            k = obj['k']
            # keyframed: list of dicts with 's' arrays
            if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
                for keyframe in k:
                    s = keyframe.get('s')
                    if isinstance(s, list) and len(s) >= 3:
                        old_rgb = _float_triplet_to_rgb(s)
                        new_rgb, hit = replace_rgb(old_rgb)
                        if hit is not None:
                            # keep alpha if present, else default 1
                            a = s[3] if len(s) > 3 else 1.0
                            keyframe['s'] = _rgb_to_float_quad(new_rgb, a)
                            stats.bump_c(hit)
            # static: list of floats [r,g,b,a]
            elif isinstance(k, list) and len(k) >= 3 and all(isinstance(x,(int,float)) for x in k[:3]):
                old_rgb = _float_triplet_to_rgb(k)
                new_rgb, hit = replace_rgb(old_rgb)
                if hit is not None:
                    a = k[3] if len(k) > 3 else 1.0
                    obj['k'] = _rgb_to_float_quad(new_rgb, a)
                    stats.bump_c(hit)

    def recolor_gradient_prop(gobj: Any):
        # Gradient object typically: {'p': <points>, 'k': [...]}
        if not isinstance(gobj, dict) or 'k' not in gobj: 
            return
        p = gobj.get('p')  # number of color points
        k = gobj['k']
        def patch_stops(stops: List[float]):
            # Color stops come first: (offset, r, g, b) * p
            limit = 4*int(p) if isinstance(p, int) and p>0 else len(stops)
            for i in range(0, limit-3, 4):
                r,g,b = stops[i+1:i+4]
                old_rgb = _float_triplet_to_rgb([r,g,b])
                new_rgb, hit = replace_rgb(old_rgb)
                if hit is not None:
                    stops[i+1:i+4] = [new_rgb[0]/255.0, new_rgb[1]/255.0, new_rgb[2]/255.0]
                    stats.bump_g(hit)
        # Keyframed gradient: list of keyframes with 's'
        if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
            for keyframe in k:
                s = keyframe.get('s')
                if isinstance(s, list):
                    patch_stops(s)
        # Static gradient: flat list of numbers
        elif isinstance(k, list) and all(isinstance(x,(int,float)) for x in k):
            patch_stops(k)

    def walk(node: Any):
        if isinstance(node, dict):
            # Dedicated handlers
            ty = node.get('ty')
            if ty in ('fl', 'st') and 'c' in node:
                recolor_color_prop(node['c'])
            if ty in ('gf', 'gs') and 'g' in node:
                recolor_gradient_prop(node['g'])
            # Also catch any stray color/gradient properties outside those types
            if 'c' in node and isinstance(node['c'], dict):
                recolor_color_prop(node['c'])
            if 'g' in node and isinstance(node['g'], dict):
                recolor_gradient_prop(node['g'])
            for k,v in list(node.items()):
                node[k] = walk(v)
            return node
        elif isinstance(node, list):
            return [walk(x) for x in node]
        else:
            return node

    walk(data)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(',',':'))
        f.write("\n")
    if verbose:
        print(stats.summary())
    return stats

def main():
    ap = argparse.ArgumentParser(description="Recolor Lottie (Bodymovin) JSON by replacing colors.")
    ap.add_argument("input", type=Path, help="Path to input Lottie JSON")
    ap.add_argument("-o","--output", type=Path, help="Path to output JSON (default: <input>.recolored.json)")
    ap.add_argument("-m","--map", action="append", default=[], help="Color mapping pair as FROM:TO (e.g., #3366FF:#FF4D4F). Can be repeated.")
    ap.add_argument("--mapfile", type=Path, help="JSON file with mappings: {\"#FROM\":\"#TO\", ...}")
    ap.add_argument("--tolerance", type=int, default=2, help="Per-channel tolerance 0..255 for near matches (default 2).")
    ap.add_argument("-v","--verbose", action="store_true", help="Print a summary of replacements.")
    args = ap.parse_args()

    if not args.input.exists():
        print(f"Input not found: {args.input}", file=sys.stderr)
        sys.exit(2)

    out = args.output or args.input.with_suffix(args.input.suffix.replace('.json','') + ".recolored.json")
    try:
        mapping = build_map(args.map, str(args.mapfile) if args.mapfile else None)
    except Exception as e:
        print(f"Mapping error: {e}", file=sys.stderr)
        sys.exit(2)

    stats = recolor_file(args.input, out, mapping, max(0, int(args.tolerance)), args.verbose)
    if args.verbose:
        print(f"\nWrote: {out}")
    else:
        print(str(out))

if __name__ == "__main__":
    main()