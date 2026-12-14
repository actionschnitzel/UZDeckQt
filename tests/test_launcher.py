from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from launcher_core import (
    LauncherError, ORIGINAL_GAMES, available_original_games, build_command, create_game,
    copy_game_images, create_original_game, discover_games,
    ensure_flatpak_override, ensure_external_wad_directory, external_iwads,
    has_external_iwad, is_original_release, load_game, system_environment,
    load_default_assets, update_game,
)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game_dir = self.root / "Spiel mit Leerzeichen"
        self.game_dir.mkdir()
        self.config = self.game_dir / "Testspiel.yaml"

    def write_config(self, extra=""):
        self.config.write_text(
            "name: Testspiel\n"
            "iwad: base.wad\n"
            "files:\n"
            "  - zweite datei.pk3\n"
            "  - erste.pk3\n"
            "config: config/gzdoom.ini\n"
            "save_dir: savegames\n" + extra,
            encoding="utf-8",
        )

    def test_default_assets_are_loaded_from_yaml(self):
        assets_file = self.root / "assets.yaml"
        assets_file.write_text(
            "doom:\n"
            "  logo: https://cdn2.steamgriddb.com/logo/doom.png\n"
            "  background: https://cdn2.steamgriddb.com/hero/doom.png\n",
            encoding="utf-8",
        )

        assets = load_default_assets(assets_file)

        self.assertEqual(
            assets["doom"]["logo"],
            "https://cdn2.steamgriddb.com/logo/doom.png",
        )
        self.assertEqual(
            assets["doom"]["background"],
            "https://cdn2.steamgriddb.com/hero/doom.png",
        )

    def test_all_original_asset_entries_exist_in_yaml(self):
        assets_file = Path(__file__).resolve().parents[1] / "assets.yaml"
        assets = load_default_assets(assets_file)
        expected = {
            "doom",
            "doom ii",
            "tnt evilution",
            "the plutonia experiment",
            "master levels",
            "no rest for the living",
            "sigil",
            "sigil ii",
            "legacy of rust",
            "freedoom: phase 1",
            "freedoom: phase 2",
        }
        self.assertTrue(expected.issubset(set(assets)))
        self.assertIn("logo", assets["doom"])
        self.assertIn("background", assets["doom"])

    def test_external_wad_directory_is_created_once(self):
        wad_directory = self.root / "Games" / "UZDeckQt" / "WADS"
        with patch("launcher_core.external_wad_directory", return_value=wad_directory):
            directory, was_created = ensure_external_wad_directory()
            self.assertEqual(directory, wad_directory)
            self.assertTrue(was_created)
            self.assertTrue(directory.is_dir())

            directory, was_created = ensure_external_wad_directory()
            self.assertEqual(directory, wad_directory)
            self.assertFalse(was_created)

    def test_external_wad_directory_requires_an_iwad_name(self):
        wad_directory = self.root / "Games" / "UZDeckQt" / "WADS"
        wad_directory.mkdir(parents=True)
        self.assertFalse(has_external_iwad(wad_directory))

        (wad_directory / "random.wad").touch()
        self.assertFalse(has_external_iwad(wad_directory))

        (wad_directory / "freedoom1.wad").touch()
        self.assertTrue(has_external_iwad(wad_directory))

        (wad_directory / "DooM.WAD").touch()
        self.assertTrue(has_external_iwad(wad_directory))

    def test_create_game_copies_files_and_writes_fixed_config_paths(self):
        wad_directory = self.root / "Games" / "UZDeckQt" / "WADS"
        wad_directory.mkdir(parents=True)
        iwad = wad_directory / "doom.wad"
        iwad.touch()
        mod_file = self.root / "brutal.pk3"
        mod_file.write_bytes(b"pk3")
        logo = self.root / "logo.png"
        logo.write_bytes(b"logo")
        background = self.root / "background.jpg"
        background.write_bytes(b"background")

        with patch("launcher_core.external_wad_directory", return_value=wad_directory):
            game = create_game(
                self.root,
                wad_directory,
                "Brutal Doom",
                iwad,
                [mod_file],
                logo,
                background,
            )

        game_directory = self.root / "Brutal Doom"
        self.assertEqual(game.iwad, iwad)
        self.assertEqual(game.files, (game_directory / "brutal.pk3",))
        self.assertTrue((game_directory / "config").is_dir())
        self.assertTrue((game_directory / "savegames").is_dir())
        self.assertTrue((game_directory / "brutal.pk3").is_file())
        self.assertTrue((game_directory / "logo.png").is_file())
        self.assertTrue((game_directory / "bg.jpg").is_file())

        data = yaml.safe_load((game_directory / "Brutal Doom.yaml").read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "Brutal Doom")
        self.assertEqual(data["iwad"], "../WADS/doom.wad")
        self.assertEqual(data["files"], ["brutal.pk3"])
        self.assertEqual(data["config"], "config/uzdoom.ini")
        self.assertEqual(data["save_dir"], "savegames")

    def test_update_game_renames_and_updates_files(self):
        wad_directory = self.root / "Games" / "UZDeckQt" / "WADS"
        wad_directory.mkdir(parents=True)
        iwad = wad_directory / "doom.wad"
        iwad.touch()
        mod_file = self.root / "brutal.pk3"
        mod_file.write_bytes(b"pk3")

        game = create_game(
            self.root,
            wad_directory,
            "Old Name",
            iwad,
            [mod_file],
        )
        updated = update_game(
            self.root,
            wad_directory,
            game,
            "New Name",
            iwad,
            [game.files[0]],
        )

        self.assertEqual(updated.name, "New Name")
        self.assertEqual(updated.source, self.root / "New Name" / "New Name.yaml")
        self.assertFalse((self.root / "Old Name").exists())
        data = yaml.safe_load(updated.source.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "New Name")
        self.assertEqual(data["files"], ["brutal.pk3"])

    def test_copy_game_images_downloads_steamgriddb_urls(self):
        game_directory = self.root / "downloaded"
        game_directory.mkdir()

        logo_url = "https://cdn2.steamgriddb.com/logo_thumb/example.png"
        background_url = "https://cdn2.steamgriddb.com/hero_thumb/example.png"

        def curl_download(arguments, **_kwargs):
            output = Path(arguments[arguments.index("--output") + 1])
            content_type = "image/jpeg" if output.name.endswith(".jpg.download") else "image/png"
            output.write_bytes(b"image-data")
            return subprocess.CompletedProcess(arguments, 0, stdout=f"200|{content_type}", stderr="")

        with (
            patch("launcher_core.shutil.which", return_value="/usr/bin/curl"),
            patch("launcher_core.subprocess.run", side_effect=curl_download),
        ):
            copy_game_images(game_directory, logo_url, background_url)

        self.assertTrue((game_directory / "logo.png").is_file())
        self.assertTrue((game_directory / "bg.png").is_file())

    def test_copy_game_images_uses_builtin_doom_assets_when_none_are_selected(self):
        game_directory = self.root / "automatic"
        game_directory.mkdir()

        def curl_download(arguments, **_kwargs):
            output = Path(arguments[arguments.index("--output") + 1])
            content_type = "image/jpeg" if output.name.endswith(".jpg.download") else "image/png"
            output.write_bytes(b"image-data")
            return subprocess.CompletedProcess(arguments, 0, stdout=f"200|{content_type}", stderr="")

        with (
            patch("launcher_core.shutil.which", return_value="/usr/bin/curl"),
            patch("launcher_core.subprocess.run", side_effect=curl_download),
        ):
            copy_game_images(
                game_directory,
                None,
                None,
                game_name="Doom",
                use_default_assets=True,
            )

        self.assertTrue((game_directory / "logo.png").is_file())
        self.assertTrue((game_directory / "bg.png").is_file())

    def test_copy_game_images_rejects_non_steamgriddb_url(self):
        game_directory = self.root / "downloaded"
        game_directory.mkdir()
        with self.assertRaises(LauncherError):
            copy_game_images(
                game_directory,
                "https://example.com/logo.png",
                None,
            )

    def test_create_original_game_copies_selected_images(self):
        wad_directory = self.root / "WADS"
        wad_directory.mkdir()
        (wad_directory / "doom.wad").touch()
        logo = self.root / "logo.png"
        logo.write_bytes(b"logo")
        background = self.root / "background.png"
        background.write_bytes(b"background")
        original = next(item for item in ORIGINAL_GAMES if item.name == "Doom")

        game = create_original_game(
            self.root,
            self.root,
            wad_directory,
            original,
            logo,
            background,
        )

        game_directory = self.root / "doom1"
        self.assertTrue((game_directory / "logo.png").is_file())
        self.assertTrue((game_directory / "bg.png").is_file())
        self.assertEqual(game.name, "Doom")

    def test_available_original_games_requires_needed_wads(self):
        wad_directory = self.root / "WADS"
        wad_directory.mkdir()
        (wad_directory / "doom.wad").touch()

        available = available_original_games(wad_directory)
        names = {original.name for original in available}
        self.assertIn("Doom", names)
        self.assertNotIn("Sigil", names)
        self.assertNotIn("Doom II", names)

        (wad_directory / "sigil.wad").touch()
        (wad_directory / "doom2.wad").touch()
        (wad_directory / "masterlevels.wad").touch()
        available = available_original_games(wad_directory)
        names = {original.name for original in available}
        self.assertIn("Sigil", names)
        self.assertIn("Master Levels", names)

    def test_shared_wads_are_resolved_from_external_directory(self):
        external = self.root / "Games" / "UZDeckQt" / "WADS"
        external.mkdir(parents=True)
        (external / "doom.wad").touch()
        self.config.write_text(
            "name: Testspiel\n"
            "iwad: ../WADS/doom.wad\n"
            "config: config.ini\n"
            "save_dir: saves\n",
            encoding="utf-8",
        )
        with patch("launcher_core.external_wad_directory", return_value=external):
            game = load_game(self.config)
        self.assertEqual(game.iwad, external / "doom.wad")

    def test_frozen_subprocess_environment_restores_system_library_path(self):
        with patch.object(sys, "frozen", True, create=True), \
             patch.dict("os.environ", {"LD_LIBRARY_PATH": "/bundled", "LD_LIBRARY_PATH_ORIG": "/system",
                                      "QT_PLUGIN_PATH": "/bundled/qt", "ADL_ORIGINAL_QT_PLUGIN_PATH": "/system/qt",
                                      "QML2_IMPORT_PATH": "/bundled/qml"},
                        clear=True):
            self.assertEqual(system_environment(), {
                "LD_LIBRARY_PATH": "/system", "QT_PLUGIN_PATH": "/system/qt",
            })
        with patch.object(sys, "frozen", True, create=True), \
             patch.dict("os.environ", {"LD_LIBRARY_PATH": "/bundled"}, clear=True):
            self.assertEqual(system_environment(), {})
        with patch.object(sys, "frozen", False, create=True), \
             patch.dict("os.environ", {"LD_LIBRARY_PATH": "/system"}, clear=True):
            self.assertEqual(system_environment(), {"LD_LIBRARY_PATH": "/system"})

    def test_command_preserves_order_and_paths(self):
        self.write_config()
        for name in ("base.wad", "zweite datei.pk3", "erste.pk3"):
            (self.game_dir / name).touch()
        game = load_game(self.config)
        with patch("launcher_core.ensure_flatpak_override", return_value="/usr/bin/flatpak"):
            command = build_command(game, self.root)
        self.assertEqual(command, [
            "/usr/bin/flatpak", "run", f"--filesystem={self.root}", "org.zdoom.UZDoom",
            "-iwad", str(game.iwad), "-file", *map(str, game.files),
            "-config", str(game.config), "-savedir", str(game.save_dir),
        ])
        self.assertTrue(game.config.parent.is_dir())
        self.assertTrue(game.save_dir.is_dir())

    def test_missing_files_are_reported_before_creating_directories(self):
        self.write_config()
        game = load_game(self.config)
        with patch("launcher_core.ensure_flatpak_override", return_value="/usr/bin/flatpak"), \
             self.assertRaises(LauncherError) as error:
            build_command(game, self.root)
        self.assertIn("base.wad", str(error.exception))
        self.assertIn("zweite datei.pk3", str(error.exception))
        self.assertFalse(game.save_dir.exists())

    def test_external_directory_gets_temporary_permission(self):
        external = self.root.parent / (self.root.name + "-external")
        external.mkdir()
        self.addCleanup(external.rmdir)
        wad = external / "base.wad"
        wad.touch()
        self.addCleanup(wad.unlink)
        self.config.write_text(
            f"name: Test\niwad: '{wad}'\nconfig: config/test.ini\nsave_dir: saves\n",
            encoding="utf-8",
        )
        with patch("launcher_core.ensure_flatpak_override", return_value="/usr/bin/flatpak"):
            command = build_command(load_game(self.config), self.root)
        self.assertIn(f"--filesystem={external}", command)
        self.assertNotIn("override", command)

    def test_discovery_reports_invalid_yaml_and_keeps_valid_games(self):
        self.write_config()
        invalid_dir = self.root / "kaputt"
        invalid_dir.mkdir()
        (invalid_dir / "kaputt.yaml").write_text("name: [", encoding="utf-8")
        games, errors = discover_games(self.root)
        self.assertEqual([game.name for game in games], ["Testspiel"])
        self.assertEqual(len(errors), 1)
        self.assertIn("kaputt", errors[0])

    def test_discovery_lists_original_releases_before_mods_in_release_order(self):
        releases = {
            "sigil": "Sigil",
            "doom2": "Doom II",
            "doom1": "Doom",
            "masterlevels": "Master Levels",
            "plutonia": "The Plutonia Experiment",
            "tnt-evilution": "TNT Evilution",
            "legacy-of-rust": "Legacy of Rust",
        }
        for directory, name in releases.items():
            game_dir = self.root / directory
            game_dir.mkdir()
            (game_dir / "game.yaml").write_text(
                f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                encoding="utf-8",
            )
        for directory, name in (("brutal", "Brutal Doom"), ("aliens", "Aliens Eradication")):
            game_dir = self.root / directory
            game_dir.mkdir()
            (game_dir / "game.yaml").write_text(
                f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                encoding="utf-8",
            )

        games, errors = discover_games(self.root)

        self.assertEqual(errors, [])
        self.assertEqual(
            [game.name for game in games],
            [
                "Doom",
                "Doom II",
                "Master Levels",
                "TNT Evilution",
                "The Plutonia Experiment",
                "Sigil",
                "Legacy of Rust",
                "Aliens Eradication",
                "Brutal Doom",
            ],
        )
        self.assertTrue(all(is_original_release(game) for game in games[:7]))
        self.assertTrue(all(not is_original_release(game) for game in games[7:]))

    def test_invalid_file_list_is_rejected(self):
        self.config.write_text(
            "name: Test\niwad: base.wad\nfiles: mod.pk3\n"
            "config: config.ini\nsave_dir: saves\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(LauncherError, "files"):
            load_game(self.config)

    def test_invalid_path_is_reported(self):
        self.config.write_text(
            'name: Test\niwad: "~unbekannter_benutzer_123/test.wad"\n'
            "config: config.ini\nsave_dir: saves\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(LauncherError, "Invalid path"):
            load_game(self.config)

    def test_flatpak_failure_is_reported(self):
        self.write_config()
        with patch("launcher_core.shutil.which", return_value=None), \
             self.assertRaisesRegex(LauncherError, "Flatpak"):
            build_command(load_game(self.config), self.root)

    def test_existing_flatpak_override_is_not_changed(self):
        granted = f"[Context]\nfilesystems={self.root};\n"
        responses = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=granted, stderr=""),
        ]
        with patch("launcher_core.shutil.which", return_value="/usr/bin/flatpak"), \
             patch("launcher_core.subprocess.run", side_effect=responses) as run:
            self.assertEqual(ensure_flatpak_override(self.root), "/usr/bin/flatpak")
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual(run.call_args_list[1].args[0], [
            "/usr/bin/flatpak", "override", "--user", "--show", "org.zdoom.UZDoom",
        ])

    def test_missing_or_read_only_override_is_set_and_rechecked(self):
        for previous in ("", f"[Context]\nfilesystems={self.root}:ro;\n"):
            with self.subTest(previous=previous):
                responses = [
                    subprocess.CompletedProcess([], 0, stdout="", stderr=""),
                    subprocess.CompletedProcess([], 0, stdout=previous, stderr=""),
                    subprocess.CompletedProcess([], 0, stdout="", stderr=""),
                    subprocess.CompletedProcess(
                        [], 0, stdout=f"[Context]\nfilesystems={self.root};\n", stderr=""
                    ),
                ]
                with patch("launcher_core.shutil.which", return_value="/usr/bin/flatpak"), \
                     patch("launcher_core.subprocess.run", side_effect=responses) as run:
                    ensure_flatpak_override(self.root)
                self.assertEqual(run.call_args_list[2].args[0], [
                    "/usr/bin/flatpak", "override", "--user", "org.zdoom.UZDoom",
                    f"--filesystem={self.root}",
                ])
                self.assertEqual(len(run.call_args_list), 4)

    def test_unconfirmed_override_prevents_game_start(self):
        self.write_config()
        responses = [subprocess.CompletedProcess([], 0, stdout="", stderr="")] * 4
        with patch("launcher_core.shutil.which", return_value="/usr/bin/flatpak"), \
             patch("launcher_core.subprocess.run", side_effect=responses), \
             self.assertRaisesRegex(LauncherError, "could not be confirmed"):
            build_command(load_game(self.config), self.root)

    def test_override_failure_is_reported(self):
        responses = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 1, stdout="", stderr="Zugriff verweigert"),
        ]
        with patch("launcher_core.shutil.which", return_value="/usr/bin/flatpak"), \
             patch("launcher_core.subprocess.run", side_effect=responses), \
             self.assertRaisesRegex(LauncherError, "Zugriff verweigert"):
            ensure_flatpak_override(self.root)


if __name__ == "__main__":
    unittest.main()
