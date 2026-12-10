# Übergabe: Action Doom Launcher als AppImage

## Ziel und Einschränkungen

- Ein gut bedienbarer Doom-Launcher für das Steam Deck mit Controller und Qt.
- Auf SteamOS soll nichts installiert werden; insbesondere kein Python-venv und
  keine separat zu installierenden Python-Module.
- Die bestehende Python-/Qt-Oberfläche soll erhalten bleiben. Der Launcher soll
  als AppImage ausgeliefert werden, das seine Python- und GUI-Abhängigkeiten
  mitbringt. Eine Umstellung auf C++ ist nicht vorgesehen.
- Das Steam Deck benötigt Linux-x86-64-Binärdateien. Der bisherige Rechner war
  ARM64; Architektur und Betriebssystem des neuen Build-Rechners prüfen.

## Aktueller Stand

- Der Launcher ist bisher in Python/PySide6 geschrieben. Auf dem Steam Deck
  scheitert `start-launcher.sh`, weil PySide6 nicht vorhanden ist.
- `main.py`, `launcher_core.py` und `controller.py` enthalten die bisherige
  Oberfläche, Startlogik und Controller-Unterstützung.
- 25 YAML-Konfigurationen liegen in eigenen Unterordnern, z. B.
  `heretic/heretic.yaml`, mit jeweiligem `config/` und `savegames/`.
- WAD-/PK3-/IWAD-/IPK3-Dateien wurden in den Launcher-Ordner kopiert;
  gemeinsame WADs liegen in `WADS/`, Heretic-/Hexen-Dateien in
  `heretic plus hexen/`. Die Originale außerhalb bleiben erhalten.
- `ActionDoomLauncher.AppImage` wurde unter Linux x86-64 in einer
  Ubuntu-22.04-Buildumgebung erstellt. Python, PySide6, PyYAML und SDL2 sind
  enthalten; die Spieledateien bleiben außerhalb.
- Der normale Start und `APPIMAGE_EXTRACT_AND_RUN=1` wurden auf dem Build-PC
  geprüft. Flatpak-Freigabe und Pfadauflösung wurden mit einem isolierten
  Flatpak-Teststub geprüft; UZDoom ist auf diesem PC nicht installiert.

## Nächste Schritte

- [x] Auf dem Ubuntu-PC Architektur und Build-Werkzeuge prüfen und ein
      Linux-x86-64-AppImage bauen. Es soll Python, PySide6, PyYAML und die
      benötigten Bibliotheken für Controller-Unterstützung mitbringen; auf
      SteamOS sollen weder Module noch ein venv installiert werden müssen.
- [ ] Kompatibilität der gebündelten Laufzeit mit SteamOS berücksichtigen und
      die Lizenzen der mitgelieferten Komponenten beachten.
- [x] Das AppImage im `ActionDoomLauncher`-Ordner bereitstellen. YAML-Dateien,
      WADs, Configs und Saves bleiben außerhalb des AppImages und beschreibbar.
      Die Pfadauflösung muss sich beim AppImage-Start am tatsächlichen Ort der
      AppImage-Datei orientieren, nicht am temporären Einhängeverzeichnis.
- [x] Bestehende YAML-Dateien unverändert unterstützen: relative Pfade beziehen
      sich auf den jeweiligen YAML-Ordner; Ladereihenfolge, Configs und Saves
      müssen erhalten bleiben.
- [x] Die bestehende Flatpak-Logik erhalten: Beim Öffnen und vor jedem
      Spielstart die dauerhafte Benutzerfreigabe für den übergeordneten
      Doom-Ordner prüfen, bei Bedarf setzen und erneut prüfen:
      `flatpak override --user org.zdoom.UZDoom --filesystem="$DOOM_ROOT"`.
      Fehler anzeigen und einen Spielstart bei fehlender Freigabe verhindern.
- [ ] Gamepad-Bedienung, Hotplug, Fokusverhalten, Touch, Tastatur und Vollbild
      auf dem Steam Deck berücksichtigen. Aktuelle Belegung steht in `README.md`.
- [ ] Spielstart und Rückkehr zum Launcher auf einem echten Steam Deck im
      Desktop- und Gaming-Modus testen. Bisher wurde nur mit einem virtuellen
      Controller getestet, nicht auf echter Steam-Deck-Hardware.
- [x] Die bestehende Python-Version und alle Spielstände bewahren. Keine
      Originaldateien oder Spielstände löschen.
- [ ] AppImage-Start über Steam und bei fehlender FUSE-Unterstützung prüfen;
      eventuellen temporären Speicherbedarf transparent machen.
- [x] Startskript und `README.md` an die AppImage-Lösung anpassen.

Die bisherigen Python-Tests stehen unter `tests/`. Vor Änderungen die vorhandene
Implementierung und die aktuellen Dateien erneut prüfen.
