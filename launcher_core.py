from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
import yaml


APP_ID = "org.zdoom.UZDoom"

IWAD_NAMES = frozenset({
    "doom2.wad",
    "extras.wad",
    "id1-tex.wad",
    "iddm1.wad",
    "sigil2.wad",
    "freedoom2.wad",
    "freedoom1.wad",
    "id1.wad",
    "masterlevels.wad",
    "sigil.wad",
    "doom.wad",
    "id1-mus.wad",
    "id1-weap.wad",
    "nerve.wad",
    "tnt.wad",
    "id1-res.wad",
    "id24res.wad",
    "plutonia.wad",
    "voices.wad",
    "doom64.iwad",
    "doom64.wad",
})

ASSETS_FILE = Path(__file__).resolve().parent / "assets.yaml"


def load_default_assets(path: Path = ASSETS_FILE) -> dict[str, dict[str, str]]:
    try:
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise LauncherError(f"Asset configuration could not be loaded:\n{path}\n{exc}") from exc
    if not isinstance(data, dict):
        raise LauncherError(f"Asset configuration must be a mapping:\n{path}")

    assets = {}
    for name, values in data.items():
        if not isinstance(name, str) or not isinstance(values, dict):
            continue
        logo = values.get("logo")
        background = values.get("background")
        entry = {}
        if isinstance(logo, str) and logo.strip():
            entry["logo"] = logo.strip()
        if isinstance(background, str) and background.strip():
            entry["background"] = background.strip()
        assets[name.casefold()] = entry
    return assets


def external_wad_directory() -> Path:
    return (Path.home() / "Games" / "UZDeckQt" / "WADS").resolve()


def has_external_iwad(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    try:
        return any(
            path.is_file() and path.name.casefold() in IWAD_NAMES
            for path in directory.iterdir()
        )
    except OSError:
        return False


def external_iwads(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    try:
        return sorted(
            (
                path for path in directory.iterdir()
                if path.is_file() and path.name.casefold() in IWAD_NAMES
            ),
            key=lambda path: path.name.casefold(),
        )
    except OSError:
        return []


@dataclass(frozen=True)
class OriginalGame:
    name: str
    folder: str
    iwad_names: tuple[str, ...]
    required_names: tuple[str, ...] = ()
    external_files: tuple[str, ...] = ()
    template_files: tuple[str, ...] = ()


ORIGINAL_GAMES = (
    OriginalGame("Doom", "doom1", ("doom.wad",)),
    OriginalGame("Doom II", "doom2", ("doom2.wad",)),
    OriginalGame("TNT Evilution", "tnt-evilution", ("tnt.wad",)),
    OriginalGame("The Plutonia Experiment", "plutonia", ("plutonia.wad",)),
    OriginalGame("Master Levels", "masterlevels", ("doom2.wad",), ("doom2.wad", "masterlevels.wad"), ("masterlevels.wad",)),
    OriginalGame("No Rest for the Living", "no-rest-for-the-living", ("doom2.wad",), ("doom2.wad", "nerve.wad"), ("nerve.wad",)),
    OriginalGame("Sigil", "sigil", ("doom.wad",), ("doom.wad", "sigil.wad"), ("sigil.wad",), ("CatsVisorBASE1.10.11.pk3", "CatsVisorC1.10.11.pk3")),
    OriginalGame("Sigil II", "sigil2", ("doom.wad",), ("doom.wad", "sigil2.wad"), ("sigil2.wad",), ("CatsVisorBASE1.10.11.pk3", "CatsVisorC1.10.11.pk3")),
    OriginalGame(
        "Legacy of Rust",
        "legacy-of-rust",
        ("doom2.wad",),
        ("doom2.wad", "id1.wad", "id1-mus.wad", "id1-res.wad", "id1-tex.wad", "id1-weap.wad", "id24res.wad"),
        ("id1.wad", "id1-mus.wad", "id1-res.wad", "id1-tex.wad", "id1-weap.wad", "id24res.wad"),
    ),
    OriginalGame("FreeDoom: Phase 1", "freedoom1", ("freedoom1.wad",)),
    OriginalGame("FreeDoom: Phase 2", "freedoom2", ("freedoom2.wad",)),
)


def available_original_games(wad_directory: Path) -> list[OriginalGame]:
    try:
        names = {path.name.casefold() for path in wad_directory.iterdir() if path.is_file()}
    except OSError:
        return []

    available = []
    for original in ORIGINAL_GAMES:
        iwad_available = any(name.casefold() in names for name in original.iwad_names)
        if original.required_names:
            required_available = all(
                any(name.casefold() == required.casefold() for name in names)
                for required in original.required_names
            )
        else:
            required_available = iwad_available
        if iwad_available and required_available:
            available.append(original)
    return available


def copy_game_images(
    game_directory: Path,
    logo: Path | str | None,
    background: Path | str | None,
    game_name: str = "",
    use_default_assets: bool = False,
) -> None:
    try:
        default_assets = load_default_assets()
    except LauncherError:
        default_assets = {}

    def curl_executable() -> Path:
        if getattr(sys, "frozen", False):
            appdir = os.environ.get("APPDIR")
            if appdir:
                bundled = Path(appdir) / "usr" / "bin" / "curl"
                if bundled.is_file():
                    return bundled
        curl = shutil.which("curl")
        if curl:
            return Path(curl)
        raise LauncherError("curl was not found.")

    def download_image(url: str, destination: Path) -> None:
        try:
            parsed = urlparse(url.strip())
            if parsed.scheme != "https" or not parsed.hostname:
                raise LauncherError("Nur sichere HTTPS-Bild-URLs sind erlaubt.")
            hostname = parsed.hostname.casefold()
            if hostname != "steamgriddb.com" and not hostname.endswith(".steamgriddb.com"):
                raise LauncherError("Die URL muss von SteamGridDB stammen.")
            curl = curl_executable()
            with tempfile.NamedTemporaryFile(
                prefix=f".{destination.name}.",
                suffix=".download",
                dir=destination.parent,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
            try:
                environment = system_environment()
                bundled_library_path = os.environ.get("LD_LIBRARY_PATH")
                if bundled_library_path:
                    environment["LD_LIBRARY_PATH"] = bundled_library_path
                result = subprocess.run(
                    [
                        str(curl),
                        "--fail",
                        "--location",
                        "--silent",
                        "--show-error",
                        "--max-time", "30",
                        "--max-filesize", str(10 * 1024 * 1024),
                        "--header", "User-Agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
                        "--header", "Referer: https://www.steamgriddb.com/",
                        "--header", "Accept: image/avif,image/webp,image/png,image/jpeg,*/*",
                        "--output", str(temporary_path),
                        "--write-out", "%{http_code}|%{content_type}",
                        url.strip(),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=35,
                    env=environment,
                )
                if result.returncode:
                    detail = result.stderr.strip() or f"curl exited with code {result.returncode}"
                    raise LauncherError(f"Image could not be downloaded:\n{url}\n{detail}")
                if "|" not in result.stdout:
                    raise LauncherError("The download response did not contain a content type.")
                status, content_type = result.stdout.rsplit("|", 1)
                if status != "200" or not content_type.casefold().startswith("image/"):
                    raise LauncherError("The URL does not contain an image.")
                temporary_path.replace(destination)
            finally:
                temporary_path.unlink(missing_ok=True)
        except LauncherError:
            raise
        except Exception as exc:
            raise LauncherError(f"Image could not be downloaded:\n{url}\n{exc}") from exc

    if logo is not None:
        if isinstance(logo, str) and urlparse(logo).scheme:
            download_image(logo, game_directory / "logo.png")
        else:
            logo = Path(logo).resolve()
            if not logo.is_file():
                raise LauncherError(f"The selected logo does not exist: {logo}")
            shutil.copy2(logo, game_directory / "logo.png")
    else:
        if use_default_assets:
            default_asset = default_assets.get(game_name.casefold())
            if default_asset and "logo" in default_asset:
                logo_url = default_asset["logo"]
                download_image(logo_url, game_directory / "logo.png")

    if background is not None:
        if isinstance(background, str) and urlparse(background).scheme:
            extension = Path(urlparse(background).path).suffix.casefold()
            destination = "bg.png" if extension == ".png" else "bg.jpg"
            download_image(background, game_directory / destination)
        else:
            background = Path(background).resolve()
            if not background.is_file():
                raise LauncherError(f"The selected background does not exist: {background}")
            extension = background.suffix.casefold()
            destination = "bg.png" if extension == ".png" else "bg.jpg"
            shutil.copy2(background, game_directory / destination)
    else:
        if use_default_assets:
            default_asset = default_assets.get(game_name.casefold())
            if default_asset and "background" in default_asset:
                background_url = default_asset["background"]
                extension = Path(urlparse(background_url).path).suffix.casefold()
                destination = "bg.png" if extension == ".png" else "bg.jpg"
                download_image(background_url, game_directory / destination)


def create_original_game(
    root: Path,
    launcher_directory: Path,
    wad_directory: Path,
    original: OriginalGame,
    logo: Path | str | None = None,
    background: Path | str | None = None,
) -> "Game":
    game_directory = (root / original.folder).resolve()
    try:
        if not game_directory.is_relative_to(root.resolve()):
            raise LauncherError("The game directory is outside the launcher directory.")
        if (game_directory / f"{original.folder}.yaml").exists():
            raise LauncherError(f"A configuration already exists for this game: {game_directory}")

        wad_directory = wad_directory.resolve()
        names = {path.name.casefold(): path for path in wad_directory.iterdir() if path.is_file()}
        iwad = next(
            (names[name.casefold()] for name in original.iwad_names if name.casefold() in names),
            None,
        )
        if iwad is None:
            raise LauncherError(f"The required IWAD is missing for “{original.name}”.")

        game_directory.mkdir(parents=True, exist_ok=True)
        (game_directory / "config").mkdir(parents=True, exist_ok=True)
        (game_directory / "savegames").mkdir(parents=True, exist_ok=True)

        files = []
        for filename in original.external_files:
            source = names.get(filename.casefold())
            if source is not None:
                shutil.copy2(source, game_directory / filename)
                files.append(filename)

        template_directory = (launcher_directory / original.folder).resolve()
        for filename in original.template_files:
            source = template_directory / filename
            if source.is_file():
                shutil.copy2(source, game_directory / filename)
                files.append(filename)

        copy_game_images(game_directory, logo, background, original.name, True)

        source = game_directory / f"{original.folder}.yaml"
        data = {
            "name": original.name,
            "iwad": f"../WADS/{iwad.name}",
            "config": "config/uzdoom.ini",
            "save_dir": "savegames",
        }
        if files:
            data["files"] = files
        source.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return load_game(source)
    except LauncherError:
        raise
    except (OSError, shutil.SameFileError) as exc:
        raise LauncherError(f"The original could not be created: {exc}") from exc


def create_game(
    root: Path,
    wad_directory: Path,
    name: str,
    iwad: Path,
    files: list[Path],
    logo: Path | str | None = None,
    background: Path | str | None = None,
) -> "Game":
    name = name.strip()
    if not name:
        raise LauncherError("The name must not be empty.")
    if name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
        raise LauncherError("The name must not contain a directory path.")

    try:
        iwad = iwad.resolve()
        wad_directory = wad_directory.resolve()
        iwad.relative_to(wad_directory)
    except (OSError, RuntimeError, ValueError) as exc:
        raise LauncherError("The selected IWAD is not in the WAD directory.") from exc
    if not iwad.is_file():
        raise LauncherError(f"The IWAD does not exist: {iwad}")

    game_directory = (root / name).resolve()
    try:
        if not game_directory.is_relative_to(root.resolve()):
            raise LauncherError("The game directory is outside the launcher directory.")
        if (game_directory / f"{name}.yaml").exists():
            raise LauncherError(f"A configuration already exists for this game: {game_directory}")

        game_directory.mkdir(parents=True, exist_ok=True)
        (game_directory / "config").mkdir(parents=True, exist_ok=True)
        (game_directory / "savegames").mkdir(parents=True, exist_ok=True)

        copied_files = []
        seen_names = set()
        for source in files:
            source = source.resolve()
            if not source.is_file():
                raise LauncherError(f"The selected file does not exist: {source}")
            destination_name = source.name
            if destination_name.casefold() in seen_names:
                raise LauncherError(f"Duplicate file: {destination_name}")
            seen_names.add(destination_name.casefold())
            shutil.copy2(source, game_directory / destination_name)
            copied_files.append(destination_name)

        copy_game_images(game_directory, logo, background, name, False)

        source = game_directory / f"{name}.yaml"
        data = {
            "name": name,
            "iwad": f"../WADS/{iwad.name}",
            "files": copied_files,
            "config": "config/uzdoom.ini",
            "save_dir": "savegames",
        }
        source.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return load_game(source)
    except LauncherError:
        raise
    except (OSError, shutil.SameFileError) as exc:
        raise LauncherError(f"The game could not be created: {exc}") from exc


def update_game(
    root: Path,
    wad_directory: Path,
    game: "Game",
    name: str,
    iwad: Path,
    files: list[Path],
    logo: Path | str | None = None,
    background: Path | str | None = None,
) -> "Game":
    name = name.strip()
    if not name:
        raise LauncherError("The name must not be empty.")
    if name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
        raise LauncherError("The name must not contain a directory path.")

    try:
        iwad = iwad.resolve()
        wad_directory = wad_directory.resolve()
        iwad.relative_to(wad_directory)
    except (OSError, RuntimeError, ValueError) as exc:
        raise LauncherError("The selected IWAD is not in the WAD directory.") from exc
    if not iwad.is_file():
        raise LauncherError(f"The IWAD does not exist: {iwad}")

    root = root.resolve()
    current_directory = game.source.parent.resolve()
    target_directory = (root / name).resolve()
    try:
        if not current_directory.is_relative_to(root):
            raise LauncherError("The game directory is outside the launcher directory.")
        if not current_directory.is_dir():
            raise LauncherError(f"The game directory does not exist: {current_directory}")
        if not target_directory.is_relative_to(root):
            raise LauncherError("The game directory is outside the launcher directory.")
        if target_directory != current_directory and target_directory.exists():
            raise LauncherError(f"A directory already exists for this game: {target_directory}")

        if target_directory != current_directory:
            shutil.move(str(current_directory), str(target_directory))

        copied_files = []
        seen_names = set()
        for source in files:
            source = source.resolve()
            if source.is_relative_to(current_directory):
                source = target_directory / source.name
            if not source.is_file():
                raise LauncherError(f"The selected file does not exist: {source}")
            destination_name = source.name
            if destination_name.casefold() in seen_names:
                raise LauncherError(f"Duplicate file: {destination_name}")
            seen_names.add(destination_name.casefold())
            destination = target_directory / destination_name
            if source != destination:
                shutil.copy2(source, destination)
            copied_files.append(destination_name)

        selected_names = {filename.casefold() for filename in copied_files}
        for old_file in game.files:
            if old_file.name.casefold() not in selected_names:
                old_destination = target_directory / old_file.name
                if old_destination.is_file():
                    old_destination.unlink()

        copy_game_images(target_directory, logo, background, name, False)

        source = target_directory / f"{name}.yaml"
        old_source = target_directory / game.source.name
        if old_source != source and old_source.is_file():
            old_source.unlink()
        data = {
            "name": name,
            "iwad": f"../WADS/{iwad.name}",
            "files": copied_files,
            "config": "config/uzdoom.ini",
            "save_dir": "savegames",
        }
        source.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return load_game(source)
    except LauncherError:
        raise
    except (OSError, shutil.SameFileError) as exc:
        raise LauncherError(f"The game could not be updated: {exc}") from exc


def ensure_external_wad_directory() -> tuple[Path, bool]:
    directory = external_wad_directory()
    try:
        if directory.is_dir():
            return directory, False
        if directory.exists():
            raise LauncherError(f"The WAD path is not a directory: {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        return directory, True
    except OSError as exc:
        raise LauncherError(f"WAD directory could not be created:\n{directory}\n{exc}") from exc

ORIGINAL_RELEASE_DIRECTORIES = frozenset({
    "doom",
    "doom1",
    "doom2",
    "masterlevels",
    "tnt-evilution",
    "plutonia",
    "no-rest-for-the-living",
    "sigil",
    "sigil2",
    "legacy-of-rust",
    "freedoom1",
    "freedoom2",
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
        raise LauncherError(f"{source}: The configuration must be a mapping.")
    required = ("name", "iwad", "config", "save_dir")
    for key in required:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise LauncherError(f"{source}: '{key}' must be a non-empty string.")
    files = data.get("files", [])
    if not isinstance(files, list) or any(
        not isinstance(item, str) or not item.strip() for item in files
    ):
        raise LauncherError(f"{source}: 'files' must be a list of non-empty paths.")
    unknown = set(data) - {*required, "files"}
    if unknown:
        raise LauncherError(f"{source}: Unbekannte Felder: {', '.join(map(str, unknown))}")

    def resolve(value: str) -> Path:
        try:
            resolved = (source.parent / Path(value).expanduser()).resolve()
            local_wads = (source.parent.parent / "WADS").resolve()
            try:
                relative = resolved.relative_to(local_wads)
            except ValueError:
                return resolved
            return external_wad_directory() / relative
        except (OSError, RuntimeError, ValueError) as exc:
            raise LauncherError(f"{source}: Invalid path {value!r}: {exc}") from exc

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
        raise LauncherError("Flatpak was not found.")

    def run(arguments: list[str], description: str) -> str:
        try:
            result = subprocess.run(
                [flatpak, *arguments], capture_output=True, text=True, check=False, timeout=15,
                env=system_environment(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LauncherError(f"{description}: {exc}") from exc
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip() or f"Error code {result.returncode}"
            raise LauncherError(f"{description}:\n{detail}")
        return result.stdout

    def has_access() -> bool:
        output = run(["override", "--user", "--show", APP_ID], "Flatpak access could not be checked")
        parser = ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(output)
        except ConfigError as exc:
            raise LauncherError(f"Flatpak access could not be read: {exc}") from exc
        entries = parser.get("Context", "filesystems", fallback="").split(";")
        path = str(root.resolve())
        relevant = [entry.strip() for entry in entries if entry.strip() in
                    {path, f"{path}:rw", f"{path}:ro", f"!{path}"}]
        return bool(relevant and relevant[-1] in {path, f"{path}:rw"})

    run(["info", APP_ID], "UZDoom is not available via Flatpak")
    if not has_access():
        run(
            ["override", "--user", APP_ID, f"--filesystem={root.resolve()}"],
            "Flatpak access could not be set",
        )
        if not has_access():
            raise LauncherError(f"Flatpak access for {root.resolve()} could not be confirmed.")
    return flatpak


def build_command(game: Game, root: Path) -> list[str]:
    flatpak = ensure_flatpak_override(root)
    missing = [path for path in (game.iwad, *game.files) if not path.is_file()]
    if missing:
        raise LauncherError("These required files are missing:\n" + "\n".join(map(str, missing)))
    if game.config.exists() and not game.config.is_file():
        raise LauncherError(f"The config path is not a file: {game.config}")
    try:
        game.config.parent.mkdir(parents=True, exist_ok=True)
        game.save_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LauncherError(f"Config or save directory could not be created: {exc}") from exc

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
