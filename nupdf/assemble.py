"""Assemble one PDF from several files, with options for each file.

:func:`merge_pdfs` applies the same treatment to every file. :func:`assemble_pdf`
takes the options of each file separately:

* which pages to keep, and in which order (``"1-3, 5, 8-end"``),
* a quarter-turn rotation of all kept pages, or of some of them only,
* recto-verso interleaving of the kept pages (single-pass duplex scans),
* reversed order (a stack scanned from the back),
* the bookmark title, or no bookmark,
* a blank page added when the file ends on an odd page, so that each file
  starts on a recto when the result is printed double-sided,
* a reduction of its size, by compressing its images.

The size of the whole output can be limited too (see :mod:`nupdf.compress`).

Conventions shared by every function of the module:

* Page specifications use **1-indexed** page numbers of the source file, as a
  PDF viewer shows them. Lists of pages passed as Python sequences are
  **0-indexed**, as in :func:`~nupdf.core.rotate_pages`.
* Rotations are **clockwise**, in degrees, and must be multiples of 90
  (PDF only stores quarter turns). They are wrapped into [0, 360): -90 is 270.
* The steps of one file run in this order: select pages, interleave, reverse,
  rotate, reduce, pad with a blank page. Rotations of single pages refer to page
  numbers of the source file, so they stay valid whatever the order.

Public names
------------
* :class:`FileOptions` -- options of one file.
* :func:`parse_pages`  -- page specification to 0-indexed page numbers.
* :func:`page_order`   -- 0-indexed pages of one file after selection,
  interleaving and reversal.
* :func:`assemble_pdf` -- write the assembled PDF.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence, Union

from pypdf import PdfWriter

from nupdf.compress import SizeResult, check_reduction, parse_size, reduce_part, write_limited
from nupdf.core import read_pdf

PathLike = Union[str, os.PathLike]

#: Words accepted for the last page in a page specification ("5-end", "last").
_LAST_WORDS = ("end", "last", "n")

#: One item of a page specification: a page, an open or closed range. Items are
#: separated by commas, semicolons or spaces (the web app and the old nuPDF
#: rotation field used semicolons).
_ITEM_RE = re.compile(r"^(\d+|end|last|n)?\s*(-)?\s*(\d+|end|last|n)?$", re.IGNORECASE)


# ── Options of one file ──────────────────────────────────────────────────


@dataclass
class FileOptions:
    """Options applied to one source file by :func:`assemble_pdf`.

    Parameters
    ----------
    pages : str or sequence of int, optional
        Pages to keep, in the order given. A string is a 1-indexed
        specification read by :func:`parse_pages` (``"1-3, 5, 8-end"``,
        ``"end-1"`` for reversed order); a sequence holds 0-indexed page
        numbers. All pages, in order, when None or an empty string. A page may
        be listed twice; it is then copied twice.
    rotate : int, default 0
        Clockwise rotation in degrees of the kept pages, a multiple of 90.
    rotate_pages : str or sequence of int, optional
        Restrict *rotate* to these pages of the source file (same forms as
        *pages*). All kept pages when None.
    page_rotations : mapping of int to int, optional
        Rotation of single pages, ``{1-indexed page: clockwise degrees}``,
        added to *rotate*. Used by the web app, where each thumbnail has its
        own rotate button.
    interleave : bool, default False
        Recto-verso: the first half of the kept pages are the fronts, the
        second half the backs, in the same order; the result alternates
        them (F1, B1, F2, B2, ...). With an odd count, the extra page is a
        front.
    reverse : bool, default False
        Reverse the order of the kept pages (after interleaving).
    bookmark : bool or str, default True
        True for a bookmark titled with the file stem, a string for a
        bookmark with that title, False for none. Ignored when
        :func:`assemble_pdf` is called with ``bookmarks=False``.
    pad_to_even : bool, default False
        Add a blank page after the file when it gives an odd number of
        pages, so that the next file starts on a recto in double-sided print.
    reduction : float, default 0
        Share of the size of the file to remove, in [0, 1), by compressing its
        images: 0.6 asks for 60 % less. When it cannot be reached, the
        smallest version is used (see :mod:`nupdf.compress`).

    Examples
    --------
    >>> FileOptions(pages="2-end", rotate=90, bookmark="Appendix")  # doctest: +ELLIPSIS
    FileOptions(pages='2-end', rotate=90, ...)
    """

    pages: str | Sequence[int] | None = None
    rotate: int = 0
    rotate_pages: str | Sequence[int] | None = None
    page_rotations: Mapping[int, int] = field(default_factory=dict)
    interleave: bool = False
    reverse: bool = False
    bookmark: bool | str = True
    pad_to_even: bool = False
    reduction: float = 0

    @classmethod
    def from_dict(cls, data: Mapping | None) -> FileOptions:
        """Build options from a mapping, e.g. JSON sent by a web form.

        Unknown keys are ignored, so that a newer form still works with an
        older nupdf. Keys of *page_rotations* may be strings (JSON object
        keys always are).

        Parameters
        ----------
        data : mapping, optional
            Keys among the fields of :class:`FileOptions`. Default options
            when None or empty.

        Returns
        -------
        FileOptions
            The options.

        Raises
        ------
        ValueError
            If a rotation is not an integer, or the reduction not a number
            in [0, 1).

        Examples
        --------
        >>> FileOptions.from_dict({"pages": "1-2", "page_rotations": {"2": 180}}).page_rotations
        {2: 180}
        """
        data = dict(data or {})
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        try:
            known["page_rotations"] = {int(k): int(v)
                                       for k, v in dict(known.get("page_rotations") or {}).items()}
            known["rotate"] = int(known.get("rotate") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"rotations must be integers in degrees, got {data!r}") from exc
        known["reduction"] = check_reduction(known.get("reduction"))
        return cls(**known)


# ── Page selection ───────────────────────────────────────────────────────


def _page_number(token: str, n_pages: int) -> int:
    """1-indexed page number of *token* ("7", "end"), checked against *n_pages*."""
    if token.lower() in _LAST_WORDS:
        return n_pages
    page = int(token)
    if not 1 <= page <= n_pages:
        raise ValueError(f"page {page} is out of range: the file has {n_pages} page(s)")
    return page


def parse_pages(spec: str | Sequence[int] | None, n_pages: int) -> list[int]:
    """0-indexed page numbers of a page specification, in the order given.

    Parameters
    ----------
    spec : str or sequence of int, optional
        1-indexed specification: items separated by commas, semicolons or
        spaces, each a page (``5``), a range (``1-3``), a range running
        backwards (``3-1``), or an open range (``8-`` to the last page,
        ``-3`` from the first page). ``end``, ``last`` and ``n`` stand for
        the last page. A sequence of int is taken as 0-indexed pages and
        only checked. None or an empty string selects every page.
    n_pages : int
        Number of pages of the file.

    Returns
    -------
    list of int
        0-indexed page numbers. Duplicates are kept.

    Raises
    ------
    ValueError
        If an item cannot be read or a page is outside the file.

    Examples
    --------
    >>> parse_pages("1-3, 5, 8-end", 9)
    [0, 1, 2, 4, 7, 8]
    >>> parse_pages("3-1", 5)
    [2, 1, 0]
    >>> parse_pages(None, 3)
    [0, 1, 2]
    """
    if spec is None or (isinstance(spec, str) and not spec.strip()):
        return list(range(n_pages))
    if not isinstance(spec, str):
        pages = [int(p) for p in spec]
        bad = [p for p in pages if not 0 <= p < n_pages]
        if bad:
            raise ValueError(f"0-indexed pages {bad} are out of range: the file has "
                             f"{n_pages} page(s)")
        return pages

    pages: list[int] = []
    # Spaces separate items too, but not inside "1 - 3": join those first.
    normalised = re.sub(r"\s*-\s*", "-", spec.strip())
    for item in filter(None, re.split(r"[,;\s]+", normalised)):
        m = _ITEM_RE.match(item)
        if not m or not (m.group(1) or m.group(3)):
            raise ValueError(f"cannot read page item {item!r} in {spec!r}; "
                             "expected e.g. '5', '1-3', '8-end' or '-3'")
        start, dash, stop = m.groups()
        if not dash:
            pages.append(_page_number(start, n_pages) - 1)
            continue
        first = _page_number(start, n_pages) if start else 1
        last = _page_number(stop, n_pages) if stop else n_pages
        step = 1 if last >= first else -1
        pages.extend(p - 1 for p in range(first, last + step, step))
    return pages


def _interleave(pages: list[int]) -> list[int]:
    """Alternate the first and second half of *pages* (fronts, then backs)."""
    mid = (len(pages) + 1) // 2
    fronts, backs = pages[:mid], pages[mid:]
    out: list[int] = []
    for i, front in enumerate(fronts):
        out.append(front)
        if i < len(backs):
            out.append(backs[i])
    return out


def page_order(options: FileOptions, n_pages: int) -> list[int]:
    """0-indexed pages of one file after selection, interleaving and reversal.

    Parameters
    ----------
    options : FileOptions
        Options of the file.
    n_pages : int
        Number of pages of the file.

    Returns
    -------
    list of int
        0-indexed source pages, in output order.

    Raises
    ------
    ValueError
        If ``options.pages`` cannot be read (see :func:`parse_pages`).

    Examples
    --------
    >>> page_order(FileOptions(interleave=True), 6)
    [0, 3, 1, 4, 2, 5]
    >>> page_order(FileOptions(pages="2-4", reverse=True), 6)
    [3, 2, 1]
    """
    pages = parse_pages(options.pages, n_pages)
    if options.interleave:
        pages = _interleave(pages)
    if options.reverse:
        pages.reverse()
    return pages


def _rotation(options: FileOptions, page: int, rotated: set[int] | None) -> int:
    """Clockwise rotation in [0, 360) of 0-indexed source *page*."""
    angle = options.page_rotations.get(page + 1, 0)
    if rotated is None or page in rotated:
        angle += options.rotate
    if angle % 90:
        raise ValueError(f"rotation of page {page + 1} is {angle}°; only multiples of 90° "
                         "are possible in a PDF")
    return angle % 360


# ── Assembly ─────────────────────────────────────────────────────────────


def assemble_pdf(  # pylint: disable=too-many-arguments, too-many-locals
    files: Sequence[PathLike | tuple[PathLike, FileOptions | Mapping | None]],
    savingpath: PathLike,
    bookmarks: bool = True,
    max_pages: int | None = None,
    *,
    max_size: int | str | None = None,
    on_reduction: Callable[[SizeResult], None] | None = None,
) -> int:
    """Write one PDF made of the pages of *files*, each with its own options.

    Parameters
    ----------
    files : sequence
        Source files in output order. Each item is a path (all pages, default
        options) or a ``(path, options)`` pair, where options is a
        :class:`FileOptions`, a mapping read by :meth:`FileOptions.from_dict`,
        or None. A path may be a PDF or an image that
        :func:`~nupdf.core.read_pdf` converts (it writes ``<image>.pdf`` next
        to the image).
    savingpath : str or os.PathLike
        Output PDF. Created or overwritten. It may be one of the inputs: all
        pages are read before it is written.
    bookmarks : bool, default True
        Add a bookmark at the first page of each file (see
        ``FileOptions.bookmark``). False adds none.
    max_pages : int, optional
        Refuse to write more pages than this. A page can be listed many times
        in a specification, so a web service sets a limit. No limit when None.
    max_size : int or str, optional
        Largest size of the output, in bytes or as read by
        :func:`~nupdf.compress.parse_size` (``"5 MB"``). The images of all
        files are compressed until it is met, after the *reduction* of each
        file. No limit when None.
    on_reduction : callable, optional
        Called with a :class:`~nupdf.compress.SizeResult` for each file that
        has a *reduction*, in order, then for the output if *max_size* is
        given. Its ``reached`` tells whether the file could be reduced as much
        as asked.

    Returns
    -------
    int
        Number of pages written.

    Raises
    ------
    ValueError
        If *files* is empty, a page specification cannot be read, a rotation
        is not a multiple of 90, a reduction or *max_size* cannot be read,
        nothing is left to write, or the output would exceed *max_pages*.
    SizeLimitError
        If the output cannot be reduced to *max_size* (a ValueError, with the
        size that can be reached in ``smallest_size``). Nothing is written.
    FileNotFoundError
        If a source file does not exist.

    Notes
    -----
    Rotations are set on the copies added to the writer, not on the source
    pages, so a page selected twice can be rotated once and kept upright once.
    A file whose selection is empty adds no page and no bookmark.

    Examples
    --------
    >>> assemble_pdf([("report.pdf", {"pages": "1-3"}),
    ...               ("scan.pdf", FileOptions(interleave=True, rotate=180))],
    ...              "out.pdf")  # doctest: +SKIP
    9
    """
    if not files:
        raise ValueError("files must contain at least one entry")
    limit = parse_size(max_size)
    writer = PdfWriter()
    for item in files:
        path, options = item if isinstance(item, tuple) else (item, None)
        if not isinstance(options, FileOptions):
            options = FileOptions.from_dict(options)
        reader = read_pdf(path)
        n_pages = len(reader.pages)
        order = page_order(options, n_pages)
        if not order:
            continue
        if max_pages is not None and len(writer.pages) + len(order) > max_pages:
            raise ValueError(f"the output would have more than {max_pages} pages")
        rotated = (None if options.rotate_pages is None
                   or (isinstance(options.rotate_pages, str) and not options.rotate_pages.strip())
                   else set(parse_pages(options.rotate_pages, n_pages)))
        start = len(writer.pages)
        reduction = check_reduction(options.reduction)
        # A file to reduce is first written alone, since its size is the reference.
        part = PdfWriter() if reduction else writer
        for page in order:
            added = part.add_page(reader.pages[page])
            angle = _rotation(options, page, rotated)
            if angle:
                added.rotate(angle)
        if reduction:
            for reduced_page in reduce_part(part, path, reduction, on_reduction).pages:
                writer.add_page(reduced_page)
        if options.pad_to_even and len(order) % 2:
            # Same size as the file's last page, so a printer does not change trays.
            box = reader.pages[order[-1]].mediabox
            writer.add_blank_page(width=float(box.width), height=float(box.height))
        if bookmarks and options.bookmark:
            title = options.bookmark if isinstance(options.bookmark, str) else Path(path).stem
            # Keyword arguments: pypdf 7 deprecates positional ones, pypdf 8 removes them.
            writer.add_outline_item(title=title, page_number=start)
    if not writer.pages:
        raise ValueError("no page selected: every file's page selection is empty")
    write_limited(writer, savingpath, limit, on_reduction)
    return len(writer.pages)
