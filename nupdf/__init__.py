"""nuPDF — PDF and image manipulation library and GUI.

Typical usage
-------------
>>> from nupdf import assemble_pdf, merge_pdfs, rotate_pages
>>> merge_pdfs(["a.pdf", "b.pdf"], "out.pdf")
>>> rotate_pages("scan.pdf", "rotated.pdf", angle=90)
>>> assemble_pdf([("a.pdf", {"pages": "1-3", "rotate": 90}), "b.pdf"], "out.pdf")
>>> assemble_pdf([("scan.pdf", {"reduction": 0.5}), "b.pdf"], "out.pdf", max_size="5 MB")
"""

from nupdf.assemble import FileOptions, assemble_pdf, parse_pages
from nupdf.compress import SizeLimitError, SizeResult, compress_pdf, parse_size
from nupdf.core import merge_pdfs, read_pdf, rotate_pages

try:
    # Single source of truth: the version in pyproject.toml.
    from importlib.metadata import PackageNotFoundError as _PNF, version as _version
    __version__ = _version("nupdf")
except _PNF:  # imported from a source tree that was never installed
    __version__ = "unknown"
__all__ = ["FileOptions", "SizeLimitError", "SizeResult", "assemble_pdf", "compress_pdf",
           "merge_pdfs", "parse_pages", "parse_size", "read_pdf", "rotate_pages"]
