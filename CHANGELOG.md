# Changelog

All notable changes to nuPDF are listed here, newest first. Versions follow
[semantic versioning](https://semver.org/).

## 1.2 (2026-11-15)

### Fixed
- Bookmarks (`bookmark=True`) pass keyword arguments to `PdfWriter.add_outline_item()`; pypdf 7 deprecates positional ones and pypdf 8 removes them.
- `nupdf.__version__` is read from the package metadata (it reported 1.0.0).

### Documentation
- The documentation shows the package version from its metadata (it showed 1.0.0 for 1.1).
- Usage page and README describe the current GUI: four sections (input files, options, rotation, output), drag and drop, Remove / Clear All, ℹ help buttons.
- CI badges point at the `master` branch; the web version (<https://chem.cogitopia.dev/nupdf>) is mentioned.
- Added this changelog.

## 1.1 (2026-04-03)
- Project URLs (homepage, documentation, repository) in `pyproject.toml`.
- Fixed the CI trigger branch and the release workflow; corrected links in the README and the documentation.

## 1.0.0 (2026-04-03)
First packaged release.
- Python API in `nupdf.core`: `read_pdf` (opens a PDF or converts a JPEG, PNG, GIF or RAW image to PDF), `rotate_pages` and `merge_pdfs` (recto-verso interleaving for duplex scans, bookmarks named after the source files).
- PyQt5 GUI in `nupdf.gui`, installed with the `gui` extra and started with the `nupdf` command.
- Sphinx documentation on Read the Docs, pytest suite, GitHub Actions CI (pytest and pylint) and PyInstaller executables for Windows, Ubuntu and macOS on each release tag.

## 0.x (2020)
- `rotatepdf.py` script and first PyQt5 GUI for merging and rotating PDFs.
