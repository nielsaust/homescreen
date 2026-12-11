from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from queue import Queue

from app.controllers.music_library_menu_controller import MusicLibraryMenuController
from app.services.music_assistant_service import MusicAssistantService


class TestArtistAlbumMenu(unittest.TestCase):
    def test_favorite_filters_and_artist_album_provider(self):
        service = MusicAssistantService(SimpleNamespace())
        service.command = Mock(return_value=[])
        service.favorite_artists()
        service.command.assert_called_with("music/artists/library_items", limit=100, offset=0,
                                           order_by="name", favorite=True)
        service.favorite_albums()
        service.command.assert_called_with("music/albums/library_items", limit=100, offset=0,
                                           order_by="name", favorite=True)
        service.artist_albums({"item_id": "5", "provider": "library"})
        service.command.assert_called_with("music/artists/artist_albums", item_id="5",
                                           provider_instance_id_or_domain="library", in_library_only=False)

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_artist_navigation_play_all_shuffle_and_back(self, thread):
        menu = Mock(current_menu_page=2, current_button_path=["music", "music_artists"],
                    button_after_ids={}, num_active_buttons=4)
        menu.main_app.settings = SimpleNamespace(music_assistant_playlist_shuffle=True)
        controller = MusicLibraryMenuController(menu)
        controller.collection, controller.item_name = "artists", "Artiest"
        controller.service = Mock()
        controller.parent = ([], 1, ["music"], True)
        controller.icon_size = (96, 96)
        old_entries = [controller.entry("artist", "Artist", "music.png", Mock())]
        controller.entries = old_entries
        artist = {"uri": "library://artist/5", "item_id": "5", "provider": "library", "name": "Artist"}
        controller.activate(artist)
        self.assertEqual(controller.collection, "artist_albums")
        self.assertEqual(controller.entries[2]["button"].text, "Speel alles")
        controller.loading = False
        controller.artist_album_items = [{"uri": "library://album/1"}, {"uri": "library://album/2"}]
        controller.entries[2]["callback"]()
        thread.call_args.kwargs["target"]()
        controller.service.play_media.assert_called_with(["library://album/1", "library://album/2"], shuffle=True)
        controller.playing_request = False
        controller.back()
        self.assertIs(controller.entries, old_entries)
        self.assertEqual(menu.current_button_path, ["music", "music_artists"])
        menu.make_menu_buttons.assert_called_with(2, old_entries)

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_album_start_uses_shuffle_off_explicitly(self, thread):
        menu = Mock(button_after_ids={})
        menu.main_app.settings = SimpleNamespace(music_assistant_playlist_shuffle=False)
        controller = MusicLibraryMenuController(menu)
        controller.collection, controller.item_name = "albums", "Album"
        controller.messages, controller.service = Queue(), Mock()
        controller.activate({"uri": "library://album/1", "name": "Album"})
        thread.call_args.kwargs["target"]()
        controller.service.play_media.assert_called_once_with("library://album/1", shuffle=False)
