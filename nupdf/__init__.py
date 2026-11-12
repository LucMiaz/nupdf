"""nuPDF — PDF and image manipulation library and GUI.

Typical usage
-------------
>>> from nupdf import merge_pdfs, rotate_pages
>>> merge_pdfs(["a.pdf", "b.pdf"], "out.pdf")
>>> rotate_pages("scan.pdf", "rotated.pdf", angle=90)
"""

from nupdf.core import merge_pdfs, read_pdf, rotate_pages

try:
    # Single source of truth: the version in pyproject.toml.
    from importlib.metadata import PackageNotFoundError as _PNF, version as _version
    __version__ = _version("nupdf")
except _PNF:  # imported from a source tree that was never installed
    __version__ = "unknown"
__all__ = ["merge_pdfs", "read_pdf", "rotate_pages"]
