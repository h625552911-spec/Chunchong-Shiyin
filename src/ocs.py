# SPDX-License-Identifier: MPL-2.0
"""Portable JSON CLI and local MCP tool implementations. No server or GUI needed."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from src import bilisegment_webui as web
from src.agent_review import annotate, read_notes
from src.local_store import exclusive

TEXT = {"type": "string", "minLength": 1, "maxLength": 200}
IDS = {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 200}
FLAG = {"type": "boolean"}
FILE = {"fileId": TEXT}
SEG = {**FILE, "segmentId": TEXT}
ACTIONS = {
    "list": ("列出已登记的录播和草稿状态。", {}, []),
    "draft": ("读取一个素材的全部选段、识歌证据、复核备注及 revision。", FILE, ["fileId"]),
    "insights": ("离线查看标签、疑似连续间隔、漏段和遗漏开头。用 audition 传绝对时间试听，不改变草稿。", FILE, ["fileId"]),
    "analyze": ("后台分段，默认跳过已有草稿、离线识别，不自动导出。", {"fileIds": IDS}, ["fileIds"]),
    "jobs": ("查看最近任务。", {}, []),
    "status": ("查询任务进度及每份素材的结果。", {"jobId": TEXT}, ["jobId"]),
    "resume": ("仅恢复未覆盖草稿的中断或失败分析；跳过已完成项。", {"jobId": TEXT}, ["jobId"]),
    "audition": ("从录播截取试听音频；start 为绝对秒数，可改传 segmentId 从段首试听，默认 12 秒。",
                 {**SEG, "start": {"type": "number", "minimum": 0},
                  "seconds": {"type": "number", "minimum": 0.1, "maximum": 30}}, ["fileId"]),
    "review": ("列出待复核选段及识别依据，建议使用 audition 听取片头、中间及片尾。", FILE, ["fileId"]),
    "suggest": ("在试听后提交该选段的判断、依据和可选歌名。仅写旁注，不会改动草稿。",
                {**SEG, "revision": TEXT, "verdict": {"type": "string",
                 "enum": ["singing", "instrumental", "speech", "uncertain", "mixed", "mergeNext", "keepSeparate"]},
                 "note": {**TEXT, "maxLength": 800}, "name": {**TEXT, "maxLength": 120}},
                ["fileId", "segmentId", "revision", "verdict", "note"]),
    "handoff": ("创建独立视频制作交接包，返回 cuts.json 和 manifest 路径，不修改剪辑工程。",
                {**FILE, "profile": {"type": "string", "enum": ["timeline", "in-out"]},
                 "segmentIds": IDS}, ["fileId"]),
}
CLI_ONLY = {
    "join": ("按指定顺序登记虚拟整场，不复制或修改原片。", {"fileIds": IDS, "name": TEXT}, ["fileIds"]),
    "unjoin": ("解除虚拟整场，保留原片和草稿。", FILE, ["fileId"]),
    "add": ("登记文件或目录路径（仅增加引用）。", {"paths": {**IDS, "items": {**TEXT, "maxLength": 2048}}}, ["paths"]),
    "export": ("从原录播导出当前草稿和片段，不移动原件，不覆盖冲突文件。",
               {**FILE, "formats": IDS, "fields": IDS, "outdir": TEXT, "plan": FLAG}, ["fileId", "formats"]),
}
EXTRA = {"analyze": {"recognize": FLAG, "overwrite": FLAG, "preview": FLAG},
         "resume": {"recognize": FLAG}}
PENDING = {"running", "queued"}


def workspace(base: Path) -> None:
    base = base.resolve()
    web.ROOT = base
    web.CONFIG_PATH = base / "config" / "bilisegment.yaml"
    web.INPUT_DIR, web.OUTPUT_DIR, web.RECYCLE_DIR = (base / name for name in ("input", "output", "recycle"))
    web.REPORT_DIR = base / "data"
    web.DRAFT_DIR = web.REPORT_DIR / "webui-drafts"
    web.CACHE_DIR = web.REPORT_DIR / "webui-cache"
    web.RECOGNITION_TEMP_DIR = web.CACHE_DIR / "temp-recognition"
    web.EXTERNAL_SOURCES_PATH = web.REPORT_DIR / "webui-sources.json"
    web.JOBS = web.JobStore(web.REPORT_DIR / "webui-jobs")
    web.FILES = web.FileRegistry()


def validate(key, value, spec):
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError(f"{key} 取值不支持。")
    kind = spec["type"]
    if kind == "array":
        ok = isinstance(value, list) and spec["minItems"] <= len(value) <= spec["maxItems"]
        if ok:
            for item in value:
                validate(key, item, spec["items"])
    elif kind == "number":
        ok = type(value) in (int, float) and math.isfinite(value) and spec["minimum"] <= value <= spec.get("maximum", math.inf)
    elif kind == "boolean":
        ok = type(value) is bool
    else:
        ok = isinstance(value, str) and value.strip() and len(value) <= spec.get("maxLength", 200)
    if not ok:
        raise ValueError(f"{key} 格式或范围不正确。")


def job_info(job):
    return {k: job[k] for k in ("id", "status", "phase", "title", "kind", "progress", "updated",
            "message", "fileId", "fileIds", "items", "error", "currentFileId") if k in job}


def job_result(key, mcp):
    if mcp:
        return {"jobId": key}
    print("jobId:", key, file=sys.stderr, flush=True)
    while (job := web.JOBS.get(key))["status"] in PENDING:
        time.sleep(0.15)
    return {**job_info(job), "jobId": key, "result": job.get("result")}


def audition(source, file_id, args, clip, mcp):
    duration = web.media_duration_seconds(source)
    start = args.get("start", clip["start"] if clip else 0)
    end = min(duration, clip["end"] if clip else duration)
    if start < (clip["start"] if clip else 0) or start >= end:
        raise ValueError("试听位置超出选段或录播。")
    length = min(end - start, args.get("seconds", 12))
    audio = web.run_process(["ffmpeg", "-v", "error", "-nostdin", *web.clip_input(source, start, start + length),
                             "-map", "0:a:0", "-vn", "-ac", "2", "-ar", "44100",
                             "-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3", "pipe:1"], capture=True).stdout
    if len(audio) < 160:
        raise ValueError("该位置没有可用音频。")
    result = {"fileId": file_id, "start": start, "seconds": length}
    if mcp:
        result["_audio"] = audio
    else:
        path = web.REPORT_DIR / "agent" / file_id / "audio" / (uuid.uuid4().hex + ".mp3")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(audio)
        result["audioFile"] = str(path)
    return result


def handoff(source, draft, args):
    profile = args.get("profile", "timeline")
    keys = ("start", "end") if profile == "timeline" else ("in", "out")
    clips = draft["segments"]
    if "segmentIds" in args:
        by_id = {row["id"]: row for row in clips}
        if any(i not in by_id for i in args["segmentIds"]):
            raise ValueError("交接清单中存在无效选段。")
        clips = [by_id[i] for i in args["segmentIds"]]
    if not clips:
        raise ValueError("没有可交接的选段。")
    folder = web.REPORT_DIR / "agent" / draft["fileId"] / "handoff" / uuid.uuid4().hex
    shots = {f"S{i:02d}": clip for i, clip in enumerate(clips, 1)}
    cuts = {}
    for key, clip in shots.items():
        parts = (list(source.slices(clip["start"], clip["end"])) if isinstance(source, web.VirtualMedia)
                 else [(source, clip["start"], clip["end"])])
        for index, (path, start, end) in enumerate(parts, 1):
            ref = key if len(parts) == 1 else f"{key}-{index:02d}"
            cuts[ref] = {"file": str(path), keys[0]: start, keys[1]: end}
    web.save_json(folder / "cuts.json", cuts)
    web.save_json(folder / "manifest.json", {
        "format": "oneclicksegmenter-handoff", "schemaVersion": 1, "version": web.APP_VERSION,
        "profile": profile, "fileId": draft["fileId"], "revision": draft["revision"],
        "original": str(source), "timeUnit": "seconds", "shots": shots, "notes": read_notes(web.REPORT_DIR, draft),
    })
    return {"manifest": str(folder / "manifest.json"), "cuts": str(folder / "cuts.json"),
            "profile": profile, "count": len(shots)}


def execute(name, args, *, mcp=False):
    actions = ACTIONS if mcp else ACTIONS | CLI_ONLY
    if name not in actions or not isinstance(args, dict):
        raise ValueError("无效的工具名或输入。")
    _, props, required = actions[name]
    if not mcp:
        props = props | EXTRA.get(name, {})
    if set(args) - props.keys() or set(required) - args.keys():
        raise ValueError(f"必填字段：{required}，允许字段：{list(props)}。")
    for key, value in args.items():
        validate(key, value, props[key])

    if name == "list":
        return web.files_payload()
    if name == "add":
        return web.register_external_sources(args["paths"])
    if name == "join":
        return web.create_join(args)
    if name == "unjoin":
        return web.remove_join(args["fileId"])
    if name == "jobs":
        return {"jobs": [job_info(job) for job in web.JOBS.list()[:50]]}
    if name == "status":
        return job_info(web.JOBS.get(args["jobId"]))
    if name == "analyze":
        settings = web.effective_webui_settings({"music-recognition-enabled": args.get("recognize", False)})
        key = web.submit_analysis(args["fileIds"], web.effective_settings(), settings,
                                  overwrite=args.get("overwrite", False), with_preview=args.get("preview", False))
        return job_result(key, mcp)
    if name == "resume":
        if mcp and web.JOBS.get(args["jobId"]).get("overwriteDrafts"):
            raise ValueError("包含覆盖操作，请在工作台恢复。")
        return job_result(web.resume_analysis(args["jobId"], allow_network=args.get("recognize", False)), mcp)

    file_id = args["fileId"]
    if name == "insights":
        return web.local_insights(file_id)
    source = web.FILES.get(file_id)
    if name == "audition" and "segmentId" not in args:
        return audition(source, file_id, args, None, mcp)
    draft = web.read_draft(file_id, source=source)
    if not draft:
        raise ValueError("尚无草稿，请先分析。")
    if name in {"review", "draft"}:
        if name == "review":
            draft["segments"] = [s for s in draft["segments"] if not s.get("review", {}).get("confirmed") and
                                 (s.get("review", {}).get("flags") or not s["name"])]
        return {"draft": draft, "notes": read_notes(web.REPORT_DIR, draft)}
    if name == "handoff":
        return handoff(source, draft, args)
    if name == "export":
        profile = web.file_profile(file_id)
        formats = web.validate_export_formats(args["formats"])
        fields = web.validate_filename_fields(args.get("fields", profile.get("filenameFields", ["sequence", "name"])))
        prefs = web.effective_webui_settings({"outdir": args.get("outdir") or profile["outdir"]}
                                             if args.get("outdir") or "outdir" in profile else None)
        prefs["outdir"] = prefs["outdir"] or "output"
        if args.get("plan"):
            return web.preview_export(dict(fileId=file_id, webuiSettings=prefs, segments=draft["segments"],
                                           exportFormats=formats, filenameFields=fields))
        key = web.JOBS.create("cut", lambda job: web.cut_worker(job, file_id, draft["segments"],
            overwrite=False, move_source=False, export_formats=formats, filename_fields=fields, webui_settings=prefs),
            fileId=file_id, title="CLI 导出：" + source.name)
        return job_result(key, mcp)
    clip = next((s for s in draft["segments"] if s["id"] == args["segmentId"]), None)
    if not clip:
        raise ValueError("未找到选段。")
    if name == "audition":
        return audition(source, file_id, args, clip, mcp)
    with exclusive(web.DRAFT_DIR / ".locks" / f"{file_id}.lock"):
        if args["revision"] != web.draft_revision(file_id) or args["revision"] != draft["revision"]:
            raise ValueError("草稿已更新，请重新读取草稿。")
        return {"suggestion": annotate(web.REPORT_DIR, draft, clip, args)}


def parser():
    import re
    cli = argparse.ArgumentParser(prog="ocs", description=f"{web.APP_NAME} {web.APP_VERSION}")
    cli.add_argument("--workspace", type=Path, default=ROOT, help="独立素材、数据和配置根目录")
    cli.add_argument("--version", action="version", version=web.APP_VERSION)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("mcp", help="本机 MCP stdio 服务")
    for action, (desc, props, required) in (ACTIONS | CLI_ONLY).items():
        command = commands.add_parser(action, help=desc, description=desc, argument_default=argparse.SUPPRESS)
        for key, spec in (props | EXTRA.get(action, {})).items():
            opts = {"required": key in required}
            if key == "recognize":
                opts["help"] = "允许首次从 npm 下载第三方识歌组件，并向网易云发送短音频指纹查歌（默认离线）"
            if spec["type"] == "boolean":
                opts["action"] = "store_true"
            elif spec["type"] == "array":
                opts["nargs"] = "+"
            elif spec["type"] == "number":
                opts["type"] = float
            command.add_argument("--" + re.sub("[A-Z]", lambda m: "-" + m[0].lower(), key), dest=key, **opts)
    return cli


def main():
    os.environ["PATH"] = str(ROOT / "bin") + os.pathsep + os.environ["PATH"]
    os.environ["KERAS_HOME"] = str(ROOT / "python" / ".keras")
    args = vars(parser().parse_args())
    workspace(args.pop("workspace"))
    action = args.pop("action")
    # Keep Python and native model diagnostics off the stdio protocol channel.
    output = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    if action == "mcp":
        from src.ocs_mcp import serve
        sys.stdin.reconfigure(encoding="utf-8")
        serve(sys.stdin, output, ACTIONS, execute, web.APP_VERSION)
        while web.JOBS.has_active({"analyze", "analyze-batch"}):
            time.sleep(0.2)
        return 0
    try:
        result = execute(action, args)
        failed = (action in {"export", "analyze", "resume"} and (result.get("status") == "failed" or
                  any(i["status"] == "failed" for i in result.get("items", [])))) or bool(result.get("errors"))
        value = {"ok": not failed, "result": result}
    except Exception as exc:
        value = {"ok": False, "error": str(exc)}
    print(json.dumps({"version": web.APP_VERSION, "schemaVersion": 1, **value}, ensure_ascii=False), file=output)
    return 0 if value["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
