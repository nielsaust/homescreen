from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from app.ui.feedback_icons import FEEDBACK_ICONS
from app.ui.ui_render_service import UiRenderService

ROOT = Path(__file__).resolve().parents[2]


class TestActionFeedback(unittest.TestCase):
    def setUp(self):
        settings = SimpleNamespace(**json.loads((ROOT / "settings.json.example").read_text()))
        self.app = SimpleNamespace(settings=settings, root=Mock())
        self.render = UiRenderService(self.app)
        self.callbacks = []

        def after(timeout, callback):
            self.callbacks.append(callback)
            return f"timer-{len(self.callbacks)}"

        self.app.root.after.side_effect = after
        self.label_patch = patch("app.ui.ui_render_service.tk.Label", side_effect=lambda *a, **k: Mock())
        self.labels = self.label_patch.start()
        self.addCleanup(self.label_patch.stop)
        self.photo_patch = patch("app.ui.ui_render_service.ImageTk.PhotoImage")
        self.photo_patch.start()
        self.addCleanup(self.photo_patch.stop)

    def test_all_feedback_icons_exist_and_fit_existing_icon_format(self):
        for name in set(FEEDBACK_ICONS.values()):
            with self.subTest(icon=name), Image.open(ROOT / "images" / "buttons" / name) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, (96, 96))

    def test_diagnostic_details_never_become_center_label_text(self):
        self.render.show_action_feedback("error", detail="A long diagnostic that must stay in the log")
        self.assertNotIn("text", self.labels.call_args.kwargs)
        label = self.render.current_overlay_label
        self.assertEqual(label.place.call_args.kwargs["width"], 100)
        self.assertEqual(label.place.call_args.kwargs["height"], 100)

    def test_new_feedback_replaces_old_label_and_cancels_its_timer(self):
        old = self.render.show_action_feedback("empty")
        old_timeout = self.render._label_timeouts[old]
        current = self.render.show_action_feedback("play")
        self.app.root.after_cancel.assert_called_with(old_timeout)
        old.destroy.assert_called_once()
        self.assertEqual(self.render.action_labels, [current])
        # A callback already queued before cancellation cannot dismiss the new label.
        self.callbacks[0]()
        current.destroy.assert_not_called()
        self.assertIs(self.render.current_overlay_label, current)
        self.callbacks[1]()
        self.assertEqual(self.render.action_labels, [])
        self.assertIsNone(self.render.current_overlay_label)

    def test_busy_label_can_outlast_normal_feedback_timeout(self):
        busy = self.render.show_action_feedback("busy", timeout_ms=0)
        self.app.root.after.assert_not_called()
        self.assertEqual(self.render.action_labels, [busy])
        play = self.render.show_action_feedback("play")
        busy.destroy.assert_called_once()
        self.render.dismiss_action_label(busy)
        self.assertEqual(self.render.action_labels, [play])

    def test_disabled_feedback_does_not_create_icon_or_timer(self):
        self.app.settings.show_feedback_label_timeout = 0
        self.assertIsNone(self.render.show_action_feedback("busy", timeout_ms=0))
        self.labels.assert_not_called()
        self.app.root.after.assert_not_called()
