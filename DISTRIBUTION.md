# 春虫拾音 1.0.0 · Windows x64 内部候选包

这是发布材料清单，不是开源放行或再分发授权。仅对应此处锁定的版本，不适用于早期群测 ZIP。不要从日用目录重新压包。当前仓库自有代码使用 MPL 2.0，名称和标志另见 BRANDING.md，依赖各自保留原许可。早期项目来源和待确认事项见 RELEASE-AUDIT.md。

## 给打包者

1. 运行包必须包含本版源文件、MPL 正文、品牌说明、第三方声明、运行时许可及构建信息。分发下载时同一位置另放 `FFmpeg-8.1-win64-source.zip`，标明这是免费获取对应源码的入口，不是运行必需的下载。必须保证接收者可访问；不能只留私有仓库链接、临时 CI 链接或 FFmpeg 首页。不要将下面的候选材料说成已通过法律审核。
2. 运行包不包含 `music/node_modules`、`music/optional`、npm、第三方指纹二进制或用户数据。不要打包已联网运行过的目录。使用者选择联网后，电脑直连 npm 官方取得可选客户端，不从维护者处取得副本。采用上游服务前仍须确认相关服务及组件的使用条件。
3. 当前独立调用 FFmpeg/FFprobe，不修改上游程序，不链接到春虫拾音源码。适用 [GPL 第 6 条](https://spdx.org/licenses/GPL-3.0-or-later.html) 及 [FFmpeg 说明](https://ffmpeg.org/legal.html)。二进制更换后必须重做版本映射和材料检查。不要把同目录中的第三方许可改写为 MPL。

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
- `downloads/` 为流水线原始分项 `.tar.xz`。`stages.tsv` 对应构建脚本，文件名后缀为上游下载命令哈希，不是文件哈希；实际 SHA-256 见 `SHA256SUMS`。保留间接依赖和各源码内的许可，排除 Linux 专用、nonfree 专用及本配置禁用的阶段。脚本清单不是静态链接证明。
- [rav1e 源码版本](https://github.com/xiph/rav1e/tree/31435de9d76fddd38f6dcc31d4014574cebb2092) 的仓库锁文件另存为 `rav1e-Cargo.lock`。`rav1e-crates/` 是按该锁文件逐项校验的 273 份注册表源码，含非目标平台和开发依赖。`compiler-crates/` 补充构建日期前可用的 cc 等构建依赖候选版本及 `cc-candidates.json`。上游 `50-rav1e.sh` 在编译阶段执行 `cargo update cc`，无法仅从下载缓存确定更新后锁文件，不能把候选版本当作实际版本证明。

### 重建提示

在 Linux、Bash、Docker Buildx 环境下先核验 `sha256sum -c SHA256SUMS`。用保留执行位的工具解开配方，将 `downloads/` 放在配方根目录的 `.cache/downloads/`。上游入口为 `./makeimage.sh win64 gpl 8.1` 和 `./build.sh win64 gpl 8.1`。使用快照时应跳过 makeimage.sh 的全量 `./download.sh`，保留 generate 步骤；把核心快照解到配方的 `ffbuild` 目录之外，预先复制至 `ffbuild` 挂载目录（在脚本重建目录之后），替换容器内的 git clone 为从该快照复制到 `/ffbuild/ffmpeg`，指定 `--extra-version=20261225`。无 Git 标签时按上游 `ffbuild/version.sh` 处理版本字符串。Rust 包可按锁定表和校验值预置到 Cargo 的缓存或本地源。

实际工具链报告为 MinGW GCC 16.2.0；另需镜像中的编译工具、Rust Windows GNU 目标和 cargo-c。上游镜像和工具依赖可能浮动。本次核验的是来源、静态材料与运行行为，没有在隔离工具链中重新构建或证明二进制逐字节可复现。交付前仍须核实动态更新的构建依赖，以及适用的第三方许可、归属和源码范围。

材料整理脚本：`python tools/collect_ffmpeg_sources.py <原料目录> <新文件.zip>`。原料目录包含上述输入、`ffdeps-51782610304.zip`、`runtimes/licenses/`、Rust 包和锁定清单。仅适用于本批次，输出必须是新路径。
