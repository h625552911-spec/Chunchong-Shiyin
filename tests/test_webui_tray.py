# SPDX-License-Identifier: MPL-2.0
import ctypes
import os
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src import bilisegment_webui as web
from src import webui_tray as tray


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.jobs = web.JobStore()
        self.url = "http://127.0.0.1:18876/"
        self.controller = tray.TrayController(self.jobs, self.url, web.LOG_FILE, False)

    def test_mode_and_project_are_independent(self):
        name = tray.instance_name(web.ROOT, False)
        self.assertEqual(name, tray.instance_name(web.ROOT / "src" / "..", False))
        self.assertNotEqual(name, tray.instance_name(web.ROOT, True))
        self.assertNotEqual(name, tray.instance_name(web.ROOT / "backup", False))
        self.assertIn("普通预览", self.controller.status())
        low = tray.TrayController(self.jobs, self.url, web.LOG_FILE, True)
        self.assertIn("流畅预览", low.status())

    def test_open_actual_url_and_log(self):
        self.assertIn(self.url, self.controller.status())
        with patch.object(os, "startfile", create=True) as start:
            self.controller.command(tray.OPEN)
            start.assert_called_once_with(self.url)
            self.controller.command(tray.SHOW_LOG)
            start.assert_called_with(str(web.LOG_FILE))

    def test_exit_waits_for_job_rejects_new_work_and_can_be_cancelled(self):
        started, finish = threading.Event(), threading.Event()

        def worker(job_id):
            self.jobs.update(job_id, progress=54, message="正在生成预览")
            started.set()
            finish.wait(5)
            return {}

        job_id = self.jobs.create("preview", worker, title="预览：测试.mp4")
        try:
            self.assertTrue(started.wait(2))
            self.assertIn("54%", self.controller.status())
            self.assertIn("正在生成预览", self.controller.status())
            self.assertIn((tray.EXIT, "任务完成后退出"), self.controller.menu())
            self.controller.command(tray.EXIT)
            self.assertIn("完成后退出", self.controller.status())
            with self.assertRaisesRegex(web.WebUIError, "取消退出"):
                self.jobs.create("cut", lambda _: {})
            self.controller.command(tray.CANCEL_EXIT)
            self.assertFalse(self.jobs.tray_activity()[0])
            self.controller.request_exit()
        finally:
            finish.set()
        deadline = time.monotonic() + 2
        while self.controller.status() is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual("completed", self.jobs.get(job_id)["status"])
        self.assertIsNone(self.controller.status())

    def test_exit_waits_for_pending_write_even_on_error(self):
        with self.assertRaises(ValueError), self.jobs.track_write():
            self.controller.request_exit()
            self.assertIsNotNone(self.controller.status())
            raise ValueError("write failed")
        self.assertIsNone(self.controller.status())
        with self.assertRaises(web.WebUIError), self.jobs.track_write():
            self.fail("write after exit")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_branded_icon_loads_without_fallback(self):
        from src import win_tray as win
        with patch.object(win, "CreateIcon", side_effect=AssertionError("Unexpected fallback icon")):
            for mode in (False, True):
                icon = win._make_icon(mode)
                self.assertTrue(win.DestroyIcon(icon))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_instance_guard_is_released(self):
        from src.win_tray import single_instance
        name = tray.instance_name(Path(__file__), False)
        with single_instance(name, False) as first, single_instance(name, False) as second:
            self.assertTrue(first)
            self.assertFalse(second)
        with single_instance(name, False) as restarted:
            self.assertTrue(restarted)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_right_click_builds_native_menu_and_routes_exit(self):
        from src import win_tray as win

        def select_exit(handle, *args):
            menu = win.w.HMENU(handle)
            count = win.user.GetMenuItemCount(menu)
            labels = {}
            for index in range(count):
                action = win.user.GetMenuItemID(menu, index)
                label = ctypes.create_unicode_buffer(128)
                win.user.GetMenuStringW(menu, index, label, len(label), 0x400)
                labels[action] = label.value
            self.assertEqual("打开 WebUI", labels[tray.OPEN])
            self.assertEqual("查看运行日志", labels[tray.SHOW_LOG])
            self.assertEqual("退出春虫拾音", labels[tray.EXIT])
            return tray.EXIT

        icon = win.TrayIcon("test", False, self.controller)
        with (patch.object(win, "TrackPopupMenu", side_effect=select_exit),
              patch.object(win, "SetForegroundWindow"), patch.object(win, "PostMessage")):
            icon._window_proc(None, win.WM_TRAY, 0, win.WM_RBUTTONUP)
        self.assertFalse(icon.running)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_shell_restart_retries_icon_registration(self):
        from src import win_tray as win
        icon = win.TrayIcon("test", False, self.controller)
        with patch.object(win, "NotifyIcon", side_effect=[True, False, False, True]) as notify:
            icon._refresh()
            icon._window_proc(None, win.TASKBAR_CREATED, 0, 0)
            self.assertFalse(icon.registered)
            icon._window_proc(None, win.WM_TIMER, 1, 0)
            self.assertTrue(icon.registered)
            self.assertEqual(win.NIM_ADD, notify.call_args.args[0])
