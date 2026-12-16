import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import shutil

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from launcher_core import (
    LauncherError, available_original_games, build_command, create_game,
    create_original_game, discover_games,
    ensure_flatpak_override, ensure_external_wad_directory, external_iwads,
    has_external_iwad, is_original_release, system_environment, update_game,
)
from controller import ControllerError, ControllerNavigation, ControllerReader


LAUNCHER_DIR = (
    Path(os.environ["APPIMAGE"]).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
ROOT = (Path.home() / "Games" / "UZDeckQt").resolve()
BUTTONS_DIR = Path(__file__).resolve().parent / "buttons"
BACKGROUND_PATH = LAUNCHER_DIR / "bg.jpg"


def find_background(directory: Path) -> tuple[Path, QPixmap] | None:
    for filename in ("bg.jpg", "bg.png"):
        path = directory / filename
        if not path.is_file():
            continue
        image = QPixmap(str(path))
        if not image.isNull():
            return path, image
    return None


def default_background_path() -> tuple[Path, QPixmap] | None:
    return find_background(LAUNCHER_DIR)


def dialog_controller_legend(include_options=False):
    legend = QWidget()
    legend.setObjectName("dialogPrompts")
    layout = QHBoxLayout(legend)
    layout.setContentsMargins(0, 4, 0, 0)
    layout.setSpacing(3)
    prompts = [(("CONTROLPAD", "LEFTSTICK"), "Up/Down: Focus")]
    if include_options:
        prompts.append(((), "Left/Right: Change"))
    prompts.extend([(("A",), "Activate"), (("B",), "Cancel")])
    for icons, text in prompts:
        for icon in icons:
            label = QLabel()
            label.setPixmap(QPixmap(str(BUTTONS_DIR / f"{icon}.png")).scaled(
                24, 24, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            ))
            label.setToolTip(icon)
            layout.addWidget(label)
        layout.addWidget(QLabel(text))
        layout.addStretch()
    return legend


class BackgroundWidget(QWidget):
    def __init__(self, path):
        super().__init__()
        self.image = QPixmap(str(path))

    def set_image(self, path):
        image = QPixmap(str(path))
        self.image = image if not image.isNull() else QPixmap()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if not self.image.isNull():
            image = self.image.scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - image.width()) // 2,
                (self.height() - image.height()) // 2, image,
            )


class LogoLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.original_logo = QPixmap()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def show_logo(self, image):
        self.original_logo = image
        self.update_logo()

    def show_placeholder(self, text):
        self.original_logo = QPixmap()
        self.setText(text)

    def update_logo(self):
        if not self.original_logo.isNull():
            available = self.contentsRect().size()
            self.setPixmap(self.original_logo.scaled(
                QSize(max(1, available.width() // 2), max(1, available.height() // 2)),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_logo()


class AddGameDialog(QDialog):
    def __init__(self, wad_directory: Path, parent=None, game=None):
        super().__init__(parent)
        self.edit_game = game
        self.setWindowTitle("Edit Game" if game is not None else "Add Game")
        if parent is not None:
            self.setGeometry(parent.geometry())
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        self.setAutoFillBackground(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        palette.setColor(QPalette.ColorRole.Base, QColor("#111111"))
        palette.setColor(QPalette.ColorRole.Text, QColor("#eeeeee"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#eeeeee"))
        self.setPalette(palette)
        self.setWindowOpacity(1.0)
        self.setStyleSheet("""
            QDialog, QWidget { background: #000000; color: #eeeeee; }
            QLineEdit, QComboBox, QScrollArea {
                background: #111111;
                color: #eeeeee;
                border: 2px solid #555555;
                padding: 6px;
            }
            QPushButton {
                background: #222222;
                color: #eeeeee;
                border: 2px solid #555555;
                padding: 8px 12px;
            }
            QPushButton:focus, QPushButton:hover { background: #444444; }
            QLineEdit:focus, QComboBox:focus, QScrollArea:focus, QPushButton:focus {
                border: 2px solid #ff3333;
            }
            QScrollArea#dialogForm { border: none; padding: 0; }
            QWidget#dialogPrompts QLabel { font-size: 14px; }
        """)

        self.wad_directory = wad_directory
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(("Originals", "Custom"))
        if game is not None:
            self.mode_combo.setEnabled(False)
            self.mode_combo.setCurrentText("Custom")
        self.original_combo = QComboBox()
        self.original_games = available_original_games(wad_directory)
        for original in self.original_games:
            self.original_combo.addItem(original.name, original)
        if not self.original_games:
            self.original_combo.setEnabled(False)
            self.original_combo.addItem("No original games available")

        self.logo_edit = QLineEdit()
        self.logo_edit.setReadOnly(True)
        self.logo_edit.hide()
        self.logo_status = QLabel("Not selected")
        logo_choose = QPushButton("Select logo")
        logo_choose.clicked.connect(lambda: self.choose_image(self.logo_edit, "Select Logo"))
        logo_choose.clicked.connect(lambda: self.update_asset_status(self.logo_edit, self.logo_status))
        if game is not None:
            logo_path = game.source.parent / "logo.png"
            if logo_path.is_file():
                self.logo_edit.setText(str(logo_path))
                self.logo_status.setText("Selected")

        self.background_edit = QLineEdit()
        self.background_edit.setReadOnly(True)
        self.background_edit.hide()
        self.background_status = QLabel("Not selected")
        background_choose = QPushButton("Select background")
        background_choose.clicked.connect(lambda: self.choose_image(self.background_edit, "Select Background"))
        background_choose.clicked.connect(lambda: self.update_asset_status(self.background_edit, self.background_status))
        if game is not None:
            background = find_background(game.source.parent)
            if background:
                self.background_edit.setText(str(background[0]))
                self.background_status.setText("Selected")

        self.name_edit = QLineEdit()
        self.iwad_combo = QComboBox()
        for iwad in external_iwads(wad_directory):
            self.iwad_combo.addItem(iwad.name, str(iwad))
        if game is not None:
            self.name_edit.setText(game.name)
            iwad_index = self.iwad_combo.findText(game.iwad.name)
            if iwad_index >= 0:
                self.iwad_combo.setCurrentIndex(iwad_index)
            self.mode_combo.setCurrentText("Custom")

        originals_page = QWidget()
        originals_layout = QVBoxLayout(originals_page)
        originals_layout.setContentsMargins(0, 12, 0, 12)
        originals_layout.addWidget(QLabel("Game:"))
        originals_layout.addWidget(self.original_combo)
        originals_layout.addStretch()

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("name:", self.name_edit)
        form.addRow("iwad:", self.iwad_combo)
        form.addRow("config:", QLabel("config/uzdoom.ini"))
        form.addRow("save_dir:", QLabel("savegames"))

        self.file_rows = []
        self.files_layout = QVBoxLayout()
        if game is not None:
            for game_file in game.files:
                self.add_file_row(str(game_file))
            if not game.files:
                self.add_file_row()
        else:
            self.add_file_row()
        add_button = QPushButton("+")
        add_button.setToolTip("Select another file")
        add_button.clicked.connect(self.add_file_row)

        files_widget = QWidget()
        files_container = QVBoxLayout(files_widget)
        files_container.setContentsMargins(0, 0, 0, 0)
        files_container.addLayout(self.files_layout)
        files_container.addWidget(add_button, alignment=Qt.AlignmentFlag.AlignLeft)
        files_scroll = QScrollArea()
        files_scroll.setWidgetResizable(True)
        files_scroll.setMinimumHeight(120)
        files_scroll.setMaximumHeight(220)
        files_scroll.setWidget(files_widget)
        form.addRow("files:", files_scroll)

        custom_page = QWidget()
        custom_layout = QVBoxLayout(custom_page)
        custom_layout.setContentsMargins(0, 12, 0, 0)
        custom_layout.addLayout(form)

        self.pages = QStackedWidget()
        self.pages.addWidget(originals_page)
        self.pages.addWidget(custom_page)
        self.mode_combo.currentIndexChanged.connect(self.mode_changed)
        if self.edit_game is not None:
            self.pages.setCurrentIndex(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "Save" if game is not None else "Add"
        )
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form_widget = QWidget()
        form_layout = QVBoxLayout(form_widget)
        form_layout.setContentsMargins(0, 0, 0, 0)
        self.type_label = QLabel("Type:")
        form_layout.addWidget(self.type_label)
        form_layout.addWidget(self.mode_combo)
        if self.edit_game is not None:
            self.type_label.hide()
            self.mode_combo.hide()
        image_form = QFormLayout()
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo_status, 1)
        logo_row.addWidget(logo_choose)
        background_row = QHBoxLayout()
        background_row.addWidget(self.background_status, 1)
        background_row.addWidget(background_choose)
        image_form.addRow("Logo:", logo_row)
        image_form.addRow("Background:", background_row)
        form_layout.addLayout(image_form)
        self.asset_info = QLabel(
            "If nothing is selected, preconfigured files "
            "are downloaded from SteamGridDB."
        )
        if self.edit_game is not None:
            self.asset_info.setText("Custom games do not use preconfigured assets.")
        self.asset_info.setWordWrap(True)
        form_layout.addWidget(self.asset_info)
        form_layout.addWidget(self.pages)
        form_scroll = QScrollArea()
        form_scroll.setObjectName("dialogForm")
        form_scroll.setWidgetResizable(True)
        form_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        form_scroll.setWidget(form_widget)

        layout = QVBoxLayout(self)
        layout.addWidget(form_scroll, 1)
        layout.addWidget(buttons)
        layout.addWidget(dialog_controller_legend(include_options=True))
        if self.edit_game is not None:
            QTimer.singleShot(0, self.name_edit.setFocus)
        else:
            QTimer.singleShot(0, self.mode_combo.setFocus)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))

    def add_file_row(self, path: str = ""):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QLineEdit()
        path_edit.setReadOnly(True)
        if path:
            path_edit.setText(path)
        choose = QPushButton("Select")
        choose.clicked.connect(lambda: self.choose_file(path_edit))
        layout.addWidget(path_edit, 1)
        layout.addWidget(choose)
        self.file_rows.append((row, path_edit))
        self.files_layout.addWidget(row)

    def choose_file(self, path_edit):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Game Files",
            str(Path.home()),
            "Doom Files (*.wad *.pk3 *.ipk3 *.deh *.bex *.zip);;All Files (*)",
        )
        if path:
            path_edit.setText(path)

    def choose_image(self, path_edit, title):
        path, _ = QFileDialog.getOpenFileName(
            self,
            title,
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg);;All Files (*)",
        )
        if path:
            path_edit.setText(path)

    def update_asset_status(self, path_edit, status_label):
        if path_edit.text().strip():
            status_label.setText("Selected")
        else:
            status_label.setText("Not selected")

    def mode_changed(self, index):
        self.pages.setCurrentIndex(index)
        if index == 0:
            self.asset_info.setText(
                "If nothing is selected, preconfigured files "
                "are downloaded from SteamGridDB."
            )
        else:
            self.asset_info.setText(
                "Custom games do not use preconfigured assets."
            )

    def selected_logo(self) -> Path | str | None:
        value = self.logo_edit.text().strip()
        return Path(value) if value else None

    def selected_background(self) -> Path | str | None:
        value = self.background_edit.text().strip()
        return Path(value) if value else None


    def selected_files(self) -> list[Path]:
        files = []
        for _, path_edit in self.file_rows:
            value = path_edit.text().strip()
            if not value:
                continue
            files.append(Path(value))
        return files

    def result_values(self) -> tuple[str, Path, list[Path]]:
        if self.mode_combo.currentText() == "Custom" and self.iwad_combo.count():
            iwad = Path(self.iwad_combo.currentData())
            return self.name_edit.text().strip(), iwad, self.selected_files()
        if self.original_games:
            original = self.original_combo.currentData()
            return original.name, Path(), []
        return "", Path(), []

    def selected_original(self):
        if self.mode_combo.currentText() != "Originals":
            return None
        if not self.original_games:
            return None
        return self.original_combo.currentData()

    def selected_custom_values(self) -> tuple[str, Path, list[Path]]:
        iwad = Path(self.iwad_combo.currentData())
        return self.name_edit.text().strip(), iwad, self.selected_files()


class RemoveGameDialog(QDialog):
    def __init__(self, parent, game_name: str, game_directory: Path):
        super().__init__(parent)
        self.setWindowTitle("Remove Game?")
        self.setGeometry(parent.geometry())
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        palette.setColor(QPalette.ColorRole.Text, QColor("#eeeeee"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#eeeeee"))
        self.setPalette(palette)
        self.setStyleSheet("""
            QDialog { background: #000000; color: #eeeeee; }
            QLabel { color: #eeeeee; font-size: 20px; }
            QPushButton {
                background: #222222;
                color: #eeeeee;
                border: 2px solid #555555;
                padding: 12px 24px;
                font-size: 18px;
            }
            QPushButton:focus, QPushButton:hover { background: #444444; }
            QPushButton:focus { border: 2px solid #ff3333; }
            QWidget#dialogPrompts QLabel { font-size: 14px; }
        """)

        message = QLabel(
            f'Do you really want to remove “{game_name}”?\n\n'
            f"The entire directory will be deleted:\n{game_directory}",
        )
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes
            | QDialogButtonBox.StandardButton.No
        )
        buttons.button(QDialogButtonBox.StandardButton.Yes).setText("Yes")
        buttons.button(QDialogButtonBox.StandardButton.No).setText("No")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(message, 1)
        layout.addWidget(buttons)
        layout.addWidget(dialog_controller_legend())
        no_button = buttons.button(QDialogButtonBox.StandardButton.No)
        QTimer.singleShot(0, no_button.setFocus)


class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("UZDeckQt")
        self.resize(1000, 700)
        self.setMinimumSize(640, 480)
        self.games = []
        self.row_to_game = {}
        self.running = []
        self.navigation = ControllerNavigation()
        self.controller = None

        self.list = QListWidget()
        self.list.setAccessibleName("Games and Mods")
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setUniformItemSizes(False)
        self.list.currentRowChanged.connect(self.show_details)
        self.list.itemActivated.connect(self.start_game)
        self.logo = LogoLabel()
        self.logo.setObjectName("logo")
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.fullscreen_shortcut = QShortcut(QKeySequence("F11"), self)
        self.fullscreen_shortcut.activated.connect(self.toggle_fullscreen)
        self.refresh_shortcut = QShortcut(QKeySequence("F5"), self)
        self.refresh_shortcut.activated.connect(self.refresh)

        game_details = QVBoxLayout()
        game_details.addWidget(self.logo, 1)
        game_details.addWidget(self.status)
        game_list = QVBoxLayout()
        game_list.addWidget(self.list, 1)
        content = QHBoxLayout()
        content.addLayout(game_list, 1)
        content.addLayout(game_details, 2)

        prompts = QWidget()
        prompts.setObjectName("prompts")
        prompt_layout = QHBoxLayout(prompts)
        prompt_layout.setContentsMargins(6, 8, 6, 8)
        prompt_layout.setSpacing(2)
        for icons, text in (
            (("CONTROLPAD", "LEFTSTICK"), "Select"),
            (("A",), "Start"),
            (("L",), "Add"),
            (("R",), "Edit"),
            (("LEFTSTICK",), "Remove"),
            (("B",), "Exit"),
            (("X",), "Fullscreen"),
            (("Y",), "Refresh"),
        ):
            for icon in icons:
                image = QLabel()
                image.setPixmap(QPixmap(str(BUTTONS_DIR / f"{icon}.png")).scaled(
                    32, 32, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                ))
                image.setToolTip(icon)
                prompt_layout.addWidget(image)
            prompt_layout.addWidget(QLabel(text))
            prompt_layout.addStretch()

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 0)
        layout.addLayout(content, 1)
        layout.addWidget(prompts)
        default_background = default_background_path()
        initial_background = default_background[0] if default_background else BACKGROUND_PATH
        self.background = BackgroundWidget(initial_background)
        self.background.setLayout(layout)
        self.setCentralWidget(self.background)
        self.setStyleSheet("""
            QWidget { background: transparent; color: #eeeeee; font-size: 18px; }
            QMainWindow, QMessageBox { background: #000000; }
            QLabel#logo { font-size: 28px; font-weight: bold; padding: 16px; }
            QListWidget { background: rgba(0, 0, 0, 128); border: none; outline: 0; }
            QListWidget::item { padding: 10px 12px; min-height: 28px; }
            QListWidget::item:selected { background: #333333; color: white; }
            QPushButton { background: #000000; border: none;
                          padding: 10px 16px; min-height: 30px; }
            QPushButton:focus, QPushButton:hover { background: #333333; }
            QPushButton:disabled { color: #888888; }
            QWidget#prompts, QWidget#prompts QLabel { background: #000000; }
            QWidget#prompts QLabel { font-size: 16px; }
        """)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_processes)
        self.timer.start(1000)
        try:
            self.controller = ControllerReader()
        except ControllerError as exc:
            QMessageBox.warning(self, "Controller unavailable", str(exc))
        self.controller_timer = QTimer(self)
        self.controller_timer.timeout.connect(self.check_controller)
        self.controller_timer.start(30)
        self.refresh()
        self.list.setFocus()
        if self.background.image.isNull():
            QMessageBox.warning(
                self, "Background unavailable",
                "The background image could not be loaded:\n"
                f"{BACKGROUND_PATH}\n{LAUNCHER_DIR / 'bg.png'}",
            )
        try:
            ensure_flatpak_override(ROOT)
        except LauncherError as exc:
            QMessageBox.critical(self, "Flatpak access failed", str(exc))

    def prompt_remove_game(self):
        row = self.list.currentRow()
        game = self.row_to_game.get(row)
        if game is None:
            QMessageBox.information(
                self,
                "Remove Game",
                "Please select a game first.",
            )
            return

        game_directory = game.source.parent.resolve()
        root = ROOT.resolve()
        try:
            if not game_directory.is_relative_to(root):
                raise LauncherError("The game directory is outside the launcher directory.")
            if not game_directory.is_dir():
                raise LauncherError(f"The game directory does not exist:\n{game_directory}")
        except LauncherError as exc:
            QMessageBox.critical(self, "Game could not be removed", str(exc))
            return

        dialog = RemoveGameDialog(self, game.name, game_directory)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            shutil.rmtree(game_directory)
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Game could not be removed",
                f"{game_directory}\n{exc}",
            )
            return

        QMessageBox.information(
            self,
            "Game removed",
            f'The game “{game.name}” was removed.',
        )
        self.refresh()

    def prompt_edit_game(self):
        row = self.list.currentRow()
        game = self.row_to_game.get(row)
        if game is None:
            QMessageBox.information(
                self,
                "Edit Game",
                "Please select a game first.",
            )
            return

        wad_directory = ensure_external_wad_directory()[0]
        dialog = AddGameDialog(wad_directory, self, game)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        name, iwad, files = dialog.result_values()
        if not name:
            QMessageBox.warning(self, "Invalid input", "Please enter a name.")
            return
        if not iwad.is_absolute():
            QMessageBox.warning(self, "Invalid input", "Please select an IWAD.")
            return
        try:
            update_game(
                ROOT,
                wad_directory,
                game,
                name,
                iwad,
                files,
                dialog.selected_logo(),
                dialog.selected_background(),
            )
        except LauncherError as exc:
            QMessageBox.critical(self, "Game could not be updated", str(exc))
            return
        QMessageBox.information(
            self,
            "Game updated",
            f'The game “{name}” was updated.',
        )
        self.refresh()

    def prompt_add_game(self):
        wad_directory = ensure_external_wad_directory()[0]
        dialog = AddGameDialog(wad_directory, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        original = dialog.selected_original()
        if original is not None:
            try:
                create_original_game(
                    ROOT,
                    LAUNCHER_DIR,
                    wad_directory,
                    original,
                    dialog.selected_logo(),
                    dialog.selected_background(),
                )
            except LauncherError as exc:
                QMessageBox.critical(self, "Game could not be created", str(exc))
                return
            QMessageBox.information(
                self,
                "Game added",
                f'The game “{original.name}” was created.',
            )
            self.refresh()
            return

        name, iwad, files = dialog.result_values()
        if not name:
            QMessageBox.warning(self, "Invalid input", "Please enter a name.")
            return
        if not iwad.is_absolute():
            QMessageBox.warning(self, "Invalid input", "Please select an IWAD.")
            return
        try:
            create_game(
                ROOT,
                wad_directory,
                name,
                iwad,
                files,
                dialog.selected_logo(),
                dialog.selected_background(),
            )
        except LauncherError as exc:
            QMessageBox.critical(self, "Game could not be created", str(exc))
            return
        QMessageBox.information(
            self,
            "Game added",
            f'The game “{name}” was created.',
        )
        self.refresh()

    def refresh(self):
        selected = self.list.currentRow()
        selected_game = self.row_to_game.get(selected)
        scroll_value = self.list.verticalScrollBar().value()
        self.games, errors = discover_games(ROOT)
        self.list.clear()
        self.row_to_game = {}

        original_games = [game for game in self.games if is_original_release(game)]
        mod_games = [game for game in self.games if not is_original_release(game)]

        def add_header(text):
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.BackgroundRole, QColor("#b00000"))
            item.setData(Qt.ItemDataRole.ForegroundRole, QColor("#ffffff"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setSizeHint(QSize(0, 48))
            self.list.addItem(item)

        if original_games:
            add_header("ORIGINALS")
            for game in original_games:
                row = self.list.count()
                self.row_to_game[row] = game
                self.list.addItem(game.name)
        if mod_games:
            add_header("MODS")
            for game in mod_games:
                row = self.list.count()
                self.row_to_game[row] = game
                self.list.addItem(game.name)

        if self.games:
            selected_row = next(
                (row for row, game in self.row_to_game.items()
                 if selected_game is not None and game.source == selected_game.source),
                next(iter(self.row_to_game)),
            )
            self.list.setCurrentRow(selected_row)
        else:
            self.show_details(-1)
        self.list.verticalScrollBar().setValue(scroll_value)
        self.list.viewport().update()
        if errors:
            self.status.setText("Configurations could not be loaded.")
            QMessageBox.warning(self, "Invalid Configuration", "\n\n".join(errors))
        else:
            self.status.clear()

    def show_details(self, row):
        game = self.row_to_game.get(row)
        if game is None:
            default_background = default_background_path()
            if default_background:
                self.background.image = default_background[1]
                self.background.update()
            else:
                self.background.set_image(BACKGROUND_PATH)
            self.logo.show_placeholder("No game available")
            return
        game_background = find_background(game.source.parent)
        if game_background:
            self.background.image = game_background[1]
            self.background.update()
        else:
            default_background = default_background_path()
            if default_background:
                self.background.image = default_background[1]
                self.background.update()
            else:
                self.background.set_image(BACKGROUND_PATH)
        path = game.source.parent / "logo.png"
        if not path.exists():
            self.logo.show_placeholder(game.name)
            return
        logo = QPixmap(str(path))
        if logo.isNull():
            self.logo.show_placeholder(f"{game.name}\n\nLogo could not be loaded:\n{path}")
        else:
            self.logo.show_logo(logo)

    def start_game(self, *_):
        row = self.list.currentRow()
        game = self.row_to_game.get(row)
        if game is None:
            return
        try:
            command = build_command(game, ROOT)
            state_root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
            log_dir = state_root / "UZDeckQt"
            log_dir.mkdir(parents=True, exist_ok=True)
            # Separate log files avoid overwriting output from simultaneous games.
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", prefix="uzdoom-", suffix=".log",
                dir=log_dir, delete=False,
            ) as log:
                process = subprocess.Popen(
                    command, stdout=log, stderr=subprocess.STDOUT,
                    env=system_environment(),
                )
                log_path = Path(log.name)
        except (LauncherError, OSError) as exc:
            QMessageBox.critical(self, "Start failed", str(exc))
            return
        self.running.append((process, game.name, log_path))
        self.status.setText(f"{game.name} was started.")

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def check_controller(self):
        if self.controller is None:
            return
        try:
            pressed, _ = self.controller.read()
        except ControllerError as exc:
            self.controller.close()
            self.controller = None
            QMessageBox.warning(self, "Controller unavailable", str(exc))
            return
        modal = QApplication.activeModalWidget()
        for action in self.navigation.update(pressed, bool(modal or self.isActiveWindow()), time.monotonic()):
            if modal:
                if action in ("up", "down"):
                    modal.focusNextPrevChild(action == "down")
                elif action in ("left", "right"):
                    focused = modal.focusWidget()
                    if isinstance(focused, QComboBox) and focused.isEnabled():
                        if action == "left":
                            focused.setCurrentIndex(max(0, focused.currentIndex() - 1))
                        else:
                            focused.setCurrentIndex(
                                min(focused.count() - 1, focused.currentIndex() + 1)
                            )
                elif action == "a":
                    focused = modal.focusWidget()
                    if isinstance(focused, QComboBox) and focused.isEnabled():
                        focused.showPopup()
                    elif isinstance(focused, QPushButton) and focused.isEnabled():
                        def activate_button():
                            if (QApplication.activeModalWidget() is modal
                                    and focused.isVisible() and focused.isEnabled()):
                                focused.click()
                        # A button can open a nested modal event loop.
                        QTimer.singleShot(0, activate_button)
                    else:
                        modal.accept()
                    return
                elif action == "b":
                    modal.reject()
                    return
                continue
            if action in ("up", "down") and self.games:
                offset = -1 if action == "up" else 1
                row = self.list.currentRow()
                while 0 <= row + offset < self.list.count():
                    row += offset
                    if row in self.row_to_game:
                        self.list.setCurrentRow(row)
                        break
            elif action == "a":
                self.start_game()
            elif action == "b":
                self.close()
            elif action == "x":
                self.toggle_fullscreen()
            elif action == "y":
                self.refresh()
            elif action == "lb":
                # Leave the timer callback before entering a modal event loop.
                QTimer.singleShot(0, self.prompt_add_game)
                return
            elif action == "rb":
                QTimer.singleShot(0, self.prompt_edit_game)
                return
            elif action == "l3":
                QTimer.singleShot(0, self.prompt_remove_game)
                return

    def closeEvent(self, event):
        self.controller_timer.stop()
        if self.controller is not None:
            self.controller.close()
            self.controller = None
        super().closeEvent(event)

    def check_processes(self):
        running = []
        for process, name, log_path in self.running:
            result = process.poll()
            if result is None:
                running.append((process, name, log_path))
            elif result:
                QMessageBox.critical(
                    self, "Game exited",
                    f"{name} exited with error code {result}.\nLog: {log_path}",
                )
            else:
                self.status.setText(f"{name} was exited.")
        self.running = running


def main():
    parser = argparse.ArgumentParser(description="UZDeckQt")
    parser.add_argument("--fullscreen", action="store_true", help="Start in fullscreen")
    args, qt_args = parser.parse_known_args()
    app = QApplication([sys.argv[0], *qt_args])
    try:
        wad_directory, was_created = ensure_external_wad_directory()
    except LauncherError as exc:
        QMessageBox.critical(None, "WAD directory could not be created", str(exc))
    else:
        if was_created or not has_external_iwad(wad_directory):
            QMessageBox.information(
                None,
                "No IWADs found",
                "No IWADs were found.\n"
                "Copy all IWADs to ~/Games/UZDeckQt/WADS "
                "and restart UZDeckQt.\n\n"
                "Included:\n"
                "- doom2.wad / DOOM2.WAD\n"
                "- doom.wad / DOOM.WAD\n"
                "- freedoom2.wad\n"
                "- freedoom1.wad\n"
                "- extras.wad\n"
                "- masterlevels.wad\n"
                "- tnt.wad\n"
                "- plutonia.wad\n"
                "- nerve.wad\n"
                "- sigil.wad\n"
                "- sigil2.wad\n"
                "- iddm1.wad\n"
                "- id1.wad\n"
                "- id1-mus.wad\n"
                "- id1-res.wad\n"
                "- id1-tex.wad\n"
                "- id1-weap.wad\n"
                "- id24res.wad\n"
                "- voices.wad",
            )
    window = Launcher()
    if args.fullscreen or os.environ.get("SteamDeck") == "1":
        window.showFullScreen()
    else:
        window.show()
    if not window.games:
        wad_directory, _ = ensure_external_wad_directory()
        if has_external_iwad(wad_directory):
            QTimer.singleShot(0, window.prompt_add_game)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
