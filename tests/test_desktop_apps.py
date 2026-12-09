import tempfile
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rclip_control.core.desktop_apps import (
    build_launch_args, discover_image_viewers, DesktopApplication,
)


class DesktopApplicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.apps = Path(self.tmp.name) / "applications"
        self.apps.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write_app(self, filename, content):
        path = self.apps / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_discovers_image_application_and_expands_multiple_files(self):
        desktop_file = self.write_app("org.example.Viewer.desktop", """[Desktop Entry]
Type=Application
Name=Example Viewer
Exec=/usr/bin/true %F
TryExec=/usr/bin/true
Icon=image-x-generic
MimeType=image/jpeg;image/png;
Categories=Graphics;Viewer;
""")
        apps = discover_image_viewers(directories=[self.apps], environ={"XDG_CURRENT_DESKTOP": "KDE"})
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0].desktop_id, "org.example.Viewer.desktop")
        self.assertEqual(apps[0].desktop_file, desktop_file)
        program, args = build_launch_args(apps[0], ["/tmp/a b.jpg", "/tmp/c.jpg"])
        self.assertEqual(program, "/usr/bin/true")
        self.assertEqual(args, ["/tmp/a b.jpg", "/tmp/c.jpg"])

    def test_ignores_hidden_and_non_image_apps(self):
        self.write_app("hidden.desktop", """[Desktop Entry]
Type=Application
Name=Hidden Viewer
Exec=/usr/bin/true %F
TryExec=/usr/bin/true
MimeType=image/jpeg;
Hidden=true
""")
        self.write_app("terminal.desktop", """[Desktop Entry]
Type=Application
Name=Terminal
Exec=/usr/bin/true
TryExec=/usr/bin/true
Categories=System;TerminalEmulator;
""")
        apps = discover_image_viewers(directories=[self.apps], environ={"XDG_CURRENT_DESKTOP": "KDE"})
        self.assertEqual(apps, [])

    def test_uri_field_code_and_single_file_limit(self):
        app = DesktopApplication("x.desktop", "Viewer", "/usr/bin/true %U", "", Path("/tmp/x.desktop"))
        program, args = build_launch_args(app, ["/tmp/a b.jpg", "/tmp/c.jpg"])
        self.assertEqual(program, "/usr/bin/true")
        self.assertEqual(args, ["file:///tmp/a%20b.jpg", "file:///tmp/c.jpg"])
        single = DesktopApplication("one.desktop", "Single", "/usr/bin/true %f", "", Path("/tmp/one.desktop"))
        with self.assertRaisesRegex(ValueError, "only declares support for one file"):
            build_launch_args(single, ["/tmp/a.jpg", "/tmp/b.jpg"])

    def test_missing_file_argument_is_appended(self):
        app = DesktopApplication("x.desktop", "Viewer", "/usr/bin/true --new-window", "", Path("/tmp/x.desktop"))
        program, args = build_launch_args(app, ["/tmp/photo one.jpg"])
        self.assertEqual(program, "/usr/bin/true")
        self.assertEqual(args, ["--new-window", "/tmp/photo one.jpg"])


if __name__ == "__main__":
    unittest.main()
