"""Reduce the size of PDF files, mostly by compressing their images.

The images of a PDF are re-encoded as JPEG, with a quality and a maximum
number of pixels taken from a ladder of :data:`N_LEVELS` levels. Level 0
leaves the images as they are. For level k in 1..N, with
t = (k - 1) / (N - 1),

    quality(k)   = q_1 + (q_N - q_1) * t,
    long_side(k) = s_1 * (s_N / s_1) ** t,

where the first and last values are :data:`QUALITY_RANGE` and
:data:`LONG_SIDE_RANGE`. The lowest level that meets the requested size is
found by bisection, so that images lose no more quality than needed. An image
is only replaced when its new version is smaller.

Conventions shared by every function of the module:

* Sizes are in **bytes**. In strings, kB, MB and GB are powers of 1000 and
  KiB, MiB and GiB powers of 1024 (see :func:`parse_size`).
* A *reduction* is the share of the size to **remove**, in [0, 1): 0.6 makes
  a file 60 % smaller, 0 leaves it unchanged.
* Text, fonts and vector drawings are never degraded; streams stored without
  compression are deflated, which is lossless. Black and white (1-bit) images,
  stencil and transparency masks and inline images are left as they are. A
  file without large images can therefore hardly be reduced.

Public names
------------
* :func:`compress_pdf`      -- reduce one PDF or image file.
* :func:`parse_size`        -- ``"5 MB"`` to a number of bytes.
* :class:`SizeResult`       -- size asked for and size obtained.
* :class:`SizeLimitError`   -- a maximum size that cannot be reached.
"""

from __future__ import annotations

import io
import logging
import math
import os
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Union

from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject

from nupdf.core import read_pdf

logger = logging.getLogger(__name__)

PathLike = Union[str, os.PathLike]

#: Number of lossy levels. With 20 levels, neighbours differ by about 10 % in
#: size and bisection encodes each image at most six times.
N_LEVELS: int = 20

#: JPEG quality (Pillow scale, 1-95) of the first and last level. Block
#: artefacts make scanned text hard to read below about 30.
QUALITY_RANGE: tuple[int, int] = (90, 30)

#: Largest long side of an image, in pixels, at the first and last level. On a
#: full A4 page this is about 340 and 85 dpi. Smaller images keep their pixels.
LONG_SIDE_RANGE: tuple[int, int] = (4000, 1000)

#: Images stored in fewer bytes than this are skipped: JPEG headers alone take
#: about 600 bytes, so logos and icons would lose quality for no real gain.
MIN_IMAGE_BYTES: int = 4096

#: Images encoded at the same time. Pillow releases the GIL while it works, so
#: threads are enough. Each one holds the pixels of an image (25 MB for an A4
#: page at 300 dpi), hence the cap.
N_THREADS: int = min(4, os.cpu_count() or 1)

#: Bytes per unit accepted by :func:`parse_size`, in lower case.
_UNITS = {"": 1, "b": 1, "kb": 10**3, "mb": 10**6, "gb": 10**9,
          "kib": 2**10, "mib": 2**20, "gib": 2**30}

#: Pillow mode of the samples of each colour space. The colour space itself is
#: kept in the PDF, so only the number of components matters here.
_MODES = {"/DeviceGray": "L", "/CalGray": "L", "/Separation": "L",
          "/DeviceRGB": "RGB", "/CalRGB": "RGB", "/Lab": "RGB", "/DeviceCMYK": "CMYK"}

#: Pillow mode for the number of components of an ICC profile.
_ICC_MODES = {1: "L", 3: "RGB", 4: "CMYK"}


# ── Sizes and results ────────────────────────────────────────────────────


class SizeLimitError(ValueError):
    """The maximum size cannot be reached, even at the strongest compression.

    Parameters
    ----------
    max_size : int
        Size asked for, in bytes.
    smallest_size : int
        Size at the strongest compression, in bytes. The same call with this
        value as *max_size* succeeds.

    Examples
    --------
    >>> SizeLimitError(1000, 2500).smallest_size
    2500
    """

    def __init__(self, max_size: int, smallest_size: int) -> None:
        super().__init__(f"the PDF cannot be reduced to {max_size} bytes; the smallest "
                         f"size that can be reached is {smallest_size} bytes")
        self.max_size = max_size
        self.smallest_size = smallest_size

    def __reduce__(self) -> tuple:
        # The default rebuilds from the message alone, which would break the
        # exception on its way back from a worker process.
        return type(self), (self.max_size, self.smallest_size)


@dataclass(frozen=True)
class SizeResult:
    """Size asked for and size obtained, for one file or for the output.

    Parameters
    ----------
    path : str
        Source file for a *reduction*, output file for a *max_size*.
    original_size : int
        Size before the reduction, in bytes. For a source file, this is the
        size of its kept pages written alone, or the size of the file on disk
        when that is smaller.
    target_size : int
        Largest size asked for, in bytes.
    size : int
        Size obtained, in bytes. For a source file, this is the size of its
        reduced pages written alone.

    Examples
    --------
    >>> SizeResult("scan.pdf", 1000, 500, 620).reached
    False
    """

    path: str
    original_size: int
    target_size: int
    size: int

    @property
    def reached(self) -> bool:
        """Whether the size obtained is within the size asked for."""
        return self.size <= self.target_size


def parse_size(size: int | str | None) -> int | None:
    """Read a size as a number of bytes.

    Parameters
    ----------
    size : int or str, optional
        A number of bytes, or a string with a number and an optional unit
        among B, kB, MB, GB (powers of 1000), KiB, MiB and GiB (powers of
        1024), in any case. The decimal mark is a point or a comma.

    Returns
    -------
    int or None
        Size in bytes, rounded down. None for None or an empty string, that
        is no limit.

    Raises
    ------
    ValueError
        If *size* cannot be read or is smaller than one byte.

    Examples
    --------
    >>> parse_size("2.5 MB")
    2500000
    >>> parse_size("10MiB")
    10485760
    """
    if size is None or (isinstance(size, str) and not size.strip()):
        return None
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([a-z]*)", str(size).strip().lower())
    if not match or match.group(2) not in _UNITS:
        raise ValueError(f"cannot read size {size!r}; expected bytes or e.g. '5 MB', '800 kB'")
    n_bytes = int(float(match.group(1).replace(",", ".")) * _UNITS[match.group(2)])
    if n_bytes < 1:
        raise ValueError(f"the maximum size must be at least one byte, got {size!r}")
    return n_bytes


def check_reduction(reduction: Any) -> float:
    """Read a reduction as a float in [0, 1).

    Parameters
    ----------
    reduction : float or str, optional
        Share of the size to remove. None and an empty string count as 0.

    Returns
    -------
    float
        The reduction.

    Raises
    ------
    ValueError
        If *reduction* is not a number in [0, 1).

    Examples
    --------
    >>> check_reduction("0.5")
    0.5
    """
    try:
        value = float(reduction or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"reduction must be a number in [0, 1), got {reduction!r}") from exc
    if not 0 <= value < 1:  # also rejects NaN
        raise ValueError("reduction is the share of the size to remove, in [0, 1) "
                         f"(0.5 for 50 %), got {reduction!r}")
    return value


# ── Images ───────────────────────────────────────────────────────────────


def _streams(writer: PdfWriter) -> Iterator[StreamObject]:
    """Yield each stream reachable from the pages of *writer* once.

    The walk goes through forms, patterns and annotations, so that images
    nested in them are found too.
    """
    stack: list = list(writer.pages)
    seen: set[int] = set()
    while stack:
        obj = stack.pop()
        if hasattr(obj, "get_object"):
            obj = obj.get_object()
        if not isinstance(obj, (DictionaryObject, ArrayObject)) or id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, StreamObject):
            yield obj
        stack.extend(obj.values() if isinstance(obj, DictionaryObject) else obj)


def _last_filter(stream: StreamObject) -> str | None:
    """Name of the last filter of *stream*, the one that defines its data format."""
    filters = stream.get("/Filter")
    filters = filters.get_object() if filters is not None else None
    if isinstance(filters, ArrayObject):
        return str(filters[-1]) if filters else None
    return str(filters) if filters is not None else None


def _images(writer: PdfWriter) -> list[StreamObject]:
    """Images of *writer* that can be re-encoded as JPEG without breaking them."""
    images, masks = [], set()
    for stream in _streams(writer):
        if stream.get("/Subtype") != "/Image":
            continue
        soft_mask = stream.get("/SMask")
        soft_mask = soft_mask.get_object() if soft_mask is not None else None
        if isinstance(soft_mask, StreamObject):
            # JPEG would leave halos around the shapes that a mask cuts out.
            masks.add(id(soft_mask))
            if "/Matte" in soft_mask:
                # Such a mask must have the same width and height as its image.
                continue
        mask = stream.get("/Mask")
        if mask is not None and isinstance(mask.get_object(), ArrayObject):
            # Colours listed as transparent would no longer match after JPEG.
            continue
        # 1-bit images are smaller, and sharper, in their own format.
        if stream.get("/ImageMask") or stream.get("/BitsPerComponent") == 1:
            continue
        if _last_filter(stream) in ("/CCITTFaxDecode", "/JBIG2Decode"):
            continue
        if len(stream._data) >= MIN_IMAGE_BYTES:  # pylint: disable=protected-access
            images.append(stream)
    return [image for image in images if id(image) not in masks]


def _decode(stream: StreamObject) -> tuple[Image.Image, Any]:
    """Samples of an image, and the colour space they are expressed in.

    The samples are not converted between colour spaces, so that the colours
    of the page do not shift. A palette is the exception: its entries are
    written out in the colour space of the palette.

    Raises
    ------
    ValueError
        If the image has a format that is not supported here.
    """
    space = stream.get("/ColorSpace")
    space = space.get_object() if space is not None else None
    parameters = space if isinstance(space, ArrayObject) else [space]
    family = str(parameters[0])
    data = stream.get_data()

    if _last_filter(stream) in ("/DCTDecode", "/JPXDecode"):
        if "ColorTransform" in str(stream.get("/DecodeParms")) or stream.get("/SMaskInData"):
            raise ValueError("JPEG with its own colour transform or transparency")
        img: Image.Image = Image.open(io.BytesIO(data))
        if img.mode not in ("L", "RGB", "CMYK") or family in ("/Indexed", "/DeviceN"):
            raise ValueError(f"unsupported mode {img.mode} in colour space {family}")
        if space is None:
            # JPEG 2000 may carry its colour space itself.
            space = NameObject({"L": "/DeviceGray", "RGB": "/DeviceRGB"}[img.mode])
        img.load()
        return img, space

    bits = stream.get("/BitsPerComponent")
    size = (int(stream["/Width"]), int(stream["/Height"]))
    if bits == 16:
        data = data[::2]  # big-endian samples: keep the high byte
    elif bits != 8:
        raise ValueError(f"unsupported depth of {bits} bits")

    if family == "/Indexed":
        base = parameters[1].get_object()
        lookup = parameters[3].get_object()
        lookup = lookup.get_data() if isinstance(lookup, StreamObject) else (
            lookup.original_bytes if isinstance(lookup, str) else bytes(lookup))
        if _mode(base) != "RGB" or "/Decode" in stream:
            raise ValueError("unsupported palette")
        img = Image.frombytes("P", size, data[:size[0] * size[1]])
        img.putpalette(lookup[:768])
        return img.convert("RGB"), base

    mode = _mode(space)
    if mode is None:
        raise ValueError(f"unsupported colour space {family}")
    img = Image.frombytes(mode, size, data[:size[0] * size[1] * len(mode)])
    if mode == "CMYK":
        # Pillow inverts CMYK when it writes a JPEG, PDF readers do not invert back.
        img = ImageChops.invert(img)
    return img, space


def _mode(space: Any) -> str | None:
    """Pillow mode for the samples of a colour space, None if not supported."""
    if not isinstance(space, ArrayObject):
        return _MODES.get(str(space))
    if space[0] == "/ICCBased":
        return _ICC_MODES.get(space[1].get_object().get("/N"))
    return _MODES.get(str(space[0]))


def _level(level: int) -> tuple[int, int]:
    """JPEG quality and longest side in pixels of *level*, in 1..N_LEVELS."""
    t = (level - 1) / (N_LEVELS - 1)
    first, last = QUALITY_RANGE
    longest, shortest = LONG_SIDE_RANGE
    return round(first + (last - first) * t), round(longest * (shortest / longest) ** t)


@dataclass
class _Encoded:
    """New version of an image: JPEG data, size in pixels, colour space."""

    data: bytes
    width: int
    height: int
    space: Any


def _encode(stream: StreamObject, level: int) -> _Encoded | None:
    """Encode an image at *level*; None when it is better left as it is."""
    quality, long_side = _level(level)
    try:
        img, space = _decode(stream)
        scale = long_side / max(img.size)
        if scale < 1:
            img = img.resize((max(1, round(img.width * scale)),
                              max(1, round(img.height * scale))), Image.LANCZOS)
        buffer = io.BytesIO()
        img.save(buffer, "JPEG", quality=quality, optimize=True)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        # Files from the wild hold damaged or exotic images, for which pypdf and
        # Pillow raise many types. The original image is still valid, so keep it.
        logger.debug("image left as it is: %s", exc)
        return None
    data = buffer.getvalue()
    if len(data) >= len(stream._data):  # pylint: disable=protected-access
        return None
    return _Encoded(data, img.width, img.height, space)


def _set_stream(stream: StreamObject, data: bytes, filter_name: str) -> None:
    """Replace the data of *stream* in place by *data*, encoded with *filter_name*.

    The object is changed in place because pypdf writes every object of a
    writer: a replaced image would stay in the file.
    """
    # pypdf has no public setter for data that is already encoded.
    stream._data = data  # pylint: disable=protected-access
    stream[NameObject("/Filter")] = NameObject(filter_name)
    for key in ("/DecodeParms", "/DL"):
        stream.pop(key, None)


# ── Reduction of a writer ────────────────────────────────────────────────


def _to_bytes(writer: PdfWriter) -> bytes:
    """Content of the PDF file that *writer* would write."""
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _deflate(writer: PdfWriter) -> None:
    """Deflate the streams of *writer* that are stored without compression."""
    for stream in _streams(writer):
        # XMP metadata stay readable, for tools that search them in the raw file.
        if _last_filter(stream) is None and stream.get("/Type") != "/Metadata":
            data = stream.get_data()
            packed = zlib.compress(data, 9)
            if len(packed) < len(data):
                _set_stream(stream, packed, "/FlateDecode")


def shrink(writer: PdfWriter, target_size: int) -> bytes:
    """Reduce *writer* until its file takes at most *target_size* bytes.

    Parameters
    ----------
    writer : pypdf.PdfWriter
        PDF to reduce. Its streams are modified in place.
    target_size : int
        Largest size asked for, in bytes.

    Returns
    -------
    bytes
        Content of the reduced PDF. It is larger than *target_size* when even
        the last level does not reach it; it is then the smallest version.

    Notes
    -----
    The size at each level is estimated from the sizes of the images, without
    writing the file. Images are decoded again at each level, since holding
    the pixels of a long scan would take gigabytes. Expect a few tenths of a
    second to one second per A4 page scanned at 300 dpi.

    Examples
    --------
    >>> data = shrink(PdfWriter(clone_from="scan.pdf"), 500_000)  # doctest: +SKIP
    """
    content = _to_bytes(writer)
    if len(content) <= target_size:
        return content
    _deflate(writer)
    content = _to_bytes(writer)
    images = _images(writer)
    if len(content) <= target_size or not images:
        return content

    def encode_all(level: int) -> tuple[list[_Encoded | None], int]:
        """New images at *level* and the estimated size of the file."""
        with ThreadPoolExecutor(N_THREADS) as pool:
            encoded = list(pool.map(lambda image: _encode(image, level), images))
        saved = sum(len(image._data) - len(new.data)  # pylint: disable=protected-access
                    for image, new in zip(images, encoded) if new)
        return encoded, len(content) - saved

    # Invariant: `best` is the encoding at level `high`, the lowest level known
    # to meet the target (or the last level, if none does).
    low, high = 1, N_LEVELS
    best, estimate = encode_all(high)
    if estimate <= target_size:
        while low < high:
            middle = (low + high) // 2
            encoded, estimate = encode_all(middle)
            if estimate <= target_size:
                best, high = encoded, middle
            else:
                low = middle + 1

    originals = [(image, dict(image), image._data)  # pylint: disable=protected-access
                 for image in images]
    while True:
        for image, new in zip(images, best):
            if new:
                _set_stream(image, new.data, "/DCTDecode")
                image.update({NameObject("/Width"): NumberObject(new.width),
                              NameObject("/Height"): NumberObject(new.height),
                              NameObject("/BitsPerComponent"): NumberObject(8),
                              NameObject("/ColorSpace"): new.space})
        result = _to_bytes(writer)
        if len(result) <= target_size or high == N_LEVELS:
            return result
        # The estimate ignores changes in the image dictionaries, a few bytes
        # each. When that is enough to pass the target, go one level further.
        for image, entries, data in originals:
            image.clear()
            image.update(entries)
            image._data = data  # pylint: disable=protected-access
        high += 1
        best, _ = encode_all(high)


def reduce_part(writer: PdfWriter, path: PathLike, reduction: float,
                on_reduction: Callable[[SizeResult], None] | None = None) -> PdfReader:
    """Reduce the pages taken from one source file, before they are merged.

    Parameters
    ----------
    writer : pypdf.PdfWriter
        Pages kept from the file. Modified in place.
    path : str or os.PathLike
        Source file.
    reduction : float
        Share of the size to remove, in [0, 1). The reference is the smaller
        of the size of the file and the size of its kept pages written alone.
    on_reduction : callable, optional
        Called with the :class:`SizeResult` of the file.

    Returns
    -------
    pypdf.PdfReader
        The reduced pages, in the same order.

    Examples
    --------
    >>> reader = reduce_part(writer, "scan.pdf", 0.5)  # doctest: +SKIP
    """
    original = min(len(_to_bytes(writer)), os.path.getsize(path))
    target = math.floor(original * (1 - reduction))
    content = shrink(writer, target)
    result = SizeResult(str(path), original, target, len(content))
    if not result.reached:
        logger.warning("%s could only be reduced to %d bytes instead of %d",
                       path, result.size, target)
    if on_reduction:
        on_reduction(result)
    return PdfReader(io.BytesIO(content))


def write_limited(writer: PdfWriter, savingpath: PathLike, max_size: int | None,
                  on_reduction: Callable[[SizeResult], None] | None = None) -> None:
    """Write *writer* to *savingpath*, reduced to *max_size* if there is one.

    Parameters
    ----------
    writer : pypdf.PdfWriter
        PDF to write. Modified in place when it has to be reduced.
    savingpath : str or os.PathLike
        Output PDF. Created or overwritten; untouched when the limit cannot
        be reached.
    max_size : int, optional
        Largest size of the output in bytes. No limit when None.
    on_reduction : callable, optional
        Called with the :class:`SizeResult` of the output when *max_size* is
        given.

    Raises
    ------
    SizeLimitError
        If the output cannot be reduced to *max_size*.

    Examples
    --------
    >>> write_limited(writer, "out.pdf", 2_000_000)  # doctest: +SKIP
    """
    content = _to_bytes(writer)
    if max_size is not None:
        original = len(content)
        if original > max_size:
            content = shrink(writer, max_size)
        if len(content) > max_size:
            raise SizeLimitError(max_size, len(content))
        if on_reduction:
            on_reduction(SizeResult(str(savingpath), original, max_size, len(content)))
    with open(savingpath, "wb") as fh:
        fh.write(content)


# ── Reduction of one file ────────────────────────────────────────────────


def compress_pdf(path: PathLike, savingpath: PathLike, reduction: float = 0,
                 max_size: int | str | None = None) -> SizeResult:
    """Reduce the size of one PDF and write the result to *savingpath*.

    Parameters
    ----------
    path : str or os.PathLike
        Input PDF, or an image that :func:`~nupdf.core.read_pdf` converts.
    savingpath : str or os.PathLike
        Output PDF. Created or overwritten. It may be the input.
    reduction : float, default 0
        Share of the size to remove, in [0, 1): 0.6 asks for a file 60 %
        smaller. When it cannot be reached, the smallest version is written.
    max_size : int or str, optional
        Largest size of the output, in bytes or as read by
        :func:`parse_size` (``"5 MB"``). No limit when None. With both
        options, the stricter one applies.

    Returns
    -------
    SizeResult
        Original size, size asked for and size obtained.

    Raises
    ------
    SizeLimitError
        If the file cannot be reduced to *max_size*. Nothing is written.
    ValueError
        If *reduction* or *max_size* cannot be read, or *path* is neither a
        PDF nor an image.
    FileNotFoundError
        If *path* does not exist.

    Notes
    -----
    A file that already meets the target is copied unchanged. Bookmarks, links
    and forms are kept. A digital signature is no longer valid once the file
    is reduced.

    Examples
    --------
    >>> compress_pdf("scan.pdf", "small.pdf", reduction=0.5)  # doctest: +SKIP
    SizeResult(path='small.pdf', original_size=812345, target_size=406172, size=391020)
    """
    reduction = check_reduction(reduction)
    limit = parse_size(max_size)
    reader = read_pdf(path)
    reader.stream.seek(0)
    content = reader.stream.read()
    original = len(content)
    target = math.floor(original * (1 - reduction))
    if limit is not None:
        target = min(target, limit)
    if original > target:
        reduced = shrink(PdfWriter(clone_from=reader), target)
        # pypdf may write a text-only file larger than it was.
        content = min(content, reduced, key=len)
    if limit is not None and len(content) > limit:
        raise SizeLimitError(limit, len(content))
    with open(savingpath, "wb") as fh:
        fh.write(content)
    return SizeResult(str(savingpath), original, target, len(content))
