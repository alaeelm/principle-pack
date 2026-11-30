"""Reading slide-deck standards."""
from .figures import interpret_figure, render_figure_images, render_page_png
from .reader import DeckError, read_deck

__all__ = ["read_deck", "render_figure_images", "render_page_png", "interpret_figure", "DeckError"]
