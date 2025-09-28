# Lottie Auto-Recolor Tool

This tool combines the functionality of `lottie_colors.py` and `lottie_recolor.py` to automatically recolor Lottie JSON animations with Bootstrap 5 colors.

## Bootstrap 5 Color Mapping Priority

The tool maps colors by occurrence count (highest first) to Bootstrap colors in this order:

1. **#0D6EFD** - Primary (Blue)
2. **#6C757D** - Secondary (Gray-600)
3. **#198754** - Success (Green)
4. **#0DCAF0** - Info (Cyan)
5. **#FFC107** - Warning (Yellow)
6. **#DC3545** - Danger (Red)
7. **#F8F9FA** - Light (Gray-100)
8. **#212529** - Dark (Gray-900)
9. **#6610F2** - Indigo
10. **#6F42C1** - Purple
11. **#D63384** - Pink
12. **#FD7E14** - Orange
13. **#20C997** - Teal

## Usage Examples

### Basic usage (auto-generates output filename)
```bash
python lottie_auto_recolor.py input.json
```

### Specify output file
```bash
python lottie_auto_recolor.py input.json -o output.json
```

### Preview mapping without applying changes
```bash
python lottie_auto_recolor.py input.json --preview
```

### Preserve white and/or black colors
```bash
python lottie_auto_recolor.py input.json --exclude-white --exclude-black
```

### Adjust color matching tolerance (0-255, default: 2)
```bash
python lottie_auto_recolor.py input.json --tolerance 5
```

### Verbose output with detailed replacement stats
```bash
python lottie_auto_recolor.py input.json --verbose
```

### Combining options
```bash
python lottie_auto_recolor.py input.json -o branded.json --exclude-white --tolerance 3 --verbose
```

## How It Works

1. **Color Extraction**: Scans the Lottie JSON for all colors in fills, strokes, and gradients
2. **Occurrence Counting**: Counts how many times each color appears
3. **Automatic Mapping**: Maps the most frequently used colors to Bootstrap primary colors first
4. **Color Replacement**: Applies the mapping with configurable tolerance for near-matches
5. **Output Generation**: Creates a new JSON file with Bootstrap colors applied

## Options

- `-o, --output`: Specify output file path (default: `<input>.bootstrap.json`)
- `--tolerance`: Color matching tolerance 0-255 (default: 2)
- `--exclude-white`: Don't remap white/near-white colors (#FFFFFF, #FEFEFE)
- `--exclude-black`: Don't remap black/near-black colors (#000000, #010101)
- `-v, --verbose`: Show detailed replacement statistics
- `--preview`: Show what mapping would be applied without making changes

## Output

The tool will:
- Display all found colors sorted by occurrence count
- Show the generated color mapping
- Apply the recoloring with specified tolerance
- Report replacement statistics
- Save the result to a new JSON file

This ensures your Lottie animations automatically use your website's Bootstrap 5 color scheme while preserving the relative importance of colors based on their usage frequency.