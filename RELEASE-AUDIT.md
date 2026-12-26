# 春虫拾音 1.0.0：分发前许可核查

## 当前候选包（独立于旧 ZIP）

- **早期分段实现**：维护者已说明，原项目作者已明确同意本项目重构和升级。保留原作者及上游链接，不公开私人通信。该说明针对本项目的修改，不能据此宣称上游整体按 MPL 许可。若保留了需授权的上游表达，公开前请将已有沟通与分发、再许可范围对应核对；必要时只补确认未覆盖部分，不必重复申请重构许可。
- **Node 与识歌**：候选包只带官方 Node 运行时和原版许可，没有预装 npm 模块，旧解码依赖不再分发。使用者确认联网后由其本机向 npm 请求版本锁定的可选组件，校验后才可调用。保留网易云查询、识歌窗口、原有命名及无需账户的本机分段。第三方组件与服务使用条件仍应遵守；说明依赖不是再分发授权。
- **FFmpeg**：已更换二进制，提供 [版本映射、构建材料和验证边界](DISTRIBUTION.md)。配套源码与程序分开提供。非固定构建依赖的实际版本及完整归属仍需最终确认；不声称完成离线重建。
- **仍需确认**：Python 环境与模型未换版，下文 INA 权重范围、SIDEKIT、libsndfile、随包二进制库及样例材料等核查项仍适用。公开前还要确认其他贡献的授权和提交邮箱隐私。本仓库未发布正式发行版。

---

# 以下为旧包首次核查快照（仅供追溯）

**范围**：私有源码初稿与 `Chunchong-Shiyin-1.0.0-Windows-x64.zip`（573,846,208 字节）。ZIP 为添加 MPL 声明前的群测包；本次没有修改、上传或重新授权这份旧包。校验值和文件清单见 [DEPENDENCIES.md](DEPENDENCIES.md)。

**结论**：可以继续在私有仓库整理自有代码。对外开放源码前先完成第一节；**现有 ZIP 暂缓对外分发，包括群文件、网盘和 GitHub Releases**。只把仓库设为私有，不能消除向群友提供副本时的分发义务。这是工程证据及发布建议，不是第三方授权书或法律意见。

## 1. 源码仓库

- **自有部分**：[MPL 2.0](LICENSE) 正文来自 [Mozilla](https://www.mozilla.org/en-US/MPL/2.0/)，源码使用 SPDX 声明。无注释格式及品牌文件边界见 [BRANDING.md](BRANDING.md)。Logo 和 ICO 不属于 MPL 代码，保留如实指称和必要许可声明。图标库 `src/webui/icons.js` 原有 ISC 和 Feather MIT 声明保持不变。
- **早期分段实现，待核实**：[历史记录](CHANGELOG.md)记载从上游适配音乐区间检测。检查 [lovegaoshi/bili-music-segmenter 的 inaseg-cloud 快照](https://github.com/lovegaoshi/bili-music-segmenter/tree/f1b34f40fa012256eac43573f5a9218cf89fc93f)：GitHub 未识别许可证，完整文件树未见常用独立许可文件。公开可读不是再许可依据，见 [GitHub 说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)。
- **对照证据**：将上游 23 个非空 Python 文件与当前 `src/` 的 19 个 Python 文件逐行比对，按去除首尾空白、不含整行注释、长度至少 17 字符统计。34 处匹配共 16 种行内容，主要是常见调用、控制语句和 FFprobe 参数。单看 [segment/segment.py](https://github.com/lovegaoshi/bili-music-segmenter/blob/f1b34f40fa012256eac43573f5a9218cf89fc93f/segment/segment.py) 与 `src/bilisegment_core.py`，3 种匹配行是模型构造及参数。上游逆向修改区间、补边后合并并过滤片头；当前实现前向聚合、补边前合并、按中点处理交叠且保留片头。没有据此判定整段照搬，也不能仅凭行匹配排除改编。对照的是现存快照，不是当年使用的确切提交。
- **放行条件**：找到原始版本及授权，或核对历史确认仅借鉴流程、没有保留需许可的表达。有疑义时取得允许修改、分发和按 MPL 提供相关代码的书面授权，或隔离替换存疑部分并复测。群友、其他私有项目提供的实现同理；没有授权的内容不能凭本项目 LICENSE 转授权。
- **发布检查**：只发布经确认的源码、测试和文档；不得附带个人配置、素材、运行目录或私有凭据。公开前检查所有分支、历史提交作者邮箱、附件、标志来源与贡献授权。连接器提交可能采用账号邮箱，隐藏邮箱设置不会自动清理已有历史。

## 2. Windows 便携包

| 组件 | 本包证据 | 分发前动作 |
| --- | --- | --- |
| FFmpeg / FFprobe | 两个 `-L` 均输出 GPL-3.0-or-later，`-version` 是 Gyan 2022-12-29、`d39b34123d`，包含 `--enable-static --enable-gpl --enable-version3` 和 x264、x265 等。ZIP 有 GPLv3 文本，没有对应构建的完整源码和构建脚本。 | 依 [GPLv3 第 6 条](https://spdx.org/licenses/GPL-3.0-only.html) 和 [FFmpeg 说明](https://ffmpeg.org/legal.html)为每个构建提供完整对应源码、适用的静态依赖、修改和构建脚本及明确获取方式。项目首页、单个 FFmpeg 源码提交或仅附许可证不是完整交付物。若拿不到原构建材料，改用可提供材料的构建，或不分发二进制。当前为独立进程调用，不仅凭同包就把春虫拾音整体改为 GPL。 |
| 网易云识歌模块 | `ncm-audio-recognize@1.3.0` 的 [package.json](https://github.com/akinazuki/NeteaseCloudMusic-Audio-Recognize/blob/e549f42ae70de69e85812fcffbbb81b294b3aea6/package.json) 声明 ISC。随包 `afp.wasm` 和 `sandbox.bundle.cjs` 与[上游快照](https://github.com/akinazuki/NeteaseCloudMusic-Audio-Recognize/tree/e549f42ae70de69e85812fcffbbb81b294b3aea6/src) Git 文件对象一致。该快照未见独立许可、WASM 的可构建源文件或单独权利说明。 | 补齐权利人声明和 ISC 文本；确认作者对两份嵌入文件的来源和再分发授权，并另核在线接口使用条款。哈希一致只证明来源，不能证明对第三方文件有授权。确认前移出分发包，禁用开关但保留文件不能解决此问题。 |
| Node 解码依赖 | `web-audio-api-cjs/src/utils.js` 直接载入 `av`、`mp3`、`flac`、`alac`、`aac`。实际 [mp3@0.1.0](https://github.com/audiocogs/mp3.js) README 标 GPL v2，缺单独 GPLv2 正文；[aac@0.1.3](https://github.com/audiocogs/aac.js) README 标 LGPL-3.0-or-later，含 LGPLv3 文本。 | 若保留，核实 GPLv2 范围、与 LGPLv3 代码组合方式、对应源码和通知。不能以包内 GPLv3 代替 GPLv2。建议仅保留 FFmpeg 已解成 PCM 的必要处理，替换通用解码链并重测；这不能替代对指纹引擎的独立授权。 |
| `flac@0.3.0`、`abc@0.5.1`、`fsa@0.5.1` | 在包内未见明确许可条款；对应 [flac](https://github.com/gregof/flac)、[abc](https://github.com/gregof/abc)、[fsa](https://github.com/gregof/fsa) 上游默认分支亦未见独立许可证。此 `flac` 是 npm 上的 gregof/flac，不是 Xiph 的 libFLAC。 | 未确认许可前不随包发布。`flac` 依赖另两项，不能仅删除目录而不替换引用。`alac` README 标 Apache 2.0、`av` 标 MIT，补齐对应许可及版权声明；`cookie-signature` 见 `Readme.md`。 |
| INA 及模型 | [0.7.14 主包](https://pypi.org/project/inaSpeechSegmenter/0.7.14/) MIT，另有 [SIDEKIT](https://github.com/ina-foss/inaSpeechSegmenter/blob/7a41b809c3cc6d8d36b24e70784779f8d16f7b5e/inaSpeechSegmenter/sidekit_mfcc.py) LGPL-3.0-or-later、Apache 2.0 和 CNRS MIT 文件。`remote_utils.py` 已修改为本地优先。模型存放两份且内容相同；[models Release](https://github.com/ina-foss/inaSpeechSegmenter/releases/tag/models) 提供同名、同长度的附件，未见附件专门授权说明。 | 保留每份文件的声明及源码，明确映射 [LGPLv3](https://spdx.org/licenses/LGPL-3.0-or-later.html) 与 GPLv3 正文，保留可修改及替换性。就 `keras_speech_music_cnn.hdf5` 确认主包 MIT 是否也涵盖模型再分发，不能仅凭 Python 元数据下结论。 |
| CED-Tiny | [上游指定版本](https://huggingface.co/mispeech/ced-tiny/tree/ace276d29dd0bb3f3517b0fa8cf300738c409019) 标 Apache-2.0；ZIP 中两文件的 SHA-256 与 [NOTICE](models/ced-tiny/NOTICE.md) 一致，随附 LICENSE。 | 保留许可、归属及上游适用声明，修改文件需说明。模型如更换需重核。 |
| SoundFile 及二进制 | Python SoundFile 为 BSD，内置 `_soundfile_data/libsndfile_x64.dll` 标识 1.2.2，附有 [LGPL 2.1](https://spdx.org/licenses/LGPL-2.1-or-later.html) 文本，未找到对应 DLL 的完整源码材料。 | 对照构建方提供该 DLL 及适用依赖的对应源码和构建材料，提供获取方式并允许替换。另清点 NumPy/SciPy 的 OpenBLAS 与编译器运行库及例外条款、LLVM、HDF5、OpenSSL、Tcl/Tk、VC 运行库等随附二进制的许可与可再分发范围。 |
| Python、Node、其他库 | Python 3.11.5 和 Node 16.20.0 含许可；ONNX Runtime 说明在库目录。`flatbuffers`、`keras`、`tensorboard-data-server`、`tensorflow`、`tensorflow-estimator` 声明 Apache 2.0，未在各自 dist-info 找到独立正文。 | 核对每个版本的 NOTICE 和归属，按组件映射共用正文，保留第三方文件许可。`certifi` 附有 MPL 说明，勿把证书数据当作本项目原创。保留 NetworkX `matching.py` 中 CC BY-SA 3.0 材料说明。核查或去掉非必需的 skimage 样例数据、Matplotlib 示例和字体等，再验证运行。 |

## 3. 复核方法与下一版验收

1. 对照 ZIP 哈希，读取所有 Python 分发元数据、Node 包清单、相应许可文件和代表性源码头；检查可执行文件的版本及许可输出、模型哈希和上游文件树。元数据无法证明每个嵌入二进制的来源，未做全球专利或在线服务条款的法律审查。
2. 识歌依赖按已安装 `dependencies` 与 `optionalDependencies` 从 `ncm-audio-recognize` 递归，82 个 Node 实例中仅 19 个可达。其余 63 个是待裁剪候选，不是已证实可删。移除前核对动态加载、peer 依赖及打包脚本。不要把当前 `node_modules` 整目录视作发布清单。
3. 下一包用白名单构建，附上本版 MPL、品牌条款、完整第三方归属、对应版本源码及可用获取路径。向收件人提供与实际二进制相符的源码，不能只给无访问权的私有链接。对未解决授权的组件采用替换、分离或暂不分发。重跑离线分段、预览、草稿、导出、识歌授权与失效回退测试。
4. 按新包重新计算指纹和清单；已分享过旧包的，针对实际接收者处理缺失的通知及源码交付。不要把本记录当作原权利人的同意或已完成的合规证明。
