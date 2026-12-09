from __future__ import annotations
from itertools import cycle
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from main import MainApp

import logging
import tkinter as tk
from tkinter import font as tkFont
import pathlib
import math
from urllib.parse import urljoin
from PIL import Image, ImageTk
from io import BytesIO

from app.services.music_art_service import MusicArtService
from app.viewmodels.music_view_model import build_music_overlay_view_model
from app.observability.domain_logger import log_event

logger = logging.getLogger(__name__)
PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]
IMAGES_DIR = PROJECT_ROOT / "images"


class MusicScreen:
    def __init__(self, main_app: MainApp, frame):
        self.main_app = main_app
        self.frame = frame

        self.album_art_image = None
        self.album_art_label = None
        self.top_overlay = None
        self.top_text_label = None
        self.bottom_overlay = None
        self.bottom_text_label = None
        self.music_info_timeout_ms = self.main_app.settings.media_titles_timeout
        self.timeout_future = None

        self.animation_id = None
        self.animation_running = False
        self.current_album_art_url = None
        self.pending_album_art_url = None
        self.queued_album_art_url = None
        self.album_art_wait_job = None
        self.loading_animation_frames = []
        self.loading_animation_frames_cycle = None
        self.current_album_art_request_id = 0

        self.art_service = MusicArtService(
            verify_ssl=self.main_app.settings.verify_ssl_on_trusted_sources,
        )

        self.create()

    def create(self):
        self.album_art_label = tk.Label(self.frame, bg="black", padx=0, pady=0)
        self.album_art_label.configure(image=self.album_art_image)
        self.album_art_label.pack(fill=tk.BOTH, expand=True)

        self.top_overlay = tk.Frame(self.frame, bg="black")
        self.top_overlay.place(relx=0, rely=0, relwidth=1, relheight=self.main_app.settings.media_titles_relative_height)

        self.top_text_label = tk.Label(
            self.top_overlay,
            bg="black",
            fg="white",
            font=tkFont.Font(
                family="Helvetica",
                size=self.main_app.settings.media_titles_font_size,
                weight="bold",
            ),
            wraplength=600,
        )
        self.top_text_label.pack(fill=tk.BOTH, expand=True)

        self.bottom_overlay = tk.Frame(self.frame, bg="black")
        self.bottom_overlay.place(
            relx=0,
            rely=(1 - self.main_app.settings.media_titles_relative_height),
            relwidth=1,
            relheight=self.main_app.settings.media_titles_relative_height,
        )

        self.bottom_text_label = tk.Label(
            self.bottom_overlay,
            bg="black",
            fg="white",
            font=tkFont.Font(
                family="Helvetica",
                size=self.main_app.settings.media_titles_font_size,
                weight="bold",
            ),
            wraplength=600,
        )
        self.bottom_text_label.pack(fill=tk.BOTH, expand=True)

        self.top_overlay.place_forget()
        self.bottom_overlay.place_forget()

        self.remove_overlays_timeout()
        self.preparing_loading_gif()

    def show(self):
        log_event(logger, logging.INFO, "music", "screen.show")
        self.clear_current()

        if self.main_app.music_object is None:
            log_event(logger, logging.ERROR, "music", "screen.show_blocked", reason="missing_music_object")
            return False

        obj = self.main_app.music_object
        state = getattr(obj, "state", None)
        title = getattr(obj, "title", None)
        artist = getattr(obj, "artist", None)
        channel = getattr(obj, "channel", None)
        album = getattr(obj, "album", None)
        album_art_api_url = getattr(obj, "album_art_api_url", None)
        album_art_music_assistant_url = getattr(obj, "album_art_music_assistant_url", None)
        show_album = bool(getattr(self.main_app.settings, "media_show_album", True))
        album_for_overlay = album if show_album else None

        if artist is None:
            log_event(logger, logging.DEBUG, "music", "screen.partial_metadata", reason="missing_artist", state=state)
            if getattr(self.main_app, "music_debug_logging", False):
                log_event(
                    logger,
                    logging.INFO,
                    "music",
                    "screen.partial_metadata_details",
                    state=state,
                    title=title,
                    channel=channel,
                    album_art=album_art_api_url,
                    album_art_music_assistant=album_art_music_assistant_url,
                )

        self._maybe_load_album_art(album_art_api_url, album_art_music_assistant_url)

        has_any_text = any([artist, title, album_for_overlay, channel])
        if self.main_app.settings.media_show_titles and has_any_text:
            self.show_overlays(artist, title, album_for_overlay, channel)
        else:
            self.remove_overlays()

        return True

    def apply_state_update(
        self,
        state,
        title,
        artist,
        channel,
        album,
        album_art_api_url,
        album_art_music_assistant_url=None,
    ):
        if state != "playing":
            self.remove_overlays()
            return

        self._maybe_load_album_art(album_art_api_url, album_art_music_assistant_url)

        if artist is None and channel is None and title is None:
            return

        show_album = bool(getattr(self.main_app.settings, "media_show_album", True))
        album_for_overlay = album if show_album else None
        if self.main_app.settings.media_show_titles:
            self.show_overlays(artist, title, album_for_overlay, channel)

    def _maybe_load_album_art(self, album_art_api_url, album_art_music_assistant_url=None):
        image_url, source = self._resolve_album_art_url(album_art_api_url, album_art_music_assistant_url)
        log_event(
            logger,
            logging.DEBUG,
            "music",
            "art.check",
            requested=image_url,
            current=self.current_album_art_url,
        )
        if image_url is None:
            log_event(logger, logging.DEBUG, "music", "art.resolved_empty")
        else:
            log_event(logger, logging.INFO, "music", "art.source_selected", source=source)
            if getattr(self.main_app, "music_debug_logging", False):
                log_event(logger, logging.INFO, "music", "art.request_computed", image_url=image_url, source=source)
        self._queue_album_art_update(image_url)

    def _resolve_album_art_url(self, album_art_api_url, album_art_music_assistant_url=None):
        prefer_ma = bool(getattr(self.main_app.settings, "prefer_music_assistant_url", False))
        ma_url = str(album_art_music_assistant_url or "").strip()
        api_url = str(album_art_api_url or "").strip()

        base_url = str(getattr(self.main_app.settings, "home_assistant_api_base_url", "") or "")

        def absolute_url(url):
            if url.startswith(("http://", "https://")):
                return url
            return urljoin(base_url.rstrip("/") + "/", url) if base_url else None

        if prefer_ma and ma_url:
            return absolute_url(ma_url), "music_assistant"
        if api_url:
            if api_url.startswith(("http://", "https://")):
                return api_url, "direct_url"
            return absolute_url(api_url), "home_assistant_proxy"
        if ma_url:
            return absolute_url(ma_url), "music_assistant_fallback"
        return None, "none"

    def clear_current(self):
        self.top_text_label.configure(text="")
        self.bottom_text_label.configure(text="")

    def clear_music_info(self):
        self.clear_current()
        self.remove_overlays()
        if self.timeout_future:
            self.frame.after_cancel(self.timeout_future)
            self.timeout_future = None

    def show_overlays(self, artist, title, album, channel):
        vm = build_music_overlay_view_model(
            artist=artist,
            title=title,
            album=album,
            channel=channel,
            sanitize=self.main_app.settings.media_sanitize_titles,
        )

        self.top_text_label.configure(text=vm.top_text)
        self.bottom_text_label.configure(text=vm.bottom_text)

        self.top_text_label.pack(fill=tk.BOTH, expand=True)
        self.bottom_text_label.pack(fill=tk.BOTH, expand=True)

        if vm.show_top:
            self.top_overlay.place(relx=0, rely=0, relwidth=1, relheight=self.main_app.settings.media_titles_relative_height)
        else:
            self.top_overlay.place_forget()

        if vm.show_bottom:
            self.bottom_overlay.place(
                relx=0,
                rely=(1 - self.main_app.settings.media_titles_relative_height),
                relwidth=1,
                relheight=self.main_app.settings.media_titles_relative_height,
            )
        else:
            self.bottom_overlay.place_forget()

        self.frame.update_idletasks()
        self.remove_overlays_timeout()

    def remove_overlays_timeout(self):
        if self.timeout_future:
            self.frame.after_cancel(self.timeout_future)
        self.timeout_future = self.frame.after(self.music_info_timeout_ms, self.remove_overlays)

    def remove_overlays(self):
        self.top_overlay.place_forget()
        self.bottom_overlay.place_forget()

    def clear_album_art(self):
        log_event(logger, logging.DEBUG, "music", "art.clear")
        self.album_art_image = None
        self.current_album_art_url = None
        self.album_art_label.configure(image=None)

    def cancel_pending_art_load(self):
        if self.album_art_wait_job is not None:
            try:
                self.frame.after_cancel(self.album_art_wait_job)
            except Exception:
                pass
            self.album_art_wait_job = None
        self.queued_album_art_url = None
        self.pending_album_art_url = None
        # Invalidate in-flight request callbacks immediately.
        self.current_album_art_request_id += 1
        self.stop_loading_animation()

    def _album_art_wait_ms(self) -> int:
        try:
            return max(0, int(getattr(self.main_app.settings, "wait_for_album_art_ms", 0) or 0))
        except Exception:
            return 0

    def _queue_album_art_update(self, image_url):
        self.queued_album_art_url = image_url
        if self.album_art_wait_job is not None:
            try:
                self.frame.after_cancel(self.album_art_wait_job)
            except Exception:
                pass
            self.album_art_wait_job = None

        wait_ms = self._album_art_wait_ms()
        if wait_ms <= 0:
            self._apply_queued_album_art_update()
            return
        self.album_art_wait_job = self.frame.after(wait_ms, self._apply_queued_album_art_update)

    def _apply_queued_album_art_update(self):
        self.album_art_wait_job = None
        image_url = self.queued_album_art_url
        self.queued_album_art_url = None

        if image_url is None:
            self.cancel_pending_art_load()
            self.clear_album_art()
            return

        if image_url == self.current_album_art_url:
            log_event(logger, logging.DEBUG, "music", "art.skipped", reason="already_loaded")
            return
        if image_url == self.pending_album_art_url:
            log_event(logger, logging.DEBUG, "music", "art.skipped", reason="already_loading")
            return

        self.pending_album_art_url = image_url
        self.clear_album_art()
        self.load_image(
            image_url,
            self.main_app.settings.media_get_remote_image_retry_amount,
        )

    def load_image(self, image_url, num_of_tries=3):
        if getattr(self.main_app, "music_debug_logging", False):
            log_event(logger, logging.INFO, "music", "art.load_start", image_url=image_url, retries=num_of_tries)
        self.current_album_art_request_id += 1
        request_id = self.current_album_art_request_id
        self.main_app.record_music_metric("art_requests")
        self.start_loading_animation()

        thread = threading.Thread(
            target=self._load_image_background,
            args=(image_url, num_of_tries, request_id),
            daemon=True,
        )
        thread.start()

    def _load_image_background(self, url, max_retries, request_id):
        retry_delay_ms = int(getattr(self.main_app.settings, "media_get_remote_image_retry_delay_ms", 500) or 0)
        image_bytes = self.art_service.fetch_album_art_bytes(
            url,
            max_retries=max_retries,
            retry_delay_ms=retry_delay_ms,
            should_abort=lambda rid=request_id: rid != self.current_album_art_request_id,
        )

        if image_bytes is None:
            self.main_app.record_music_metric("art_errors")
            self.frame.after(0, lambda rid=request_id: self._apply_placeholder_if_current(rid))
            return

        self.frame.after(
            0,
            lambda data=image_bytes, image_url=url, rid=request_id: self._apply_remote_image_if_current(
                data, image_url, rid
            ),
        )

    def _apply_remote_image_if_current(self, image_bytes, url, request_id):
        if request_id != self.current_album_art_request_id:
            return
        try:
            image = Image.open(BytesIO(image_bytes))
            img_org_width, img_org_height = image.size
            aspect_ratio = img_org_width / img_org_height
            target_size = (self.main_app.settings.screen_width, math.floor(self.main_app.settings.screen_width / aspect_ratio))

            new_image = image.resize(target_size, Image.LANCZOS)
            new_size = (self.main_app.settings.screen_width, self.main_app.settings.screen_height)
            if aspect_ratio != 1.0:
                new_image.thumbnail(new_size, Image.LANCZOS)

            self.album_art_image = ImageTk.PhotoImage(new_image)
            self.album_art_label.configure(image=self.album_art_image)
            self.current_album_art_url = url
            self.main_app.record_music_metric("art_success")
            if getattr(self.main_app, "music_debug_logging", False):
                log_event(logger, logging.INFO, "music", "art.load_success", url=url)
        except Exception as e:
            log_event(logger, logging.ERROR, "music", "art.apply_failed", error=e)
            self.main_app.record_music_metric("art_errors")
            self._apply_placeholder_if_current(request_id)
            return
        finally:
            self.pending_album_art_url = None
            self.stop_loading_animation()
            self.main_app.root.update_idletasks()

    def _apply_placeholder_if_current(self, request_id):
        if request_id != self.current_album_art_request_id:
            return
        try:
            self.main_app.record_music_metric("art_placeholder")
            if getattr(self.main_app, "music_debug_logging", False):
                log_event(logger, logging.INFO, "music", "art.placeholder_used")
            self.load_local_image(IMAGES_DIR / "no_album_art.png")
            self.main_app.root.update_idletasks()
        finally:
            self.pending_album_art_url = None
            self.stop_loading_animation()

    def load_local_image(self, image_path):
        try:
            image = Image.open(image_path)
            image = image.resize((self.main_app.settings.screen_width, self.main_app.settings.screen_height), Image.LANCZOS)

            self.album_art_image = ImageTk.PhotoImage(image)
            self.album_art_label.configure(image=self.album_art_image)
            return None
        except Exception as e:
            log_event(logger, logging.ERROR, "music", "art.placeholder_load_failed", error=e)
            return None

    def preparing_loading_gif(self):
        gif_path = IMAGES_DIR / "loading.gif"
        gif_image = Image.open(gif_path)
        self.loading_animation_frames = []
        try:
            while True:
                self.loading_animation_frames.append(ImageTk.PhotoImage(gif_image.copy()))
                gif_image.seek(len(self.loading_animation_frames))
        except EOFError:
            pass

        self.loading_animation_frames_cycle = cycle(self.loading_animation_frames)

    def start_loading_animation(self):
        log_event(logger, logging.DEBUG, "music", "art.loading_animation_start")
        if not self.loading_animation_frames_cycle:
            log_event(logger, logging.WARNING, "music", "art.loading_animation_unavailable")
            return
        self.stop_loading_animation()
        self.animation_running = True
        self.animate_loading()

    def animate_loading(self):
        if self.animation_running:
            frame = next(self.loading_animation_frames_cycle)
            self.album_art_label.config(image=frame)
            self.animation_id = self.frame.after(100, self.animate_loading)

    def stop_loading_animation(self):
        log_event(logger, logging.DEBUG, "music", "art.loading_animation_stop")
        self.animation_running = False
        if self.animation_id is not None:
            self.frame.after_cancel(self.animation_id)
            self.animation_id = None
