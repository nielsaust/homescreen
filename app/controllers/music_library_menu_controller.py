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
        self.navigation_stack = []
        self.control_count = 2
        self.artist = None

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
        if collection not in {"radio", "playlists", "albums", "artists"}:
            raise ValueError(f"Unsupported music collection: {collection}")
        service = MusicAssistantService(self.menu.main_app.settings)
        try:
            service.validate()
        except MusicAssistantError as exc:
            self.feedback(exc.feedback_kind, str(exc))
            return
        self.close()
        self.collection = collection
        self.item_name = {"playlists": "Playlist", "radio": "Radio", "albums": "Album", "artists": "Artiest"}[collection]
        self.menu_id = f"music_{collection}"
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
        fetch_items = {"playlists": service.favorite_playlists, "radio": service.radios,
                       "albums": service.favorite_albums, "artists": service.favorite_artists}.get(self.collection)
        if self.collection == "artist_albums":
            artist = self.artist
            fetch_items = lambda: service.artist_albums(artist)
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
                    settings = self.menu.main_app.settings
                    size = (int(getattr(settings, "menu_button_width", 360)),
                            int(getattr(settings, "menu_button_height", 300)))
                    image = service.thumbnail(item, size, cover=True)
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
                label = self.entries[index + self.control_count]["button"].label
                if self.entries[index + self.control_count].get("artwork_kind"):
                    label.set_artwork(image)
                else:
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
        if self.collection == "artist_albums":
            self.artist_album_items = items
        new_entries = [self.entry(f"{self.collection}_item_{index}", item.get("name") or self.item_name, "music.png",
                                  lambda item=item: self.activate(item))
                       for index, item in enumerate(items)]
        kind = {"radio": "Radio", "playlists": "Playlist", "albums": "Album", "artist_albums": "Album", "artists": "Artiest"}[self.collection]
        for entry in new_entries:
            entry["artwork_kind"] = kind
        self.menu.create_buttons(new_entries)
        self.menu.remove_current_menu()
        controls, old_items = self.entries[:self.control_count], self.entries[self.control_count:]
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
                          if self.collection == "playlists" else f"Geen items beschikbaar: {self.collection}.")

    def activate(self, item):
        if self.collection == "artists":
            self.open_artist(item)
        else:
            self.play(item)

    def open_artist(self, artist):
        if self.loading or self.playing_request:
            return
        self.generation += 1
        self._cancel_poll()
        self.clear_busy_feedback()
        self.menu.remove_current_menu()
        self.navigation_stack.append((self.entries, self.collection, self.item_name,
                                      self.menu.current_menu_page, list(self.menu.current_button_path)))
        self.artist = artist
        self.collection, self.item_name, self.control_count = "artist_albums", "Album", 3
        self.entries = [self.entry("artist_back", "Terug", "back.png", self.back),
                        self.entry("artist_refresh", "Vernieuwen", "music.png", self.refresh),
                        self.entry("artist_play_all", "Speel alles", "play.png", self.play_artist_albums)]
        self.artist_album_items = []
        self.menu.create_buttons(self.entries)
        self.menu.current_button_path = self.menu.current_button_path + [artist["uri"]]
        self.loading = True
        generation = self.generation
        self.menu.make_menu_buttons(buttons=self.entries)
        if generation == self.generation:
            self._start_loading()

    def play_artist_albums(self):
        if self.loading or self.playing_request:
            return
        if not self.artist_album_items:
            self.feedback("empty", "Geen albums beschikbaar voor deze artiest.")
            return
        self.play({"name": self.artist.get("name") or "Artiest",
                   "uri": [item["uri"] for item in self.artist_album_items]})

    def play(self, item):
        if self.loading or self.playing_request:
            return
        self.playing_request = True
        name = item.get("name") or self.item_name
        self.feedback("busy")
        generation, messages, service = self.generation, self.messages, self.service
        playback_options = {}
        if self.collection in {"playlists", "albums", "artist_albums"}:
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
        if self.navigation_stack:
            self.generation += 1
            self._cancel_poll()
            self.clear_busy_feedback()
            self.menu.remove_current_menu()
            entries = self.entries
            self.entries, self.collection, self.item_name, page, path = self.navigation_stack.pop()
            self.control_count, self.artist = 2, None
            self.loading = self.playing_request = False
            self._dispose_entries(entries)
            self.menu.current_button_path = path
            self.menu.make_menu_buttons(page, self.entries)
            self.menu.update_buttons()
            return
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
        for saved in self.navigation_stack:
            entries += saved[0]
        self.navigation_stack = []
        self.control_count, self.artist = 2, None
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
