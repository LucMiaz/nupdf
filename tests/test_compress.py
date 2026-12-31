"""Tests for :mod:`nupdf.compress` and the size options of the merging functions.

The images are gradients with random noise from a fixed seed, which JPEG
compresses like a photograph or a scan. Sizes are checked against the size
asked for, and pixels against the original image, so that a wrong colour space
or an inverted image is noticed.
"""

from __future__ import annotations

import io
import pickle
import random
from pathlib import Path

import pypdf
import pytest
from PIL import Image, ImageChops, ImageStat
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, ByteStringObject, DictionaryObject, NameObject,
                           NumberObject, StreamObject)

from nupdf import (FileOptions, SizeLimitError, assemble_pdf, compress_pdf, merge_pdfs,
                   parse_size)
from nupdf.compress import LONG_SIDE_RANGE, N_LEVELS, _encode, _images, check_reduction


def photo(width: int = 700, height: int = 900, seed: int = 0) -> Image.Image:
    """Colour gradient with noise."""
    noise = Image.frombytes("L", (width, height), random.Random(seed).randbytes(width * height))
    ramp = Image.linear_gradient("L").resize((width, height))
    bands = (ramp, ramp.transpose(Image.ROTATE_180), Image.new("L", (width, height), 90))
    return Image.merge("RGB", [Image.blend(band, noise, 0.1) for band in bands])


def image_object(img: Image.Image, space=None, **entries) -> StreamObject:
    """Uncompressed PDF image with the samples of *img*."""
    stream = StreamObject()
    stream.set_data(img.tobytes())
    names = {"L": "/DeviceGray", "1": "/DeviceGray", "RGB": "/DeviceRGB", "CMYK": "/DeviceCMYK"}
    stream.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(img.width),
        NameObject("/Height"): NumberObject(img.height),
        NameObject("/BitsPerComponent"): NumberObject(1 if img.mode == "1" else 8),
        NameObject("/ColorSpace"): space or NameObject(names[img.mode]),
    })
    stream.update({NameObject(f"/{key}"): value for key, value in entries.items()})
    return stream


def writer_with(stream: StreamObject) -> PdfWriter:
    """One-page PDF that holds *stream* as an image."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=350, height=450)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject(
        {NameObject("/Im0"): writer._add_object(stream)})})
    return writer


@pytest.fixture
def scan(tmp_path: Path) -> Path:
    """Three-page PDF of photographs, about 1 MB."""
    path = tmp_path / "scan.pdf"
    pages = [photo(seed=i) for i in range(3)]
    pages[0].save(path, save_all=True, append_images=pages[1:], quality=95)
    return path


@pytest.fixture
def scan2(tmp_path: Path) -> Path:
    """One-page PDF of a photograph."""
    path = tmp_path / "scan2.pdf"
    photo(seed=9).save(path, quality=95)
    return path


# ── Reading the options ──────────────────────────────────────────────────


@pytest.mark.parametrize("size, expected", [
    (5000, 5000), ("5000", 5000), ("5 MB", 5_000_000), ("2,5mb", 2_500_000),
    ("800 kB", 800_000), ("1 MiB", 1_048_576), (None, None), (" ", None),
])
def test_parse_size_reads_units(size, expected):
    assert parse_size(size) == expected


@pytest.mark.parametrize("size", ["big", "5 XB", 0, "-3 MB", "0.2 B"])
def test_parse_size_rejects_unreadable_or_empty_sizes(size):
    with pytest.raises(ValueError):
        parse_size(size)


@pytest.mark.parametrize("reduction", [1, 50, -0.1, "half", float("nan")])
def test_reduction_must_be_a_share_below_one(reduction):
    """50 is refused, since it is most likely a percentage."""
    with pytest.raises(ValueError, match="reduction"):
        check_reduction(reduction)


# ── One file ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("reduction", [0.3, 0.6, 0.8])
def test_reduction_is_reached(scan, tmp_path, reduction):
    out = tmp_path / "out.pdf"
    result = compress_pdf(scan, out, reduction=reduction)
    assert result.reached
    assert out.stat().st_size == result.size <= scan.stat().st_size * (1 - reduction)
    assert len(pypdf.PdfReader(out).pages) == 3


def test_smaller_reduction_keeps_more_quality(scan, tmp_path):
    """Images are not compressed more than the target needs."""
    mild = compress_pdf(scan, tmp_path / "a.pdf", reduction=0.3)
    strong = compress_pdf(scan, tmp_path / "b.pdf", reduction=0.8)
    assert mild.size > strong.size


def test_file_already_small_enough_is_copied(scan, tmp_path):
    out = tmp_path / "out.pdf"
    compress_pdf(scan, out, max_size="100 MB")
    assert out.read_bytes() == scan.read_bytes()


def test_reduction_out_of_reach_gives_the_smallest_file(multi_page_pdf, tmp_path):
    """A file without images cannot be reduced; this is reported, not raised."""
    result = compress_pdf(multi_page_pdf, tmp_path / "out.pdf", reduction=0.9)
    assert not result.reached
    assert result.size <= result.original_size


def test_unreachable_max_size_raises_and_writes_nothing(scan, tmp_path):
    out = tmp_path / "out.pdf"
    with pytest.raises(SizeLimitError) as info:
        compress_pdf(scan, out, max_size=2000)
    assert not out.exists()
    # The size given by the error can be reached.
    assert compress_pdf(scan, out, max_size=info.value.smallest_size).reached


def test_size_limit_error_survives_pickling():
    """Web applications often run nuPDF in a worker process."""
    error = pickle.loads(pickle.dumps(SizeLimitError(10, 20)))
    assert (error.max_size, error.smallest_size) == (10, 20)


def test_compress_keeps_bookmarks(scan, tmp_path):
    merged, out = tmp_path / "merged.pdf", tmp_path / "out.pdf"
    merge_pdfs([scan], merged)
    compress_pdf(merged, out, reduction=0.5)
    assert [o.title for o in pypdf.PdfReader(out).outline] == ["scan"]


# ── Kinds of images ──────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["L", "RGB", "CMYK", "indexed"])
def test_colours_are_kept(kind):
    """The samples stored in the JPEG are those of the original image."""
    img = photo()
    space = None
    if kind == "indexed":
        palette = img.quantize(64)
        colours = bytes(palette.getpalette()[:192])
        space = ArrayObject([NameObject("/Indexed"), NameObject("/DeviceRGB"), NumberObject(63),
                             ByteStringObject(colours)])
        stream, expected = image_object(palette, space), palette.convert("RGB")
    else:
        expected = img.convert(kind)
        stream = image_object(expected)
    encoded = _encode(stream, N_LEVELS // 2)
    stored = Image.open(io.BytesIO(encoded.data))
    if kind == "CMYK":
        stored = ImageChops.invert(stored)  # undo the inversion that Pillow applies on reading
    difference = ImageChops.difference(stored, expected)
    # 10 of 255 levels: the noise that JPEG removes; an inverted band gives over 50.
    assert max(ImageStat.Stat(difference).mean) < 10
    assert encoded.space == NameObject({"L": "/DeviceGray", "CMYK": "/DeviceCMYK"}.get(
        kind, "/DeviceRGB"))


def test_large_images_are_scaled_down_at_the_last_level():
    """The long side is limited, and the proportions are kept."""
    encoded = _encode(image_object(photo(1500, 3000)), N_LEVELS)
    assert (encoded.width, encoded.height) == (LONG_SIDE_RANGE[1] // 2, LONG_SIDE_RANGE[1])


def test_masks_and_bilevel_images_are_left_alone():
    mask = image_object(photo().convert("L"))
    writer = PdfWriter()
    mask_ref = writer._add_object(mask)
    page = writer.add_blank_page(width=350, height=450)
    images = {
        "/Seen": image_object(photo(), SMask=mask_ref),
        "/Bilevel": image_object(photo().convert("1")),
        "/ColourKey": image_object(photo(), Mask=ArrayObject([NumberObject(0)] * 6)),
    }
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject(
        {NameObject(name): writer._add_object(image) for name, image in images.items()})})
    assert [id(image) for image in _images(writer)] == [id(images["/Seen"])]


def test_damaged_image_does_not_stop_the_reduction(tmp_path):
    """An image that cannot be decoded is kept as it is."""
    broken = image_object(photo())
    broken[NameObject("/Width")] = NumberObject(5000)  # more pixels than data
    assert _encode(broken, N_LEVELS) is None


# ── Merging ──────────────────────────────────────────────────────────────


def test_each_file_has_its_own_reduction(scan, scan2, tmp_path):
    out, results = tmp_path / "out.pdf", []
    n = assemble_pdf([(scan, FileOptions(reduction=0.7)), scan2], out,
                     on_reduction=results.append)
    assert n == 4
    assert [(Path(r.path).name, r.reached) for r in results] == [("scan.pdf", True)]
    # The file without a reduction keeps its image untouched.
    kept = pypdf.PdfReader(out).pages[3]["/Resources"]["/XObject"]
    source = pypdf.PdfReader(scan2).pages[0]["/Resources"]["/XObject"]
    assert ([image.get_object().get_data() for image in kept.values()]
            == [image.get_object().get_data() for image in source.values()])


def test_reduction_refers_to_the_kept_pages(scan, tmp_path):
    """With one page of three, the reference is about a third of the file."""
    results = []
    assemble_pdf([(scan, {"pages": "1", "reduction": "0.5", "rotate": 90})],
                 tmp_path / "out.pdf", on_reduction=results.append)
    assert results[0].original_size < scan.stat().st_size / 2
    assert pypdf.PdfReader(tmp_path / "out.pdf").pages[0].rotation == 90


def test_max_size_limits_the_merged_file(scan, scan2, tmp_path):
    out, results = tmp_path / "out.pdf", []
    assemble_pdf([(scan, {"reduction": 0.2}), scan2], out, max_size="300 kB",
                 on_reduction=results.append)
    assert out.stat().st_size <= 300_000
    assert [r.path for r in results] == [str(scan), str(out)]
    assert [o.title for o in pypdf.PdfReader(out).outline] == ["scan", "scan2"]


def test_merge_pdfs_takes_one_reduction_or_one_per_file(scan, scan2, tmp_path):
    results = []
    merge_pdfs([scan, scan2], tmp_path / "a.pdf", reduction=0.5, on_reduction=results.append)
    merge_pdfs([scan, scan2], tmp_path / "b.pdf", reduction=[0, 0.5], on_reduction=results.append)
    assert [Path(r.path).stem for r in results] == ["scan", "scan2", "scan2"]
    with pytest.raises(ValueError, match="1 reductions for 2 files"):
        merge_pdfs([scan, scan2], tmp_path / "c.pdf", reduction=[0.5])


@pytest.mark.parametrize("same_file", [None, True])
def test_merge_pdfs_writes_nothing_when_the_limit_fails(scan, tmp_path, same_file):
    """The interleaving of two files goes through a first merge, kept in memory."""
    out = tmp_path / "out.pdf"
    with pytest.raises(SizeLimitError):
        merge_pdfs([scan, scan], out, recto_verso=True, same_file=same_file, max_size=1000)
    assert not out.exists()


def test_from_dict_reads_the_reduction_of_a_web_form():
    assert FileOptions.from_dict({"reduction": "0.4"}).reduction == 0.4
    assert FileOptions.from_dict({"reduction": ""}).reduction == 0
    with pytest.raises(ValueError, match="reduction"):
        FileOptions.from_dict({"reduction": 40})
