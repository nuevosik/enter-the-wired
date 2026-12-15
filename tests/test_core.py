import os
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication, QLabel, QPlainTextEdit

from core import steam_helpers
from core.appinfo_editor import AppInfoEditor
from core.tasks import download_depots_task as ddt
from core.tasks.process_zip_task import ProcessZipTask
from ui.dialogs.online_guide import OnlineGuideDialog
from ui.dialogs.steam_repair import MillenniumRepairDialog
from utils.steam_manifest import build_acf_content
from utils.task_runner import TaskRunner


class LuaParseTest(unittest.TestCase):
    def test_parse_lua_extracts_app_depot_dlc_and_size(self):
        lua = (
            'addappid(12345,0,"appkey") -- Test Game\n'
            'addappid(67890,0,"depotkey")\n'
            'addappid(11111) -- DLC One\n'
            'setManifestid(67890,"999",123456)\n'
        )
        data = {}
        ProcessZipTask._parse_lua(lua, data)
        self.assertEqual(data["appid"], "12345")
        self.assertEqual(data["game_name"], "Test Game")
        self.assertEqual(data["depots"]["67890"]["key"], "depotkey")
        self.assertEqual(data["dlcs"]["11111"], "DLC One")
        self.assertEqual(data["manifest_sizes"]["67890"], "123456")


class AcfTest(unittest.TestCase):
    def test_build_acf_content_escapes_and_lists_depot(self):
        game_data = {
            "appid": "123",
            "game_name": 'My "Game"',
            "installdir": "MyGame",
            "selected_depots_list": ["100"],
            "manifests": {"100": "777"},
            "depots": {"100": {"size": "42"}},
        }
        acf = build_acf_content(game_data, 42, "MyGame", include_depots=True)
        self.assertIn('"name"\t\t"My \\"Game\\""', acf)
        self.assertIn('"installdir"\t\t"MyGame"', acf)
        self.assertIn('"100"', acf)
        self.assertIn('"manifest"\t\t"777"', acf)
        self.assertIn('"size"\t\t"42"', acf)


class AppInfoEditorTest(unittest.TestCase):
    @staticmethod
    def _build_appinfo(vdf_data: bytes = b"abc") -> bytes:
        entry = (
            struct.pack("<IIIIQ", 100, 60 + len(vdf_data), 0, 0, 0)
            + b"\x00" * 20
            + struct.pack("<I", 0)
            + b"\x00" * 20
            + vdf_data
        )
        string_table = b"strtab"
        offset = 16 + len(entry) + 4
        return (
            struct.pack("<IIQ", 0x29, 1, offset)
            + entry
            + struct.pack("<I", 0)
            + string_table
        )

    def test_roundtrip_and_token_update_is_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "appinfo.vdf"
            path.write_bytes(self._build_appinfo())

            editor = AppInfoEditor(path)
            self.assertTrue(editor.read_appinfo())
            self.assertTrue(editor.set_token(100, 123456))
            self.assertTrue(editor.set_token(200, 654321))
            self.assertTrue(editor.write_appinfo())

            self.assertEqual([p.name for p in Path(td).iterdir()], ["appinfo.vdf"])

            reloaded = AppInfoEditor(path)
            self.assertTrue(reloaded.read_appinfo())
            self.assertEqual(len(reloaded.apps), 2)
            self.assertEqual(reloaded.get_app(100)["pics_token"], 123456)
            self.assertEqual(reloaded.get_app(200)["pics_token"], 654321)
            self.assertEqual(reloaded.string_table_data, b"strtab")


class GreenLumaTest(unittest.TestCase):
    def test_donor_allocation_preserves_and_frees_slots(self):
        with tempfile.TemporaryDirectory() as td:
            steam_path = os.path.join(td, "steam")
            app_list = os.path.join(steam_path, "AppList")
            os.makedirs(app_list)
            ini_path = Path(app_list) / "AppList.ini"

            for appid in ("111", "222", "333", "444"):
                steam_helpers.write_greenluma_applist_ini(app_list, appid)

            ini = ini_path.read_text(encoding="utf-8")
            self.assertIn("480 = 111", ini)
            self.assertIn("90 = 222", ini)
            self.assertIn("7 = 333", ini)
            self.assertNotIn("444", ini)

            with mock.patch.object(steam_helpers, "get_greenluma_dir", return_value=None):
                removed = steam_helpers.remove_greenluma_applist_mapping(
                    steam_path, "222"
                )
            self.assertEqual(removed, 1)
            ini = ini_path.read_text(encoding="utf-8")
            self.assertNotIn("222", ini)
            self.assertIn("480 = 111", ini)

            steam_helpers.write_greenluma_applist_ini(app_list, "444")
            ini = ini_path.read_text(encoding="utf-8")
            self.assertIn("90 = 444", ini)


class MillenniumRepairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_detection_is_linux_only_and_finds_known_paths(self):
        with mock.patch.object(steam_helpers.sys, "platform", "win32"):
            self.assertEqual(steam_helpers.find_millennium_installation(), [])

        existing = {"/usr/lib/millennium", "/usr/bin/steam.millennium.bak"}
        env = {"XDG_CONFIG_HOME": "/cfg", "XDG_DATA_HOME": "/data"}
        with (
            mock.patch.object(steam_helpers.sys, "platform", "linux"),
            mock.patch.dict(steam_helpers.os.environ, env),
            mock.patch.object(
                steam_helpers.os.path,
                "exists",
                side_effect=lambda path: path in existing,
            ),
        ):
            found = steam_helpers.find_millennium_installation()
        self.assertEqual(
            found, ["/usr/lib/millennium", "/usr/bin/steam.millennium.bak"]
        )

    def test_dialog_contains_paths_commands_and_link(self):
        dialog = MillenniumRepairDialog(detected_paths=["/usr/lib/millennium"])
        texts = "\n".join(label.text() for label in dialog.findChildren(QLabel))
        commands = [box.toPlainText() for box in dialog.findChildren(QPlainTextEdit)]
        self.assertIn("/usr/lib/millennium", texts)
        self.assertIn(steam_helpers.MILLENNIUM_UNINSTALL_URL, texts)
        self.assertIn(steam_helpers.MILLENNIUM_UNINSTALL_COMMAND, commands)
        self.assertIn(steam_helpers.MILLENNIUM_UNINSTALL_COMMAND_FISH, commands)
        dialog.deleteLater()


class OnlineGuideDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_online_guide_contains_links_and_warning(self):
        dialog = OnlineGuideDialog()
        labels = dialog.findChildren(QLabel)
        text = "\n".join(label.text() for label in labels)
        self.assertIn("Steamworks", text)
        self.assertIn("launchers externos", text)
        self.assertIn("SLSonline", text)
        self.assertIn("Unsteam", text)
        self.assertIn("Online Fix", text)
        self.assertIn("instale apenas em jogos compatíveis", text)
        self.assertIn("ferramentas para jogos Steamworks no Windows", text)
        self.assertIn("https://www.youtube.com/watch?v=b2kVDJS0JU4", text)
        self.assertIn("https://github.com/ZzEdovec/onlinefix-linux", text)
        dialog.deleteLater()


class PyQtTaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_download_error_emits_tuple_and_not_completed(self):
        task = ddt.DownloadDepotsTask()
        errors = []
        completed = []
        task.error.connect(errors.append)
        task.completed.connect(lambda: completed.append(True))
        with mock.patch.object(ddt, "ensure_dotnet_availability", return_value=False):
            task.run({"appid": "1"}, [], "")
        self.assertEqual(len(errors), 1)
        self.assertIs(errors[0][0], RuntimeError)
        self.assertEqual(completed, [])

    def test_failed_download_cleans_its_keys_file(self):
        with tempfile.TemporaryDirectory() as td:
            task = ddt.DownloadDepotsTask()
            errors = []
            task.error.connect(errors.append)
            game_data = {
                "appid": "1",
                "game_name": "Game",
                "depots": {"100": {"key": "secret"}},
                "manifests": {},
            }
            with (
                mock.patch.object(ddt, "ensure_dotnet_availability", return_value=True),
                mock.patch.object(ddt, "get_work_dir", return_value=Path(td)),
                mock.patch.object(ddt, "get_dotnet_path", return_value="dotnet"),
            ):
                task.run(game_data, ["100"], td)
            self.assertEqual(len(errors), 1)
            self.assertEqual(list(Path(td).glob("mistwalker_keys_*")), [])

    def test_worker_error_and_cleanup_complete_unblock_event_loop(self):
        loop = QEventLoop()
        errors = []
        started = threading.Event()
        release = threading.Event()

        def boom():
            started.set()
            release.wait(2)
            raise ValueError("boom")

        runner = TaskRunner()
        runner.cleanup_complete.connect(loop.quit)
        worker = runner.run(boom)
        worker.error.connect(errors.append)
        self.assertTrue(started.wait(2))
        release.set()

        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(2000)
        loop.exec()
        timeout.stop()

        self.assertTrue(errors)
        self.assertIs(errors[0][0], ValueError)


if __name__ == "__main__":
    unittest.main()
