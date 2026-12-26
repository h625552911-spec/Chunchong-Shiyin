# 春虫拾音 1.0.1 · Windows x64 分发说明

本说明对应 1.0.1，第三方运行时与 1.0.0 公开测试版相同，不能用来给早期 ZIP 补签授权。自有源码按 [MPL 2.0](LICENSE) 提供；[品牌](BRANDING.md)、[第三方组件](THIRD-PARTY.md)分别处理。具体查证范围与剩余疑点见[核查记录](RELEASE-AUDIT.md)。本说明不是第三方授权书。

## 同一下载位置要提供什么

- **普通用户只需** `Chunchong-Shiyin-1.0.1-Windows-x64.zip`。包含应用源码、独立 Python、FFmpeg、FFprobe、Node.js、INA 和 CED-Tiny、许可文本及各项通知。首次使用需阅读 [Windows 运行库条件](WINDOWS-RUNTIME.txt)，同意后再运行；不采集个人信息。仅自动化使用请先单独运行 `accept-runtime-terms.bat`，不要让 Agent 代替用户接受。
- **发布者同时提供** `Chunchong-Shiyin-1.0.1-source.zip`、`Python-third-party-sources.zip`、`FFmpeg-core-source.zip`、`FFmpeg-deps-A.zip`、`FFmpeg-deps-B.zip`。随下载页标出这五份免费源码的入口、Windows 条件、核查说明和 `SHA256SUMS.txt`。群文件、网盘等也要确保每位接收者有同等访问权，不额外收费、无需请求授权才能获取源码；保存同版材料，不要只贴私有仓库或临时 CI 链接。发布前先复核下文和核查记录的开放项。
- FFmpeg/FFprobe 由独立进程调用，二进制未改，不将其链接到本项目。参见 [GPLv3 第 1、6 条](https://spdx.org/licenses/GPL-3.0-only.html) 和 [FFmpeg 说明](https://ffmpeg.org/legal.html)。保留 LGPL 相关库的修改、替换、重新链接及为调试修改所需的逆向工程权利。第三方许可不改为 MPL；校验值仅用于核对发布副本。
- 不要重压日用目录。不得随包分发已确认记录、个人数据、`music/node_modules`、`music/optional` 或 npm。可选联网识歌由最终用户授权后从上游取用，须另行确认服务及组件的使用条件。

## 固定的工具版本

| 运行文件 | SHA-256 |
| --- | --- |
| bin/ffmpeg.exe | `e54a23bd04378cb34755e025c146e67f4660ee5ab516038cfa5b11957bb218dc` |
| bin/ffprobe.exe | `3fb40bcc307a1a93bad821b9692ef187f4c71db6f7cb490ed91cd99da4738820` |
| bin/node.exe | `48d1892809ac34d21aed7b21b3fbf6d6a4273b34a6637215e02f2d8fcefcb38e` |

- [Windows GPL 静态构建](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-25-12-42)：`ffmpeg-n8.1.4-49-gaa9f7a5289-win64-gpl-8.1.zip`，SHA-256 `c6c56d330a9f9e3c494a5a4218fdb797b9dbb97ef2859c8087c57f283ddf5d40`。原包 `LICENSE.txt` 与核心源码 `COPYING.GPLv3` 一致，存为 `licenses/FFmpeg-GPLv3.txt`；`licenses/FFmpeg-build.txt` 是实际版本和 configure 参数。未携带 ffplay。
- [Node 24.24.0 x64](https://nodejs.org/dist/v24.24.0/)：`node-v24.24.0-win-x64.zip`，SHA-256 `97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc`。取原版签名 exe 和同包完整 `LICENSE`（含随附库通知，`licenses/node-LICENSE.txt`）。不带 npm、通用音频解码包或任何预装 npm 模块。
- [识歌上游](https://github.com/akinazuki/NeteaseCloudMusic-Audio-Recognize) Aki Nazuki，`ncm-audio-recognize@1.3.0` 元数据声明 ISC。下载地址、原包 SHA-512 及文件 SHA-256 固定在 `src/music_component.py`。安装时只读白名单，保留上游 README 和 package.json，不运行安装脚本。本项目的 `music/pcm.js` 仅处理 FFmpeg 生成的单声道 48 kHz PCM16 WAV，不改上游代码；使用 Node 的模块解析接口为上游该次导入提供适配。识歌组件和查询接口并非本站或网易云官方支持的产品，内含指纹引擎的单独权利说明仍有待明确。

## FFmpeg 源码材料说明

- [构建流水线 51782610304](https://github.com/FFmpeg-Builds/FFmpeg-Builds/actions/runs/51782610304) 的 `download-cache`，artifact 17848050079，SHA-256 `d605af73fa9eede2d7a77a833594f7caed23053028cedb2a696fecfa208ef6ed`。这是获取原料的记录，不是给最终用户的持久链接。
- `ff-core-aa9f7a5289.zip` 为 [核心快照](https://github.com/FFmpeg/FFmpeg/tree/aa9f7a5289e6f597d472ac07999080a699975ce7)；`ff-recipes.zip` 为 [构建配方](https://github.com/FFmpeg-Builds/FFmpeg-Builds/tree/a205323295fe2ab7b3b7c459c73cd5b025fdce48)，包含脚本、补丁、镜像定义和上游 MIT 许可。配方提交同时匹配发布标签和 Actions 记录。
- 依据 [win64 gpl 8.1 实际构建日志](https://github.com/FFmpeg-Builds/FFmpeg-Builds/actions/runs/51782610304/job/160087936346) 核对 97 个挂载的下载缓存。`stages.tsv` 和仓库 `tools/ffmpeg-win64-8.1-inputs.tsv` 各行给出脚本、原始文件名、大小和实际 SHA-256。文件名内的摘要是上游下载命令的缓存键，并非文件哈希。构建输入含间接依赖和工具，不等于静态链接表。运行包的 `licenses/ffmpeg-components/` 提供按原始归档哈希检索的声明和通知。
- [rav1e 源码](https://github.com/xiph/rav1e/tree/31435de9d76fddd38f6dcc31d4014574cebb2092)的仓库锁文件为 `rav1e-Cargo.lock`。`rav1e-crates/` 为按锁文件逐项校验的 273 份注册表源码，含开发及其他平台依赖。`compiler-crates/` 与 `cc-candidates.json` 补充 10 份构建工具候选源码。上游 `50-rav1e.sh` 执行 `cargo update cc`，本次流水线该层复用缓存；cc 是 Cargo 构建依赖，不是运行时另需安装的组件，不能把候选版本说成实际使用版本。

### rav1e 构建缓存核对

在公开的 `ghcr.io/ffmpeg-builds/ffmpeg-builds/win64-gpl-8.1` 容器中比对了以下记录。层序号会随缓存更新，复核以摘要为准：

- 目标镜像 `sha256:154d14c762533261d82bc58238ac8b1eea8b3b5c1b4805d626cf662c3e0735f8` 的 linux/amd64 层 `sha256:2033c6a2f4a0fe1674f4d95ecc5489a6db7c816f9f2a37360f6e907d134a8afa` 和 2026-12-24 13:52:43 UTC 的构建缓存层 `sha256:7e636cebf2dab06db5ec56fc21385822bf241ebbc2e793d1d69e25bd1de17a93` 均含同一 `librav1e.a`，SHA-256 为 `7204779ed7483ee69c7d945a66ee7a8ea9cecf15d47cfae80dadbfdcb8bb675a`。
- 构建层可见 275 份注册表归档，其中 272 份与原锁文件一致；cc 1.2.26 换为 [1.15.0](https://static.crates.io/crates/cc/cc-1.15.0.crate)，新增 find-msvc-tools 0.1.18 和 shlex 2.0.1，保留 shlex 1.3.0。根目录运行 `sha256sum -c rav1e-observed-SHA256SUMS` 可单独校验这些源码。其余归档仅留作原始依赖和对照，不表示参与最终构建。缓存内未保留更新后的锁文件，不把下载清单等同于每个 crate 的实际链接证明。

### 核验与重建

1. 三份 FFmpeg ZIP 均是独立归档，不是分卷压缩。将三份解到同一空目录，进入 `FFmpeg-8.1-win64-source`，在 Linux 分别执行 `sha256sum -c SHA256SUMS-core`、`sha256sum -c SHA256SUMS-A` 和 `sha256sum -c SHA256SUMS-B`。两个依赖包合计 97 份 `downloads/*.tar.xz`。保留文件名，勿直接执行未经检查的第三方脚本。
2. 用保留执行位的工具解开配方与核心快照。在独立 Linux、Bash、Docker Buildx 环境下，将 `downloads/` 放入配方目录的 `.cache/downloads/`。在配方副本跳过 makeimage.sh 的全量 `./download.sh`，保留 generate，使用 `./makeimage.sh win64 gpl 8.1`。Rust 源码可按锁定表和校验值预置到 Cargo 缓存或本地源。上游 Windows 基础镜像记录为 `ghcr.io/ffmpeg-builds/ffmpeg-builds/base-win64@sha256:3706e35a0fd33d6278246a9b5dd2307cc1dbdcdad355cdb8b89804f8d4e1dcf5`。
3. 在配方副本 build.sh 创建 ffbuild 挂载目录后，将指定的核心快照根目录复制为 `ffbuild/core`；把容器中 git clone 那一行替换为 `cp -a /ffbuild/core ffmpeg`，指定 `--extra-version=20261225`。无 Git 标签时按核心的 ffbuild/version.sh 处理版本字符串。执行 `./build.sh win64 gpl 8.1`，与附带版本、编译参数和格式能力对照。实际报告为 MinGW GCC 16.2.0；另需镜像中的编译工具、Rust Windows GNU 目标和 cargo-c。镜像、工具及上游引用可能变化；未在本机完整重编译，不能证明二进制逐字节可复现。

仓库整理工具：`python tools/collect_ffmpeg_sources.py <原料目录> <新输出目录>`。输入为上述固定快照、`ffdeps-51782610304.zip`、`runtimes/licenses/`、Rust 包与清单。输出是已校验的三份 ZIP，不执行下载内容；不能仅用它从空目录下载或重建程序。

## Python 与模型

- `licenses/python-runtime/`：CPython 3.11.5、Tcl/Tk、微软运行库、OpenSSL 等的版本与许可。`python/LICENSE.txt` 和其中 Windows 附加条件须保留。分发者须核实自己适用的条款，要求后续分发者和外部用户同意对微软代码的保护条件；应用、Python 及其他开源组件不受这组额外条件约束。BAT 的确认仅记录在本地 data 目录，不代替发布者核实授权。
- `licenses/python-packages/`：69 个分发包的材料、版权、字体、原生库及来源。初始核查与实际发包范围见其中的 `README.md` 和 `distribution.json`。`licenses/ina/` 附原版源码、模型证据、SIDEKIT 许可及改动补丁；`licenses/sndfile/` 附 LGPL 和替换说明。
- `Python-third-party-sources.zip`：`packages/` 下为 Eigen、OpenBLAS、GCC、证书等材料，`sndfile/` 下为 SoundFile、libsndfile 和编解码库的源码、配方与重链接说明。它不是整个解释器的源码镜像。
