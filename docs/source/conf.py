# Configuration file for the Sphinx documentation builder.
import os
import sys

sys.path.insert(0, os.path.abspath("../.."))

# -- Project information -----------------------------------------------------
project = "nuPDF"
copyright = "2025-2026, Luc T. Miaz"
author = "Luc T. Miaz"

# Read the version from the installed package metadata (RTD installs the package),
# so the docs never drift from pyproject.toml again.
try:
    from importlib.metadata import version as _pkg_version
    release = _pkg_version("nupdf")
except Exception:  # package not installed, e.g. building from a bare checkout
    release = "unknown"
version = release

# -- General configuration ---------------------------------------------------
extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "autoapi.extension",
    "myst_parser",               # Markdown pages (the changelog)
]

autoapi_dirs = ["../../nupdf"]
autoapi_type = "python"
autoapi_options = [
    "members",
    "undoc-members",
    "show-inheritance",
    "show-module-summary",
]

# PyQt5 is optional and may not be installed in the RTD environment
autodoc_mock_imports = ["PyQt5"]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

# -- Options for HTML output -------------------------------------------------
html_theme = "sphinx_rtd_theme"
