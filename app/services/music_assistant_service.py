from __future__ import annotations

from io import BytesIO
from urllib.parse import quote, urlencode, urlparse
from uuid import uuid4

import requests
from PIL import Image, ImageOps


class MusicAssistantError(Exception):
    """A connection, configuration or command error safe to show in the UI."""

    def __init__(self, message, feedback_kind="error"):
        super().__init__(message)
        self.feedback_kind = feedback_kind


class MusicAssistantService:
    def __init__(self, settings):
        self.base_url = str(getattr(settings, "music_assistant_api_base_url", "") or "").strip().rstrip("/")
        self.token = str(getattr(settings, "music_assistant_api_token", "") or "").strip()
        self.player_id = str(getattr(settings, "music_assistant_player_id", "") or "").strip()
        self.verify_ssl = bool(getattr(settings, "verify_ssl_on_trusted_sources", True))

    def validate(self):
        if urlparse(self.base_url).scheme not in {"http", "https"} or not urlparse(self.base_url).netloc:
            raise MusicAssistantError("Stel het Music Assistant-serveradres in.", "setup")
        if not self.token:
            raise MusicAssistantError("Stel het Music Assistant-toegangstoken in.", "setup")

    def command(self, command, **args):
        self.validate()
        try:
            response = requests.post(
                f"{self.base_url}/api",
                headers={"Authorization": f"Bearer {self.token}"},
                json={"message_id": uuid4().hex, "command": command, "args": args},
                timeout=(5, 20), verify=self.verify_ssl,
            )
            if response.status_code in {401, 403}:
                raise MusicAssistantError("Controleer het Music Assistant-token en de rechten.", "setup")
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            kind = "connection" if isinstance(exc, (requests.ConnectionError, requests.Timeout)) else "error"
            raise MusicAssistantError("Music Assistant is niet bereikbaar of gaf een ongeldig antwoord.", kind) from exc
        if isinstance(data, dict) and "error_code" in data:
            raise MusicAssistantError("Music Assistant kon de opdracht niet uitvoeren.")
        # HTTP normally returns the result directly; also accept wrapped responses.
        return data.get("result", data) if isinstance(data, dict) else data

    def radios(self):
        return self._library_items("radios", "Music Assistant gaf geen geldige zenderlijst terug.")

    def favorite_playlists(self):
        return self._library_items("playlists", "Music Assistant gaf geen geldige playlistlijst terug.", favorite=True)

    def favorite_albums(self):
        return self._library_items("albums", "Music Assistant gaf geen geldige albumlijst terug.", favorite=True)

    def favorite_artists(self):
        return self._library_items("artists", "Music Assistant gaf geen geldige artiestenlijst terug.", favorite=True)

    def artist_albums(self, artist):
        items = self.command("music/artists/artist_albums", item_id=str(artist["item_id"]),
                             provider_instance_id_or_domain=artist["provider"], in_library_only=False)
        if not isinstance(items, list):
            raise MusicAssistantError("Music Assistant gaf geen geldige albumlijst terug.")
        return [item for item in items if isinstance(item, dict) and item.get("uri")]

    def _library_items(self, collection, error_message, **filters):
        items = []
        offset = 0
        while True:
            batch = self.command(f"music/{collection}/library_items", limit=100, offset=offset,
                                 order_by="name", **filters)
            if not isinstance(batch, list):
                raise MusicAssistantError(error_message)
            items.extend(item for item in batch if isinstance(item, dict) and item.get("uri"))
            if len(batch) < 100:
                return items
            offset += len(batch)

    def play_radio(self, uri):
        self.play_media(uri)

    def play_media(self, uri, shuffle=None):
        if not self.player_id:
            raise MusicAssistantError("Stel de Music Assistant-speler in.", "setup")
        queue = self.command("player_queues/get_active_queue", player_id=self.player_id)
        queue_id = queue.get("queue_id") if isinstance(queue, dict) else None
        if not queue_id:
            # External sources such as AirPlay have no active MA queue. The
            # player's own MA queue can still be used to start radio playback.
            queues = self.command("player_queues/all")
            if isinstance(queues, list):
                queue_id = next((item.get("queue_id") for item in queues
                                 if isinstance(item, dict) and item.get("queue_id") == self.player_id
                                 and item.get("available", True)), None)
        if not queue_id:
            raise MusicAssistantError("Geen beschikbare wachtrij voor de ingestelde speler.", "unavailable")
        options = {} if shuffle is None else {"shuffle": bool(shuffle)}
        self.command("player_queues/play_media", queue_id=queue_id, media=uri, option="replace", **options)

    def thumbnail(self, station, size, cover=False):
        images = (station.get("metadata") or {}).get("images") or []
        image = next((item for item in images if item.get("type") == "thumb"), None)
        if not image:
            return None
        if image.get("proxy_id"):
            url = f"{self.base_url}/imageproxy/{quote(image['proxy_id'], safe='')}?fmt=png"
        else:
            # Older MA versions use a path/provider query instead of a proxy id.
            url = f"{self.base_url}/imageproxy?{urlencode({'path': image.get('path', ''), 'provider': image.get('provider', 'url'), 'fmt': 'png'})}"
        response = requests.get(url, headers={"Authorization": f"Bearer {self.token}"},
                                timeout=(5, 10), verify=self.verify_ssl)
        response.raise_for_status()
        with Image.open(BytesIO(response.content)) as source:
            if cover:
                # Preserve all original edges and the aspect ratio. The tile
                # decides how to pad its current on-screen dimensions.
                image = source.convert("RGBA")
                image.thumbnail((max(size), max(size)), Image.Resampling.LANCZOS)
                return image
            # Keep station logos intact and use exactly the existing menu icon size.
            return ImageOps.pad(source.convert("RGBA"), size, method=Image.Resampling.LANCZOS,
                                color=(0, 0, 0, 0))
