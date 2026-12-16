![logo](https://github.com/actionschnitzel/UZDeckQt/blob/main/logo_gh.png?raw=true)

A controller-friendly game launcher for UZDoom on Linux, especially optimized for SteamOS in Steam Deck Game Mode.

<p align="center">
  <img src="/Screenshots/UI1.png" width="49%">
  <img src="/Screenshots/UI2.png" width="49%">
</p>

UZDeckQt is inspired by the game-selection menu of the Nightdive Studios version of DOOM. It provides a full-screen PySide6/Qt interface for browsing and starting original Doom games, source ports, mods, and custom WAD collections through the `org.zdoom.UZDoom` Flatpak.

**Current status:** Pre-Alpha

[Download the latest AppImage](https://github.com/actionschnitzel/UZDeckQt/releases/latest)

UZDeckQt is free software, licensed under the **GNU General Public License v3.0 or later**. See [LICENSE](LICENSE) for the full license text.

> **No game content included:** The AppImage and project do not distribute WAD, IWAD, PK3, IPK3, mod, or other game assets. It also does not include game logos or game-specific backgrounds. You must provide your own legally obtained game files; logos and backgrounds can be selected locally or downloaded from SteamGridDB.

## What UZDeckQt does

- Discovers game configurations in `~/Games/UZDeckQt/*/*.yaml`.
- Separates discovered entries into **ORIGINALS** and **MODS** in the game list.
- Starts a selected game through UZDoom Flatpak with the configured IWAD, mod files, config file, and save directory.
- Creates missing config and save directories automatically before launching.
- Verifies that the UZDoom Flatpak is installed and grants it read/write access to `~/Games/UZDeckQt` when needed.
- Keeps separate log files for UZDoom processes and reports non-zero exit codes in the launcher.
- Provides SDL2-based gamepad navigation for Steam Deck and other compatible controllers.
- Supports mouse, keyboard, controller, and Steam Deck Game Mode input.
- Offers an **Add Game** dialog for creating original-game entries or custom mod entries and copying their assets into the launcher directory.
- Offers an **Remove Selected Game** action that deletes the selected game's entire data directory after confirmation.
- Supports fullscreen mode and a F11 fullscreen shortcut.
- Refreshes the game list with F5 or the controller Y button.
- Uses bundled `curl` to download supported logo and background assets from SteamGridDB.

## Gamepad controls

| Controller | Action |
|---|---|
| D-pad / left stick up and down | Select a game |
| D-pad / left stick left and right | Change the focused option |
| A | Start the selected game or confirm a dialog |
| LB / L | Add a game |
| RB / R | Edit the selected game |
| L3 / left stick button | Remove the selected game |
| B | Close UZDeckQt or cancel a dialog |
| X | Toggle fullscreen |
| Y | Refresh the game list |

The controller implementation also recognizes hotplugged SDL2-compatible game controllers.
In the Add and Edit dialogs, up/down moves between controls and left/right
changes the focused dropdown. The focused control has a red border.

## Installation and starting

The AppImage is the preferred distribution format because it bundles the Python runtime, PySide6, PyYAML, SDL2, `curl`, CA certificates, and other required runtime dependencies. Make the AppImage executable and start it directly:

```text
chmod +x UZDeckQt.AppImage
./UZDeckQt.AppImage
```

`start-launcher.sh` starts the AppImage when present. Otherwise, it falls back to `python3 main.py` for development and source runs:

```text
./start-launcher.sh
python3 main.py --fullscreen
```

For source runs, `curl` must be installed on the host system. The AppImage includes its own `curl` binary and CA certificates.

## Releases and versioning

Publish a GitHub Release from a Git tag to build and attach the AppImage automatically. The tag is the only application version identifier:

```text
v1.2.3
```

The release workflow builds `UZDeckQt.AppImage` on Linux x86-64 and attaches it as:

```text
UZDeckQt-v1.2.3-x86_64.AppImage
```

Release tags may contain letters, digits, dots, underscores, and hyphens. Use semantic-style tags such as `v1.2.3` consistently. The workflow is triggered when a GitHub Release is published, not when a tag is created alone.

UZDoom must be installed as the `org.zdoom.UZDoom` Flatpak. Copy legally obtained IWAD files into `~/Games/UZDeckQt/WADS/` before adding or starting games.

## Configuration and storage

UZDeckQt stores all launcher data below `~/Games/UZDeckQt/`. IWAD files are kept in `WADS/`, while each game or mod has its own subdirectory containing a YAML configuration, optional logo, optional background, config files, and save files.

For example:

```text
~/Games/UZDeckQt/
├── WADS/
│   ├── doom.wad
│   └── doom2.wad
├── brutal-doom/
│   ├── brutal-doom.yaml
│   ├── brutal.pk3
│   ├── logo.png
│   ├── bg.jpg
│   ├── config/
│   │   └── uzdoom.ini
│   └── savegames/
└── doom2/
    ├── doom2.yaml
    ├── config/
    └── savegames/
```

Relative paths in YAML files are resolved from the directory containing the YAML file. The `WADS/` directory is shared; a path such as `../WADS/doom.wad` is resolved through `~/Games/UZDeckQt/WADS/doom.wad`.

### Example YAML configuration

```yaml
name: Brutal Doom Black Edition
iwad: doom.wad
files:
  - BDBE_v3.38.pk3
  - mapsofchaos.wad
  - UDV_v2.13_A_BASE.pk3
  - UDV_v2.13_B_VISOR_Alt_1.pk3
  - UDV_v2.13_C_GFX_HIRES_Mugshot_BASE.pk3
  - UDV_v2.13_D_MISC_FONT_B_DisableMenuFont.pk3
  - IDKFAv2.wad
config: config/gzdoom.ini
save_dir: savegames
```

The required YAML fields are `name`, `iwad`, `config`, and `save_dir`. Optional `files` entries pass additional WAD, PK3, IPK3, DEH, BEX, or ZIP files to UZDoom through `-file`.

The launcher builds a command similar to:

```text
flatpak run --filesystem=... org.zdoom.UZDoom \
  -iwad /path/to/doom.wad \
  -file /path/to/mod1.pk3 /path/to/mod2.wad \
  -config /path/to/uzdoom.ini \
  -savedir /path/to/savegames
```

## Adding games and assets

Use **Add Game** to choose between:

- **Originals:** Creates a supported Doom release entry only when the required IWAD and, for releases such as Master Levels or Sigil, additional required files are present in `WADS/`.
- **Custom:** Creates a named entry for an IWAD selected from `WADS/` and copies one or more additional game files into the new game directory.

The dialog can copy a selected logo and background into the game directory. For supported original releases, UZDeckQt can instead download preconfigured logos and backgrounds from SteamGridDB. Custom games do not use these preconfigured assets.

If no game-specific logo is available, UZDeckQt shows the game name. If no game-specific background is available, it uses `bg.jpg` or `bg.png` from the launcher directory.

UZDeckQt does **not** include any WAD files or commercial game assets. You must provide your own legally obtained files.

A useful source for logos and backgrounds is [SteamGridDB](https://www.steamgriddb.com/).

### Asset Credits

**Pixel Art Asset 3** von [Greenpixels](https://greenpixels.itch.io/pixel-art-asset-3), lizenziert unter [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). Änderungen: [keine / kurz beschreiben].
