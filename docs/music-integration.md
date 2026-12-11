# Music Integration (MQTT + Home Assistant)

## Blueprint Import

State-change blueprint import link:

`https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/nielsaust/homescreen/blob/main/homeassistant/media_player_to_mqtt_music_blueprint.yaml`
[Import Blueprint into my Home Assistant](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/nielsaust/homescreen/blob/main/homeassistant/media_player_to_mqtt_music_blueprint.yaml)

Manual refresh blueprint import link:

`https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/nielsaust/homescreen/blob/main/homeassistant/manual_music_refresh_to_mqtt_blueprint.yaml`
[Import Blueprint into my Home Assistant](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/nielsaust/homescreen/blob/main/homeassistant/manual_music_refresh_to_mqtt_blueprint.yaml)

Then create automations from these blueprints and configure:

- `media_player_entity`: the player to track
- `mqtt_topic`: `music`
- `include_music_assistant_art`:
  - `true` for Music Assistant players
  - `false` for regular players
- Manual refresh blueprint defaults:
  - request topic: `screen_commands/update_music`
  - publish topic: `music`

## App Configuration (Homescreen)

Ensure the app is configured to consume the same MQTT topic:

1. Run `make configuration`
2. Enable:
   - `enable_mqtt: true`
   - `enable_music: true`
3. Ensure topic mapping includes:
   - `music` topic key -> `music` (in `local_config/mqtt_topics.json`)
4. If you include Music Assistant artwork field in the blueprint:
   - set `prefer_music_assistant_url: true` in `local_config/settings.json`
5. For all available HA blueprints in this repo, see:
   - `docs/home-assistant-blueprints.md`

## Expected MQTT Payload

The app consumes music messages on the configured `music` topic with this shape:

```json
{
  "state": "playing|paused|idle",
  "title": "Track title",
  "artist": "Artist name",
  "album": "Album name",
  "channel": "Optional channel/source",
  "album_art_api_url": "/api/media_player_proxy/... or full URL",
  "album_art_music_assistant_url": "https://... (optional)"
}
```

Notes:

- `album_art_music_assistant_url` is preferred when `prefer_music_assistant_url=true`.
- The app also accepts legacy alias `album_art_api_url_music_assistant`.

## Optional Script Generator

Generate a Home Assistant script snippet from current local settings:

```bash
python3 tools/generate_ha_music_script.py
```

## Radio via Music Assistant

The Music menu includes **Radio**. Opening it fetches all radio stations saved in
your Music Assistant library (including stations beyond the first API page).
Add stations to that library in Music Assistant first; this is not a search of
the entire Radio Browser/TuneIn catalogue.

Configure these values in `local_config/settings.json`, then restart Homescreen:

```json
{
  "music_assistant_api_base_url": "http://192.168.1.10:8095",
  "music_assistant_api_token": "YOUR_MA_ACCESS_TOKEN",
  "music_assistant_player_id": "YOUR_MA_PLAYER_ID"
}
```

Use the direct Music Assistant server address, not the Home Assistant Ingress
URL. Create a long-lived token in Music Assistant under **Settings → Profile**;
it must allow reading the library and controlling playback. The player ID is
the Music Assistant player ID, not a Home Assistant `media_player.*` entity ID.
You can find players using the MA `players/all` API command. See the
[Music Assistant API documentation](https://www.music-assistant.io/api/) and
your server's `/api-docs` for commands and IDs.

Station logos fit the same 96 × 96 icon area as the existing menu buttons,
preserving their proportions. Swipe through pages as usual. **Terug** returns
to Music and **Vernieuwen** fetches the library again. A missing/broken logo uses
the music icon. Empty libraries and connection/configuration errors show a
status icon while navigation stays available; details are recorded in the log.

Tapping a station replaces the active queue of the configured player with that
station and starts playback. When an external source such as AirPlay is active,
the player's own available MA queue is used instead. The menu closes after MA accepts the command;
the existing MQTT music integration continues to supply playback metadata.
Requests run in background workers; late results after leaving Radio are ignored.

## Favorite playlists via Music Assistant

**Muziek → Playlists** lists playlists marked as favorites in Music
Assistant. It uses `music/playlists/library_items` with `favorite=true`, fetching
every API page. The same server, token and player settings as Radio apply; no
configuration wizard rerun is needed to add the new button to an existing menu.

Covers use the same 96 × 96 icon area, pagination, refresh and back navigation as
Radio. Tapping a playlist starts it on the configured player and replaces that
player's queue. Empty favorites and failed requests show a status icon. Playback
metadata still arrives through the existing MQTT integration.

The root Music menu includes **Shuffle**. The default is
off (`music_assistant_playlist_shuffle=false`). The setting is saved using the
normal `store_settings` policy and applies the next time a favorite playlist is
started from Homescreen. The chosen value is sent explicitly as `shuffle` in
the `player_queues/play_media` request, including `false` for playback in playlist
order. It does not change a currently playing playlist or radio playback.
Existing menus receive the toggle automatically after restarting Homescreen;
no configuration wizard rerun is needed.

## Favorite albums and artists

**Muziek → Albums** lists favorite albums. Tapping an album starts it on the
configured player. **Muziek → Artisten** lists favorite artists; tapping an artist
opens its available albums (including albums not marked as favorites) and a
**Speel alles** button. That button queues all the displayed artist albums through
Music Assistant. Back returns to the previous artist page, then to Music. Refresh
reloads the currently opened list, with the same artwork and loading feedback.

**Shuffle** applies to playlists, albums and an artist's **Speel alles** action.
The existing `music_assistant_playlist_shuffle` setting is retained so saved
preferences carry over. It is applied when starting playback and does not
change radio playback. New menu buttons appear automatically after a restart.

Radio, album, playlist and artist items use artwork with a dark fade at the
bottom, a white title (maximum two lines) and a type label underneath. Artwork
is fitted proportionally with all original edges intact; mismatched aspect
ratios have dark padding. Long titles end in an ellipsis.
Missing artwork uses a music placeholder. The whole tile remains one touch
surface for taps and swipes. Back/Refresh/Play all controls use
the existing menu button style.

Radio/playlist loading and startup use a held hourglass in the central feedback
slot. It disappears after the list loads and changes to Play once a playback
command is accepted. See `docs/menu-system.md` for the full icon mapping.

**Vernieuwen** re-reads the current Music Assistant library (radios or favorite
playlists) and reloads the artwork. It does not initiate a provider sync or start
playback. The existing list and Back/Refresh controls remain visible while the
request runs. On success the items are replaced, retaining the current page
where possible. On failure the previous list remains and Refresh can be retried.
Repeated taps while loading are ignored. Navigating away invalidates late results.
