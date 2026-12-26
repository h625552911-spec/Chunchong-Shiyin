# 春虫拾音 1.0.1 · Windows x64 核查记录

本版沿用 1.0.0 公开测试版的第三方运行时和配套源码，仅更新应用代码与文档，实际文件以同目录 `SHA256SUMS.txt` 为准。结论只适用于这批文件。以下是技术核验、依据强弱和剩余问题，不是法律意见、保证书或第三方授权。代码仓库、Windows 运行包与可选在线服务的许可范围不同。

## 原创代码、品牌和上游

- [原创源码为 MPL 2.0](LICENSE)，[名称、标志另行保留](BRANDING.md)。Lucide、Feather 原声明见 `src/webui/icons.js`。
- 早期参考 [lovegaoshi/bili-music-segmenter](https://github.com/lovegaoshi/bili-music-segmenter/tree/f1b34f40fa012256eac43573f5a9218cf89fc93f)，维护者已获原作者同意继续重构和升级。致谢不代表上游整体改为 MPL。若公开内容仍有需授权的上游表达或第三方贡献，应核对分发和再许可范围；不公开私人通信。发布仓库前同时检查历史提交的邮箱和隐私。
- 分发者请按[分发说明](DISTRIBUTION.md)在同一位置免费提供准确对应的源码、许可、构建材料、风险说明和哈希。旧群测 ZIP 的工具版本不同，不适用本清单。公开仓库本身不会补足另行发布二进制的义务。

## 已核验与随附内容

| 对象 | 证据与交付 |
| --- | --- |
| FFmpeg、FFprobe | 独立进程，GPL-3.0-or-later。与上游发布、源码和配方提交对应；[Windows 实际任务](https://github.com/FFmpeg-Builds/FFmpeg-Builds/actions/runs/51782610304/job/160087936346)挂载的 97 份缓存均已按名称配对并计算摘要。核心、构建脚本、补丁和依赖分成三份 ZIP；`licenses/ffmpeg-components/` 含来源索引、通知和 Cargo 补充证据。不是只给 FFmpeg 首页。 |
| Python | 3.11.5，附 PSF、历史许可、Windows 条件、Tcl/Tk、OpenSSL 等说明。与官方嵌入包重合的解释器和两份 VC DLL 逐字节相同，签名有效。版本、范围与声明见 `licenses/python-runtime/`。 |
| Python 第三方包 | 核查 69 个分发包，初始 9,491 个文件。补 5 份缺失许可和 46 份 TensorFlow Intel 声明，后者通过 RECORD 校验。运行包保留全部 69 个库；`licenses/python-packages/distribution.json` 记录实际文件、摘要和 87 件未打包的非业务资源。未修改原版元数据，不承诺第三方样例 API 可用。 |
| INA、SIDEKIT | [官方资产](https://github.com/ina-foss/inaSpeechSegmenter/releases/tag/models)与[旧版 0.3.0](https://pypi.org/project/inaSpeechSegmenter/0.3.0/#files)和[0.6.8](https://pypi.org/project/inaSpeechSegmenter/0.6.8/#files)的两份 wheel、两份源码包中该权重逐字节相同，打包脚本明列 HDF5，均附同一 MIT 声明。依据包级证据原样保留模型，不推及其他模型或训练集。0.7.14 主包 13 个 Python 模块中仅 remote_utils.py 改为本地优先。`licenses/ina/` 含证据、原始源码与补丁，SIDEKIT 部分按 LGPL-3.0-or-later，保留替换及调试权。 |
| CED-Tiny | [锁定版本](https://huggingface.co/mispeech/ced-tiny/tree/ace276d29dd0bb3f3517b0fa8cf300738c409019)标 Apache-2.0，配置与模型哈希见 [NOTICE](models/ced-tiny/NOTICE.md)。 |
| SoundFile | [官方 0.13.1 包](https://pypi.org/project/soundfile/0.13.1/#files)的 libsndfile 1.2.2 DLL 与[构建提交](https://github.com/bastibe/libsndfile-binaries/commit/1ac5f9412cedaac97667bf5f2c7d4d4fea91999e)完全一致。附动态库替换说明和 8 份源码归档、端口补丁及构建资料。 |
| Node 与联网识歌 | 官方签名 Node 24.24.0 与完整许可随包。无预装 npm 包；使用者主动确认后才由其电脑向上游请求并校验[指纹组件](https://github.com/akinazuki/NeteaseCloudMusic-Audio-Recognize)。说明见 [第三方组件](THIRD-PARTY.md)。离线分段无需识歌组件。 |

## 尚不能作保证的地方

1. **Windows 转分发条件**：[CPython 附加条件](https://github.com/python/cpython/blob/v3.11.5/PC/crtlicense.txt)和[微软说明](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)应结合实际来源和发布者资格核对。这里是随 Python 分发的原版组件，非独立微软安装包。发布者须核实适用授权、在下载前展示条件，并让接收者、下游分发者同意。首启提供离线确认；确认不是替发布者取得授权。仅适用于微软代码，不增加对开源组件的限制。
2. **对应源码与重链接**：原生构建日志和链接对象未全部获得。NumPy OpenBLAS 含 libquadmath，另附 GCC、OpenBLAS、MinGW、同期 Rtools 配方、补丁和重链接参考。SoundFile 内的 Ogg、mpg123 版本按构建证据推定。[LAME 旧说明](https://lame.sourceforge.io/license.txt)与 3.100 的部分文件头口径不同；mpglib 与 FFT 的历史声明需一并复核。参见 `licenses/python-packages/RELINK.md` 和配套源码 `sndfile/README.md`。保留适用 LGPL 权利，未宣称已验证全部链接对象、实际重建或所有静态依赖。
3. **构建与专利**：FFmpeg 依赖清单不是链接表；已通过公开镜像层核对 rav1e 构建缓存的 275 份 Rust 源码，包括 cc 1.15.0。28 处未随 crate 单列正文的声明已逐项补证：9 处有对应上游版本，3 处为同项目参考，16 处据元数据映射标准文本。详见 CRATE-SUPPLEMENT.txt。未断言能完全复现。编码格式专利、地域和商业用途另行评估；例如 [LCEVCdec](https://github.com/v-novaltd/LCEVCdec/blob/main/COPYING)明确区分代码版权与专利。没有将其称为专利许可。
4. **模型与在线服务**：未见 INA 权重另发逐文件授权书，已记录包级 MIT 证据。识歌库元数据声明 ISC，不代表其中所有引擎及在线服务均获得单独授权；不随包转发可选引擎，不保证外部接口持续可用。请仅处理有权使用的素材。

披露疑点不能代替必要授权或对应源码。发布者应在分发前解决适用于自己的未决条件；如需先分享可审查的项目代码，源码附件不含 Python、FFmpeg、模型权重或识歌引擎。
