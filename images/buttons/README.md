# Button Icons

Store menu button icons in this folder (`images/buttons`).

Current icon style/source:
- [Icons8 Forma Regular Filled](https://icons8.com/icons/forma-regular-filled)
- You can download more icons from the same set to match the existing look.

Recommended format:
- `PNG` file (`.png`)
- `96x96` pixels
- Transparent background

Notes:
- Other icon sets are also possible, but this Icons8 set matches the current UI best.
- Keep high contrast so icons stay visible on active/inactive button colors.
- Use simple shapes; avoid tiny details that disappear on the touchscreen.
- Use short, lowercase filenames with dashes (example: `volume-up.png`).

Central feedback icons use white versions from the same set (96 × 96 PNG):

- `hourglass-white.png`: [Empty Hourglass](https://img.icons8.com/forma-regular-filled/96/FFFFFF/empty-hourglass.png)
- `settings-white.png`: [Settings](https://img.icons8.com/forma-regular-filled/96/FFFFFF/settings.png)
- `error-white.png`: [Error](https://img.icons8.com/forma-regular-filled/96/FFFFFF/error.png)
- `info-white.png`: [Info](https://img.icons8.com/forma-regular-filled/96/FFFFFF/info.png)

The mapping from action/status to image is in `app/ui/feedback_icons.py`.

The playlist shuffle toggle uses [Shuffle](https://img.icons8.com/forma-regular-filled/96/000000/shuffle.png)
from the same set, saved as `shuffle.png` (96 × 96 PNG).
