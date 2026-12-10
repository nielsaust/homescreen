from __future__ import annotations

import logging
from queue import Empty, Queue
import threading

from PIL import ImageTk

from app.services.music_assistant_service import MusicAssistantError, MusicAssistantService
from app.ui.menu_button import MenuButton

logger = logging.getLogger(__name__)


class RadioMenuController:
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

    def open(self):
        service = MusicAssistantService(self.menu.main_app.settings)
        try:
            service.validate()
        except MusicAssistantError as exc:
            self.feedback(str(exc))
            return
        self.close()
        self.service = service
        self.parent = (self.menu.current_buttons_ref, self.menu.current_menu_page,
                       list(self.menu.current_button_path), self.menu.in_subpage)
        self.messages = Queue()
        self.generation += 1
        generation = self.generation
        self.menu.remove_current_menu()
        self.entries = [self.entry("radio_back", "Terug", "back.png", self.back),
                        self.entry("radio_refresh", "Vernieuwen", "music.png", self.refresh)]
        self.menu.create_buttons(self.entries)
        self.menu.in_subpage = True
        self.menu.current_button_path = self.menu.current_button_path + ["music_radio"]
        self.menu.make_menu_buttons(buttons=self.entries)
        self.feedback("Radiostations laden…")
        self.icon_size = self.entries[1]["button"].label.image.width(), self.entries[1]["button"].label.image.height()
        self.poll_job = self.menu.frame.after(50, self.poll)
        threading.Thread(target=self.load, args=(generation, self.messages, service), daemon=True).start()

    @staticmethod
    def entry(identifier, text, image, callback):
        return {"button": MenuButton(identifier, text, image, "radio_dynamic"),
                "screen": [], "callback": callback}

    def refresh(self):
        self.back()
        self.open()

    def load(self, generation, messages, service):
        try:
            stations = service.radios()
            messages.put((generation, "stations", stations))
            for index, station in enumerate(stations):
                if generation != self.generation:
                    return
                try:
                    image = service.thumbnail(station, self.icon_size)
                    if image is not None:
                        messages.put((generation, "image", (index, image)))
                except Exception:
                    # A broken logo must not prevent browsing or playing the station.
                    logger.debug("Radio thumbnail unavailable for item %s", index)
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
            if kind == "stations":
                self.apply_stations(value)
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

    def apply_stations(self, stations):
        new_entries = [self.entry(f"radio_station_{index}", station.get("name") or "Radio", "music.png",
                                  lambda station=station: self.play(station))
                       for index, station in enumerate(stations)]
        self.menu.create_buttons(new_entries)
        self.menu.remove_current_menu()
        self.entries.extend(new_entries)
        self.menu.make_menu_buttons(buttons=self.entries)
        if not stations:
            self.feedback("Geen radiostations in de Music Assistant-bibliotheek.")

    def play(self, station):
        if self.playing_request:
            return
        self.playing_request = True
        self.feedback(f"Starten: {station.get('name') or 'Radio'}…")
        generation, messages, service = self.generation, self.messages, self.service

        def worker():
            try:
                service.play_radio(station["uri"])
                messages.put((generation, "played", station.get("name") or "Radio"))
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
