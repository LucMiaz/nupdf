Usage
=====

Python API
----------

Reading a file
~~~~~~~~~~~~~~

:func:`nupdf.core.read_pdf` opens a PDF or converts a supported image format
(JPEG, PNG, GIF, RAW) to PDF on the fly.

.. code-block:: python

    from nupdf.core import read_pdf

    reader = read_pdf("document.pdf")
    print(f"Pages: {len(reader.pages)}")

    # Works with images too — saves document.pdf.pdf alongside the image
    reader = read_pdf("scan.jpg")

Rotating pages
~~~~~~~~~~~~~~

:func:`nupdf.core.rotate_pages` rotates all or a subset of pages.

.. code-block:: python

    from nupdf.core import rotate_pages

    # Rotate all pages 90° clockwise
    rotate_pages("input.pdf", "output.pdf", angle=90)

    # Rotate only pages 0 and 2 (0-indexed) by 180°
    rotate_pages("input.pdf", "output.pdf", pages=[0, 2], angle=180)

Merging files
~~~~~~~~~~~~~

:func:`nupdf.core.merge_pdfs` combines several PDF/image files.

.. code-block:: python

    from nupdf.core import merge_pdfs

    merge_pdfs(
        ["front.pdf", "back.pdf"],
        "merged.pdf",
        recto_verso=False,
        same_file=None,
        bookmark=True,
    )

Recto-verso interleaving
~~~~~~~~~~~~~~~~~~~~~~~~

If you have a duplex scanner that outputs fronts and backs in separate files:

.. code-block:: python

    merge_pdfs(
        ["fronts.pdf", "backs.pdf"],
        "interleaved.pdf",
        recto_verso=True,
        same_file=True,   # fronts and backs are separate files
        bookmark=False,
    )

If all pages are in a single file (fronts in the first half, backs in the
second):

.. code-block:: python

    merge_pdfs(
        ["both_sides.pdf"],
        "interleaved.pdf",
        recto_verso=True,
        same_file=None,
        bookmark=False,
    )

Options for each file
~~~~~~~~~~~~~~~~~~~~~

:func:`nupdf.assemble.assemble_pdf` (new in 1.3) merges files that each have
their own options: pages to keep and their order, rotation of all or some
pages, recto-verso interleaving, reversed order, the bookmark title, and a
blank page after a file that ends on an odd page.

.. code-block:: python

   from nupdf import FileOptions, assemble_pdf

   assemble_pdf(
       [
           ("report.pdf", FileOptions(pages="1-3, 7-end", bookmark="Report")),
           ("scan.pdf", FileOptions(interleave=True, rotate=180, rotate_pages="2-end")),
           ("photo.jpg", {"rotate": 90, "pad_to_even": True}),
           "annex.pdf",
       ],
       "out.pdf",
   )

Page specifications are 1-indexed: ``5``, ``1-3``, ``3-1`` (backwards),
``8-`` or ``8-end`` (to the last page), ``-3`` (from the first page),
separated by commas, semicolons or spaces. The steps of one file run in the
order: select, interleave, reverse, rotate, reduce, pad.

Reducing the size
~~~~~~~~~~~~~~~~~

The size of a PDF can be reduced by compressing its images (new in 1.4). There
are two options, which can be combined:

+----------------+----------------------+---------------------------------------------+
| Option         | Applies to           | Value                                       |
+================+======================+=============================================+
| ``reduction``  | each merged file     | Share of the size to remove, in [0, 1).     |
|                |                      | ``0.6`` asks for 60 % less, ``0`` (default) |
|                |                      | leaves the file unchanged.                  |
+----------------+----------------------+---------------------------------------------+
| ``max_size``   | the merged PDF       | Bytes, or a text such as ``"5 MB"``,        |
|                |                      | ``"800 kB"`` or ``"2 MiB"``. ``None``       |
|                |                      | (default) sets no limit.                    |
+----------------+----------------------+---------------------------------------------+

.. code-block:: python

   from nupdf import assemble_pdf, compress_pdf, merge_pdfs

   # A reduction for one file only
   assemble_pdf([("scan.pdf", {"reduction": 0.6}), "report.pdf"], "out.pdf")

   # A maximum size for the merged PDF
   assemble_pdf(["scan.pdf", "report.pdf"], "out.pdf", max_size="5 MB")

   # merge_pdfs takes one reduction for all files, or one per file
   merge_pdfs(["scan.pdf", "report.pdf"], "out.pdf", reduction=[0.6, 0], max_size="5 MB")

   # One file, without merging; bookmarks, links and forms are kept
   compress_pdf("scan.pdf", "small.pdf", reduction=0.5)

With both options, each file is reduced first. The merged PDF is then
compressed further if it is still larger than ``max_size``.

**Reference size.** The reduction of a file refers to its kept pages written
alone as a PDF, or to the size of the file on disk if that is smaller. If two
pages of a long scan are kept, a reduction of 0.5 thus halves the size of these
two pages.

**What is compressed.** Images are encoded as JPEG in 20 levels, from quality
90 and at most 4000 pixels on the long side to quality 30 and 1000 pixels
(about 85 dpi on an A4 page). The first level that meets the requested size is
used, so that images lose no more quality than needed. An image is replaced
only when its new version is smaller. Text, fonts and drawings keep their
quality. Black and white (1-bit) images, transparency masks and images smaller
than 4 kB are left as they are. A PDF without large images can therefore hardly
be reduced.

**When the size cannot be reached.** If a ``reduction`` cannot be reached, the
smallest version of the file is used and a warning is logged. If ``max_size``
cannot be reached, :class:`~nupdf.compress.SizeLimitError` is raised and no file
is written. The exception gives the smallest size that can be reached, and the
same call with this size succeeds:

.. code-block:: python

   from nupdf import SizeLimitError

   try:
       assemble_pdf(files, "out.pdf", max_size="1 MB")
   except SizeLimitError as error:
       assemble_pdf(files, "out.pdf", max_size=error.smallest_size)

**Sizes obtained.** ``on_reduction`` is called with a
:class:`~nupdf.compress.SizeResult` for each file that has a reduction, then for
the merged PDF if ``max_size`` is given:

.. code-block:: python

   def show(result):
       print(result.path, result.original_size, "->", result.size, result.reached)

   assemble_pdf([("scan.pdf", {"reduction": 0.6})], "out.pdf", on_reduction=show)

The compression takes up to about one second per A4 page scanned at 300 dpi.
A digital signature is no longer valid once a file is reduced.

Page-range syntax (GUI)
-----------------------

When entering pages in the GUI input field, use the following syntax:

+-------------------+-------------------------------+
| Input             | Pages selected (1-indexed)    |
+===================+===============================+
| ``3``             | Page 3                        |
+-------------------+-------------------------------+
| ``1-4``           | Pages 1, 2, 3, 4              |
+-------------------+-------------------------------+
| ``1-3;5``         | Pages 1, 2, 3, 5              |
+-------------------+-------------------------------+
| ``2;4-6;9``       | Pages 2, 4, 5, 6, 9           |
+-------------------+-------------------------------+
| *(empty)*         | All pages                     |
+-------------------+-------------------------------+

Supported input formats
-----------------------

+---------------------+------------------------------------------+
| Extension(s)        | Notes                                    |
+=====================+==========================================+
| ``.pdf``            | Native; no conversion needed             |
+---------------------+------------------------------------------+
| ``.jpg`` / ``.jpeg``| Converted to PDF via Pillow              |
+---------------------+------------------------------------------+
| ``.png``            | Converted to PDF via Pillow              |
+---------------------+------------------------------------------+
| ``.gif``            | Converted to PDF via Pillow              |
+---------------------+------------------------------------------+
| ``.raw``            | Converted to PDF via Pillow              |
+---------------------+------------------------------------------+

Desktop GUI
-----------

Install the ``gui`` extra, then launch the interface with the ``nupdf`` command
(or ``python -m nupdf.gui``):

.. code-block:: bash

    pip install "nupdf[gui]"
    nupdf

The window has five sections, worked through from top to bottom, and a
**▶ Start** button that runs the operation. Every control has a tooltip, every
option has an **ℹ** button with a longer explanation, and **❓ How to use** opens
a quick-start guide.

+-----------------------------------------+-----------------------------------------------------+
| Control                                 | Description                                         |
+=========================================+=====================================================+
| **1 · Input Files**                                                                           |
+-----------------------------------------+-----------------------------------------------------+
| Add Files…                              | Open a multi-file dialog                            |
+-----------------------------------------+-----------------------------------------------------+
| Add Folder…                             | Recursively add all supported files in a folder     |
+-----------------------------------------+-----------------------------------------------------+
| File list                               | Drop files here from the file manager; drag rows    |
|                                         | to reorder. Duplicates are ignored.                 |
+-----------------------------------------+-----------------------------------------------------+
| ▲ Up / ▼ Down                           | Move the selected file in the processing order      |
+-----------------------------------------+-----------------------------------------------------+
| ✕ Remove / Clear All                    | Remove the selected files / all files               |
+-----------------------------------------+-----------------------------------------------------+
| **2 · Options**                                                                               |
+-----------------------------------------+-----------------------------------------------------+
| Merge all files into a single PDF       | Combine all listed files into one PDF               |
+-----------------------------------------+-----------------------------------------------------+
| PDF Bookmarks                           | Add an outline entry named after each source file   |
+-----------------------------------------+-----------------------------------------------------+
| Recto-verso interleaving                | Interleave front and back pages of duplex scans     |
+-----------------------------------------+-----------------------------------------------------+
| Fronts and backs in separate files      | Fronts and backs come from two files                |
+-----------------------------------------+-----------------------------------------------------+
| **3 · Rotation** (optional)                                                                   |
+-----------------------------------------+-----------------------------------------------------+
| Angle                                   | Clockwise degrees (90, 180, 270); 0 skips rotation  |
+-----------------------------------------+-----------------------------------------------------+
| Pages                                   | Page-range string (see above); empty = all pages    |
+-----------------------------------------+-----------------------------------------------------+
| **4 · File size** (optional)                                                                  |
+-----------------------------------------+-----------------------------------------------------+
| Reduce by                               | Reduction in percent, applied to the selected files |
|                                         | or to all files; shown next to the file names       |
+-----------------------------------------+-----------------------------------------------------+
| Max size                                | Largest size of the output in MB; 0 = no limit      |
+-----------------------------------------+-----------------------------------------------------+
| **5 · Output**                                                                                |
+-----------------------------------------+-----------------------------------------------------+
| Choose output file…                     | Choose where to write the output PDF                |
+-----------------------------------------+-----------------------------------------------------+
