"""The book's Sphinx settings (P1-11). How to build it: index.md.

LEDGER Decision-by-build 126: Sphinx, MyST-NB and the book theme, without Jupyter Book's wrapper.
"""

project = "UCGLE-F1"
author = "UCGLE-F1 authors"
html_title = "UCGLE-F1: the engine's results and their limits"

extensions = ["myst_nb"]
exclude_patterns = ["_build", "**/.ipynb_checkpoints", "tests"]
myst_enable_extensions = ["dollarmath"]

# Every cell runs in every build, and one that raises stops it.
nb_execution_mode = "force"
nb_execution_raise_on_error = True
nb_execution_show_tb = True
nb_execution_timeout = 3600
nb_merge_streams = True

html_theme = "sphinx_book_theme"
html_theme_options = {"use_download_button": False}
# The release mkdocs.yml uses. Never a moving tag (Gate 1 round 3B).
mathjax_path = "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-mml-chtml.js"
