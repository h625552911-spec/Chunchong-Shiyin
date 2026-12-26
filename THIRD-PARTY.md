# 春虫拾音 1.0.1 · 第三方组件

本项目的 [MPL 2.0](LICENSE) 不代替第三方条款。[品牌图形](BRANDING.md)另行处理。以下区分源码和便携包；对许可证的简述不替代原文，也不表示取得了任何服务、模型或二进制的额外授权。

## 源码仓库

- `src/webui/icons.js` 是 [Lucide](https://github.com/lucide-icons/lucide/blob/main/LICENSE) 图标子集，内含 ISC 许可和源自 Feather 的 MIT 许可及声明。请原样保留。它不是品牌专有图形。
- [CED-Tiny 来源说明](models/ced-tiny/NOTICE.md)和 [Apache 2.0 文本](models/ced-tiny/LICENSE)随源码提供，但仓库不含权重。第三方许可、版权声明由原权利人保留。
- 早期版本参考并适配了 [lovegaoshi/bili-music-segmenter](https://github.com/lovegaoshi/bili-music-segmenter/blob/f1b34f40fa012256eac43573f5a9218cf89fc93f/segment/segment.py) 的分段流程。感谢原作者同意本项目继续重构和升级。此说明不改变原仓库或其他贡献者的许可。
- `music/ncm_recognize.js`、`music/pcm.js` 和 `src/music_component.py` 是本项目的可选识歌适配。仓库不含第三方指纹库，`music/package.json` 没有需要预装的依赖。使用者须确认有权处理输入素材，并遵守第三方服务条款。

## Windows x64 便携包

以下对应 1.0.1，沿用 1.0.0 公开测试版的第三方运行时，工具链版本、来源、指纹、配套源码与未解决项见[分发说明](DISTRIBUTION.md)和[核查记录](RELEASE-AUDIT.md)。[组件索引](DEPENDENCIES.md)列出 Python 版本及关键文件哈希。

- [Python](https://www.python.org/) 3.11.5：见 python/LICENSE.txt、[Microsoft 运行库条件](WINDOWS-RUNTIME.txt)、`licenses/python-runtime/` 和 `licenses/python-packages/`。Python 库版本见 licenses/runtime-versions.txt，各依赖许可见 python/Lib/site-packages 中相应的 dist-info 或库目录。
- [inaSpeechSegmenter](https://pypi.org/project/inaSpeechSegmenter/0.7.14/) 0.7.14：主项目 MIT，见 `python/Lib/site-packages/inaSpeechSegmenter-0.7.14.dist-info/LICENSE`。`remote_utils.py` 已调整为优先加载本地模型。`sidekit_mfcc.py` 为 SIDEKIT 代码，LGPL-3.0-or-later；`features_vbx.py` 使用 Apache-2.0；`pyannote_viterbi.py` 另有 CNRS 的 MIT 声明。[模型附件](https://github.com/ina-foss/inaSpeechSegmenter/releases/tag/models)与上游两个早期 MIT 包中的权重相同，按包级依据保留原声明；不宣称另有权重专项授权。证据、原版源码、补丁、LGPL/GPL 正文和替换说明见 `licenses/ina/`。
- [CED-Tiny](https://huggingface.co/mispeech/ced-tiny) 由 mispeech 提供，模型来源、版本和 SHA-256 见 models/ced-tiny/NOTICE.md，随附 LICENSE。使用 ONNX Runtime CPU 执行。
- [FFmpeg / FFprobe](https://ffmpeg.org/)：`n8.1.4-49-gaa9f7a5289-20261225`，由 [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-25-12-42) 提供的独立程序，GPL-3.0-or-later。见 `licenses/FFmpeg-GPLv3.txt`、`licenses/FFmpeg-build.txt`、`licenses/ffmpeg-components/` 及一键包旁的 `FFmpeg-core-source.zip`、`FFmpeg-deps-A.zip`、`FFmpeg-deps-B.zip`。
- [Node.js v24.24.0](https://nodejs.org/dist/v24.24.0/)：见 `licenses/node-LICENSE.txt`。不随包提供 npm 依赖。经使用者选择后，首次联网识歌从 npm 官方获取 Aki Nazuki 的 [ncm-audio-recognize 1.3.0](https://www.npmjs.com/package/ncm-audio-recognize/v/1.3.0)。上游声明 ISC，但未发现 `afp.wasm` 和 `sandbox.bundle.cjs` 的单独权利说明。不得将下载过的用户组件目录打入分发包。本项目并非网易云官方产品，不保证接口可用或授予第三方服务使用权。
- SoundFile 自带的 [libsndfile](https://github.com/libsndfile/libsndfile) 另适用 LGPL，见 `python/Lib/site-packages/_soundfile_data/COPYING`、`licenses/sndfile/`。配套源码与重链接说明见 `Python-third-party-sources.zip` 中的 `sndfile/` 和 `packages/`。允许依相应许可替换、修改这些库并为调试修改进行逆向工程。ONNX Runtime 的 MIT 和第三方说明见 `python/Lib/site-packages/onnxruntime/LICENSE` 和 `ThirdPartyNotices.txt`。

本地工作台沿用 OneClickSegmenter 的部分文件格式和接口。第三方权利人没有为本产品背书。
