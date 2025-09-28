#!/usr/bin/env python3
"""
lottie_auto_recolor.py
Automatically recolor Lottie JSON files with Bootstrap 5 color palette.

This script combines the functionality of lottie_colors.py and lottie_recolor.py:
1. Extracts colors from the Lottie JSON and counts occurrences
2. Maps the most frequent colors to Bootstrap 5 colors automatically
3. Applies the recoloring with the generated mapping

Usage:
  python lottie_auto_recolor.py input.json
  python lottie_auto_recolor.py input.json -o output.json --tolerance 3 --verbose
  python lottie_auto_recolor.py input.json --exclude-white --exclude-black

Bootstrap 5 Color Palette (in priority order):
  Primary: #0D6EFD (blue)
  Secondary: #6C757D (gray-600)
  Success: #198754 (green)
  Info: #0DCAF0 (cyan)
  Warning: #FFC107 (yellow)
  Danger: #DC3545 (red)
  Light: #F8F9FA (gray-100)
  Dark: #212529 (gray-900)
  Additional: #6610F2 (indigo), #6F42C1 (purple), #D63384 (pink), #FD7E14 (orange), #20C997 (teal)
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Any, Dict, List, Tuple, Set

# Bootstrap 5 color palette (in priority order for auto-mapping)
BOOTSTRAP_COLORS = [
    "#0D6EFD",  # blue/primary
    "#6C757D",  # gray-600/secondary
    "#198754",  # green/success
    "#0DCAF0",  # cyan/info
    "#FFC107",  # yellow/warning
    "#DC3545",  # red/danger
    "#F8F9FA",  # gray-100/light
    "#212529",  # gray-900/dark
    "#6610F2",  # indigo
    "#6F42C1",  # purple
    "#D63384",  # pink
    "#FD7E14",  # orange
    "#20C997",  # teal
]

# Common colors to potentially preserve or handle specially
COMMON_COLORS = {
    "#FFFFFF": "white",
    "#000000": "black",
    "#FEFEFE": "near-white",
    "#010101": "near-black",
}

def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x

def f_to_255(x: float) -> int:
    return int(round(clamp01(float(x)) * 255))

def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02X}{g:02X}{b:02X}"

def hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.strip().upper()
    if not h.startswith('#'):
        h = '#' + h
    if len(h) == 4:  # #RGB -> #RRGGBB
        h = '#' + ''.join(c*2 for c in h[1:])
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))

def normalize_hex(h: str) -> str:
    h = h.strip()
    if not h.startswith('#'):
        h = '#' + h
    h = h.upper()
    if len(h) == 4:  # #RGB -> #RRGGBB
        h = '#' + ''.join(c*2 for c in h[1:])
    if len(h) != 7 or any(c not in '0123456789ABCDEF#' for c in h):
        raise ValueError(f"Invalid hex color: {h}")
    return h

class ColorPalette:
    def __init__(self):
        self.counts: Dict[str, int] = {}
        self.types: Dict[str, Set[str]] = {}
        self.layers: Dict[str, Set[str]] = {}

    def add(self, hex_color: str, typ: str, layer: str|None):
        self.counts[hex_color] = self.counts.get(hex_color, 0) + 1
        self.types.setdefault(hex_color, set()).add(typ)
        if layer:
            self.layers.setdefault(hex_color, set()).add(layer)

    def get_sorted_colors(self) -> List[Tuple[str, int]]:
        """Return colors sorted by count (descending), then by hex value"""
        return sorted(self.counts.items(), key=lambda kv: (-kv[1], kv[0]))

def _float_triplet_to_rgb(k: List[float]) -> Tuple[int, int, int]:
    return (f_to_255(k[0]), f_to_255(k[1]), f_to_255(k[2]))

def _rgb_to_float_quad(rgb: Tuple[int, int, int], a: float) -> List[float]:
    r, g, b = rgb
    return [r/255.0, g/255.0, b/255.0, float(a)]

def _match_rgb(a: Tuple[int, int, int], b: Tuple[int, int, int], tol: int) -> bool:
    return all(abs(a[i]-b[i]) <= tol for i in range(3))

def scan_color_prop(palette: ColorPalette, obj: Any, layer_name: str|None, typ_label: str):
    if not isinstance(obj, dict) or 'k' not in obj:
        return
    k = obj['k']
    # keyframed: list of dicts with 's' arrays
    if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
        for keyframe in k:
            s = keyframe.get('s')
            if isinstance(s, list) and len(s) >= 3:
                r, g, b = _float_triplet_to_rgb(s)
                palette.add(rgb_to_hex(r, g, b), typ_label, layer_name)
    # static: list of floats [r,g,b,(a)]
    elif isinstance(k, list) and len(k) >= 3:
        r, g, b = _float_triplet_to_rgb(k)
        palette.add(rgb_to_hex(r, g, b), typ_label, layer_name)

def scan_gradient_prop(palette: ColorPalette, gobj: Any, layer_name: str|None, typ_label: str):
    if not isinstance(gobj, dict) or 'k' not in gobj:
        return
    p = gobj.get('p')
    k = gobj['k']
    def add_stops(stops: List[float]):
        limit = 4*int(p) if isinstance(p, int) and p > 0 else len(stops)
        for i in range(0, limit-3, 4):
            r = f_to_255(stops[i+1])
            g = f_to_255(stops[i+2])
            b = f_to_255(stops[i+3])
            palette.add(rgb_to_hex(r, g, b), typ_label, layer_name)

    if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
        for keyframe in k:
            s = keyframe.get('s')
            if isinstance(s, list):
                add_stops(s)
    elif isinstance(k, list):
        add_stops(k)

def extract_colors(data: Any) -> ColorPalette:
    """Extract all colors from Lottie JSON data"""
    palette = ColorPalette()

    def walk(node: Any, layer_name: str|None):
        if isinstance(node, dict):
            ty = node.get('ty')
            nm = node.get('nm')
            # Update layer name if this is a layer or group with a name
            if nm and ty in (0, 1, 2, 3, 4, 5, 13, 'gr'):
                layer_name = nm if isinstance(nm, str) else layer_name

            # Shape colors
            if ty in ('fl', 'st'):
                if 'c' in node:
                    scan_color_prop(palette, node['c'], layer_name, 'fill' if ty=='fl' else 'stroke')
            if ty in ('gf', 'gs'):
                if 'g' in node:
                    scan_gradient_prop(palette, node['g'], layer_name, 'gradient')

            # Generic color properties
            if 'c' in node and isinstance(node['c'], dict):
                scan_color_prop(palette, node['c'], layer_name, 'color')
            if 'g' in node and isinstance(node['g'], dict):
                scan_gradient_prop(palette, node['g'], layer_name, 'gradient')

            for k, v in node.items():
                walk(v, layer_name)
        elif isinstance(node, list):
            for v in node:
                walk(v, layer_name)

    walk(data, None)
    return palette

def generate_color_mapping(palette: ColorPalette, exclude_white: bool = False, exclude_black: bool = False) -> Dict[str, str]:
    """Generate automatic color mapping from extracted colors to Bootstrap colors"""
    sorted_colors = palette.get_sorted_colors()
    mapping = {}
    bootstrap_idx = 0

    for color_hex, count in sorted_colors:
        # Skip common colors if requested
        if exclude_white and color_hex.upper() in ["#FFFFFF", "#FEFEFE"]:
            continue
        if exclude_black and color_hex.upper() in ["#000000", "#010101"]:
            continue

        # Map to next available Bootstrap color
        if bootstrap_idx < len(BOOTSTRAP_COLORS):
            mapping[color_hex] = BOOTSTRAP_COLORS[bootstrap_idx]
            bootstrap_idx += 1

    return mapping

def apply_recoloring(data: Any, mapping: Dict[str, str], tolerance: int = 2) -> Dict[str, int]:
    """Apply color mapping to Lottie JSON data"""
    # Convert mapping to RGB for tolerance matching
    numeric_map: Dict[Tuple[int, int, int], Tuple[int, int, int]] = {
        hex_to_rgb(k): hex_to_rgb(v) for k, v in mapping.items()
    }

    replacements = {}

    def replace_rgb(rgb: Tuple[int, int, int]) -> Tuple[Tuple[int, int, int], str|None]:
        # Exact match first
        if rgb in numeric_map:
            return numeric_map[rgb], rgb_to_hex(*rgb)
        # Near match by tolerance
        for src_rgb, dst_rgb in numeric_map.items():
            if _match_rgb(rgb, src_rgb, tolerance):
                return dst_rgb, rgb_to_hex(*src_rgb)
        return rgb, None

    def recolor_color_prop(obj: Any):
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
                            replacements[hit] = replacements.get(hit, 0) + 1
            # static: list of floats [r,g,b,a]
            elif isinstance(k, list) and len(k) >= 3 and all(isinstance(x, (int, float)) for x in k[:3]):
                old_rgb = _float_triplet_to_rgb(k)
                new_rgb, hit = replace_rgb(old_rgb)
                if hit is not None:
                    a = k[3] if len(k) > 3 else 1.0
                    obj['k'] = _rgb_to_float_quad(new_rgb, a)
                    replacements[hit] = replacements.get(hit, 0) + 1

    def recolor_gradient_prop(gobj: Any):
        if not isinstance(gobj, dict) or 'k' not in gobj:
            return
        p = gobj.get('p')
        k = gobj['k']
        def patch_stops(stops: List[float]):
            limit = 4*int(p) if isinstance(p, int) and p > 0 else len(stops)
            for i in range(0, limit-3, 4):
                r, g, b = stops[i+1:i+4]
                old_rgb = _float_triplet_to_rgb([r, g, b])
                new_rgb, hit = replace_rgb(old_rgb)
                if hit is not None:
                    stops[i+1:i+4] = [new_rgb[0]/255.0, new_rgb[1]/255.0, new_rgb[2]/255.0]
                    replacements[hit] = replacements.get(hit, 0) + 1

        if isinstance(k, list) and k and isinstance(k[0], dict) and 's' in k[0]:
            for keyframe in k:
                s = keyframe.get('s')
                if isinstance(s, list):
                    patch_stops(s)
        elif isinstance(k, list) and all(isinstance(x, (int, float)) for x in k):
            patch_stops(k)

    def walk(node: Any):
        if isinstance(node, dict):
            ty = node.get('ty')
            if ty in ('fl', 'st') and 'c' in node:
                recolor_color_prop(node['c'])
            if ty in ('gf', 'gs') and 'g' in node:
                recolor_gradient_prop(node['g'])
            # Also catch any stray color/gradient properties
            if 'c' in node and isinstance(node['c'], dict):
                recolor_color_prop(node['c'])
            if 'g' in node and isinstance(node['g'], dict):
                recolor_gradient_prop(node['g'])
            for k, v in list(node.items()):
                node[k] = walk(v)
            return node
        elif isinstance(node, list):
            return [walk(x) for x in node]
        else:
            return node

    walk(data)
    return replacements

def main():
    parser = argparse.ArgumentParser(description="Auto-recolor Lottie JSON with Bootstrap 5 colors")
    parser.add_argument("input", type=Path, help="Input Lottie JSON file")
    parser.add_argument("-o", "--output", type=Path, help="Output file (default: <input>.json)")
    parser.add_argument("--tolerance", type=int, default=2, help="Color matching tolerance 0-255 (default: 2)")
    parser.add_argument("--exclude-white", action="store_true", help="Don't remap white/near-white colors")
    parser.add_argument("--exclude-black", action="store_true", help="Don't remap black/near-black colors")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show detailed output")
    parser.add_argument("--preview", action="store_true", help="Show mapping without applying changes")

    args = parser.parse_args()

    if not args.input.exists():
        print(f"Error: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    # Load input file
    try:
        with open(args.input, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(f"Error loading input file: {e}", file=sys.stderr)
        sys.exit(1)

    # Extract colors
    print("Extracting colors from Lottie JSON...")
    palette = extract_colors(data)
    sorted_colors = palette.get_sorted_colors()

    if not sorted_colors:
        print("No colors found in the input file.")
        sys.exit(0)

    print(f"\nFound {len(sorted_colors)} unique colors:")
    for i, (color, count) in enumerate(sorted_colors):
        types = ",".join(sorted(palette.types.get(color, [])))
        print(f"  {i+1:2d}. {color} (used {count} times in {types})")

    # Generate mapping
    mapping = generate_color_mapping(palette, args.exclude_white, args.exclude_black)

    if not mapping:
        print("No colors to remap after applying exclusions.")
        sys.exit(0)

    print(f"\nGenerated color mapping:")
    for i, (src, dst) in enumerate(mapping.items()):
        count = palette.counts[src]
        print(f"  {i+1:2d}. {src} → {dst} (Bootstrap) [{count} occurrences]")

    if args.preview:
        print("\nPreview mode - no changes applied.")
        sys.exit(0)

    # Apply recoloring
    print(f"\nApplying recoloring with tolerance {args.tolerance}...")
    replacements = apply_recoloring(data, mapping, args.tolerance)

    # Output file
    output_path = args.output or args.input.with_suffix(args.input.suffix.replace('.json', '') + ".json")

    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
            f.write("\n")
    except Exception as e:
        print(f"Error writing output file: {e}", file=sys.stderr)
        sys.exit(1)

    # Report results
    total_replacements = sum(replacements.values())
    print(f"\nCompleted! {total_replacements} color instances replaced.")

    if args.verbose and replacements:
        print("\nDetailed replacement summary:")
        for color, count in sorted(replacements.items()):
            dst_color = mapping.get(color, "unknown")
            print(f"  {color} → {dst_color}: {count} replacements")

    print(f"\nOutput saved to: {output_path}")

if __name__ == "__main__":
    main()