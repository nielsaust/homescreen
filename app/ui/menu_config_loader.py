from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_MENU_PATH = ROOT / "local_config" / "menu.json"
EXAMPLE_MENU_PATH = ROOT / "local_config" / "menu.json.example"


def playlist_shuffle_menu_item() -> dict:
    return {
        "id": "music_playlist_shuffle", "text": "Shuffle",
        "image": "shuffle.png", "action": "music_playlist_shuffle",
        "action_spec": {"kind": "setting_toggle", "attr": "music_assistant_playlist_shuffle"},
        "state_spec": {
            "type": "setting_bool", "source": "music_assistant_playlist_shuffle", "default": False,
            "action_text": "[shuffle]", "on_text": "Aan", "off_text": "Uit",
        },
    }


def _load_raw() -> dict:
    if LOCAL_MENU_PATH.exists():
        return json.loads(LOCAL_MENU_PATH.read_text(encoding="utf-8"))
    if EXAMPLE_MENU_PATH.exists():
        return json.loads(EXAMPLE_MENU_PATH.read_text(encoding="utf-8"))
    return {
        "menu_schema": [],
        "button_setting_requirements": {},
        "action_specs": {},
        "state_specs": [],
    }


def load_menu_config() -> dict:
    config = _load_raw()
    normalize_idle_screen_menu(config)
    # Existing installations keep their personal menu; add the new built-in item
    # in memory so upgrading does not require replacing local menu.json.
    for entry in _flatten_entries(config.get("menu_schema", [])):
        if entry.get("id") == "music":
            children = entry.setdefault("screen", [])
            for index, (action, text) in enumerate((("radio", "Radio"), ("playlists", "Playlist"),
                                                   ("albums", "Albums"), ("artists", "Artisten")), 1):
                identifier = f"music_{action}"
                if not any(child.get("id") == identifier for child in children):
                    button = {
                        "id": identifier, "text": text, "image": "music.png",
                        "action": identifier,
                        "action_spec": {"kind": "media", "op": action},
                    }
                    previous_order = children[index - 1].get("order") if len(children) >= index else None
                    if isinstance(previous_order, int):
                        button["order"] = previous_order + 1
                    children.insert(index, button)
            if not any(child.get("id") == "music_playlist_shuffle" for child in children):
                toggle = playlist_shuffle_menu_item()
                previous_order = children[2].get("order") if len(children) > 2 else None
                if isinstance(previous_order, int):
                    toggle["order"] = previous_order + 1
                children.insert(3, toggle)
            for child in children:
                if child.get("id") == "music_playlist_shuffle":
                    child["text"] = "Shuffle"
    return config


def normalize_idle_screen_menu(config: dict) -> None:
    """Keep the established Idle menu; merge the wizard's old alias into it."""
    entries = _flatten_entries(config.get("menu_schema", []))
    idle_menus = [entry for entry in entries if entry.get("id") == "idle_screen_options"]
    legacy_menus = [entry for entry in entries if entry.get("id") == "weather_options"]
    if not legacy_menus:
        return
    primary = idle_menus[0] if idle_menus else legacy_menus[0]
    primary["id"] = "idle_screen_options"
    duplicates = [entry for entry in legacy_menus if entry is not primary]
    children = primary.setdefault("screen", [])
    known_ids = {child.get("id") for child in children}
    for duplicate in duplicates:
        for child in duplicate.get("screen", []):
            if child.get("action") == "back" or child.get("id") in known_ids:
                continue
            children.append(copy.deepcopy(child))
            known_ids.add(child.get("id"))

    def remove_duplicates(container):
        container[:] = [entry for entry in container if not any(entry is old for old in duplicates)]
        for entry in container:
            if isinstance(entry.get("screen"), list):
                remove_duplicates(entry["screen"])

    remove_duplicates(config.get("menu_schema", []))


def save_local_menu_config(data: dict) -> None:
    LOCAL_MENU_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_MENU_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def get_menu_schema() -> list[dict]:
    return copy.deepcopy(load_menu_config().get("menu_schema", []))


def _flatten_entries(entries: list[dict]) -> list[dict]:
    out: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        out.append(entry)
        children = entry.get("screen") or []
        if isinstance(children, list):
            out.extend(_flatten_entries(children))
    return out


def get_button_setting_requirements() -> dict[str, list[str]]:
    config = load_menu_config()
    merged: dict[str, list[str]] = copy.deepcopy(config.get("button_setting_requirements", {}))
    entries = _flatten_entries(config.get("menu_schema", []))
    for entry in entries:
        button_id = str(entry.get("id", "")).strip()
        if not button_id:
            continue
        requirements = entry.get("setting_requirements")
        if isinstance(requirements, list):
            normalized = [str(item).strip() for item in requirements if str(item).strip()]
            if normalized:
                merged[button_id] = normalized
    return merged


def get_action_specs() -> dict[str, dict]:
    config = load_menu_config()
    merged: dict[str, dict] = copy.deepcopy(config.get("action_specs", {}))
    entries = _flatten_entries(config.get("menu_schema", []))
    for entry in entries:
        action_id = str(entry.get("action", "")).strip()
        if not action_id or action_id in ("back", "open_page"):
            continue
        spec = entry.get("action_spec")
        if isinstance(spec, dict) and spec:
            merged[action_id] = copy.deepcopy(spec)
    return merged


def get_state_specs() -> list[dict]:
    config = load_menu_config()
    merged: list[dict] = copy.deepcopy(config.get("state_specs", []))
    entries = _flatten_entries(config.get("menu_schema", []))
    for entry in entries:
        spec = entry.get("state_spec")
        if not isinstance(spec, dict):
            continue
        normalized = copy.deepcopy(spec)
        if not normalized.get("button_id"):
            button_id = str(entry.get("id", "")).strip()
            if button_id:
                normalized["button_id"] = button_id
        if normalized.get("button_id"):
            merged.append(normalized)
    return merged
