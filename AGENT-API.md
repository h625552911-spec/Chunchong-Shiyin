# 春虫拾音 1.0.1 · 本机自动化接口（Windows x64）

首次使用 Windows 便携包，用户须先手动启动 WebUI 或 `accept-runtime-terms.bat` 阅读并确认 [Windows 运行库使用条件](WINDOWS-RUNTIME.txt)。未确认时 `ocs.bat` 和 `start-mcp.bat` 只在 stderr 提示并以状态 2 退出，不占用协议 stdin，不自动同意。代理不得代替用户决定。

首次使用请在素材库或通过 `ocs.bat add` 登记录播。新包的 `webui-auto-input: false` 同时作用于工作台、CLI 和 MCP 的素材列表。旧配置未声明此项时保留自动发现 input。MCP 服务标识为 `chunchong-shiyin`，保留已有 `ocs_` 工具名、草稿和交接格式。

1.0.1：list 仍列出全部录播，文件项的 reviewed 表示已审阅（含随整场标记的分卷）。需要待审阅列表时筛选 reviewed 为 false。完成审阅与单段确认分开；CLI 和 MCP 不新增移动或删除原片命令。任务记录中的 finish 为本机用户发起的原片处置，不可自动重试。

无需安装系统 Python、Node、MCP SDK，无需打开托盘或浏览器。在运行程序的这台 Windows 电脑上使用。WebUI、CLI 和 MCP 共用同一工作区的素材 ID、V2 分段、模型缓存、草稿和任务记录。旧的 `run-bilisegment-once.bat` 是无人值守自动切片，**不是**下面的草稿流程。

## 联网识歌权限

CLI 的 `analyze` 和 `resume` 默认离线。仅在用户同意后传入 `--recognize`，该参数同时允许按需下载指纹库和联网查歌。MCP 始终离线，不下载指纹库。

Windows 一键包不含第三方指纹库。仅在用户同意联网且有可识别任务时，首次由用户电脑直连 registry.npmjs.org 下载 ncm-audio-recognize 1.3.0 原包（约 110 KB）。程序校验原包 SHA512 和必要文件 SHA256，仅保存到 music/optional/ncm-audio-recognize-1.3.0。无需 npm，不执行 npm install。

查歌时只向网易云发送本机生成的短音频指纹，不上传素材或账号信息。下载、校验或查询失败时跳过识歌，保留分段草稿。需重新下载时，退出程序后移走上述版本目录再重试。

## 虚拟整场

- 可在 WebUI 直接创建。CLI 也可用 `ocs.bat join --file-ids ID_1 ID_2 --name 整场名称`，按传入顺序登记同一工作区内可拼接的原始分卷，返回 joinedId。用 `ocs.bat unjoin --file-id JOINED_ID` 解除关系，不删除媒体、草稿。MCP 不提供登记和移除权限。
- 分卷不兼容时，CLI join 返回 ok:false 和具体差异，未生成整场。POST /api/joins 同时返回 HTTP 400、code=incompatible_volumes。不要强制拼接或转码；需要分开处理时，将原分卷 ID 分别交给 analyze。不要将失败的整场当成已创建。
- list 的 joins 包含离线项。可用整场在 files 中标为 sourceType=virtual，parts 含原分卷 id、name、start、duration。选整场分析时不要再选它的分卷，除非需要两套不同草稿。分析、试听、草稿、导出均以整场秒数为准。不要把 virtual: 标识当成磁盘路径。
- handoff 的 shots 保持整场时间；cuts.json 落到实际原分卷和卷内秒数，跨卷选段按顺序拆成 S01-01、S01-02 等条目。count 是原选段数，不是拆分后的条目数。

## 主播工作区与离线证据

- `--workspace` 仍指整套应用数据根目录。主播工作区是其中的来源分组，由 WebUI 管理。`list` 和 `ocs_list` 返回 profiles、profileRevision 及每个文件实际使用的 profileId；空 ID 表示继承全局。不要根据文件名猜测归属。
- 单次 analyze 可以跨主播，每份素材单独套用提交时的分段参数，恢复时复用原计划。素材换至另一个工作区后需重新提交。工作区可以禁用联网，不能替调用方授权。MCP 不提供联网识歌开关。
- `ocs.bat insights --file-id FILE_ID` 和 `ocs_insights` 读取已保存草稿，不运行新推理、不提交音频、不改稿。结果包含 fileId、revision、focus、available、tags（选段标签及 check）、gaps（间隔两侧 ID、理由、是否同名）、missed（疑似漏段，可选 nextId 表示也可并入后段）、leadIns（建议入点 start 到原入点 end）。时间均为绝对秒。music、vocal、speech 分别为对应帧占比 0–100，不是置信度。available=false 时仅能读取已有标签，空建议不表示没有遗漏。
- 复核间隔时，按绝对 start 调 audition，不传 segmentId，以便听见边界外的音频。超过 30 秒请分次试听。两段衔接意见交给 suggest，传前段的 segmentId；后段变化或插入新段后旧意见失效。漏段还没有 ID，不要把它写入其他段，交给用户在“本地复核”中试听、补入。无需 Agent 也可在 WebUI 完成上述操作。

## 快速验证

在项目目录打开 PowerShell，先执行 `.\ocs.bat list`。把下方示例值替换为返回的实际 ID；不要把演示文字当真实路径。

```powershell
.\ocs.bat --version
.\ocs.bat add --paths "F:\录播\歌回" "F:\单独一场.mp4"
.\ocs.bat list
.\ocs.bat analyze --file-ids FILE_ID
.\ocs.bat insights --file-id FILE_ID
.\ocs.bat jobs
.\ocs.bat status --job-id JOB_ID
.\ocs.bat resume --job-id JOB_ID
.\ocs.bat draft --file-id FILE_ID
.\ocs.bat review --file-id FILE_ID
.\ocs.bat audition --file-id FILE_ID --start 150.5 --seconds 12
.\ocs.bat suggest --file-id FILE_ID --segment-id SEGMENT_ID --revision REVISION --verdict singing --note "只试听了中段，片尾仍待核对"
.\ocs.bat handoff --file-id FILE_ID --profile timeline --segment-ids SEGMENT_ID
.\ocs.bat export --file-id FILE_ID --formats wav mp4 --fields sequence name --plan
.\ocs.bat export --file-id FILE_ID --formats wav mp4 --fields sequence name
```

- 常规子命令 stdout 输出一行 UTF-8 JSON：`{"version":"1.0.1","schemaVersion":1,"ok":true,"result":{...}}`。业务失败返回 `ok:false` 和 `error` 或逐项结果，退出码 1。参数语法错误由 argparse 输出到 stderr，退出码 2。帮助、版本和 MCP 流除外。不要把 stderr 合并进 JSON；模型日志、分析/导出 jobId 在 stderr。
- 批量选项接受空格分隔的多个值。所有子命令前可加 `--workspace "D:\另一个工作区"`，此时使用该目录的 input、config 和 data；运行时及模型仍取自一键包。无此参数时默认使用程序目录，非调用者的当前路径。
- `add` 持久登记路径，建议用绝对路径；只添加引用。其他命令只接受已登记的 fileId。文件改变后重新 list。CLI analyze 等到任务结束；默认跳过已有草稿，不生成视频预览，不联网识歌，不自动切片。可加 `--preview`、`--recognize`（允许下载并联网查歌）、`--overwrite`（会替换草稿，请先备份）。resume 默认离线；原任务开启过联网识歌时，显式加 `--recognize` 才会继续使用。
- 任务在 `data/webui-jobs`。status 检查 status 和 items；批次有成功也有失败时整体状态可为 completed，必须逐项核对。恢复生成新 jobId，只重跑失败和未完成素材，复用已有分析缓存，不是精确到某帧的断点。录播已移动、草稿已被修改时应重新选择；不自动恢复导出、移动或覆盖。不要对同一工作区并发运行旧版自动切片脚本。
- CLI export 优先使用显式 `--outdir`、`--fields`，其次使用主播预设，最后回退到全局目录（未设置时为 output）和 sequence、name。仍须指定 `--formats`，选项：mp3、wav、mp4、flv、mkv-hires；命名栏位 sequence、name、sourceName。先用 --plan 查看目标，再执行；不移动原片、不覆盖冲突媒体。整体导出更新同素材的便携草稿。job 的 result.outputs 为本次结果文件。旧版 audio-only 不参与这条命令。

## 给其他 Agent 的 MCP 配置

这是标准输入输出子进程，不开网络端口、不需要 Tailscale。在客户端的本机 MCP 配置内添加以下条目，两条路径都要替换为实际安装位置。支持直接运行 BAT 的客户端也可使用 `start-mcp.bat`。手动双击该文件会等待协议输入，不是 WebUI。

```json
{
  "mcpServers": {
    "chunchong-shiyin": {
      "command": "D:\\Chunchong\\python\\python.exe",
      "args": ["-B", "-s", "-X", "utf8", "D:\\Chunchong\\src\\ocs.py", "mcp"]
    }
  }
}
```

只提供工具，使用 [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 和 [tools/list、tools/call](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)。协商协议 2025-11-25、2025-06-18、2025-03-26 或 2024-11-05。输入一行一个 JSON-RPC 2.0 对象，参数使用 camelCase；工具的实际输入约束以 tools/list 为准。业务错误检查 isError。工具返回文本 JSON，较新协议另有 structuredContent；不提供网络服务、项目写入、任意路径登记、删除、直接改稿或媒体导出工具。

| 工具 | 参数与行为 |
|---|---|
| ocs_list / ocs_jobs | 无参数；素材与来源 / 最近 50 个任务 |
| ocs_analyze | fileIds 数组；只分段，跳过已有草稿，立即返回 jobId |
| ocs_status / ocs_resume | jobId；查询 / 恢复未完成分析，拒绝包含覆盖的恢复 |
| ocs_draft / ocs_review | fileId；完整草稿 / 尚未确认且有疑点或无歌名的选段 |
| ocs_insights | fileId；离线标签、间隔、漏段及入点建议，含源草稿 revision |
| ocs_audition | fileId，可选绝对 start、seconds（0.1–30，默认 12）、segmentId。指定段时限定到段内，默认从段首。返回 MP3 音频内容；CLI 则返回本机试听文件路径 |
| ocs_suggest | fileId、segmentId、revision、verdict、note，可选 name。verdict 为 singing / instrumental / speech / mixed / uncertain / mergeNext / keepSeparate |
| ocs_handoff | fileId，可选 profile 和 segmentIds 数组。按数组顺序，缺省为整份草稿时间顺序 |

**复核协议**：先读取 revision，试听片头、中间、片尾，注明实际听过的位置。客户端不支持音频或证据不足时请返回 uncertain，不把候选歌名当作已核实的事实。工具本身没有额外内置大模型，不会自动调用云端 AI。使用远端 Agent 客户端时，它可能将文件名、路径、草稿或试听音频发给其模型提供方，请先核实用户授权。仅连接可信本机客户端。

旁注写入 `data/agent/<fileId>/review.json`。同选段后一条替换前一条，提交时校验版本，起止点改变后旧意见不再显示。重新进入审阅页或切回浏览器可看到意见，采用歌名与确认本段仍需人工操作。便携草稿不含这些旁注。

## 视频制作交接

handoff 每次在 `data/agent/<fileId>/handoff/<独立ID>/` 生成新文件，不复制录播，不覆盖已有工程。manifest.json 标识 oneclicksegmenter-handoff，schemaVersion 1，含原片、草稿版本、选段、识歌信息和旁注。cuts.json 使用 S01、S02… 键，起止均为原片时间轴绝对秒数：

- timeline：`{"S01":{"file":"F:\\录播.mp4","start":10.1,"end":35.2}}`
- in-out：`{"S01":{"file":"F:\\录播.mp4","in":10.1,"out":35.2}}`

不同视频制作工程的镜头编号、字段及编排并不统一；先让接收端核对字段并映射镜头号，不要直接替换已有 cuts.json。交接包包含本机绝对路径，**不是**跨机器便携草稿。跨机器请用 WebUI 的导出草稿并同时保存原片。随包分享前请排除私有 data、配置备份及日志。
