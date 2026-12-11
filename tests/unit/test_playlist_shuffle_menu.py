from __future__ import annotations

import copy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.controllers.action_dispatcher import ActionDispatcher
from app.ui.menu_config_loader import load_menu_config, playlist_shuffle_menu_item
from app.ui.menu_state_resolver import MenuStateResolver
from tools.configuration_wizard import _music_menu_item


class TestPlaylistShuffleMenu(unittest.TestCase):
    def test_toggle_is_added_once_inside_music_without_changing_main_order(self):
        config = {"menu_schema": [{"id": "first", "order": 10},
                                  {"id": "music", "order": 20, "screen": []},
                                  {"id": "last", "order": 30}]}
        before = copy.deepcopy(config)
        with patch("app.ui.menu_config_loader._load_raw", return_value=config):
            load_menu_config()
            load_menu_config()
        music = config["menu_schema"][1]
        self.assertEqual([(e["id"], e["order"]) for e in config["menu_schema"]],
                         [(e["id"], e["order"]) for e in before["menu_schema"]])
        self.assertEqual(sum(e["id"] == "music_playlist_shuffle" for e in music["screen"]), 1)
        self.assertTrue(any(e["id"] == "music_playlist_shuffle" for e in music["screen"]))

    def test_toggle_defaults_off_and_persists_both_directions(self):
        settings = SimpleNamespace(store_settings=True, save_settings=Mock())
        app = SimpleNamespace(settings=settings, publish_event=Mock())
        dispatcher = ActionDispatcher.__new__(ActionDispatcher)
        dispatcher.main_app = app
        entry = playlist_shuffle_menu_item()
        spec = {"button_id": entry["id"], **entry["state_spec"]}
        resolver = MenuStateResolver(app)
        self.assertFalse(resolver._resolve_spec(spec)["active"])
        for enabled in (True, False):
            dispatcher.dispatch_spec(entry["action"], entry["action_spec"], user_initiated=True)
            self.assertIs(settings.music_assistant_playlist_shuffle, enabled)
            self.assertIs(resolver._resolve_spec(spec)["active"], enabled)
        self.assertEqual(settings.save_settings.call_count, 2)
        self.assertEqual(app.publish_event.call_count, 2)

    def test_configuration_wizard_uses_same_toggle_contract(self):
        entry = next(e for e in _music_menu_item()["screen"] if e["id"] == "music_playlist_shuffle")
        self.assertEqual(entry["action_spec"], playlist_shuffle_menu_item()["action_spec"])
        self.assertEqual(entry["state_spec"], playlist_shuffle_menu_item()["state_spec"])
