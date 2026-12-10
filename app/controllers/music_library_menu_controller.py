from __future__ import annotations

import logging
from queue import Empty, Queue
import threading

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

    def feedback(self, text):
        self.menu.main_app.display_controller.place_action_label(text=text)

    def open(self, collection="radio"):
        if collection not in {"radio", "playlists"}:
            raise ValueError(f"Unsupported music collection: {collection}")
        service = MusicAssistantService(self.menu.main_app.settings)
        try:
            service.validate()
        except MusicAssistantError as exc:
            self.feedback(str(exc))
            return
        self.close()
        self.collection = collection
        self.item_name = "Playlist" if collection == "playlists" else "Radio"
        self.menu_id = "music_playlists" if collection == "playlists" else "music_radio"
        self.service = service
        self.parent = (self.menu.current_buttons_ref, self.menu.current_menu_page,
                       list(self.menu.current_button_path), self.menu.in_subpage)
        self.messages = Queue()
        self.generation += 1
        generation = self.generation
        self.menu.remove_current_menu()
        self.entries = [self.entry(f"{self.collection}_back", "Terug", "back.png", self.back),
                        self.entry(f"{self.collection}_refresh", "Vernieuwen", "music.png", self.refresh)]
        self.menu.create_buttons(self.entries)
        self.menu.in_subpage = True
        self.menu.current_button_path = self.menu.current_button_path + [self.menu_id]
        self.menu.make_menu_buttons(buttons=self.entries)
        self.feedback("Favoriete playlists laden…" if collection == "playlists" else "Radiostations laden…")
        self.icon_size = self.entries[1]["button"].label.image.width(), self.entries[1]["button"].label.image.height()
        self.poll_job = self.menu.frame.after(50, self.poll)
        fetch_items = service.favorite_playlists if collection == "playlists" else service.radios
        threading.Thread(target=self.load, args=(generation, self.messages, service, fetch_items), daemon=True).start()

    @staticmethod
    def entry(identifier, text, image, callback):
        return {"button": MenuButton(identifier, text, image, "music_library_dynamic"),
                "screen": [], "callback": callback}

    def refresh(self):
        collection = self.collection
        self.back()
        self.open(collection)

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
            messages.put((generation, "error", str(exc)))

    def poll(self):
        self.poll_job = None
        for _ in range(20):
            try:
                generation, kind, value = self.messages.get_nowait()
            except Empty:
                break
            if generation != self.generation:
                continue
            if kind == "items":
                self.apply_items(value)
            elif kind == "image":
                index, image = value
                label = self.entries[index + 2]["button"].label
                label.image = ImageTk.PhotoImage(image)
                label.configure(image=label.image)
            elif kind == "error":
                self.playing_request = False
                self.feedback(value)
            elif kind == "played":
                self.feedback(f"Afspelen: {value}")
                self.menu.exit_menu()
                return
        self.poll_job = self.menu.frame.after(50, self.poll)

    def apply_items(self, items):
        new_entries = [self.entry(f"{self.collection}_item_{index}", item.get("name") or self.item_name, "music.png",
                                  lambda item=item: self.play(item))
                       for index, item in enumerate(items)]
        self.menu.create_buttons(new_entries)
        self.menu.remove_current_menu()
        self.entries.extend(new_entries)
        self.menu.make_menu_buttons(buttons=self.entries)
        if not items:
            self.feedback("Geen favoriete playlists in de Music Assistant-bibliotheek."
                          if self.collection == "playlists" else "Geen radiostations in de Music Assistant-bibliotheek.")

    def play(self, item):
        if self.playing_request:
            return
        self.playing_request = True
        name = item.get("name") or self.item_name
        self.feedback(f"Starten: {name}…")
        generation, messages, service = self.generation, self.messages, self.service

        def worker():
            try:
                service.play_media(item["uri"])
                messages.put((generation, "played", name))
            except MusicAssistantError as exc:
                messages.put((generation, "error", str(exc)))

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
        if self.poll_job is not None:
            self.menu.frame.after_cancel(self.poll_job)
            self.poll_job = None
        for entry in self.entries:
            button = entry["button"]
            job = self.menu.button_after_ids.pop(button, None)
            if job is not None:
                self.menu.frame.after_cancel(job)
            if button.label is not None:
                button.label.destroy()
        self.entries = []
        self.playing_request = False
        self.parent = None
