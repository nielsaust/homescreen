from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image
import requests

from app.services.music_assistant_service import MusicAssistantError, MusicAssistantService
from app.ui.menu_config_loader import load_menu_config, get_action_specs


class TestMusicAssistantService(unittest.TestCase):
    def setUp(self):
        self.service = MusicAssistantService(SimpleNamespace(
            music_assistant_api_base_url="http://ma.example:8095/",
            music_assistant_api_token="test-token", music_assistant_player_id="speaker",
        ))

    @patch("app.services.music_assistant_service.requests.post")
    def test_http_command_auth_and_direct_result(self, post):
        post.return_value.json.return_value = [{"uri": "library://radio/1"}]
        self.assertEqual(self.service.command("music/radios/library_items"), [{"uri": "library://radio/1"}])
        args, kwargs = post.call_args
        self.assertEqual(args[0], "http://ma.example:8095/api")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")
        self.assertEqual(kwargs["json"]["command"], "music/radios/library_items")
        self.assertTrue(kwargs["timeout"])

    @patch("app.services.music_assistant_service.requests.post")
    def test_auth_and_connection_errors_are_safe_to_display(self, post):
        post.return_value.status_code = 401
        with self.assertRaisesRegex(MusicAssistantError, "token") as unauthorized:
            self.service.command("players/all")
        self.assertEqual(unauthorized.exception.feedback_kind, "setup")
        post.side_effect = requests.Timeout("secret URL or token")
        with self.assertRaises(MusicAssistantError) as caught:
            self.service.command("players/all")
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(caught.exception.feedback_kind, "connection")

    def test_radios_paginates_and_ignores_invalid_items(self):
        first = [{"uri": f"library://radio/{n}"} for n in range(100)]
        self.service.command = Mock(side_effect=[first, [{"uri": "library://radio/100"}, {}]])
        self.assertEqual(len(self.service.radios()), 101)
        self.assertEqual(self.service.command.call_args.kwargs["offset"], 100)

    def test_favorite_playlists_keep_filter_on_every_page(self):
        first = [{"uri": f"library://playlist/{n}", "favorite": True} for n in range(100)]
        self.service.command = Mock(side_effect=[first, [{"uri": "library://playlist/100"}]])
        self.assertEqual(len(self.service.favorite_playlists()), 101)
        for call in self.service.command.call_args_list:
            self.assertEqual(call.args[0], "music/playlists/library_items")
            self.assertIs(call.kwargs["favorite"], True)
        self.assertEqual(self.service.command.call_args.kwargs["offset"], 100)

    def test_playlist_uses_shared_playback_and_group_queue(self):
        self.service.command = Mock(side_effect=[{"queue_id": "group-leader"}, None])
        self.service.play_media("library://playlist/17")
        self.service.command.assert_called_with("player_queues/play_media", queue_id="group-leader",
                                                media="library://playlist/17", option="replace")

    def test_playlist_shuffle_is_sent_explicitly_for_both_on_and_off(self):
        for enabled in (True, False):
            with self.subTest(shuffle=enabled):
                self.service.command = Mock(side_effect=[{"queue_id": "group-leader"}, None])
                self.service.play_media("library://playlist/17", shuffle=enabled)
                self.service.command.assert_called_with(
                    "player_queues/play_media", queue_id="group-leader",
                    media="library://playlist/17", option="replace", shuffle=enabled,
                )

    def test_play_resolves_group_queue_and_replaces_it(self):
        self.service.command = Mock(side_effect=[{"queue_id": "group-leader"}, None])
        self.service.play_radio("library://radio/2")
        self.service.command.assert_any_call("player_queues/get_active_queue", player_id="speaker")
        self.service.command.assert_called_with("player_queues/play_media", queue_id="group-leader",
                                                media="library://radio/2", option="replace")

    def test_missing_player_or_queue_does_not_send_playback(self):
        self.service.command = Mock(return_value=None)
        with self.assertRaisesRegex(MusicAssistantError, "wachtrij"):
            self.service.play_radio("library://radio/2")
        self.assertEqual(self.service.command.call_count, 2)
        self.service.player_id = ""
        with self.assertRaisesRegex(MusicAssistantError, "speler"):
            self.service.play_radio("library://radio/2")
        self.assertEqual(self.service.command.call_count, 2)

    def test_external_source_uses_available_player_queue(self):
        self.service.command = Mock(side_effect=[None, [
            {"queue_id": "other-player", "available": True},
            {"queue_id": "speaker", "available": True, "active": False},
        ], None])
        self.service.play_radio("library://radio/2")
        self.service.command.assert_called_with("player_queues/play_media", queue_id="speaker",
                                                media="library://radio/2", option="replace")

    def test_external_source_does_not_play_on_unavailable_queue(self):
        self.service.command = Mock(side_effect=[None, [{"queue_id": "speaker", "available": False}]])
        with self.assertRaisesRegex(MusicAssistantError, "wachtrij"):
            self.service.play_radio("library://radio/2")
        self.assertEqual(self.service.command.call_count, 2)

    @patch("app.services.music_assistant_service.requests.get")
    def test_tile_artwork_keeps_original_edges_before_ui_scaling(self, get):
        source = Image.new("RGB", (256, 256), "red")
        source.paste("blue", (0, 0, 16, 256))
        data = BytesIO()
        source.save(data, "PNG")
        get.return_value.content = data.getvalue()
        image = self.service.thumbnail({"metadata": {"images": [
            {"type": "thumb", "proxy_id": "abc"},
        ]}}, (360, 300), cover=True)
        self.assertEqual(image.size, (256, 256))
        self.assertEqual(image.getpixel((0, 128)), (0, 0, 255, 255))

    @patch("app.services.music_assistant_service.requests.get")
    def test_logo_is_padded_to_menu_icon_dimensions(self, get):
        data = BytesIO()
        Image.new("RGB", (200, 100), "red").save(data, "PNG")
        get.return_value.content = data.getvalue()
        logo = self.service.thumbnail({"metadata": {"images": [
            {"type": "thumb", "proxy_id": "abc", "path": "logo.png"},
        ]}}, (96, 96))
        self.assertEqual(logo.size, (96, 96))
        self.assertEqual(logo.getpixel((48, 0))[3], 0)
        self.assertEqual(logo.getpixel((48, 48)), (255, 0, 0, 255))
        self.assertIn("/imageproxy/abc?fmt=png", get.call_args.args[0])
        self.assertIsNone(self.service.thumbnail({}, (96, 96)))

    @patch("app.ui.menu_config_loader._load_raw")
    def test_existing_personal_menu_gets_radio_once_with_action(self, load):
        music = {"id": "music", "screen": [{"id": "music_back"}]}
        load.return_value = {"menu_schema": [music]}
        self.assertEqual(load_menu_config()["menu_schema"][0]["screen"][1]["id"], "music_radio")
        load_menu_config()
        self.assertEqual(len(music["screen"]), 6)
        self.assertEqual(get_action_specs()["music_radio"], {"kind": "media", "op": "radio"})
        self.assertEqual(get_action_specs()["music_playlists"], {"kind": "media", "op": "playlists"})
