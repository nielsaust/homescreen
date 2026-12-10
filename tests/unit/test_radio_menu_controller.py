from __future__ import annotations

from queue import Queue
from types import SimpleNamespace
import unittest
import time
from unittest.mock import Mock

from app.controllers.radio_menu_controller import RadioMenuController
from app.ui.menu_button import MenuButton
from app.ui.screens.menu_screen import MenuScreen
from app.controllers.action_dispatcher import ActionDispatcher


class TestRadioMenuController(unittest.TestCase):
    def setUp(self):
        self.menu = Mock(button_after_ids={})
        self.radio = RadioMenuController(self.menu)
        self.radio.messages = Queue()

    def test_late_results_after_close_are_ignored(self):
        old_generation = self.radio.generation
        self.radio.close()
        self.radio.messages.put((old_generation, "stations", [{"uri": "old"}]))
        self.radio.apply_stations = Mock()
        self.radio.poll()
        self.radio.apply_stations.assert_not_called()

    def test_back_restores_music_page_and_destroys_dynamic_labels(self):
        parent_buttons = [{"button": MenuButton("music_back", "Terug", "back.png", "back")}]
        self.radio.parent = (parent_buttons, 2, ["music"], True)
        button = MenuButton("radio_station", "Station", "music.png", "radio_dynamic")
        button.label = Mock()
        self.radio.entries = [{"button": button}]
        self.radio.poll_job = "poll"
        self.radio.back()
        self.menu.frame.after_cancel.assert_called_with("poll")
        button.label.destroy.assert_called_once()
        self.menu.make_menu_buttons.assert_called_once_with(2, parent_buttons)
        self.assertEqual(self.menu.current_button_path, ["music"])
        self.assertTrue(self.menu.in_subpage)

    def test_menu_closes_only_after_play_command_succeeds(self):
        self.radio.messages.put((self.radio.generation, "error", "Niet bereikbaar"))
        self.radio.poll()
        self.menu.exit_menu.assert_not_called()
        self.radio.messages.put((self.radio.generation, "played", "Station"))
        self.radio.poll()
        self.menu.exit_menu.assert_called_once()

    def test_station_tap_runs_callback_and_swipe_does_not_play(self):
        menu = Mock()
        menu.edit_mode = False
        menu.in_subpage = True
        menu.main_app.settings = SimpleNamespace(gesture_min_movement=30, hold_time=1,
                                                 button_down_color_change_time=100)
        menu.button_color = {"down": "white"}
        button = MenuButton("radio", "Radio", "music.png", "radio_dynamic")
        button.label = Mock()
        callback = Mock()
        for movement in (0, 100):
            menu.button_click_time = time.time()
            menu.click_x = menu.click_y = 0
            MenuScreen.handle_button_release(menu, SimpleNamespace(x_root=movement, y_root=0),
                                             button, {"callback": callback})
        callback.assert_called_once_with()
        menu.main_app.touch_controller.handle_menu_button.assert_not_called()
        menu.main_app.interaction_service.handle.assert_called_once_with("left")

    def test_radio_action_opens_dynamic_menu(self):
        dispatcher = ActionDispatcher.__new__(ActionDispatcher)
        dispatcher.main_app = Mock()
        menu = Mock()
        dispatcher.main_app.display_controller.screen_objects = {"menu": menu}
        dispatcher._execute("music_radio", {"kind": "media", "op": "radio"})
        menu.radio.open.assert_called_once()
