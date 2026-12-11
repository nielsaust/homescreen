from __future__ import annotations

from queue import Queue
from types import SimpleNamespace
import unittest
import time
import tkinter as tk
from unittest.mock import Mock, patch

from app.controllers.music_library_menu_controller import MusicLibraryMenuController
from app.ui.menu_button import MenuButton
from app.ui.screens.menu_screen import MenuScreen
from app.controllers.action_dispatcher import ActionDispatcher
from app.services.music_assistant_service import MusicAssistantError


class TestRadioMenuController(unittest.TestCase):
    def setUp(self):
        self.menu = Mock(button_after_ids={}, num_active_buttons=4, current_menu_page=1)
        self.radio = MusicLibraryMenuController(self.menu)
        self.radio.messages = Queue()
        self.menu.main_app.settings = SimpleNamespace()

    def test_late_results_after_close_are_ignored(self):
        old_generation = self.radio.generation
        self.radio.close()
        self.radio.messages.put((old_generation, "items", [{"uri": "old"}]))
        self.radio.apply_items = Mock()
        self.radio.poll()
        self.radio.apply_items.assert_not_called()

    def test_back_restores_music_page_and_destroys_dynamic_labels(self):
        parent_buttons = [{"button": MenuButton("music_back", "Terug", "back.png", "back")}]
        self.radio.parent = (parent_buttons, 2, ["music"], True)
        button = MenuButton("radio_station", "Station", "music.png", "radio_dynamic")
        button.label = Mock()
        label = button.label
        self.radio.entries = [{"button": button}]
        self.radio.poll_job = "poll"
        self.radio.back()
        self.menu.frame.after_cancel.assert_called_with("poll")
        label.destroy.assert_called_once()
        self.assertIsNone(button.label)
        self.menu.make_menu_buttons.assert_called_once_with(2, parent_buttons)
        self.assertEqual(self.menu.current_button_path, ["music"])
        self.assertTrue(self.menu.in_subpage)

    def test_menu_closes_only_after_play_command_succeeds(self):
        self.radio.messages.put((self.radio.generation, "error", ("connection", "Niet bereikbaar")))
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
        menu.music_library.open.assert_called_once_with("radio")

    def test_playlist_action_opens_shared_menu(self):
        dispatcher = ActionDispatcher.__new__(ActionDispatcher)
        dispatcher.main_app = Mock()
        menu = Mock()
        dispatcher.main_app.display_controller.screen_objects = {"menu": menu}
        dispatcher._execute("music_playlists", {"kind": "media", "op": "playlists"})
        menu.music_library.open.assert_called_once_with("playlists")

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    @patch("app.controllers.music_library_menu_controller.MusicAssistantService")
    def test_playlists_open_fetches_favorites_and_refresh_keeps_collection(self, service_class, thread):
        self.menu.current_buttons_ref = []
        self.menu.current_menu_page = 2
        self.menu.current_button_path = ["music"]
        self.menu.in_subpage = True

        def create_buttons(entries):
            for entry in entries:
                entry["button"].label = Mock()
                entry["button"].label.image.width.return_value = 96
                entry["button"].label.image.height.return_value = 96

        self.menu.create_buttons.side_effect = create_buttons
        self.radio.open("playlists")
        self.assertEqual(self.menu.current_button_path, ["music", "music_playlists"])
        self.assertEqual(thread.call_args.kwargs["args"][-1], service_class.return_value.favorite_playlists)
        self.assertEqual(self.radio.icon_size, (96, 96))
        self.radio.loading = False
        parent = self.radio.parent
        entries = list(self.radio.entries)
        thread.reset_mock()
        self.radio.refresh()
        self.assertIs(self.radio.parent, parent)
        self.assertEqual(self.menu.current_button_path, ["music", "music_playlists"])
        self.assertEqual(self.radio.entries, entries)
        for entry in entries:
            entry["button"].label.destroy.assert_not_called()
        self.assertEqual(thread.call_args.kwargs["args"][-1], service_class.return_value.favorite_playlists)

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_playlist_tap_plays_playlist_uri_and_waits_for_response(self, thread):
        self.radio.service = Mock()
        self.radio.item_name = "Playlist"
        self.radio.collection = "playlists"
        self.radio.play({"name": "Roadtrip", "uri": "library://playlist/7"})
        self.menu.main_app.display_controller.show_action_feedback.assert_called_with("busy", detail=None, timeout_ms=0)
        self.menu.exit_menu.assert_not_called()
        thread.call_args.kwargs["target"]()
        self.radio.service.play_media.assert_called_once_with("library://playlist/7", shuffle=False)
        self.assertEqual(self.radio.messages.get_nowait(), (self.radio.generation, "played", "Roadtrip"))

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_playlist_shuffle_uses_value_at_tap_and_does_not_change_radio(self, thread):
        self.radio.service = Mock()
        self.radio.item_name = "Playlist"
        self.radio.collection = "playlists"
        self.menu.main_app.settings.music_assistant_playlist_shuffle = True
        self.radio.play({"name": "Roadtrip", "uri": "library://playlist/7"})
        # A later toggle must not change an action that has already started.
        self.menu.main_app.settings.music_assistant_playlist_shuffle = False
        thread.call_args.kwargs["target"]()
        self.radio.service.play_media.assert_called_once_with("library://playlist/7", shuffle=True)
        self.radio.playing_request = False
        self.radio.service.reset_mock()
        self.radio.collection = "radio"
        self.menu.main_app.settings.music_assistant_playlist_shuffle = True
        self.radio.play({"name": "Radio", "uri": "library://radio/1"})
        thread.call_args.kwargs["target"]()
        self.radio.service.play_media.assert_called_once_with("library://radio/1")

    def test_leaving_music_menu_dismisses_owned_busy_label(self):
        display = self.menu.main_app.display_controller
        self.radio.feedback("busy")
        busy = display.show_action_feedback.return_value
        self.radio.close()
        display.dismiss_action_label.assert_called_once_with(busy)
        self.assertIsNone(self.radio.busy_label)

    def test_success_icon_is_not_dismissed_when_menu_closes(self):
        display = self.menu.main_app.display_controller
        self.radio.feedback("busy")
        self.radio.feedback("play")
        self.radio.close()
        display.dismiss_action_label.assert_not_called()
        display.show_action_feedback.assert_called_with("play", detail=None, timeout_ms=None)

    def test_empty_collection_uses_info_icon_instead_of_text_label(self):
        self.radio.collection = "playlists"
        self.radio.apply_items([])
        self.menu.main_app.display_controller.show_action_feedback.assert_called_once_with(
            "empty", detail="Geen favoriete playlists in de Music Assistant-bibliotheek.", timeout_ms=None,
        )

    def test_close_cancels_click_timer_on_its_own_widget_with_real_tcl(self):
        # A real Tcl interpreter reproduces the Python 3.12 command ownership
        # error from the log without requiring a window/display server.
        interpreter = tk.Tcl()

        class Widget(tk.Misc):
            def __init__(self):
                self.tk = interpreter.tk
                self._tclCommands = []

        self.menu.frame = Widget()
        self.radio.poll_job = self.menu.frame.after(10000, lambda: None)
        button = MenuButton("refresh", "Vernieuwen", "music.png", "music_library_dynamic")
        label = button.label = Widget()
        self.menu.button_after_ids[button] = label.after(10000, lambda: None)
        self.radio.entries = [{"button": button}]
        self.radio.close()
        self.assertIsNone(label._tclCommands)
        self.assertFalse(interpreter.tk.call("after", "info"))
        self.assertEqual(self.menu.button_after_ids, {})
        self.radio.close()  # A second cleanup cannot delete the commands again.

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_refresh_replaces_items_in_place_and_fetches_same_collection(self, thread):
        for collection in ("radio", "playlists"):
            with self.subTest(collection=collection):
                self.setUp()
                self.radio.collection = collection
                self.radio.item_name = "Radio" if collection == "radio" else "Playlist"
                self.radio.service = Mock()
                self.radio.service.radios.return_value = [{"uri": "library://radio/2", "name": "New radio"}]
                self.radio.service.favorite_playlists.return_value = [{"uri": "library://playlist/7", "name": "New playlist"}]
                self.radio.service.thumbnail.return_value = None
                self.radio.parent = ([], 2, ["music"], True)
                self.radio.icon_size = (96, 96)
                controls = [self.radio.entry("back", "Terug", "back.png", self.radio.back),
                            self.radio.entry("refresh", "Vernieuwen", "music.png", self.radio.refresh)]
                old_item = self.radio.entry("old", "Old", "music.png", Mock())
                old_label = old_item["button"].label = Mock()
                for entry in controls:
                    entry["button"].label = Mock()
                self.radio.entries = controls + [old_item]
                self.menu.current_menu_page = 2
                self.radio.refresh()
                self.assertEqual(self.radio.entries, controls + [old_item])
                self.assertTrue(self.radio.loading)
                thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
                with patch("app.controllers.music_library_menu_controller.ImageTk.PhotoImage"):
                    self.radio.poll()
                self.assertEqual(self.radio.entries[:2], controls)
                self.assertEqual(len(self.radio.entries), 3)
                self.assertEqual(self.radio.entries[2]["button"].text,
                                 "New radio" if collection == "radio" else "New playlist")
                old_label.destroy.assert_called_once()
                for entry in controls:
                    entry["button"].label.destroy.assert_not_called()
                self.menu.make_menu_buttons.assert_called_with(1, buttons=self.radio.entries)
                self.radio.service.play_media.assert_not_called()

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_refresh_failure_keeps_old_items_and_allows_retry(self, thread):
        self.radio.collection = "radio"
        self.radio.parent = ([], 1, ["music"], True)
        self.radio.service = Mock()
        self.radio.service.radios.side_effect = MusicAssistantError("Offline", "connection")
        old_entries = [self.radio.entry("old", "Old", "music.png", Mock())]
        self.radio.entries = old_entries
        self.radio.refresh()
        generation = self.radio.generation
        self.radio.refresh()  # Ignore repeated taps while this request is pending.
        self.assertEqual(self.radio.generation, generation)
        self.assertEqual(thread.call_count, 1)
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.radio.poll()
        self.assertIs(self.radio.entries, old_entries)
        self.assertFalse(self.radio.loading)
        self.menu.main_app.display_controller.show_action_feedback.assert_called_with(
            "connection", detail="Offline", timeout_ms=None,
        )
        self.radio.refresh()
        self.assertGreater(self.radio.generation, generation)
        self.assertEqual(thread.call_count, 2)

    def test_stale_poll_does_not_replace_new_polls_timer(self):
        generation = self.radio.generation
        self.radio.close()
        self.radio.poll_job = "new poll"
        self.radio.poll(generation)
        self.assertEqual(self.radio.poll_job, "new poll")
        self.menu.frame.after.assert_not_called()

    def test_partial_widget_cleanup_does_not_break_back_navigation(self):
        parent_buttons = [{"button": MenuButton("music", "Muziek", "music.png", "open_page")}]
        self.radio.parent = (parent_buttons, 1, ["music"], True)
        bad = self.radio.entry("bad", "Old", "music.png", Mock())
        bad["button"].label = Mock()
        bad["button"].label.destroy.side_effect = tk.TclError("can't delete Tcl command")
        good = self.radio.entry("good", "Old", "music.png", Mock())
        good_label = good["button"].label = Mock()
        self.radio.entries = [bad, good]
        with self.assertLogs("app.controllers.music_library_menu_controller", level="WARNING"):
            self.radio.back()
        good_label.destroy.assert_called_once()
        self.assertEqual(self.radio.entries, [])
        self.assertIsNone(self.radio.parent)
        self.menu.make_menu_buttons.assert_called_once_with(1, parent_buttons)
        self.radio.close()

    @patch("app.controllers.music_library_menu_controller.threading.Thread")
    def test_refresh_during_render_does_not_start_second_poll_loop(self, thread):
        self.radio.parent = ([], 1, ["music"], True)
        self.radio.collection = "radio"
        self.radio.service = Mock()
        self.radio.messages.put((self.radio.generation, "items", []))
        self.radio.apply_items = Mock(side_effect=lambda items: self.radio.refresh())
        self.radio.poll()
        self.menu.frame.after.assert_called_once()
        thread.assert_called_once()
