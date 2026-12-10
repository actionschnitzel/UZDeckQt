import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from launcher_core import (
    LauncherError, build_command, discover_games, ensure_flatpak_override,
    is_original_release, system_environment,
)
from controller import ControllerError, ControllerNavigation, ControllerReader


LAUNCHER_DIR = (
    Path(os.environ["APPIMAGE"]).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
ROOT = LAUNCHER_DIR.parent
XBOX_DIR = Path(__file__).resolve().parent / "XBOX"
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


class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Action Doom Launcher")
        self.resize(1000, 700)
        self.setMinimumSize(640, 480)
        self.games = []
        self.row_to_game = {}
        self.running = []
        self.navigation = ControllerNavigation()
        self.controller = None

        self.list = QListWidget()
        self.list.setAccessibleName("Spiele und Mods")
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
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
            (("CONTROLPAD", "LEFTSTICK"), "Auswählen"),
            (("A",), "Starten"),
            (("B",), "Beenden"),
            (("X",), "Vollbild"),
            (("Y",), "Aktualisieren"),
        ):
            for icon in icons:
                image = QLabel()
                image.setPixmap(QPixmap(str(XBOX_DIR / f"{icon}.png")).scaled(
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
            QMessageBox.warning(self, "Controller nicht verfügbar", str(exc))
        self.controller_timer = QTimer(self)
        self.controller_timer.timeout.connect(self.check_controller)
        self.controller_timer.start(30)
        self.refresh()
        self.list.setFocus()
        if self.background.image.isNull():
            QMessageBox.warning(
                self, "Hintergrundbild nicht verfügbar",
                "Das Hintergrundbild konnte nicht geladen werden:\n"
                f"{BACKGROUND_PATH}\n{LAUNCHER_DIR / 'bg.png'}",
            )
        try:
            ensure_flatpak_override(ROOT)
        except LauncherError as exc:
            QMessageBox.critical(self, "Flatpak-Freigabe fehlgeschlagen", str(exc))

    def refresh(self):
        selected = self.list.currentRow()
        selected_game = self.row_to_game.get(selected)
        self.games, errors = discover_games(LAUNCHER_DIR)
        self.list.clear()
        self.row_to_game = {}

        original_games = [game for game in self.games if is_original_release(game)]
        mod_games = [game for game in self.games if not is_original_release(game)]

        def add_header(text):
            item = QListWidgetItem(text)
            item.setBackground(QColor("#b00000"))
            item.setForeground(QColor("#ffffff"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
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
        if errors:
            self.status.setText("Konfigurationen konnten nicht geladen werden.")
            QMessageBox.warning(self, "Ungültige Konfiguration", "\n\n".join(errors))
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
            self.logo.show_placeholder("SPIELE-LOGO\nPlatzhalter")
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
            self.logo.show_placeholder(f"{game.name}\n\nSpiele-Logo (Platzhalter)")
            return
        logo = QPixmap(str(path))
        if logo.isNull():
            self.logo.show_placeholder(f"{game.name}\n\nLogo konnte nicht geladen werden:\n{path}")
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
            log_dir = state_root / "ActionDoomLauncher"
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
            QMessageBox.critical(self, "Start fehlgeschlagen", str(exc))
            return
        self.running.append((process, game.name, log_path))
        self.status.setText(f"{game.name} wurde gestartet.")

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
            QMessageBox.warning(self, "Controller nicht verfügbar", str(exc))
            return
        modal = QApplication.activeModalWidget()
        for action in self.navigation.update(pressed, bool(modal or self.isActiveWindow()), time.monotonic()):
            if modal:
                if action == "a":
                    modal.accept()
                elif action == "b":
                    modal.reject()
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
                    self, "Spiel beendet",
                    f"{name} wurde mit Fehlercode {result} beendet.\nProtokoll: {log_path}",
                )
            else:
                self.status.setText(f"{name} wurde beendet.")
        self.running = running


def main():
    parser = argparse.ArgumentParser(description="Action Doom Launcher")
    parser.add_argument("--fullscreen", action="store_true", help="Im Vollbild starten")
    args, qt_args = parser.parse_known_args()
    app = QApplication([sys.argv[0], *qt_args])
    window = Launcher()
    if args.fullscreen or os.environ.get("SteamDeck") == "1":
        window.showFullScreen()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
