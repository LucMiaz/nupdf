# Changelog

All notable changes to nuPDF are listed here, newest first. Versions follow
[semantic versioning](https://semver.org/).

## 1.4 (unreleased)

### Added
- The size of PDFs can be reduced by compressing their images (module `nupdf.compress`), in two ways that can be combined:
  - `reduction`, the share of the size of a file to remove (0.6 for 60 % less). It is an option of each file in `FileOptions`, and an argument of `merge_pdfs` (one number, or one per file).
  - `max_size`, the largest size of the merged PDF, in bytes or as text (`"5 MB"`). It is an argument of `assemble_pdf` and `merge_pdfs`. `SizeLimitError` is raised, with the smallest size that can be reached, when the limit cannot be met; nothing is written then.
- `compress_pdf` reduces one file with the same two options and keeps its bookmarks, links and forms.
- `on_reduction` (argument of `assemble_pdf` and `merge_pdfs`) receives the size before and after for each reduced file, as a `SizeResult`.
- `parse_size` reads sizes such as `"5 MB"` or `"800 kB"`.
- GUI: a *File size* section sets the reduction of the selected files or of all files, and a maximum size for the output.

### Changed
- `merge_pdfs` with `same_file=True` no longer writes an intermediate file to the output path.

### Fixed
- `rotate_pages` keeps the bookmarks, form fields and metadata of the PDF. In the GUI, a rotation after a merge removed the bookmarks.

## 1.3 (2026-12-16)

### Added
- `assemble_pdf` (module `nupdf.assemble`) merges files that each have their own options (`FileOptions`, or a dict): pages to keep and their order (`"1-3, 5, 8-end"`, backwards ranges, a page listed twice is copied twice), rotation of all kept pages or of some of them, single-page rotations, recto-verso interleaving and reversal of one file, a bookmark title per file (or none), and a blank page after a file that ends on an odd page. `max_pages` caps the output, for web services.
- `parse_pages` reads 1-indexed page specifications; `page_order` gives the pages of one file after selection, interleaving and reversal.
- The web version (chem.cogitopia.dev/nupdf) uses these options, with page thumbnails to leave pages out or turn them.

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
