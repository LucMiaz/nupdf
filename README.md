# nuPDF

[![CI](https://img.shields.io/github/actions/workflow/status/LucMiaz/nupdf/ci.yml?branch=master&label=tests)](https://github.com/LucMiaz/nupdf/actions)
[![Python](https://img.shields.io/pypi/pyversions/nupdf)](https://pypi.org/project/nupdf/)
[![License](https://img.shields.io/github/license/LucMiaz/nupdf)](LICENSE)
[![Docs](https://nupdf.readthedocs.io/en/latest/)](https://nupdf.readthedocs.io)

**nuPDF** merges, rotates, reorders and compresses PDF and image files.  
The module can be used via Python API or aa optional PyQt5 desktop Graphical User Interface (GUI). The GUI is available under *Releases* on this page, on the right panel.

---

## Features

| Feature | Description |
|---|---|
| Merge | Combine any number of PDF/image files into a single PDF |
| Rotate | Rotate individual pages or entire documents |
| Recto-verso | Interleave pages for duplex scanner output |
| Bookmarks | Add PDF outline entries named after the source files |
| Size reduction | Compress images, by a ratio for each file or down to a maximum size for the merged PDF |
| Image support | Auto-convert JPEG, PNG, GIF and RAW to PDF via Pillow |
| GUI | Optional PyQt5 desktop interface |
| Executables | Pre-built binaries for Windows, Ubuntu and macOS |

---

## Web tool for occasional use

If you just want to test it or have only a few documents to merge, you can use the python package [here](https://chem.cogitopia.dev/nupdf) without installation. 

## Installation

```bash
# Core library only
pip install nupdf

# With the optional GUI
pip install "nupdf[gui]"
```

---

## Quick start — Python API

```python
from nupdf.core import read_pdf, rotate_pages, merge_pdfs

# Open a PDF (or convert an image on the fly)
reader = read_pdf("scan.jpg")
print(f"Pages: {len(reader.pages)}")

# Rotate all pages 90° clockwise
rotate_pages("input.pdf", "rotated.pdf", angle=90)

# Rotate only pages 0 and 2 (0-indexed) by 180°
rotate_pages("input.pdf", "rotated.pdf", pages=[0, 2], angle=180)

# Merge two files (with PDF bookmarks)
merge_pdfs(
    ["report.pdf", "appendix.pdf"],
    "combined.pdf",
    recto_verso=False,
    same_file=None,
    bookmark=True,
)
```

### Recto-verso interleaving

Duplex scanners often output fronts and backs as separate files.
`merge_pdfs` can interleave them in the correct reading order:

```python
# Fronts and backs in separate files
merge_pdfs(
    ["fronts.pdf", "backs.pdf"],
    "interleaved.pdf",
    recto_verso=True,
    same_file=True,
)

# All pages in one file (fronts in first half, backs in second half)
merge_pdfs(
    ["both_sides.pdf"],
    "interleaved.pdf",
    recto_verso=True,
    same_file=None,
)
```

### Options for each file (`assemble_pdf`, new in 1.3)

`assemble_pdf` merges files that each have their own options: which pages to
keep and in which order, rotation of all or some pages, recto-verso
interleaving, reversed order, the bookmark title, and a blank page to make the
page count even (each file then starts on a recto in double-sided print).

```python
from nupdf import FileOptions, assemble_pdf

assemble_pdf(
    [
        ("report.pdf", FileOptions(pages="1-3, 7-end", bookmark="Report")),
        ("scan.pdf", FileOptions(interleave=True, rotate=180, rotate_pages="2-end")),
        ("photo.jpg", {"rotate": 90, "pad_to_even": True}),   # a dict works too
        "annex.pdf",                                         # all pages, defaults
    ],
    "out.pdf",
)
```

Page numbers in specifications are 1-indexed: `5`, `1-3`, `3-1` (backwards),
`8-` or `8-end` (to the last page), `-3` (from the first page), separated by
commas, semicolons or spaces. A page listed twice is copied twice. The steps of
one file run in the order: select, interleave, reverse, rotate, reduce, pad. Single-page
rotations (`page_rotations={2: 90}`) use page numbers of the source file.

### Reducing the size (new in 1.4)

The size of a PDF can be reduced by compressing its images, in two ways:

- `reduction` applies to **each file** that is merged. It is the share of the
  size to remove, from 0 (unchanged) to below 1: `0.6` asks for 60 % less.
- `max_size` applies to **the merged PDF**. It is a number of bytes, or a text
  such as `"5 MB"` or `"800 kB"` (1 MB = 1,000,000 bytes).

```python
from nupdf import SizeLimitError, assemble_pdf, compress_pdf

# Reduce the scan by 60 %, and leave the report as it is
assemble_pdf([("scan.pdf", {"reduction": 0.6}), "report.pdf"], "out.pdf")

# Keep the merged PDF below 5 MB
try:
    assemble_pdf(["scan.pdf", "report.pdf"], "out.pdf", max_size="5 MB")
except SizeLimitError as error:
    print(f"The smallest possible size is {error.smallest_size} bytes")

# Reduce one file, without merging
result = compress_pdf("scan.pdf", "small.pdf", reduction=0.5)
print(result.original_size, result.size, result.reached)
```

Both options can be combined: the files are then reduced one by one first, and
the merged PDF is compressed further if it is still too large. `merge_pdfs`
takes the same options, with `reduction` as one number for all files or a list
with one number per file.

Images are compressed no more than needed. Text and drawings keep their
quality, hence a PDF without large images can hardly be reduced. When a
`reduction` cannot be reached, the smallest version of the file is used. When
`max_size` cannot be reached, a `SizeLimitError` is raised and nothing is
written. See the
[documentation](https://nupdf.readthedocs.io/en/latest/usage.html#reducing-the-size)
for details.

---

## GUI

Launch the graphical interface:

```bash
# From source
nupdf

# Or run directly
python -m nupdf.gui
```

```
┌──────────────────────────────────────────────┐
│  nuPDF                         ❓ How to use │
│ ┌ 1 · Input Files ─────────────────────────┐ │
│ │ [📄 Add Files…]  [📂 Add Folder…]        │ │
│ │ ┌──────────────────────────────────────┐ │ │
│ │ │ /path/to/file1.pdf                   │ │ │
│ │ │ /path/to/file2.jpg                   │ │ │
│ │ └──────────────────────────────────────┘ │ │
│ │ Tip — drag files here directly           │ │
│ │ [▲ Up] [▼ Down] [✕ Remove] [🗑 Clear All] │ │
│ └──────────────────────────────────────────┘ │
│ ┌ 2 · Options ─────────────────────────────┐ │
│ │ ☑ Merge all files into a single PDF   ℹ  │ │
│ │ ☑ PDF Bookmarks                       ℹ  │ │
│ │ ☐ Recto-verso interleaving            ℹ  │ │
│ │ ☐ Fronts and backs in separate files  ℹ  │ │
│ └──────────────────────────────────────────┘ │
│ ┌ 3 · Rotation (optional) ─────────────────┐ │
│ │ Angle: [ 0 ]    Pages: [ empty = all ]   │ │
│ └──────────────────────────────────────────┘ │
│ ┌ 4 · File size (optional) ────────────────┐ │
│ │ Reduce by: [ 50 % ] [selected] [all]  ℹ  │ │
│ │ Max size:  [ no limit ]               ℹ  │ │
│ └──────────────────────────────────────────┘ │
│ ┌ 5 · Output ──────────────────────────────┐ │
│ │ [💾 Choose output file…]                 │ │
│ │ saving/path/output.pdf                   │ │
│ └──────────────────────────────────────────┘ │
│ [               ▶  Start               ]     │
│ ✓ Ready — 2 file(s) queued.                  │
└──────────────────────────────────────────────┘
```

### Page-range syntax

| Input | Pages selected (1-indexed) |
|---|---|
| `3` | Page 3 |
| `1-4` | Pages 1, 2, 3, 4 |
| `1-3;5` | Pages 1, 2, 3, 5 |
| `2;4-6;9` | Pages 2, 4, 5, 6, 9 |
| *(empty)* | All pages |

### Supported input formats

| Extension | Notes |
|---|---|
| `.pdf` | Native; no conversion needed |
| `.jpg` / `.jpeg` | Converted to PDF via Pillow |
| `.png` | Converted to PDF via Pillow |
| `.gif` | Converted to PDF via Pillow |
| `.raw` | Converted to PDF via Pillow |

---

## Project structure

```
nupdf/
├── nupdf/
│   ├── __init__.py      # Public API surface
│   ├── core.py          # PDF/image manipulation logic
│   ├── assemble.py      # Merging with options for each file
│   ├── compress.py      # Size reduction
│   └── gui.py           # PyQt5 desktop interface
├── tests/
│   ├── conftest.py      # pytest fixtures
│   ├── test_core.py     # Unit tests for core module
│   ├── test_assemble.py # Unit tests for assemble module
│   └── test_compress.py # Unit tests for compress module
├── docs/
│   └── source/          # Sphinx documentation
├── .github/workflows/
│   ├── ci.yml           # pytest + pylint on push/PR
│   └── release.yml      # PyInstaller binaries on version tag
└── pyproject.toml
```

---

## Development

```bash
git clone https://github.com/LucMiaz/nupdf.git
cd nupdf
pip install -e ".[gui,dev]"

# Run tests
pytest

# Lint
pylint nupdf/core.py
pylint nupdf/gui.py --disable=import-error

# Build docs
cd docs && make html
```

### Creating a release

Tag a commit with a version number to trigger the automated release workflow:

```bash
git tag v1.2.3
git push origin v1.2.3
```

GitHub Actions will build standalone executables for Windows, Ubuntu and
macOS and attach them to a new GitHub Release automatically.

---

## Privacy

No data is collected by the package (it works offline, relying on pypdf and Pillow). The Web tool uses nupdf, and doesn't collect personal data or documents. Only anonymised usage statistics (hashed IP, country of origin, page used, timestamp) are kept for 90 days by the web tool. 

## License

MIT — see [LICENSE](LICENSE).
