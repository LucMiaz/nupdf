"""Core PDF and image manipulation utilities for nuPDF.

This module provides three public functions:

* :func:`read_pdf`      — open a PDF or convert an image to PDF
* :func:`rotate_pages` — rotate selected pages of a PDF
* :func:`merge_pdfs`   — merge multiple PDFs/images into one PDF

Dependencies: ``pypdf`` for PDF I/O, ``Pillow`` for image conversion.

Example
-------
>>> from nupdf.core import merge_pdfs, rotate_pages
>>> merge_pdfs(["scan_front.pdf", "scan_back.pdf"], "merged.pdf", recto_verso=True)
>>> rotate_pages("merged.pdf", "merged_rotated.pdf", pages=[0], angle=90)
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Sequence, Union

from PIL import Image
from pypdf import PdfReader, PdfWriter

if TYPE_CHECKING:
    from nupdf.compress import SizeResult

# ---------------------------------------------------------------------------
# Type alias
# ---------------------------------------------------------------------------
PathLike = Union[str, os.PathLike]


def read_pdf(path: PathLike) -> PdfReader:
    """Open *path* as a :class:`~pypdf.PdfReader`.

    If *path* is not a valid PDF — for example a JPEG, PNG, GIF, or RAW image
    — it is first converted to a single-page PDF saved next to the original
    file (with ``.pdf`` appended to its full name).  The PdfReader for that
    converted file is then returned.

    Parameters
    ----------
    path:
        Path to a PDF or a Pillow-readable image file.

    Returns
    -------
    pypdf.PdfReader
        An open reader for the (possibly converted) PDF.

    Raises
    ------
    FileNotFoundError
        If *path* does not exist on disk.
    ValueError
        If the file cannot be opened as a PDF or as a Pillow image.

    Examples
    --------
    >>> reader = read_pdf("document.pdf")
    >>> print(len(reader.pages))
    3
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # First attempt: open directly as PDF
    try:
        reader = PdfReader(str(path))
        _ = len(reader.pages)  # raises PdfReadError if not valid
        return reader
    except Exception:  # pylint: disable=broad-exception-caught
        pass

    # Second attempt: convert image → PDF via Pillow
    try:
        img = Image.open(path).convert("RGB")
    except Exception as exc:
        raise ValueError(
            f"Cannot open '{path}' as a PDF or as an image: {exc}"
        ) from exc

    pdf_path = path.with_suffix(path.suffix + ".pdf")
    img.save(str(pdf_path))
    return PdfReader(str(pdf_path))


def rotate_pages(
    path: PathLike,
    savingpath: PathLike,
    pages: Optional[Sequence[int]] = None,
    angle: int = 90,
) -> None:
    """Rotate one or more pages of a PDF and write the result to *savingpath*.

    The rotation is **clockwise**.  Only multiples of 90° are supported by the
    PDF specification; non-multiples are rounded down to the nearest 90°.
    Angles outside ``[0, 360)`` are normalised automatically.  Bookmarks, links
    and form fields of the input are kept.

    Parameters
    ----------
    path:
        Input PDF or image file.
    savingpath:
        Destination path for the output PDF.  Created or overwritten.
    pages:
        Sequence of **0-indexed** page numbers to rotate.  When *None*
        (the default) every page is rotated.
    angle:
        Clockwise rotation angle in degrees.  Non-multiples of 90 are
        truncated; values outside ``[0, 360)`` are normalised.

    Raises
    ------
    ValueError
        If *path* cannot be opened as a PDF or image.
    FileNotFoundError
        If *path* does not exist.

    Examples
    --------
    Rotate the first page 90° clockwise:

    >>> rotate_pages("input.pdf", "output.pdf", pages=[0], angle=90)

    Rotate all pages 180°:

    >>> rotate_pages("input.pdf", "output.pdf", angle=180)
    """
    # Normalise: snap to nearest 90°, then wrap into [0, 360)
    angle = 90 * int(angle / 90)
    angle = ((angle % 360) + 360) % 360

    # Clone the whole document: adding its pages one by one to an empty writer
    # would lose the bookmarks, the form fields and the metadata.
    writer = PdfWriter(clone_from=read_pdf(path))
    pages_set = set(pages) if pages is not None else None

    for i, page in enumerate(writer.pages):
        if pages_set is None or i in pages_set:
            page.rotate(angle)

    with open(savingpath, "wb") as fh:
        writer.write(fh)


def merge_pdfs(  # pylint: disable=too-many-locals, too-many-arguments
    pdffiles: Sequence[PathLike],
    savingpath: PathLike,
    recto_verso: bool = False,
    same_file: Optional[bool] = None,
    bookmark: bool = True,
    *,
    reduction: float | Sequence[float] = 0,
    max_size: int | str | None = None,
    on_reduction: Callable[[SizeResult], None] | None = None,
) -> None:
    """Merge multiple PDF/image files into a single output PDF.

    Parameters
    ----------
    pdffiles:
        Ordered list of PDF or image paths to include in the merge.
    savingpath:
        Destination path for the merged PDF.  Created or overwritten.
    recto_verso:
        When *True* the pages of each source file are interleaved in a
        *zipper* pattern: the first half of the document is paired
        page-by-page with the second half.

        **Use-case:** scanning a double-sided document with a single-pass
        scanner.  Scan all front pages into one run (pages 0 … n/2−1),
        flip the paper stack and scan the backs (pages n/2 … n−1).  The
        resulting file has fronts then backs; enable *recto_verso* to
        interleave them into reading order.
    same_file:
        Only meaningful when *recto_verso* is *True*.  Set to *True* when
        the front and back pages are stored in **two separate files** in
        *pdffiles*.  The files are first concatenated normally, then the
        recto-verso interleaving is applied to the combined result.
    bookmark:
        When *True* (default) a named bookmark is added at the first page
        of each source document using the source filename stem as the title.
    reduction:
        Share of the size of each source file to remove, in [0, 1), by
        compressing its images: 0.6 asks for 60 % less.  One number for all
        files, or a sequence with one number per file.  When it cannot be
        reached, the smallest version of the file is used.
    max_size:
        Largest size of the output, in bytes or as text (``"5 MB"``, see
        :func:`nupdf.compress.parse_size`).  It is applied after *reduction*.
        No limit when *None*.
    on_reduction:
        Called with a :class:`nupdf.compress.SizeResult` for each file that
        has a *reduction*, then for the output if *max_size* is given.

    Raises
    ------
    ValueError
        If *pdffiles* is empty, *reduction* or *max_size* cannot be read, or
        there are not as many reductions as files.
    SizeLimitError
        If the output cannot be reduced to *max_size* (a ValueError, see
        :class:`nupdf.compress.SizeLimitError`).  Nothing is written.

    Examples
    --------
    Simple merge with bookmarks:

    >>> merge_pdfs(["chapter1.pdf", "chapter2.pdf"], "book.pdf")

    Recto-verso from a single combined scan file:

    >>> merge_pdfs(["both_sides.pdf"], "sorted.pdf", recto_verso=True)

    Recto-verso from two separate scan files (fronts then backs):

    >>> merge_pdfs(["fronts.pdf", "backs.pdf"], "sorted.pdf",
    ...            recto_verso=True, same_file=True)

    Halve the size of the first file, and keep the output below 5 MB:

    >>> merge_pdfs(["scan.pdf", "text.pdf"], "small.pdf",
    ...            reduction=[0.5, 0], max_size="5 MB")
    """
    # Imported here because nupdf.compress itself needs read_pdf from this module.
    from nupdf.compress import (  # pylint: disable=import-outside-toplevel, cyclic-import
        check_reduction, parse_size, reduce_part, write_limited)

    if not pdffiles:
        raise ValueError("pdffiles must contain at least one entry.")
    if reduction is None or isinstance(reduction, (int, float, str)):
        reduction = [reduction] * len(pdffiles)
    if len(reduction) != len(pdffiles):
        raise ValueError(f"got {len(reduction)} reductions for {len(pdffiles)} files")
    reductions = [check_reduction(r) for r in reduction]
    limit = parse_size(max_size)

    # same_file + recto_verso: merge linearly first, then interleave
    if same_file and recto_verso:
        recto_verso = False

    writer = PdfWriter()

    for pdf_path, file_reduction in zip(pdffiles, reductions):
        reader = read_pdf(pdf_path)
        n_pages = len(reader.pages)

        if recto_verso:
            mid = (n_pages + 1) // 2
            recto: list[int] = list(range(mid))
            verso: list[int] = list(range(mid, n_pages))
            page_order: list[int] = []
            while recto or verso:
                if recto:
                    page_order.append(recto.pop(0))
                if verso:
                    page_order.append(verso.pop(0))
        else:
            page_order = list(range(n_pages))

        start_page = len(writer.pages)
        # A file to reduce is first written alone, since its size is the reference.
        part = PdfWriter() if file_reduction else writer
        for i in page_order:
            part.add_page(reader.pages[i])
        if file_reduction:
            for page in reduce_part(part, pdf_path, file_reduction, on_reduction).pages:
                writer.add_page(page)

        if bookmark:
            title = Path(pdf_path).stem
            writer.add_outline_item(title=title, page_number=start_page)

    # Second pass: apply recto-verso interleaving to the combined file. It is
    # kept in memory, so that nothing is written if max_size cannot be reached.
    if same_file:
        combined = io.BytesIO()
        writer.write(combined)
        pages = PdfReader(combined).pages
        mid = (len(pages) + 1) // 2
        writer = PdfWriter()
        for i in range(mid):
            writer.add_page(pages[i])
            if mid + i < len(pages):
                writer.add_page(pages[mid + i])
        if bookmark:
            writer.add_outline_item(title=Path(savingpath).stem, page_number=0)

    write_limited(writer, savingpath, limit, on_reduction)
