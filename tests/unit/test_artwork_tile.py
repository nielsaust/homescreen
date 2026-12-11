from __future__ import annotations

import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from PIL import Image

from app.ui.widgets.artwork_tile import artwork_background, title_lines
from app.ui.screens.menu_screen import MenuScreen
from app.ui.menu_button import MenuButton


class TestArtworkTile(unittest.TestCase):
    def test_artwork_preserves_top_margin_and_pads_portrait_without_stretch(self):
        source = Image.new("RGB", (200, 400), "red")
        source.paste("blue", (0, 0, 200, 50))
        result = artwork_background(source, (360, 300))
        self.assertEqual(result.size, (360, 300))
        self.assertEqual(result.getpixel((180, 0)), (0, 0, 255, 255))
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 0, 255))
        self.assertLess(result.getpixel((180, 299))[0], 25)
        self.assertEqual(source.getpixel((100, 0)), (0, 0, 255))

    def test_square_cover_keeps_both_side_margins_in_rectangular_tile(self):
        source = Image.new("RGB", (256, 256), "red")
        source.paste("blue", (0, 0, 16, 256))
        source.paste("green", (240, 0, 256, 256))
        result = artwork_background(source, (360, 300))
        self.assertEqual(result.getpixel((32, 20))[:3], (0, 0, 255))
        self.assertEqual(result.getpixel((327, 20))[:3], (0, 128, 0))

    def test_long_title_and_unbroken_names_fit_two_lines(self):
        for text in ("500 Random tracks (from library)", "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 3):
            result = title_lines(text, lambda value: len(value) * 10, 160)
            self.assertLessEqual(len(result.splitlines()), 2)
            self.assertTrue(result.endswith("…"))
            self.assertTrue(all(len(line) * 10 <= 160 for line in result.splitlines()))
        self.assertEqual(title_lines("Air", len, 20), "Air")

    @patch("app.ui.screens.menu_screen.tkFont.Font")
    @patch("app.ui.widgets.artwork_tile.ArtworkTile")
    def test_artwork_entry_uses_single_widget_in_existing_menu(self, widget, font):
        screen = MenuScreen.__new__(MenuScreen)
        screen.frame = Mock()
        screen.main_app = SimpleNamespace(settings=SimpleNamespace(menu_item_font_size=28))
        button = MenuButton("album", "Album", "music.png", "music_library_dynamic")
        screen.create_buttons([{"button": button, "artwork_kind": "Album"}])
        self.assertIs(button.label, widget.return_value)
        widget.assert_called_once_with(screen.frame, "Album", "Album", screen.main_app.settings)
