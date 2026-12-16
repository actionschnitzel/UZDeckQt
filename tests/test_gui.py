import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

import main
from launcher_core import load_game


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_add_game_dialog_collects_name_iwad_and_file_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            wad_directory = Path(temp) / "WADS"
            wad_directory.mkdir()
            iwad = wad_directory / "doom.wad"
            iwad.touch()
            mod_file = Path(temp) / "brutal.pk3"
            mod_file.touch()

            dialog = main.AddGameDialog(wad_directory)
            dialog.mode_combo.setCurrentText("Custom")
            dialog.name_edit.setText("Brutal Doom")
            dialog.add_file_row()
            dialog.file_rows[1][1].setText(str(mod_file))
            dialog.logo_edit.setText(str(Path(temp) / "logo.png"))
            dialog.background_edit.setText(str(Path(temp) / "background.png"))
            name, selected_iwad, files = dialog.result_values()

            self.assertEqual(name, "Brutal Doom")
            self.assertEqual(selected_iwad, iwad)
            self.assertEqual(files, [mod_file])
            self.assertEqual(
                dialog.selected_logo(),
                Path(temp) / "logo.png",
            )
            self.assertEqual(
                dialog.selected_background(),
                Path(temp) / "background.png",
            )
            self.assertIn("preconfigured assets", dialog.asset_info.text())
            self.assertFalse(dialog.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
            self.assertTrue(dialog.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent))
            self.assertEqual(dialog.windowOpacity(), 1.0)

    def test_add_and_remove_dialogs_fill_the_parent_window(self):
        with tempfile.TemporaryDirectory() as temp:
            wad_directory = Path(temp) / "WADS"
            wad_directory.mkdir()
            with patch.object(main, "LAUNCHER_DIR", Path(temp)), \
                 patch.object(main, "ROOT", Path(temp)), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                window.resize(640, 480)
                window.show()
                try:
                    add_dialog = main.AddGameDialog(wad_directory, window)
                    remove_dialog = main.RemoveGameDialog(
                        window,
                        "Doom",
                        Path(temp) / "doom",
                    )
                    self.assertEqual(add_dialog.geometry(), window.geometry())
                    self.assertEqual(remove_dialog.geometry(), window.geometry())
                finally:
                    window.close()

    def test_add_dialog_controller_navigation(self):
        with tempfile.TemporaryDirectory() as temp:
            wad_directory = Path(temp) / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()
            with patch.object(main, "LAUNCHER_DIR", Path(temp)), \
                 patch.object(main, "ROOT", Path(temp)), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    dialog = main.AddGameDialog(wad_directory, window)
                    dialog.mode_combo.setFocus()
                    dialog.show()
                    self.app.processEvents()

                    controller = Mock()
                    controller.read.side_effect = [
                        ({"left"}, 1),
                        ({"right"}, 1),
                        ({"down"}, 1),
                    ]
                    window.controller = controller
                    with patch.object(
                        main.QApplication,
                        "activeModalWidget",
                        return_value=dialog,
                    ):
                        window.check_controller()
                        self.assertEqual(dialog.mode_combo.currentText(), "Originals")
                        window.check_controller()
                        self.assertEqual(dialog.mode_combo.currentText(), "Custom")
                        window.check_controller()
                        self.assertIsNot(dialog.focusWidget(), dialog.mode_combo)
                finally:
                    dialog.close()
                    window.close()

    def test_controller_dialog_close_does_not_trigger_main_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wad_directory = root / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()
            game_dir = root / "Doom"
            game_dir.mkdir()
            (game_dir / "Doom.yaml").write_text(
                "name: Doom\niwad: ../WADS/doom.wad\n"
                "config: config/uzdoom.ini\nsave_dir: savegames\n",
                encoding="utf-8",
            )
            for opening_button in ("lb", "rb", "l3"):
                for closing_button in ("a", "b"):
                    with self.subTest(opening=opening_button, closing=closing_button), \
                         patch.object(main, "LAUNCHER_DIR", root), \
                         patch.object(main, "ROOT", root), \
                         patch.object(main, "ensure_flatpak_override"), \
                         patch.object(main, "ensure_external_wad_directory",
                                      return_value=(wad_directory, False)), \
                         patch.object(main, "ControllerReader", return_value=Mock()):
                        window = main.Launcher()
                        window.controller_timer.stop()
                        window.show()
                        self.app.processEvents()
                        state = {opening_button}
                        window.controller.read.side_effect = lambda: (set(state), 1)
                        observations = {}

                        def prepare_dialog():
                            dialog = QApplication.activeModalWidget()
                            observations["dialog"] = dialog
                            if isinstance(dialog, main.AddGameDialog):
                                if closing_button == "b":
                                    widget = (dialog.mode_combo if opening_button == "lb"
                                              else dialog.name_edit)
                                else:
                                    widget = dialog.findChild(main.QDialogButtonBox).button(
                                        main.QDialogButtonBox.StandardButton.Cancel
                                    )
                                widget.setFocus()
                            elif isinstance(dialog, main.RemoveGameDialog):
                                dialog.findChild(main.QDialogButtonBox).button(
                                    main.QDialogButtonBox.StandardButton.No
                                ).setFocus()

                        def observe_and_unblock():
                            observations["still_modal"] = QApplication.activeModalWidget()
                            observations["started_while_held"] = start.call_count
                            observations["closed_while_held"] = close.call_count
                            if QApplication.activeModalWidget() is not None:
                                QApplication.activeModalWidget().reject()

                        try:
                            with patch.object(window, "isActiveWindow", return_value=True), \
                                 patch.object(window, "start_game") as start, \
                                 patch.object(window, "close") as close:
                                window.check_controller()
                                window.controller_timer.start(10)
                                QTimer.singleShot(40, state.clear)
                                QTimer.singleShot(80, prepare_dialog)
                                QTimer.singleShot(120, lambda: state.add(closing_button))
                                QTimer.singleShot(230, observe_and_unblock)
                                QTimer.singleShot(270, state.clear)
                                QTimer.singleShot(320, lambda: state.add("a"))
                                QTest.qWait(400)
                                self.assertIsInstance(
                                    observations.get("dialog"),
                                    main.RemoveGameDialog if opening_button == "l3"
                                    else main.AddGameDialog,
                                )
                                self.assertIsNone(observations.get("still_modal"))
                                self.assertEqual(observations.get("started_while_held"), 0)
                                self.assertEqual(observations.get("closed_while_held"), 0)
                                start.assert_called_once_with()
                                close.assert_not_called()
                                self.assertTrue(game_dir.is_dir())
                        finally:
                            window.controller_timer.stop()
                            window.close()

    def test_controller_confirm_saves_without_starting_game(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wad_directory = root / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()
            game_dir = root / "Doom"
            game_dir.mkdir()
            (game_dir / "Doom.yaml").write_text(
                "name: Doom\niwad: ../WADS/doom.wad\n"
                "config: config/uzdoom.ini\nsave_dir: savegames\n",
                encoding="utf-8",
            )
            for opening_button in ("lb", "rb"):
                with self.subTest(opening=opening_button), \
                     patch.object(main, "LAUNCHER_DIR", root), \
                     patch.object(main, "ROOT", root), \
                     patch.object(main, "ensure_flatpak_override"), \
                     patch.object(main, "ensure_external_wad_directory",
                                  return_value=(wad_directory, False)), \
                     patch.object(main, "create_original_game") as create, \
                     patch.object(main, "update_game") as update, \
                     patch.object(main.QMessageBox, "information"), \
                     patch.object(main, "ControllerReader", return_value=Mock()):
                    window = main.Launcher()
                    window.controller_timer.stop()
                    window.show()
                    self.app.processEvents()
                    state = {opening_button}
                    window.controller.read.side_effect = lambda: (set(state), 1)

                    def focus_confirm():
                        dialog = QApplication.activeModalWidget()
                        if isinstance(dialog, main.AddGameDialog):
                            dialog.findChild(main.QDialogButtonBox).button(
                                main.QDialogButtonBox.StandardButton.Ok
                            ).setFocus()

                    def unblock():
                        if QApplication.activeModalWidget() is not None:
                            QApplication.activeModalWidget().reject()

                    try:
                        with patch.object(window, "isActiveWindow", return_value=True), \
                             patch.object(window, "start_game") as start:
                            window.check_controller()
                            window.controller_timer.start(10)
                            QTimer.singleShot(40, state.clear)
                            QTimer.singleShot(80, focus_confirm)
                            QTimer.singleShot(120, lambda: state.add("a"))
                            QTimer.singleShot(250, unblock)
                            QTest.qWait(300)
                            (create if opening_button == "lb" else update).assert_called_once()
                            start.assert_not_called()
                    finally:
                        window.controller_timer.stop()
                        window.close()

    def test_controller_works_in_nested_modal_dialog(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wad_directory = root / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ensure_external_wad_directory",
                              return_value=(wad_directory, False)), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                window.show()
                self.app.processEvents()
                state = {"lb"}
                window.controller.read.side_effect = lambda: (set(state), 1)
                observations = {}

                def open_nested_dialog(dialog, *_):
                    child = main.QDialog(dialog)
                    child.setWindowModality(Qt.WindowModality.ApplicationModal)
                    child.exec()

                def focus_logo_button():
                    dialog = QApplication.activeModalWidget()
                    if isinstance(dialog, main.AddGameDialog):
                        observations["outer"] = dialog
                        next(button for button in dialog.findChildren(main.QPushButton)
                             if button.text() == "Select logo").setFocus()

                def observe_child():
                    observations["child"] = QApplication.activeModalWidget()

                def observe_outer():
                    observations["after_child"] = QApplication.activeModalWidget()

                def unblock():
                    modal = QApplication.activeModalWidget()
                    if modal is not None:
                        modal.reject()

                try:
                    with patch.object(window, "isActiveWindow", return_value=True), \
                         patch.object(window, "start_game") as start, \
                         patch.object(window, "close") as close, \
                         patch.object(main.AddGameDialog, "choose_image", open_nested_dialog):
                        window.check_controller()
                        window.controller_timer.start(10)
                        QTimer.singleShot(40, state.clear)
                        QTimer.singleShot(80, focus_logo_button)
                        QTimer.singleShot(120, lambda: state.add("a"))
                        QTimer.singleShot(160, state.clear)
                        QTimer.singleShot(200, observe_child)
                        QTimer.singleShot(230, lambda: state.add("b"))
                        QTimer.singleShot(310, observe_outer)
                        QTimer.singleShot(320, state.clear)
                        QTimer.singleShot(360, lambda: state.add("b"))
                        QTimer.singleShot(470, unblock)
                        QTest.qWait(500)
                        self.assertIsInstance(observations.get("outer"), main.AddGameDialog)
                        self.assertIsInstance(observations.get("child"), main.QDialog)
                        self.assertIsNot(observations["child"], observations["outer"])
                        self.assertIs(observations.get("after_child"), observations["outer"])
                        self.assertIsNone(QApplication.activeModalWidget())
                        start.assert_not_called()
                        close.assert_not_called()
                finally:
                    window.controller_timer.stop()
                    window.close()

    def test_dialog_legend_and_focus_border(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wad_directory = root / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()
            game_dir = root / "Doom"
            game_dir.mkdir()
            source = game_dir / "Doom.yaml"
            source.write_text(
                "name: Doom\niwad: ../WADS/doom.wad\n"
                "config: config/uzdoom.ini\nsave_dir: savegames\n",
                encoding="utf-8",
            )
            parent = main.QWidget()
            parent.setStyleSheet("QWidget { font-size: 18px; }")
            parent.resize(640, 480)
            parent.show()
            for game in (None, load_game(source)):
                with self.subTest(edit=game is not None):
                    dialog = main.AddGameDialog(wad_directory, parent, game)
                    dialog.show()
                    dialog.activateWindow()
                    self.app.processEvents()
                    legend = dialog.findChild(main.QWidget, "dialogPrompts")
                    texts = [label.text() for label in legend.findChildren(QLabel)]
                    self.assertIn("Up/Down: Focus", texts)
                    self.assertIn("Left/Right: Change", texts)
                    self.assertIn("Activate", texts)
                    self.assertIn("Cancel", texts)
                    self.assertLessEqual(legend.sizeHint().width(), legend.width())
                    dialog.mode_combo.setCurrentText("Custom")
                    self.app.processEvents()
                    self.assertEqual(dialog.size(), parent.size())
                    button = dialog.findChild(main.QDialogButtonBox).button(
                        main.QDialogButtonBox.StandardButton.Cancel
                    )
                    for widget in (dialog.iwad_combo, dialog.name_edit, button):
                        widget.setFocus()
                        self.app.processEvents()
                        self.assertTrue(widget.hasFocus())
                        self.assertEqual(
                            widget.grab().toImage().pixelColor(0, 0),
                            QColor("#ff3333"),
                        )
                    dialog.close()
            dialog = main.RemoveGameDialog(parent, "Doom", game_dir)
            dialog.show()
            dialog.activateWindow()
            self.app.processEvents()
            legend = dialog.findChild(main.QWidget, "dialogPrompts")
            self.assertIn("Cancel", [label.text() for label in legend.findChildren(QLabel)])
            self.assertLessEqual(legend.sizeHint().width(), legend.width())
            button = dialog.findChild(main.QDialogButtonBox).button(
                main.QDialogButtonBox.StandardButton.No
            )
            button.setFocus()
            self.app.processEvents()
            self.assertTrue(button.hasFocus())
            self.assertEqual(button.grab().toImage().pixelColor(0, 0), QColor("#ff3333"))
            dialog.close()
            parent.close()

    def test_add_game_dialog_switches_between_originals_and_custom(self):
        with tempfile.TemporaryDirectory() as temp:
            wad_directory = Path(temp) / "WADS"
            wad_directory.mkdir()
            (wad_directory / "doom.wad").touch()

            dialog = main.AddGameDialog(wad_directory)
            self.assertEqual(dialog.mode_combo.currentText(), "Originals")
            self.assertEqual(dialog.pages.currentIndex(), 0)
            self.assertIn("preconfigured", dialog.asset_info.text())
            self.assertTrue(dialog.original_combo.count() > 0)
            self.assertEqual(dialog.selected_original().name, "Doom")

            dialog.mode_combo.setCurrentText("Custom")
            self.assertEqual(dialog.pages.currentIndex(), 1)
            self.assertIsNone(dialog.selected_original())

    def test_edit_game_dialog_always_opens_custom_mask(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wad_directory = root / "WADS"
            wad_directory.mkdir()
            iwad = wad_directory / "doom.wad"
            iwad.touch()
            game_directory = root / "Doom"
            game_directory.mkdir()
            source = game_directory / "Doom.yaml"
            source.write_text(
                "name: Doom\niwad: ../WADS/doom.wad\n"
                "config: config/uzdoom.ini\nsave_dir: savegames\n",
                encoding="utf-8",
            )
            game = load_game(source)

            dialog = main.AddGameDialog(wad_directory, game=game)

            self.assertEqual(dialog.mode_combo.currentText(), "Custom")
            self.assertFalse(dialog.mode_combo.isEnabled())
            self.assertFalse(dialog.mode_combo.isVisible())
            self.assertEqual(dialog.pages.currentIndex(), 1)
            self.assertIsNone(dialog.selected_original())

    def test_main_window_has_controller_actions_without_add_edit_remove_buttons(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(main, "LAUNCHER_DIR", Path(temp)), \
             patch.object(main, "ROOT", Path(temp)), \
             patch.object(main, "ensure_flatpak_override"), \
             patch.object(main, "ControllerReader", return_value=Mock()):
            window = main.Launcher()
            window.controller_timer.stop()
            try:
                self.assertFalse(hasattr(window, "add_game_button"))
                self.assertFalse(hasattr(window, "edit_game_button"))
                self.assertFalse(hasattr(window, "remove_game_button"))
            finally:
                window.close()

    def test_main_window_remove_button_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game_directory = root / "doom1"
            game_directory.mkdir()
            (game_directory / "doom1.yaml").write_text(
                "name: Doom\niwad: ../WADS/doom.wad\n"
                "config: config/uzdoom.ini\nsave_dir: savegames\n",
                encoding="utf-8",
            )
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()), \
                 patch.object(main.RemoveGameDialog, "exec",
                              side_effect=[
                                  main.QDialog.DialogCode.Rejected,
                                  main.QDialog.DialogCode.Accepted,
                              ]), \
                 patch.object(main.QMessageBox, "information"):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    window.list.setCurrentRow(
                        next(row for row, game in window.row_to_game.items()
                             if game.name == "Doom")
                    )
                    window.prompt_remove_game()
                    self.assertTrue(game_directory.is_dir())
                    window.prompt_remove_game()
                    self.assertFalse(game_directory.exists())
                finally:
                    window.close()

    def test_first_start_reports_external_wad_directory(self):
        wad_directory = Path("/tmp/Games/UZDeckQt/WADS")
        app = Mock()
        app.exec.return_value = 0
        with patch.object(sys, "argv", ["main.py"]), \
             patch.object(main, "QApplication", return_value=app), \
             patch.object(main, "ensure_external_wad_directory",
                          return_value=(wad_directory, True)), \
             patch.object(main, "Launcher") as launcher, \
             patch.object(main.QMessageBox, "information") as information:
            self.assertEqual(main.main(), 0)
        information.assert_called_once()
        self.assertIn("No IWADs found", information.call_args.args[1])
        self.assertIn("Copy all IWADs", information.call_args.args[2])
        self.assertIn("- doom2.wad / DOOM2.WAD", information.call_args.args[2])
        self.assertIn("- freedoom1.wad", information.call_args.args[2])
        self.assertIn("- voices.wad", information.call_args.args[2])
        launcher.return_value.show.assert_called_once()

    def test_original_and_mod_headers_are_red_and_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for directory, name in (("doom1", "Doom"), ("brutal", "Brutal Doom")):
                game_dir = root / directory
                game_dir.mkdir()
                (game_dir / "game.yaml").write_text(
                    f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                    encoding="utf-8",
                )
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    self.assertEqual(
                        [window.list.item(row).text() for row in range(window.list.count())],
                        ["ORIGINALS", "Doom", "MODS", "Brutal Doom"],
                    )
                    for row in (0, 2):
                        item = window.list.item(row)
                        self.assertEqual(item.background().color(), QColor("#b00000"))
                        self.assertEqual(item.foreground().color(), QColor("#ffffff"))
                        self.assertEqual(item.flags(), Qt.ItemFlag.NoItemFlags)

                    for index in range(30):
                        game_dir = root / f"mod-{index}"
                        game_dir.mkdir()
                        (game_dir / "game.yaml").write_text(
                            f"name: Mod {index}\niwad: test.wad\n"
                            "config: config.ini\nsave_dir: saves\n",
                            encoding="utf-8",
                        )
                    window.refresh()
                    scrollbar = window.list.verticalScrollBar()
                    scrollbar.setValue(scrollbar.maximum())
                    QApplication.processEvents()
                    scrollbar.setValue(0)
                    QApplication.processEvents()

                    originals = window.list.item(0)
                    self.assertEqual(originals.text(), "ORIGINALS")
                    self.assertEqual(originals.background().color(), QColor("#b00000"))
                    self.assertEqual(originals.foreground().color(), QColor("#ffffff"))
                finally:
                    window.close()

    def test_game_background_fallback_and_list_transparency(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for directory, name in (("doom1", "Doom"), ("brutal", "Brutal Doom")):
                game_dir = root / directory
                game_dir.mkdir()
                (game_dir / "game.yaml").write_text(
                    f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                    encoding="utf-8",
                )

            main_background = QImage(16, 8, QImage.Format.Format_RGB32)
            main_background.fill(QColor("#123456"))
            main_background.save(str(root / "bg.png"))
            game_background = QImage(16, 8, QImage.Format.Format_RGB32)
            game_background.fill(QColor("#654321"))
            game_background.save(str(root / "doom1" / "bg.png"))

            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    self.assertIn("rgba(0, 0, 0, 128)", window.styleSheet())
                    doom_row = next(row for row, game in window.row_to_game.items()
                                    if game.name == "Doom")
                    window.list.setCurrentRow(doom_row)
                    self.assertEqual(
                        window.background.image.toImage().pixelColor(0, 0),
                        QColor("#654321"),
                    )
                    mod_row = next(row for row, game in window.row_to_game.items()
                                   if game.name == "Brutal Doom")
                    window.list.setCurrentRow(mod_row)
                    self.assertEqual(
                        window.background.image.toImage().pixelColor(0, 0),
                        QColor("#123456"),
                    )
                finally:
                    window.close()

    def test_background_is_visible_and_resizes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "background.png"
            image = QImage(16, 8, QImage.Format.Format_RGB32)
            image.fill(QColor("#812345"))
            self.assertTrue(image.save(str(path)))
            with patch.object(main, "BACKGROUND_PATH", path), \
                 patch.object(main, "LAUNCHER_DIR", Path(temp)), \
                 patch.object(main, "ROOT", Path(temp)), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    window.show()
                    for width, height in ((640, 480), (1000, 700)):
                        window.resize(width, height)
                        self.app.processEvents()
                        color = window.centralWidget().grab().toImage().pixelColor(2, 2)
                        self.assertEqual(color, QColor("#812345"))
                finally:
                    window.close()

    def test_missing_background_is_reported(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(main, "BACKGROUND_PATH", Path(temp) / "missing.jpg"), \
             patch.object(main, "LAUNCHER_DIR", Path(temp)), \
             patch.object(main, "ROOT", Path(temp)), \
             patch.object(main, "ensure_flatpak_override"), \
             patch.object(main, "ControllerReader", return_value=Mock()), \
             patch.object(main.QMessageBox, "warning") as warning:
            window = main.Launcher()
            try:
                warning.assert_called_once()
                self.assertIn("missing.jpg", warning.call_args.args[2])
            finally:
                window.close()

    def test_logos_follow_selection_resize_and_missing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("A", "B", "C"):
                game_dir = root / name
                game_dir.mkdir()
                (game_dir / "game.yaml").write_text(
                    f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                    encoding="utf-8",
                )
            image = QImage(800, 200, QImage.Format.Format_ARGB32)
            image.fill(QColor("#994466"))
            self.assertTrue(image.save(str(root / "A" / "logo.png")))
            (root / "C" / "logo.png").write_text("kein Bild", encoding="utf-8")
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    window.resize(640, 480)
                    window.show()
                    self.app.processEvents()
                    small = window.logo.pixmap().size()
                    self.assertGreater(small.width(), 0)
                    self.assertAlmostEqual(small.width() / small.height(), 4, delta=0.1)
                    full = window.logo.original_logo.scaled(
                        window.logo.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio,
                    ).size()
                    self.assertLessEqual(abs(2 * small.width() - full.width()), 2)
                    self.assertLessEqual(abs(2 * small.height() - full.height()), 2)
                    window.resize(1000, 700)
                    self.app.processEvents()
                    self.assertGreater(window.logo.pixmap().width(), small.width())
                    window.list.setCurrentRow(2)
                    self.assertEqual(window.logo.text(), "B")
                    self.assertTrue(window.logo.original_logo.isNull())
                    window.list.setCurrentRow(3)
                    self.assertIn("Logo could not be loaded", window.logo.text())
                    window.list.setCurrentRow(1)
                    self.assertFalse(window.logo.pixmap().isNull())
                finally:
                    window.close()

    def test_keyboard_refresh_and_list_activation(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(main, "LAUNCHER_DIR", Path(temp)), \
             patch.object(main, "ROOT", Path(temp)), \
             patch.object(main, "ensure_flatpak_override"), \
             patch.object(main, "ControllerReader", return_value=Mock()), \
             patch.object(main.Launcher, "refresh") as refresh, \
             patch.object(main.Launcher, "start_game") as start:
            window = main.Launcher()
            window.controller_timer.stop()
            try:
                window.list.addItem("Testspiel")
                window.list.setCurrentRow(0)
                window.show()
                window.activateWindow()
                window.list.setFocus()
                self.app.processEvents()
                refresh.reset_mock()
                QTest.keyClick(window.list, Qt.Key.Key_F5)
                refresh.assert_called_once()
                QTest.keyClick(window.list, Qt.Key.Key_Return)
                start.assert_called_once()
            finally:
                window.close()

    def test_game_list_logo_and_controller_prompts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for index in range(25):
                game_dir = root / str(index)
                game_dir.mkdir()
                (game_dir / "game.yaml").write_text(
                    f"name: Spiel {index:02}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                    encoding="utf-8",
                )
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=Mock()):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    self.assertEqual(window.status.text(), "")
                    window.resize(640, 480)
                    window.show()
                    self.app.processEvents()
                    self.assertEqual(window.width(), 640)
                    self.assertLess(window.list.mapTo(window, window.list.rect().topLeft()).x(),
                                    window.logo.mapTo(window, window.logo.rect().topLeft()).x())
                    self.assertGreater(window.list.verticalScrollBar().maximum(), 0)
                    self.assertFalse(window.list.verticalScrollBar().isVisible())
                    wheel = QWheelEvent(
                        QPointF(20, 20), QPointF(20, 20), QPoint(), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False,
                    )
                    QApplication.sendEvent(window.list.viewport(), wheel)
                    self.assertGreater(window.list.verticalScrollBar().value(), 0)
                    window.list.setCurrentRow(25)
                    self.assertTrue(window.list.viewport().rect().intersects(
                        window.list.visualItemRect(window.list.currentItem())))
                    self.assertIn(window.list.currentItem().text(), window.logo.text())
                    prompts = window.findChild(main.QWidget, "prompts")
                    icons = [label.pixmap() for label in prompts.findChildren(QLabel)
                             if label.toolTip()]
                    self.assertEqual(len(icons), 9)
                    self.assertTrue(all(not icon.isNull() for icon in icons))
                    for label in prompts.findChildren(QLabel):
                        self.assertGreaterEqual(label.width(), label.sizeHint().width())
                    self.assertGreater(prompts.mapTo(window, prompts.rect().topLeft()).y(),
                                       window.list.mapTo(window, window.list.rect().topLeft()).y())
                finally:
                    window.close()

    def test_controller_errors_remain_visible(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(main, "LAUNCHER_DIR", Path(temp)), \
             patch.object(main, "ROOT", Path(temp)), \
             patch.object(main, "ensure_flatpak_override"), \
             patch.object(main.QMessageBox, "warning") as warning:
            with patch.object(main, "ControllerReader", side_effect=main.ControllerError("SDL-Fehler")):
                window = main.Launcher()
                try:
                    self.assertIn("SDL-Fehler", warning.call_args.args[2])
                finally:
                    window.close()
            warning.reset_mock()
            controller = Mock()
            controller.read.side_effect = main.ControllerError("Abfragefehler")
            with patch.object(main, "ControllerReader", return_value=controller):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    window.check_controller()
                    self.assertIn("Abfragefehler", warning.call_args.args[2])
                    self.assertIsNone(window.controller)
                    controller.close.assert_called_once()
                finally:
                    window.close()

    def test_selection_launch_and_exit_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game_dir = root / "spiel"
            game_dir.mkdir()
            (game_dir / "spiel.yaml").write_text(
                "name: Testspiel\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                encoding="utf-8",
            )
            command = [sys.executable, "-c", "print('Testfehler'); raise SystemExit(4)"]
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override") as ensure, \
                 patch.object(main, "build_command", return_value=command), \
                 patch.dict(os.environ, {"XDG_STATE_HOME": temp}), \
                 patch.object(main.QMessageBox, "critical") as error:
                window = main.Launcher()
                try:
                    ensure.assert_called_once_with(main.ROOT)
                    self.assertEqual(window.list.count(), 2)
                    self.assertEqual(window.list.item(0).text(), "MODS")
                    self.assertEqual(window.list.currentItem().text(), "Testspiel")
                    window.start_game()
                    process, name, log = window.running[0]
                    process.wait(timeout=10)
                    window.check_processes()
                    self.assertEqual(window.running, [])
                    self.assertIn("Testfehler", log.read_text(encoding="utf-8"))
                    self.assertIn("error code 4", error.call_args.args[2])
                    self.assertIn(str(log), error.call_args.args[2])
                finally:
                    window.close()

    def test_controller_selection_launch_and_dialog(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("Eins", "Zwei"):
                game_dir = root / name
                game_dir.mkdir()
                (game_dir / f"{name}.yaml").write_text(
                    f"name: {name}\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                    encoding="utf-8",
                )
            controller = Mock()
            controller.read.side_effect = [
                ({"down"}, 1), (set(), 1), ({"a"}, 1), (set(), 1), ({"b"}, 1),
                (set(), 1), ({"a"}, 1),
            ]
            modal = Mock()
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override"), \
                 patch.object(main, "ControllerReader", return_value=controller):
                window = main.Launcher()
                window.controller_timer.stop()
                try:
                    with patch.object(window, "isActiveWindow", return_value=True), \
                         patch.object(window, "start_game") as start, \
                         patch.object(main.QApplication, "activeModalWidget", return_value=None):
                        window.check_controller()
                        self.assertEqual(window.list.currentItem().text(), "Zwei")
                        window.check_controller()
                        window.check_controller()
                        start.assert_called_once_with()
                    with patch.object(main.QApplication, "activeModalWidget", return_value=modal):
                        window.check_controller()
                        window.check_controller()
                        modal.reject.assert_called_once_with()
                        window.check_controller()
                        window.check_controller()
                        modal.accept.assert_called_once_with()
                finally:
                    window.close()
                controller.close.assert_called_once_with()

    def test_flatpak_error_is_shown_on_open_and_blocks_game(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game_dir = root / "spiel"
            game_dir.mkdir()
            (game_dir / "spiel.yaml").write_text(
                "name: Testspiel\niwad: test.wad\nconfig: config.ini\nsave_dir: saves\n",
                encoding="utf-8",
            )
            with patch.object(main, "LAUNCHER_DIR", root), \
                 patch.object(main, "ROOT", root), \
                 patch.object(main, "ensure_flatpak_override", side_effect=main.LauncherError("Fehler")), \
                 patch.object(main, "build_command", side_effect=main.LauncherError("Fehler")), \
                 patch.object(main, "ControllerReader", return_value=Mock()), \
                 patch.object(main.QMessageBox, "critical") as error, \
                 patch.object(main.subprocess, "Popen") as process:
                window = main.Launcher()
                try:
                    self.assertEqual(error.call_count, 1)
                    window.start_game()
                    self.assertEqual(error.call_count, 2)
                    process.assert_not_called()
                finally:
                    window.close()


if __name__ == "__main__":
    unittest.main()
