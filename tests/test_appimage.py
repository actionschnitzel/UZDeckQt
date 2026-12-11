import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APPIMAGE = ROOT / "UZDeckQt.AppImage"
GIO_MODULES = (
    Path("/usr/lib/x86_64-linux-gnu/gio/modules/libdconfsettings.so"),
    Path("/usr/lib/x86_64-linux-gnu/gio/modules/libgvfsdbus.so"),
)


class AppImageTests(unittest.TestCase):
    @unittest.skipUnless(
        APPIMAGE.is_file() and shutil.which("unsquashfs")
        and all(module.is_file() for module in GIO_MODULES),
        "AppImage, unsquashfs oder Ubuntu-GIO-Module nicht verfügbar",
    )
    def test_system_gio_modules_load_with_packaged_libraries(self):
        offset = subprocess.check_output(
            [str(APPIMAGE), "--appimage-offset"], text=True
        ).strip()
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(
                ["unsquashfs", "-quiet", "-o", offset, "-d", temp,
                 str(APPIMAGE), "usr/bin/_internal/*"],
                check=True, capture_output=True, text=True,
            )
            environment = os.environ.copy()
            environment["LD_LIBRARY_PATH"] = str(Path(temp) / "usr/bin/_internal")
            result = subprocess.run(
                [sys.executable, "-c",
                 "import ctypes, sys; [ctypes.CDLL(path) for path in sys.argv[1:]]",
                 *map(str, GIO_MODULES)],
                env=environment, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
