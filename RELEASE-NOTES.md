# 春虫拾音 1.0.0 · Windows x64 测试版

从录播里找出演唱片段，试听、校对、命名，再把切片和可以继续编辑的草稿带走。

**只使用软件，请只下载 `Chunchong-Shiyin-1.0.0-Windows-x64.zip`。** 解压到可写的短路径，双击 `start-webui.bat`。低配电脑可用 `start-webui-low-spec.bat`。首次启动请阅读 Windows 运行库使用条件，接受按 Y，退出按 N。启动后在系统托盘中可以重新打开页面或退出程序。

- 首次打开不扫描个人目录。选择录播文件或文件夹，按主播建立工作区；需要时可将同一场的兼容分卷虚拟合并。
- 可先预览再分段，也可排队批量处理并继续审阅其他场次。识别结果只是候选，导出前请试听核对。保留原录播，便携草稿需配合原素材使用。
- 本机分段、预览和导出不需要联网，不要求安装 Python、Node 或 AI 助手。联网识歌可选，用户确认后首次从 npm 官方获取约 110 KB 组件，向第三方服务提交音频指纹。网络或匹配失败仍可手填歌名。
- 只使用 CLI / MCP 时，先由使用者运行 `accept-runtime-terms.bat`。使用说明见软件内 `便携版使用说明.txt` 和 `AGENT-API.md`。

## 源码与第三方说明

同一下载位置提供以下免费附件，**不是安装分卷**：

| 文件 | 内容 |
| --- | --- |
| `Chunchong-Shiyin-1.0.0-source.zip` | 春虫拾音源码、测试和文档。原创代码 MPL 2.0，名称和标志另见 BRANDING.md。 |
| `FFmpeg-core-source.zip`、`FFmpeg-deps-A.zip`、`FFmpeg-deps-B.zip` | FFmpeg 源码、构建脚本与依赖。三份解到同一空目录，按 DISTRIBUTION.md 校验。 |
| `Python-third-party-sources.zip` | Python 相关原生库源码、构建材料与重链接说明。 |
| `SHA256SUMS.txt` | 本批次附件的校验值。 |

第三方组件按各自许可提供。下载前请阅读 [Windows 运行库条件](WINDOWS-RUNTIME.txt)、[核查记录](RELEASE-AUDIT.md)和[第三方说明](THIRD-PARTY.md)。INA 权重依据上游曾随 MIT 包直接分发的证据保留，未发现另发的权重授权书。部分原生库的完整构建与重链接尚未独立复现。项目不代表网易云或其他第三方，未获得对在线服务、所有专利或素材的概括授权。请只使用有权处理的录播。
