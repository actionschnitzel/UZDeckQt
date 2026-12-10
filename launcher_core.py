from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import sys

import yaml


APP_ID = "org.zdoom.UZDoom"

ORIGINAL_RELEASE_DIRECTORIES = frozenset({
    "doom",
    "doom1",
    "doom2",
    "masterlevels",
    "tnt-evilution",
    "plutonia",
    "doom64",
    "no-rest-for-the-living",
    "sigil",
    "sigil2",
    "legacy-of-rust",
})


class LauncherError(Exception):
    pass


def system_environment() -> dict[str, str]:
    environment = os.environ.copy()
    if getattr(sys, "frozen", False):
        original = environment.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            environment.pop("LD_LIBRARY_PATH", None)
        else:
            environment["LD_LIBRARY_PATH"] = original
        for name in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
            original = environment.pop(f"ADL_ORIGINAL_{name}", None)
            if original is None:
                environment.pop(name, None)
            else:
                environment[name] = original
    return environment


@dataclass(frozen=True)
class Game:
    name: str
    source: Path
    iwad: Path
    files: tuple[Path, ...]
    config: Path
    save_dir: Path


def is_original_release(game: Game) -> bool:
    return game.source.parent.name.casefold() in ORIGINAL_RELEASE_DIRECTORIES


def load_game(source: Path) -> Game:
    try:
        with source.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise LauncherError(f"{source}: {exc}") from exc

    if not isinstance(data, dict):
        raise LauncherError(f"{source}: Die Konfiguration muss eine Zuordnung sein.")
    required = ("name", "iwad", "config", "save_dir")
    for key in required:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise LauncherError(f"{source}: '{key}' muss eine nichtleere Zeichenkette sein.")
    files = data.get("files", [])
    if not isinstance(files, list) or any(
        not isinstance(item, str) or not item.strip() for item in files
    ):
        raise LauncherError(f"{source}: 'files' muss eine Liste nichtleerer Pfade sein.")
    unknown = set(data) - {*required, "files"}
    if unknown:
        raise LauncherError(f"{source}: Unbekannte Felder: {', '.join(map(str, unknown))}")

    def resolve(value: str) -> Path:
        try:
            return (source.parent / Path(value).expanduser()).resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise LauncherError(f"{source}: Ungültiger Pfad {value!r}: {exc}") from exc

    return Game(
        name=data["name"],
        source=source,
        iwad=resolve(data["iwad"]),
        files=tuple(resolve(item) for item in files),
        config=resolve(data["config"]),
        save_dir=resolve(data["save_dir"]),
    )


def discover_games(root: Path) -> tuple[list[Game], list[str]]:
    games = []
    errors = []
    for source in sorted(root.glob("*/*.yaml")):
        try:
            games.append(load_game(source))
        except LauncherError as exc:
            errors.append(str(exc))

    original_release_order = {
        "doom1": 0,
        "doom": 0,
        "doom2": 1,
        "masterlevels": 2,
        "tnt-evilution": 3,
        "plutonia": 4,
        "doom64": 5,
        "no-rest-for-the-living": 6,
        "sigil": 7,
        "sigil2": 8,
        "legacy-of-rust": 9,
    }

    def sort_key(game: Game) -> tuple[int, int, str]:
        directory = game.source.parent.name.casefold()
        name = game.name.casefold()
        if directory in original_release_order:
            return (0, original_release_order[directory], name)
        return (1, 0, name)

    games.sort(key=sort_key)
    return games, errors


def ensure_flatpak_override(root: Path) -> str:
    flatpak = shutil.which("flatpak")
    if not flatpak:
        raise LauncherError("Flatpak wurde nicht gefunden.")

    def run(arguments: list[str], description: str) -> str:
        try:
            result = subprocess.run(
                [flatpak, *arguments], capture_output=True, text=True, check=False, timeout=15,
                env=system_environment(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LauncherError(f"{description}: {exc}") from exc
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip() or f"Fehlercode {result.returncode}"
            raise LauncherError(f"{description}:\n{detail}")
        return result.stdout

    def has_access() -> bool:
        output = run(["override", "--user", "--show", APP_ID], "Flatpak-Freigabe konnte nicht geprüft werden")
        parser = ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(output)
        except ConfigError as exc:
            raise LauncherError(f"Flatpak-Freigabe konnte nicht gelesen werden: {exc}") from exc
        entries = parser.get("Context", "filesystems", fallback="").split(";")
        path = str(root.resolve())
        relevant = [entry.strip() for entry in entries if entry.strip() in
                    {path, f"{path}:rw", f"{path}:ro", f"!{path}"}]
        return bool(relevant and relevant[-1] in {path, f"{path}:rw"})

    run(["info", APP_ID], "UZDoom ist nicht über Flatpak verfügbar")
    if not has_access():
        run(
            ["override", "--user", APP_ID, f"--filesystem={root.resolve()}"],
            "Flatpak-Freigabe konnte nicht gesetzt werden",
        )
        if not has_access():
            raise LauncherError(f"Flatpak-Freigabe für {root.resolve()} konnte nicht bestätigt werden.")
    return flatpak


def build_command(game: Game, root: Path) -> list[str]:
    flatpak = ensure_flatpak_override(root)
    missing = [path for path in (game.iwad, *game.files) if not path.is_file()]
    if missing:
        raise LauncherError("Diese benötigten Dateien fehlen:\n" + "\n".join(map(str, missing)))
    if game.config.exists() and not game.config.is_file():
        raise LauncherError(f"Die Config ist keine Datei: {game.config}")
    try:
        game.config.parent.mkdir(parents=True, exist_ok=True)
        game.save_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LauncherError(f"Config- oder Spielstandordner konnte nicht angelegt werden: {exc}") from exc

    root = root.resolve()
    app_data = (Path.home() / ".var/app" / APP_ID).resolve()
    permissions = {root}
    for path in (game.iwad, *game.files, game.config, game.save_dir):
        directory = path if path == game.save_dir else path.parent
        if not directory.is_relative_to(root) and not directory.is_relative_to(app_data):
            permissions.add(directory)
    command = [flatpak, "run"]
    command.extend(f"--filesystem={directory}" for directory in sorted(permissions))
    command.extend([APP_ID, "-iwad", str(game.iwad)])
    if game.files:
        command.extend(["-file", *(str(path) for path in game.files)])
    command.extend(["-config", str(game.config), "-savedir", str(game.save_dir)])
    return command
