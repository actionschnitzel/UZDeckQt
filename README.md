# UZDeckQt
Qt frontend for UZDoom an Steam Deck Game Mode

<p align="center">
  <img src="/Screenshots/UI1.png" width="49%">
  <img src="/Screenshots/UI2.png" width="49%">
</p>

UZDeckQt is inspired by the game selection menu of the Nightdive Studios version of DOOM. It uses **UZDoom (Flatpak)** as its backend.

The application features a Qt-based interface and supports controller input in both **SteamOS Game Mode** and **Desktop Mode**.

**Current status:** Pre-Alpha

## How it works

UZDeckQt scans its main directory for subdirectories containing a YAML configuration file. These files must be created manually for each game or mod.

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

The configured parameters are passed directly to UZDoom. If the specified configuration or save directory does not exist, UZDeckQt will create it automatically.

## Assets and directory structure

UZDeckQt does **not** include any WAD files or game assets. You are expected to provide your own legally obtained game files and assets.

IWAD files must be placed in the `WADS` directory. All mods must be stored in their respective subdirectories, together with their corresponding `logo.png` and background image (`bg.png` or `bg.jpg`).

### Example directory structure

```text
.
├── bg.png
├── config
├── gzdoom.ini
├── logo.png
├── NEONOVER.wad
├── neonover.yaml
└── savegames
```

If no background image with the expected filename is found in a game directory, UZDeckQt falls back to the default `bg.png` located in the main application directory.

A good source for game logos and backgrounds is [SteamGridDB](https://www.steamgriddb.com/).

## To Do

- [ ] Add a GUI dialog for automatically creating game and mod directories.

- [ ] **Automatic directory setup:** On first launch, UZDeckQt should automatically create the required directory structure under `~/Games/UZDeckQt/`.

  The following directories will be created:

  ```text
  ~/Games/UZDeckQt/
  ├── doom/
  ├── doom1/
  ├── doom2/
  ├── masterlevels/
  ├── tnt-evilution/
  ├── plutonia/
  ├── doom64/
  ├── no-rest-for-the-living/
  ├── sigil/
  ├── sigil2/
  ├── legacy-of-rust/
  └── WADS/
  ```

- [ ] **Centralized game file management:** The launcher should use these directories as the default locations for game files, IWADs, mods, and their respective configuration files. This eliminates the need to manually configure individual game paths.

- [ ] **GUI-based game and mod setup:** Add a graphical dialog for creating and managing game and mod directories directly from within UZDeckQt.