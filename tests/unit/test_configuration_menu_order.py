from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import configuration_wizard as wizard
from app.ui.menu_registry import _sort_entries_by_order


class TestConfigurationMenuOrder(unittest.TestCase):
    def test_overwriting_music_keeps_personalized_main_and_submenu_order(self):
        music = wizard._music_menu_item()
        music["order"] = 20
        music["hidden"] = True
        music["screen"].reverse()
        for index, child in enumerate(music["screen"]):
            child["order"] = index * 10
        music["screen"][0]["hidden"] = True
        schema = [{"id": "first", "order": 10}, music, {"id": "last", "order": 30}]
        before = copy.deepcopy(schema)
        with patch.object(wizard, "_prompt_bool", return_value=True):
            wizard._upsert_menu_item(schema, wizard._music_menu_item(), ask_overwrite=True)
        self.assertEqual(schema, before)
        ordered = _sort_entries_by_order(list(enumerate(schema)))
        self.assertEqual([e["id"] for e in ordered], ["first", "music", "last"])

    def test_legacy_menu_without_order_keeps_array_position(self):
        music = {"id": "music", "text": "Old label", "screen": []}
        schema = [{"id": "first"}, music, {"id": "last"}]
        wizard._upsert_menu_item(schema, wizard._music_menu_item(), ask_overwrite=False)
        self.assertNotIn("order", schema[1])
        self.assertEqual([e["id"] for e in _sort_entries_by_order(list(enumerate(schema)))],
                         ["first", "music", "last"])

    def test_music_configuration_leaves_weather_and_other_tiles_untouched(self):
        config = {"menu_schema": [
            {"id": "music", "order": 20, "text": "Muziek"},
            {"id": "weather_options", "order": 30, "screen": [{"id": "custom"}]},
            {"id": "personal", "order": 10},
        ]}
        untouched = copy.deepcopy(config["menu_schema"][1:])
        with patch.object(wizard, "_load_menu_config", return_value=config), \
             patch.object(wizard, "_save_menu_config") as save:
            wizard._apply_feature_menu_defaults({"enable_music": True, "enable_weather": True},
                                               ask_overwrite=False, feature="music")
        self.assertEqual(config["menu_schema"][1:], untouched)
        self.assertEqual(config["menu_schema"][0]["order"], 20)
        save.assert_called_once()

    def test_weather_configuration_does_not_remove_disabled_music(self):
        config = {"menu_schema": [{"id": "music", "order": 20, "screen": []}]}
        with patch.object(wizard, "_load_menu_config", return_value=config), \
             patch.object(wizard, "_save_menu_config"):
            wizard._apply_feature_menu_defaults({"enable_music": False, "enable_weather": True},
                                               ask_overwrite=False, feature="weather")
        self.assertEqual(config["menu_schema"][0], {"id": "music", "order": 20, "screen": []})

    def test_wizard_saves_exact_previous_menu_as_backup(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "menu.json"
            previous = '{"menu_schema": [{"id": "music", "order": 20}]}'
            path.write_text(previous)
            with patch.object(wizard, "MENU_PATH", path):
                wizard._save_menu_config({"menu_schema": []})
            backups = list(path.parent.glob("menu.*.json.backup"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(), previous)
            self.assertEqual(json.loads(path.read_text()), {"menu_schema": []})
