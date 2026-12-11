from __future__ import annotations

import logging
import math
from queue import Empty, Queue
import threading
import tkinter as tk

from PIL import ImageTk

from app.services.music_assistant_service import MusicAssistantError, MusicAssistantService
from app.ui.menu_button import MenuButton

logger = logging.getLogger(__name__)


class MusicLibraryMenuController:
    """Loads MA data in workers; only the Tk polling callback touches widgets."""

    def __init__(self, menu):
        self.menu = menu
        self.generation = 0
        self.entries = []
        self.poll_job = None
        self.playing_request = False
        self.parent = None
        self.busy_label = None
        self.loading = False

    def feedback(self, kind, detail=None):
        label = self.menu.main_app.display_controller.show_action_feedback(
            kind, detail=detail, timeout_ms=0 if kind == "busy" else None,
        )
        self.busy_label = label if kind == "busy" else None

    def clear_busy_feedback(self):
        if self.busy_label is not None:
            self.menu.main_app.display_controller.dismiss_action_label(self.busy_label)
            self.busy_label = None

    def open(self, collection="radio"):
        if collection not in {"radio", "playlists"}:
            raise ValueError(f"Unsupported music collection: {collection}")
        service = MusicAssistantService(self.menu.main_app.settings)
        try:
            service.validate()
        except MusicAssistantError as exc:
            self.feedback(exc.feedback_kind, str(exc))
            return
        self.close()
        self.collection = collection
        self.item_name = "Playlist" if collection == "playlists" else "Radio"
        self.menu_id = "music_playlists" if collection == "playlists" else "music_radio"
        self.service = service
        self.parent = (self.menu.current_buttons_ref, self.menu.current_menu_page,
                       list(self.menu.current_button_path), self.menu.in_subpage)
        generation = self.generation
        self.menu.remove_current_menu()
        self.entries = [self.entry(f"{self.collection}_back", "Terug", "back.png", self.back),
                        self.entry(f"{self.collection}_refresh", "Vernieuwen", "music.png", self.refresh)]
        self.menu.create_buttons(self.entries)
        self.menu.in_subpage = True
        self.menu.current_button_path = self.menu.current_button_path + [self.menu_id]
        self.loading = True
        self.menu.make_menu_buttons(buttons=self.entries)
        if generation != self.generation:
            return
        self.icon_size = self.entries[1]["button"].label.image.width(), self.entries[1]["button"].label.image.height()
        self._start_loading()

    @staticmethod
    def entry(identifier, text, image, callback):
        return {"button": MenuButton(identifier, text, image, "music_library_dynamic"),
                "screen": [], "callback": callback}

    def refresh(self):
        if self.parent is None or self.loading or self.playing_request:
            return
        self.menu.close_timeout()
        self._start_loading()

    def _start_loading(self):
        self.generation += 1
        generation = self.generation
        self._cancel_poll()
        self.loading = True
        self.messages = Queue()
        self.feedback("busy")
        self.poll_job = self.menu.frame.after(50, lambda: self.poll(generation))
        service = self.service
        fetch_items = service.favorite_playlists if self.collection == "playlists" else service.radios
        threading.Thread(target=self.load, args=(generation, self.messages, service, fetch_items), daemon=True).start()

    def _cancel_poll(self):
        job, self.poll_job = self.poll_job, None
        if job is not None:
            try:
                self.menu.frame.after_cancel(job)
            except tk.TclError:
                logger.debug("Music list poll was already removed")

    def load(self, generation, messages, service, fetch_items):
        try:
            items = fetch_items()
            messages.put((generation, "items", items))
            for index, item in enumerate(items):
                if generation != self.generation:
                    return
                try:
                    image = service.thumbnail(item, self.icon_size)
                    if image is not None:
                        messages.put((generation, "image", (index, image)))
                except Exception:
                    # A broken cover must not prevent browsing or playback.
                    logger.debug("Music thumbnail unavailable for item %s", index)
        except MusicAssistantError as exc:
            messages.put((generation, "error", (exc.feedback_kind, str(exc))))

    def poll(self, expected_generation=None):
        generation = self.generation if expected_generation is None else expected_generation
        if generation != self.generation:
            return
        self.poll_job = None
        messages = self.messages
        for _ in range(20):
            try:
                message_generation, kind, value = messages.get_nowait()
            except Empty:
                break
            if message_generation != self.generation:
                continue
            if kind == "items":
                self.apply_items(value)
            elif kind == "image":
                index, image = value
                label = self.entries[index + 2]["button"].label
                label.image = ImageTk.PhotoImage(image)
                label.configure(image=label.image)
            elif kind == "error":
                self.loading = False
                self.playing_request = False
                self.feedback(*value)
            elif kind == "played":
                self.feedback("play")
                self.menu.exit_menu()
                return
            # Menu rendering can flush Tk events. Refresh/Back may have run
            # inside that flush; an older poll must not restart its timer.
            if generation != self.generation:
                return
        self.poll_job = self.menu.frame.after(50, lambda: self.poll(generation))

    def apply_items(self, items):
        generation = self.generation
        new_entries = [self.entry(f"{self.collection}_item_{index}", item.get("name") or self.item_name, "music.png",
                                  lambda item=item: self.play(item))
                       for index, item in enumerate(items)]
        self.menu.create_buttons(new_entries)
        self.menu.remove_current_menu()
        controls, old_items = self.entries[:2], self.entries[2:]
        self.entries = controls + new_entries
        self._dispose_entries(old_items)
        self.loading = False
        self.clear_busy_feedback()
        max_page = max(1, math.ceil(len(self.entries) / self.menu.num_active_buttons))
        page = min(self.menu.current_menu_page, max_page)
        self.menu.make_menu_buttons(page, buttons=self.entries)
        if generation != self.generation:
            return
        if not items:
            self.feedback("empty", "Geen favoriete playlists in de Music Assistant-bibliotheek."
                          if self.collection == "playlists" else "Geen radiostations in de Music Assistant-bibliotheek.")

    def play(self, item):
        if self.loading or self.playing_request:
            return
        self.playing_request = True
        name = item.get("name") or self.item_name
        self.feedback("busy")
        generation, messages, service = self.generation, self.messages, self.service
        playback_options = {}
        if self.collection == "playlists":
            playback_options["shuffle"] = bool(
                getattr(self.menu.main_app.settings, "music_assistant_playlist_shuffle", False)
            )

        def worker():
            try:
                service.play_media(item["uri"], **playback_options)
                messages.put((generation, "played", name))
            except MusicAssistantError as exc:
                messages.put((generation, "error", (exc.feedback_kind, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    def back(self):
        parent = self.parent
        self.menu.remove_current_menu()
        self.close()
        if parent is not None:
            buttons, page, path, in_subpage = parent
            self.menu.current_button_path = path
            self.menu.in_subpage = in_subpage
            self.menu.make_menu_buttons(page, buttons)
            self.menu.update_buttons()

    def close(self):
        self.generation += 1
        # Detach state before disposing widgets so cleanup is idempotent even
        # if a Tcl callback has already been deleted by another event.
        entries, self.entries = self.entries, []
        self.parent = None
        self.loading = False
        self.playing_request = False
        self.clear_busy_feedback()
        self._cancel_poll()
        self._dispose_entries(entries)

    def _dispose_entries(self, entries):
        for entry in entries:
            button = entry["button"]
            label, button.label = button.label, None
            job = self.menu.button_after_ids.pop(button, None)
            if label is None:
                continue
            if job is not None:
                # The click-colour timer was registered with label.after().
                # Cancelling it through frame deletes the Tcl command without
                # removing it from the label's own cleanup list (Python 3.12).
                try:
                    label.after_cancel(job)
                except tk.TclError:
                    logger.debug("Music button timer was already removed: %s", button.id)
            try:
                label.destroy()
            except tk.TclError:
                logger.warning("Music button cleanup failed: %s", button.id, exc_info=True)
