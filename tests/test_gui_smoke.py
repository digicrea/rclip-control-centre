"""GUI smoke tests. Use only QtCore/QtGui/QtWidgets (the modules installed via APT)
and run on the 'offscreen' Qt platform, so no window appears."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from helpers import make_fake_rclip, make_photos  # noqa: E402


def wait_until(cond, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from rclip_control.core.config import Config
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        for k in ("FAKE_FAIL", "FAKE_HANG", "FAKE_STEP", "FAKE_PIDFILE"):
            os.environ.pop(k, None)
        self.rdir = self.tmp / "tools" / "Rclip"
        self.rdir.mkdir(parents=True)
        make_fake_rclip(self.rdir / "rclip-4.1.3-amd64.appimage", "4.1.3")
        self.coll = self.tmp / "Photos 2026"
        make_photos(self.coll, ["a.jpg", "b c.png", "sub/d.jpeg"])
        self.cfgdir = self.tmp / "cfg"
        self.cfg = Config(self.cfgdir)
        self.cfg.load()
        self.cfg["rclip_dir"] = str(self.rdir)
        self.cfg["selected_appimage"] = "rclip-4.1.3-amd64.appimage"
        self.cfg["collection_dir"] = str(self.coll)
        self.cfg.save()
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            w.close()
        self._td.cleanup()

    def make_window(self, **answers):
        from rclip_control.core.config import Config
        from rclip_control.gui.main_window import MainWindow
        cfg = Config(self.cfgdir)
        cfg.load()
        w = MainWindow(cfg)
        self.windows.append(w)
        w.calls = []
        w._warn = lambda t, x: w.calls.append(("warn", t, x))
        w._ask_yes_no = lambda t, x: (w.calls.append(("yesno", t, x)), answers.get("yesno", False))[1]
        w._ask_locate = lambda t, x: (w.calls.append(("locate", t, x)), False)[1]
        w.opened_locator = 0
        w.open_locator = lambda: setattr(w, "opened_locator", w.opened_locator + 1)
        w.show()
        return w

    def ready(self, w):
        self.assertTrue(wait_until(lambda: w.current is not None), "installation was not validated")

    def search(self, w, text="bird"):
        w.query_edit.setText(text)
        w.query_edit.returnPressed.emit()           # same signal as pressing Enter
        self.assertTrue(wait_until(lambda: w._search_worker is None and w.count_label.text() != ""), "search did not finish")

    def test_startup_validates_and_search_fills_table(self):
        w = self.make_window()
        self.ready(w)
        self.assertEqual(w.version_combo.count(), 1)
        self.assertIn("4.1.3", w.install_status.text())
        self.assertTrue(w.raw_check.isEnabled())
        self.assertTrue(w.search_btn.isEnabled())
        self.search(w)
        self.assertEqual(w.table.rowCount(), 3)
        self.assertEqual(w.count_label.text().split()[0], "3")
        paths = {w.table.item(r, 2).text() for r in range(3)}
        self.assertIn(str(self.coll / "b c.png"), paths)
        self.assertEqual(w.table.item(0, 0).text(), "0.300")
        self.assertEqual(w.calls, [])

    def test_options_reach_the_command_and_persist(self):
        w = self.make_window()
        self.ready(w)
        w.top_spin.setValue(2)
        w.noindex_check.setChecked(True)
        self.search(w)
        self.assertEqual(w.table.rowCount(), 2)
        cmd = [l for l in w.log.toPlainText().splitlines() if l.startswith("Command:")][0]
        self.assertIn("--no-indexing", cmd)
        self.assertIn("--top 2", cmd)
        w2 = self.make_window()
        self.assertEqual(w2.top_spin.value(), 2)
        self.assertTrue(w2.noindex_check.isChecked())
        self.assertEqual(w2.collection_edit.text(), str(self.coll))

    def test_first_run_opens_locator(self):
        self.cfg["rclip_dir"] = ""
        self.cfg.save()
        w = self.make_window()
        self.assertTrue(wait_until(lambda: w.opened_locator == 1))

    def test_moved_rclip_folder_warns_and_offers_locate(self):
        self.rdir.rename(self.tmp / "tools" / "Rclip-moved")
        w = self.make_window()
        self.assertTrue(wait_until(lambda: any(c[0] == "locate" for c in w.calls)))
        self.assertIn(str(self.rdir), w.calls[0][2])
        self.assertIsNone(w.current)
        self.assertFalse(w.search_btn.isEnabled())
        self.assertEqual(w.config["rclip_dir"], str(self.rdir), "stored setting must not be changed silently")

    def test_new_version_offer_decline_then_accept(self):
        make_fake_rclip(self.rdir / "rclip-4.2.0-amd64.appimage", "4.2.0")
        w = self.make_window(yesno=False)
        self.assertTrue(wait_until(lambda: any(c[0] == "yesno" for c in w.calls)))
        self.assertEqual(w.current.version, "4.1.3")
        self.assertEqual(w.config["selected_appimage"], "rclip-4.1.3-amd64.appimage")
        w2 = self.make_window(yesno=False)           # declined once: not asked again
        self.ready(w2)
        wait_until(lambda: False, 0.5)
        self.assertEqual([c for c in w2.calls if c[0] == "yesno"], [])
        w2.config["declined_switch"] = ""
        w2.recheck_installation()
        self.assertTrue(wait_until(lambda: any(c[0] == "yesno" for c in w2.calls)))
        w3 = self.make_window(yesno=True)
        w3.config["declined_switch"] = ""
        w3.recheck_installation()
        self.assertTrue(wait_until(lambda: w3.current is not None and w3.current.version == "4.2.0"))
        self.assertEqual(w3.config["selected_appimage"], "rclip-4.2.0-amd64.appimage")
        self.assertTrue((self.rdir / "rclip-4.1.3-amd64.appimage").exists())

    def test_version_picker_switches_and_saves(self):
        make_fake_rclip(self.rdir / "rclip-4.2.0-amd64.appimage", "4.2.0")
        w = self.make_window(yesno=False)
        self.ready(w)
        wait_until(lambda: w.version_combo.count() == 2)
        w.version_combo.setCurrentIndex(w.version_combo.findText("Rclip 4.2.0", flags=__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.MatchFlag.MatchStartsWith))
        self.assertEqual(w.current.version, "4.2.0")
        self.assertEqual(w.config["selected_appimage"], "rclip-4.2.0-amd64.appimage")

    def test_install_and_collection_must_differ(self):
        w = self.make_window()
        self.ready(w)
        w.set_collection(str(self.rdir))
        self.assertEqual(w.calls[-1][0], "warn")
        self.assertEqual(w.config["collection_dir"], str(self.coll))
        w.set_collection(str(self.tmp))              # contains the install folder: asks, answer No
        self.assertEqual(w.calls[-1][0], "yesno")
        self.assertEqual(w.config["collection_dir"], str(self.coll))

    def test_failure_is_reported(self):
        os.environ["FAKE_FAIL"] = "1"
        w = self.make_window()
        self.ready(w)
        w.query_edit.setText("x")
        w.start_search()
        self.assertTrue(wait_until(lambda: w._search_worker is None and w.calls))
        self.assertEqual(w.calls[-1][0], "warn")
        self.assertIn("boom", w.calls[-1][2])
        self.assertTrue(w.search_btn.isEnabled())

    def test_cancel(self):
        os.environ["FAKE_HANG"] = "1"
        os.environ["FAKE_PIDFILE"] = str(self.tmp / "pid")
        w = self.make_window()
        self.ready(w)
        w.query_edit.setText("x")
        w.start_search()
        self.assertTrue(wait_until(lambda: w.busy and w.cancel_btn.isVisible() and (self.tmp / "pid").exists()))
        self.assertFalse(w.search_btn.isEnabled())
        w.cancel_search()
        self.assertTrue(wait_until(lambda: not w.busy, 15))
        self.assertEqual(w.status_label.text(), "Search cancelled.")
        self.assertTrue(w.search_btn.isEnabled())
        self.assertEqual(w.table.rowCount(), 0)

    def test_empty_query_and_missing_collection(self):
        w = self.make_window()
        self.ready(w)
        w.query_edit.setText("   ")
        w.start_search()
        self.assertFalse(w.busy)
        self.assertIn("query", w.status_label.text())
        w.config["collection_dir"] = str(self.tmp / "gone")
        w.query_edit.setText("bird")
        w.start_search()
        self.assertEqual(w.calls[-1][0], "warn")

    def test_locator_dialog_finds_and_verifies(self):
        from rclip_control.core.config import Config
        from rclip_control.gui.locator_dialog import LocatorDialog
        (self.tmp / "empty" / "rclip").mkdir(parents=True)      # a decoy folder with the right name
        cfg = Config(self.cfgdir)
        cfg.load()
        dlg = LocatorDialog(None, cfg, "rclip")
        dlg.set_roots([self.tmp])
        dlg.start_search()
        self.assertTrue(wait_until(lambda: dlg._worker is None, 30))
        self.assertEqual(dlg.tree.topLevelItemCount(), 2)
        rows = {dlg.tree.topLevelItem(i).text(0): dlg.tree.topLevelItem(i).text(1) for i in range(2)}
        self.assertTrue(rows[str(self.rdir)].startswith("Valid: Rclip 4.1.3"))
        self.assertTrue(rows[str(self.tmp / "empty" / "rclip")].startswith("Not usable"))
        self.assertTrue(dlg.ok_btn.isEnabled(), "the valid folder should be preselected")
        dlg.tree.clearSelection()
        for i in range(2):
            if dlg.tree.topLevelItem(i).text(0).endswith("rclip") and "empty" in dlg.tree.topLevelItem(i).text(0):
                dlg.tree.setCurrentItem(dlg.tree.topLevelItem(i))
        self.assertFalse(dlg.ok_btn.isEnabled(), "an unverified folder cannot be confirmed")
        for i in range(2):
            if dlg.tree.topLevelItem(i).text(0) == str(self.rdir):
                dlg.tree.setCurrentItem(dlg.tree.topLevelItem(i))
        dlg.accept()
        self.assertEqual(dlg.chosen.directory, self.rdir)

    def test_locator_nothing_found_message(self):
        from rclip_control.core.config import Config
        from rclip_control.gui.locator_dialog import LocatorDialog
        cfg = Config(self.cfgdir)
        cfg.load()
        dlg = LocatorDialog(None, cfg, "no-such-folder-name")
        dlg.set_roots([self.tmp])
        dlg.start_search()
        self.assertTrue(wait_until(lambda: dlg._worker is None, 30))
        self.assertIn("No folder with that name", dlg.status.text())


if __name__ == "__main__":
    unittest.main()
