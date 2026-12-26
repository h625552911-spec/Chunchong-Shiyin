# SPDX-License-Identifier: MPL-2.0
"""Background launcher for both local WebUI modes. The CLI remains a console app."""
from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import sys
import threading
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from . import APP_NAME

if TYPE_CHECKING:
    from .bilisegment_webui import JobStore

OPEN, SHOW_LOG, EXIT, CANCEL_EXIT = 1, 2, 3, 4
ROOT = Path(__file__).resolve().parents[1]


def instance_name(root: Path, low_spec: bool) -> str:
    # Keep the legacy mutex so an in-place upgrade cannot start two writers.
    key = str(root.resolve()).casefold().encode("utf-8")
    return f"OneClickSegmenter.{hashlib.sha256(key).hexdigest()[:20]}.{int(low_spec)}"


def show_error(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)


def job_text(job: dict) -> str:
    title = job.get("title") or job["kind"]
    detail = job["message"].replace("\n", " ").strip()
    if len(title) > 36:
        title = title[:35] + "…"
    if len(detail) > 52:
        detail = detail[:51] + "…"
    return f"{job['progress']:.0f}%  {title}  {detail}"


class TrayController:
    def __init__(self, jobs: JobStore, url: str, log: Path, low_spec: bool):
        self.jobs = jobs
        self.url = url
        self.log = log
        self.title = APP_NAME + " · " + ("流畅预览" if low_spec else "普通预览")

    def status(self) -> str | None:
        pending, writes, jobs = self.jobs.tray_activity()
        if pending and not (jobs or writes):
            return None
        text = f"{self.title}\n{self.url}\n"
        if pending:
            text += "完成后退出 · "
        if jobs:
            count = f"{len(jobs)} 个任务 · " if len(jobs) > 1 else ""
            return text + count + job_text(jobs[0])
        return text + ("正在处理请求" if writes else "服务运行中 · 空闲")

    def menu(self) -> list[tuple[int, str]]:
        pending, writes, jobs = self.jobs.tray_activity()
        items = [(0, self.title), (0, self.url)]
        if jobs:
            items.extend((0, job_text(job)) for job in jobs[:4])
            if len(jobs) > 4:
                items.append((0, f"另有 {len(jobs) - 4} 个任务"))
        else:
            items.append((0, "正在处理请求" if writes else "服务运行中 · 空闲"))
        items.extend([(0, ""), (OPEN, "打开 WebUI"), (SHOW_LOG, "查看运行日志"), (0, "")])
        if pending:
            items.append((CANCEL_EXIT, "取消退出"))
        else:
            items.append((EXIT, "任务完成后退出" if jobs or writes else f"退出{APP_NAME}"))
        return items

    def open_webui(self) -> None:
        try:
            os.startfile(self.url)
        except OSError:
            logging.exception("Could not open browser")
            show_error(f"无法打开默认浏览器，请手动访问：\n{self.url}")

    def request_exit(self) -> None:
        self.jobs.set_exit_pending(True)

    def command(self, action: int) -> None:
        if action == OPEN:
            self.open_webui()
        elif action == SHOW_LOG:
            try:
                os.startfile(str(self.log))
            except OSError:
                show_error(f"请用记事本打开日志：\n{self.log}")
        elif action == EXIT:
            self.request_exit()
        elif action == CANCEL_EXIT:
            self.jobs.set_exit_pending(False)


def launch(argv: list[str] | None = None) -> None:
    from . import bilisegment_webui as web
    from .win_tray import TrayIcon, single_instance

    args = web.parse_args(argv)
    name = instance_name(web.ROOT, args.low_spec_preview)
    with single_instance(name, reopen=not args.no_browser) as first:
        if not first:
            return
        with web.create_server(args) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            controller = TrayController(web.JOBS, url, web.LOG_FILE, args.low_spec_preview)
            tray = TrayIcon(name, args.low_spec_preview, controller)
            http = threading.Thread(target=server.serve_forever, args=(0.2,), name="webui-http", daemon=True)
            http.start()
            try:
                tray.run(open_browser=not args.no_browser)
            finally:
                server.shutdown()
                http.join()
                logging.info("Stopped %s WebUI: %s", APP_NAME, url)


def main() -> int:
    log = ROOT / "logs" / "bilisegment-webui.log"
    try:
        # pythonw has no console; some model libraries still write to standard streams.
        log.parent.mkdir(parents=True, exist_ok=True)
        if sys.stderr is None:
            sys.stderr = log.open("a", encoding="utf-8", errors="replace", buffering=1)
        if sys.stdout is None:
            sys.stdout = sys.stderr
        if sys.stdin is None:
            sys.stdin = open(os.devnull, encoding="utf-8")
        launch()
    except (Exception, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code == 0:
            return 0
        try:
            with log.open("a", encoding="utf-8") as handle:
                traceback.print_exc(file=handle)
        except OSError:
            pass
        show_error(f"无法启动后台工作台：{exc}\n\n日志位置：{log}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
