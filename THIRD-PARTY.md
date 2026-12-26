# 春虫拾音 1.0.0 · 第三方组件

本项目的 [MPL 2.0](LICENSE) 不代替第三方条款。[品牌图形](BRANDING.md)另行处理。以下区分源码和便携包；对许可证的简述不替代原文，也不表示取得了任何服务、模型或二进制的额外授权。

## 源码仓库

- `src/webui/icons.js` 是 [Lucide](https://github.com/lucide-icons/lucide/blob/main/LICENSE) 图标子集，内含 ISC 许可和源自 Feather 的 MIT 许可及声明。请原样保留。它不是品牌专有图形。
- [CED-Tiny 来源说明](models/ced-tiny/NOTICE.md)和 [Apache 2.0 文本](models/ced-tiny/LICENSE)随源码提供，但仓库不含权重。第三方许可、版权声明由原权利人保留。
- 旧记录提到适配了 [bili-music-segmenter 的分段流程](https://github.com/lovegaoshi/bili-music-segmenter/blob/f1b34f40fa012256eac43573f5a9218cf89fc93f/segment/segment.py)。这不是转授权声明，历史来源及发布前处理见[核查记录](RELEASE-AUDIT.md)。
- `music/ncm_recognize.js` 是调用可选服务的适配脚本。`music/package.json` 声明依赖，不含第三方实现或模型。调用网络接口前须遵守服务条款，并自行确认对输入素材的使用权限。

## Windows x64 便携包

下列路径相对于解压根目录。版本与许可材料对应 1.0.0 群测 ZIP，另见[依赖清单](DEPENDENCIES.md)。**此清单不是分发放行记录**，打包者请先阅读[发布核查及待办](RELEASE-AUDIT.md)。

- [Python](https://www.python.org/) 3.11：见 python/LICENSE.txt。Python 库版本见 licenses/runtime-versions.txt，各依赖许可见 python/Lib/site-packages 中相应的 dist-info 或库目录。
- [inaSpeechSegmenter](https://pypi.org/project/inaSpeechSegmenter/0.7.14/) 0.7.14：主项目 MIT，见 `python/Lib/site-packages/inaSpeechSegmenter-0.7.14.dist-info/LICENSE`。`remote_utils.py` 已调整为优先加载本地模型。`sidekit_mfcc.py` 为 SIDEKIT 代码，LGPL-3.0-or-later；`features_vbx.py` 使用 Apache-2.0；`pyannote_viterbi.py` 另有 CNRS 的 MIT 声明。[模型附件](https://github.com/ina-foss/inaSpeechSegmenter/releases/tag/models)的分发范围单独核对。
- [CED-Tiny](https://huggingface.co/mispeech/ced-tiny) 由 mispeech 提供，模型来源、版本和 SHA-256 见 models/ced-tiny/NOTICE.md，随附 LICENSE。使用 ONNX Runtime CPU 执行。
- [FFmpeg / FFprobe](https://ffmpeg.org/)：2022-12-29-git-d39b34123d-full_build-www.gyan.dev，启用 GPL 和 version3 的 Windows 静态构建。见 licenses/FFmpeg-GPLv3.txt、[构建发布页](https://www.gyan.dev/ffmpeg/builds/)及 [FFmpeg 代码版本](https://github.com/FFmpeg/FFmpeg/tree/d39b34123d)。运行 bin\ffmpeg.exe -version 查看完整编译配置。
- [Node.js](https://github.com/nodejs/node/tree/v16.20.0) v16.20.0，见 `licenses/node-LICENSE.txt`。选配识歌使用 [ncm-audio-recognize](https://github.com/akinazuki/NeteaseCloudMusic-Audio-Recognize) 1.3.0 及其依赖，元数据和所附许可在 `music/node_modules/`。该包声明 ISC，不代表能对所有内嵌文件和依赖作同样保证。联网查询需用户授权；本项目非网易云官方产品。
- SoundFile 自带的 [libsndfile](https://github.com/libsndfile/libsndfile) 另适用 LGPL，见 `python/Lib/site-packages/_soundfile_data/COPYING`。ONNX Runtime 的 MIT 和第三方说明见 `python/Lib/site-packages/onnxruntime/LICENSE` 和 `ThirdPartyNotices.txt`。

本地工作台沿用 OneClickSegmenter 的部分文件格式和接口。第三方权利人没有为本产品背书。
