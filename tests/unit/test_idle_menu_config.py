from __future__ import annotations

import copy
import unittest
from unittest.mock import patch

from app.ui.menu_config_loader import load_menu_config, normalize_idle_screen_menu, _flatten_entries
from tools import configuration_wizard as wizard


class TestIdleMenuConfig(unittest.TestCase):
    def test_existing_idle_tile_keeps_layout_and_custom_controls(self):
        idle = {"id": "idle_screen_options", "text": "Idle screen", "order": 110,
                "image": "clock.png", "hidden": True, "screen": [
                    {"id": "idle_back", "action": "back"},
                    {"id": "time_format_cycle", "text": "Mijn tijdnotatie", "order": 30},
                ]}
        config = {"menu_schema": [idle, {"id": "weather_options", "order": 500, "screen": [
            {"id": "weather_back", "action": "back"},
            {"id": "time_format_cycle", "text": "Default tijdnotatie"},
            {"id": "weather_units_cycle", "order": 40},
        ]}, {"id": "other", "order": 120}]}
        with patch("app.ui.menu_config_loader._load_raw", return_value=config):
            result = load_menu_config()
        self.assertEqual([entry["id"] for entry in result["menu_schema"]], ["idle_screen_options", "other"])
        self.assertEqual((idle["order"], idle["image"], idle["hidden"]), (110, "clock.png", True))
        self.assertEqual([child["id"] for child in idle["screen"]],
                         ["idle_back", "time_format_cycle", "weather_units_cycle"])
        self.assertEqual(idle["screen"][1]["text"], "Mijn tijdnotatie")
        before = copy.deepcopy(result)
        normalize_idle_screen_menu(result)
        self.assertEqual(result, before)

    def test_existing_idle_inside_options_wins_over_new_top_level_tile(self):
        idle = {"id": "idle_screen_options", "order": 50, "screen": []}
        config = {"menu_schema": [{"id": "system_options", "screen": [idle]},
                                  {"id": "weather_options", "screen": []}]}
        normalize_idle_screen_menu(config)
        self.assertEqual(len(config["menu_schema"]), 1)
        self.assertIs(config["menu_schema"][0]["screen"][0], idle)

    def test_legacy_only_menu_is_renamed_without_reordering(self):
        config = {"menu_schema": [{"id": "first"},
                                  {"id": "weather_options", "order": 35, "screen": []}]}
        normalize_idle_screen_menu(config)
        self.assertEqual(config["menu_schema"], [{"id": "first"},
                         {"id": "idle_screen_options", "order": 35, "screen": []}])

    def test_weather_wizard_reuses_nested_idle_and_does_not_add_top_level_duplicate(self):
        idle = wizard._weather_menu_item()
        idle["order"] = 50
        config = {"menu_schema": [{"id": "system_options", "screen": [idle]}]}
        with patch.object(wizard, "_load_menu_config", return_value=config), \
             patch.object(wizard, "_save_menu_config"):
            wizard._apply_feature_menu_defaults({"enable_weather": True}, False, feature="weather")
        self.assertEqual(len(config["menu_schema"]), 1)
        self.assertEqual(idle["order"], 50)
        self.assertEqual(sum(e.get("id") == "idle_screen_options"
                             for e in _flatten_entries(config["menu_schema"])), 1)

    def test_idle_time_and_off_remain_configurable_with_weather_disabled(self):
        config = {"menu_schema": []}
        with patch.object(wizard, "_load_menu_config", return_value=config), \
             patch.object(wizard, "_save_menu_config"):
            wizard._apply_feature_menu_defaults({"enable_weather": False}, False, feature="weather")
        idle = config["menu_schema"][0]
        self.assertEqual(idle["id"], "idle_screen_options")
        self.assertTrue(any(child.get("id") == "show_on_idle_cycle" for child in idle["screen"]))
