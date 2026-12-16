"""Tests for :mod:`nupdf.assemble`: page specifications and per-file options.

The PDFs of this module have pages 100 + (0-indexed source page) points wide,
so the widths of the output pages tell which source page ended up where. They
shadow the shared fixtures of conftest.py, whose pages all have the same size.
"""

from __future__ import annotations

from pathlib import Path

import pypdf
import pytest
from pypdf import PdfWriter

from nupdf.assemble import FileOptions, assemble_pdf, page_order, parse_pages


def make_pdf(path: Path, n_pages: int) -> Path:
    """Write a blank PDF of *n_pages* pages, page i being 100 + i points wide."""
    writer = PdfWriter()
    for i in range(n_pages):
        writer.add_blank_page(width=100 + i, height=200)
    with open(path, "wb") as fh:
        writer.write(fh)
    return path


@pytest.fixture
def simple_pdf(tmp_path: Path) -> Path:
    """One-page PDF."""
    return make_pdf(tmp_path / "simple.pdf", 1)


@pytest.fixture
def multi_page_pdf(tmp_path: Path) -> Path:
    """Four-page PDF."""
    return make_pdf(tmp_path / "multi.pdf", 4)


@pytest.fixture
def five_page_pdf(tmp_path: Path) -> Path:
    """Five-page PDF."""
    return make_pdf(tmp_path / "five.pdf", 5)


def widths(path) -> list[int]:
    """Source page (0-indexed) of each output page, read from its width."""
    return [int(float(p.mediabox.width)) - 100 for p in pypdf.PdfReader(str(path)).pages]


def rotations(path) -> list[int]:
    """Clockwise rotation of each output page."""
    return [p.rotation for p in pypdf.PdfReader(str(path)).pages]


# ── parse_pages ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("spec, expected", [
    ("1-3, 5, 8-end", [0, 1, 2, 4, 7, 8]),
    ("1-3;5", [0, 1, 2, 4]),
    ("2 4 6", [1, 3, 5]),
    ("1 - 3", [0, 1, 2]),
    ("7-", [6, 7, 8]),
    ("-2", [0, 1]),
    ("last", [8]),
    ("3-1", [2, 1, 0]),
    ("end-8", [8, 7]),
    ("1,1", [0, 0]),
    ("", list(range(9))),
    (None, list(range(9))),
    ([8, 0], [8, 0]),
])
def test_parse_pages_reads_1_indexed_specifications(spec, expected):
    """Specifications are 1-indexed; sequences are 0-indexed and kept."""
    assert parse_pages(spec, 9) == expected


@pytest.mark.parametrize("spec", ["0", "10", "1-10", "a", "1--3", [9]])
def test_parse_pages_rejects_out_of_range_or_unreadable(spec):
    with pytest.raises(ValueError):
        parse_pages(spec, 9)


def test_interleave_then_reverse():
    """Interleaving pairs the halves of the kept pages; reversal comes after it."""
    assert page_order(FileOptions(interleave=True), 5) == [0, 3, 1, 4, 2]
    assert page_order(FileOptions(pages="1-4", interleave=True, reverse=True), 6) == [3, 1, 2, 0]


def test_from_dict_ignores_unknown_keys_and_reads_json_keys():
    opts = FileOptions.from_dict({"pages": "2", "rotate": "90", "page_rotations": {"1": -90},
                                  "colour": "red"})
    assert (opts.pages, opts.rotate, opts.page_rotations) == ("2", 90, {1: -90})


# ── assemble_pdf ─────────────────────────────────────────────────────────


def test_selection_and_order_across_files(multi_page_pdf, five_page_pdf, tmp_path):
    out = tmp_path / "out.pdf"
    n = assemble_pdf([(multi_page_pdf, {"pages": "4,1"}), (five_page_pdf, FileOptions(pages="2-3"))],
                     out, bookmarks=False)
    assert n == 4
    assert widths(out) == [3, 0, 1, 2]


def test_rotation_of_all_some_and_single_pages(multi_page_pdf, tmp_path):
    """rotate applies to rotate_pages only; page_rotations add to it per source page."""
    out = tmp_path / "out.pdf"
    assemble_pdf([(multi_page_pdf, {"rotate": 90, "rotate_pages": "1-2",
                                    "page_rotations": {"2": 90, "4": -90}})], out)
    assert rotations(out) == [90, 180, 0, 270]


def test_page_selected_twice_is_rotated_independently(simple_pdf, tmp_path):
    """Rotation is set on the copy in the writer, not on the shared source page."""
    out = tmp_path / "out.pdf"
    assemble_pdf([(simple_pdf, {}), (simple_pdf, {"rotate": 180})], out, bookmarks=False)
    assert rotations(out) == [0, 180]


def test_rotation_must_be_quarter_turn(simple_pdf, tmp_path):
    with pytest.raises(ValueError, match="multiples of 90"):
        assemble_pdf([(simple_pdf, {"rotate": 45})], tmp_path / "out.pdf")


def test_pad_to_even_adds_blank_page_of_same_size(five_page_pdf, simple_pdf, tmp_path):
    out = tmp_path / "out.pdf"
    assemble_pdf([(five_page_pdf, {"pad_to_even": True}), simple_pdf], out, bookmarks=False)
    # 5 pages, a blank as wide as the last one (source page 4), then the next file
    assert widths(out) == [0, 1, 2, 3, 4, 4, 0]


def test_bookmarks_titles_and_skips(simple_pdf, multi_page_pdf, five_page_pdf, tmp_path):
    out = tmp_path / "out.pdf"
    assemble_pdf([(simple_pdf, {"bookmark": "Cover"}), (multi_page_pdf, {"bookmark": False}),
                  five_page_pdf], out)
    reader = pypdf.PdfReader(str(out))
    titles = [(o.title, reader.get_destination_page_number(o)) for o in reader.outline]
    assert titles == [("Cover", 0), ("five", 5)]


def test_images_are_converted(small_png, simple_pdf, tmp_path):
    out = tmp_path / "out.pdf"
    assert assemble_pdf([small_png, (simple_pdf, {"rotate": 270})], out) == 2


def test_empty_file_list_raises(simple_pdf, tmp_path):
    with pytest.raises(ValueError):
        assemble_pdf([], tmp_path / "out.pdf")


def test_max_pages_limits_repeated_selections(simple_pdf, tmp_path):
    """A page listed many times cannot blow up the output past max_pages."""
    with pytest.raises(ValueError, match="more than 3 pages"):
        assemble_pdf([(simple_pdf, {"pages": "1,1,1,1"})], tmp_path / "out.pdf", max_pages=3)
