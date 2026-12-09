import json
import os
import signal
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import HELP_TEXT, make_fake_rclip, make_photos  # noqa: E402
from rclip_control.core import discovery, locator, paths, runner  # noqa: E402
from rclip_control.core.config import Config  # noqa: E402


def _alive(pid: int) -> bool:
    """True if the process exists and is not a zombie (an unreaped dead process)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        for k in ("FAKE_FAIL", "FAKE_HANG", "FAKE_STEP", "FAKE_PIDFILE"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._td.cleanup()


class ConfigTests(Tmp):
    def test_roundtrip_and_unknown_keys(self):
        c = Config(self.tmp)
        c.load()
        c["top"] = 25
        c["collection_dir"] = "/photos/a b"
        c["future_key"] = {"x": 1}
        self.assertIsNone(c.save())
        c2 = Config(self.tmp)
        c2.load()
        self.assertEqual(c2["top"], 25)
        self.assertEqual(c2["collection_dir"], "/photos/a b")
        self.assertEqual(c2["future_key"], {"x": 1})

    def test_damaged_file_is_kept_not_overwritten(self):
        (self.tmp / "config.json").write_text("{not json")
        c = Config(self.tmp)
        c.load()
        self.assertIsNotNone(c.load_warning)
        self.assertEqual(c["top"], 10)
        broken = list(self.tmp.glob("config.json.broken-*"))
        self.assertEqual(len(broken), 1)
        self.assertEqual(broken[0].read_text(), "{not json")

    def test_wrong_types_fall_back_to_defaults(self):
        (self.tmp / "config.json").write_text(json.dumps({"top": True, "no_indexing": 1, "rclip_dir": "/x"}))
        c = Config(self.tmp)
        c.load()
        self.assertEqual(c["top"], 10)
        self.assertFalse(c["no_indexing"])
        self.assertEqual(c["rclip_dir"], "/x")


class DiscoveryTests(Tmp):
    def test_version_parsing_and_ordering(self):
        self.assertEqual(discovery.parse_version_output("rclip 4.1.3\n"), "4.1.3")
        self.assertIsNone(discovery.parse_version_output("hello 1.0"))
        self.assertGreater(discovery.version_key("4.10.0"), discovery.version_key("4.9.9"))

    def test_capabilities_from_real_help(self):
        caps = discovery.parse_capabilities(HELP_TEXT)
        for flag in ("--json", "--null", "--top", "--no-indexing", "--experimental-raw-support",
                     "--include-hidden", "--interactive", "--filepath-only", "--exclude-dir"):
            self.assertTrue(caps.has(flag), flag)
        self.assertEqual(caps.machine_format(), "json")
        self.assertFalse(caps.has("--does-not-exist"))
        self.assertEqual(discovery.parse_capabilities(HELP_TEXT.replace("--json", "--jsonx")).machine_format(), "null")

    def test_scan_finds_versions_any_name_any_case(self):
        make_fake_rclip(self.tmp / "rclip-4.1.3-amd64.appimage", "4.1.3")
        make_fake_rclip(self.tmp / "Rclip_new.AppImage", "4.2.0")
        make_fake_rclip(self.tmp / "other-tool.AppImage", "1.0")
        (self.tmp / "notes.txt").write_text("hi")
        res = discovery.scan_directory(self.tmp)
        self.assertEqual([i.version for i in res.valid_installs], ["4.2.0", "4.1.3"])
        self.assertEqual(discovery.best_install(res.installs).path.name, "Rclip_new.AppImage")
        self.assertEqual(len(res.skipped), 1)
        self.assertIn("other-tool.AppImage", res.skipped[0])
        self.assertTrue(res.valid_installs[0].caps.has("--json"))

    def test_not_executable_gives_explanation_and_is_not_changed(self):
        p = make_fake_rclip(self.tmp / "rclip-1.0-amd64.appimage")
        p.chmod(0o644)
        res = discovery.scan_directory(self.tmp)
        self.assertFalse(res.installs[0].valid)
        self.assertIn("executable", res.installs[0].problem)
        self.assertEqual(p.stat().st_mode & 0o111, 0)

    def test_broken_appimage(self):
        p = self.tmp / "rclip-broken.appimage"
        p.write_text("#!/bin/sh\necho 'fuse: failed to exec fusermount' >&2\nexit 1\n")
        p.chmod(0o755)
        res = discovery.scan_directory(self.tmp)
        self.assertFalse(res.installs[0].valid)
        self.assertIn("FUSE", res.installs[0].problem)

    def test_not_an_executable_format(self):
        p = self.tmp / "rclip-garbage.appimage"
        p.write_bytes(b"\x00\x01\x02 not a program")
        p.chmod(0o755)
        res = discovery.scan_directory(self.tmp)
        self.assertFalse(res.installs[0].valid)

    def test_empty_and_missing_folder(self):
        self.assertIsNotNone(discovery.scan_directory(self.tmp).error)
        self.assertIsNotNone(discovery.scan_directory(self.tmp / "nope").error)


class RunnerTests(Tmp):
    def setUp(self):
        super().setUp()
        self.exe = make_fake_rclip(self.tmp / "rclip-4.1.3-amd64.appimage")
        self.caps = discovery.parse_capabilities(HELP_TEXT)
        self.coll = self.tmp / "my photos & \"stuff\""
        self.coll.mkdir()

    def req(self, query="bird", **kw):
        return runner.SearchRequest(self.exe, self.caps, self.coll, query, **kw)

    def test_command_is_a_list_with_query_after_separator(self):
        cmd = runner.build_command(self.req("--top 5 -f ; rm -rf /", top=7, no_indexing=True, raw=True))
        self.assertEqual(cmd.args[-2:], ["--", "--top 5 -f ; rm -rf /"])
        self.assertIn("--no-indexing", cmd.args)
        self.assertIn("--experimental-raw-support", cmd.args)
        self.assertEqual(cmd.args[cmd.args.index("--top") + 1], "7")
        self.assertEqual(cmd.fmt, "json")

    def test_unsupported_option_is_reported_not_silent(self):
        caps = discovery.parse_capabilities(HELP_TEXT.replace("--experimental-raw-support", "--xx"))
        cmd = runner.build_command(runner.SearchRequest(self.exe, caps, self.coll, "bird", raw=True))
        self.assertNotIn("--experimental-raw-support", cmd.args)
        self.assertEqual(len(cmd.notes), 1)

    def test_empty_query(self):
        res = runner.search(self.req("   "))
        self.assertIn("query", res.error)

    def test_search_json_with_awkward_filenames(self):
        names = ["a b.jpg", "quote\"s.png", "new\nline.jpg", "sub dir/ü ñ.jpeg", ".hidden.jpg"]
        make_photos(self.coll, names)
        res = runner.search(self.req(top=10))
        self.assertIsNone(res.error, res.error)
        got = sorted(Path(h.path).relative_to(self.coll).as_posix() for h in res.hits)
        self.assertEqual(got, sorted(n for n in names if not n.startswith(".")))
        self.assertTrue(all(isinstance(h.score, float) for h in res.hits))
        self.assertEqual(len(res.hits), 4)

    def test_top_limits_results(self):
        make_photos(self.coll, [f"{i}.jpg" for i in range(6)])
        self.assertEqual(len(runner.search(self.req(top=3)).hits), 3)

    def test_zero_results(self):
        make_photos(self.coll, ["a.jpg"])
        res = runner.search(self.req("nothing"))
        self.assertIsNone(res.error)
        self.assertEqual(res.hits, [])

    def test_progress_lines_split_on_carriage_return(self):
        make_photos(self.coll, [f"{i}.jpg" for i in range(5)])
        seen = []
        res = runner.search(self.req(), on_stderr=seen.append)
        progress = [runner.parse_progress(l) for l in seen if runner.parse_progress(l)]
        self.assertEqual(progress[-1], (5, 5))
        self.assertEqual(len(progress), 5)
        self.assertTrue(any("checking images" in l for l in seen))
        self.assertEqual(seen, res.stderr_lines)

    def test_no_indexing_means_no_progress(self):
        make_photos(self.coll, ["a.jpg"])
        res = runner.search(self.req(no_indexing=True))
        self.assertEqual(res.stderr_lines, [])

    def test_null_format_fallback(self):
        caps = discovery.parse_capabilities(HELP_TEXT.replace("--json", "--jsonx"))
        make_photos(self.coll, ["a b.jpg", "c.jpg"])
        res = runner.search(runner.SearchRequest(self.exe, caps, self.coll, "x"))
        self.assertIsNone(res.error)
        self.assertEqual(len(res.hits), 2)
        self.assertIn("--null", res.command)

    def test_nonzero_exit_gives_message(self):
        os.environ["FAKE_FAIL"] = "1"
        res = runner.search(self.req())
        self.assertIn("exit code 3", res.error)
        self.assertIn("boom", res.error)
        self.assertEqual(res.hits, [])

    def test_missing_collection(self):
        res = runner.search(runner.SearchRequest(self.exe, self.caps, self.tmp / "gone", "x"))
        self.assertIn("does not exist", res.error)

    def test_bad_json(self):
        with self.assertRaises(runner.SearchError):
            runner.parse_output("json", b"{not json")
        with self.assertRaises(runner.SearchError):
            runner.parse_output("json", b'[{"score": 1}]')

    def test_cancel_stops_process_and_children(self):
        make_photos(self.coll, ["a.jpg"])
        pidfile = self.tmp / "child.pid"
        os.environ["FAKE_HANG"] = "1"
        os.environ["FAKE_PIDFILE"] = str(pidfile)
        cancel = threading.Event()
        holder = {}
        t = threading.Thread(target=lambda: holder.setdefault("r", runner.search(self.req(), cancel=cancel, grace=3)))
        t.start()
        for _ in range(100):
            if pidfile.exists() and pidfile.read_text():
                break
            time.sleep(0.05)
        child = int(pidfile.read_text())
        started = time.monotonic()
        cancel.set()
        t.join(timeout=15)
        self.assertFalse(t.is_alive())
        self.assertTrue(holder["r"].cancelled)
        self.assertLess(time.monotonic() - started, 8)
        time.sleep(0.3)
        self.assertFalse(_alive(child), "the child process of the AppImage is still running")


class LocatorTests(Tmp):
    def test_finds_nested_folder_case_insensitive_and_skips_rules(self):
        (self.tmp / "Apps" / "Rclip").mkdir(parents=True)
        (self.tmp / ".hidden" / "rclip").mkdir(parents=True)
        (self.tmp / "node_modules" / "rclip").mkdir(parents=True)
        (self.tmp / "deep" / "a" / "b" / "c" / "d" / "e" / "f" / "rclip").mkdir(parents=True)
        (self.tmp / "other" / "RCLIP-old").mkdir(parents=True)
        (self.tmp / "other" / "RCLIP-old" / "rclip-inside").mkdir()
        found = sorted(p.relative_to(self.tmp).as_posix() for p in locator.find_folders("rclip", [self.tmp], blocked=set()))
        self.assertEqual(found, ["Apps/Rclip", "other/RCLIP-old"])

    def test_symlinks_not_followed(self):
        real = self.tmp / "real" / "rclip"
        real.mkdir(parents=True)
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "link").symlink_to(self.tmp / "real", target_is_directory=True)
        found = list(locator.find_folders("rclip", [outside], blocked=set()))
        self.assertEqual(found, [])

    def test_blocked_mount_not_entered(self):
        (self.tmp / "net" / "rclip").mkdir(parents=True)
        (self.tmp / "local" / "rclip").mkdir(parents=True)
        found = list(locator.find_folders("rclip", [self.tmp], blocked={str(self.tmp.resolve() / "net")}))
        self.assertEqual([p.parent.name for p in found], ["local"])

    def test_cancel(self):
        (self.tmp / "a" / "rclip").mkdir(parents=True)
        ev = threading.Event()
        ev.set()
        self.assertEqual(list(locator.find_folders("rclip", [self.tmp], cancel=ev, blocked=set())), [])

    def test_nested_roots_are_deduplicated(self):
        (self.tmp / "Documents").mkdir()
        self.assertEqual(locator.dedupe_roots([self.tmp, self.tmp / "Documents"]), [self.tmp.resolve()])

    def test_mountinfo_parsing(self):
        text = (
            "36 25 0:32 / /mnt/nas rw,relatime shared:1 - nfs4 server:/export rw\n"
            "40 25 0:40 / /home/u/my\\040drive rw - fuse.sshfs u@h:/ rw\n"
            "41 25 8:1 / /data rw - ext4 /dev/sda1 rw\n"
            "42 25 8:2 / /media/ntfs rw - fuseblk /dev/sdb1 rw\n"
        )
        self.assertEqual(locator.parse_mountinfo(text), {"/mnt/nas", "/home/u/my drive"})

    def test_default_roots_never_include_filesystem_root(self):
        self.assertNotIn(Path("/"), locator.default_roots())


class PathGuardTests(Tmp):
    def test_relations(self):
        a = self.tmp / "Rclip"
        b = self.tmp / "photos"
        a.mkdir()
        b.mkdir()
        self.assertIsNone(paths.directory_relation(a, b))
        self.assertEqual(paths.directory_relation(a, a), "same")
        self.assertEqual(paths.directory_relation(a, self.tmp), "collection_contains_install")
        self.assertEqual(paths.directory_relation(self.tmp, a), "install_contains_collection")
        self.assertIsNone(paths.directory_relation("", b))


if __name__ == "__main__":
    unittest.main()
