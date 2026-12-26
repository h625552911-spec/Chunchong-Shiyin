# 春虫拾音 1.0.0 · Windows x64 依赖索引

第 2 次打包。`SHA256SUMS.txt` 列出同一下载位置各附件的实际 SHA-256。第三方许可、二进制依赖和来源请同时查阅 [THIRD-PARTY.md](THIRD-PARTY.md)、[DISTRIBUTION.md](DISTRIBUTION.md) 及运行包内的 `licenses/`。下表只汇总 Python 原始元数据，个别库的补充许可在 `licenses/python-packages/`，不得把元数据当作独立授权。

`licenses/python-packages/distribution.json` 是此次实际打包清单。初始核查清单（files.json）另包含未打包的 45 件演示数据、41 件 AFM 和 1 件非本项目使用的图像演示分类器；Python 模块、声音模型、分段与导出功能均保留。本包不是通用 Python 开发环境，不提供完整的科学计算包样例集。

## Python：69 个分发包

按 `python/Lib/site-packages/` 内的 `.dist-info/METADATA` 扫描，取 License-Expression、简短 License 字段或 Trove 分类器。材料路径相对此目录，包括版权、作者和通知文件。

| 分发包 | 版本 | 包声明 | 包内材料 |
| --- | --- | --- | --- |
| `PyYAML` | 6.0.1 | MIT | `PyYAML-6.0.1.dist-info/LICENSE` |
| `Pyro4` | 4.82 | MIT | `Pyro4-4.82.dist-info/LICENSE` |
| `absl-py` | 2.4.0 | Apache-2.0 | `absl_py-2.4.0.dist-info/licenses/AUTHORS`<br>`absl_py-2.4.0.dist-info/licenses/LICENSE` |
| `astunparse` | 1.6.3 | BSD | `astunparse-1.6.3.dist-info/AUTHORS.rst`<br>`astunparse-1.6.3.dist-info/LICENSE` |
| `certifi` | 2023.7.22 | MPL-2.0 | `certifi-2023.7.22.dist-info/LICENSE` |
| `cffi` | 2.0.0 | MIT | `cffi-2.0.0.dist-info/licenses/AUTHORS`<br>`cffi-2.0.0.dist-info/licenses/LICENSE` |
| `charset-normalizer` | 3.2.0 | MIT | `charset_normalizer-3.2.0.dist-info/LICENSE` |
| `contourpy` | 1.3.2 | BSD License | `contourpy-1.3.2.dist-info/LICENSE` |
| `cryptography` | 48.0.0 | Apache-2.0 OR BSD-3-Clause | `cryptography-48.0.0.dist-info/licenses/LICENSE`<br>`cryptography-48.0.0.dist-info/licenses/LICENSE.APACHE`<br>`cryptography-48.0.0.dist-info/licenses/LICENSE.BSD` |
| `cycler` | 0.12.1 | BSD License | `cycler-0.12.1.dist-info/LICENSE` |
| `flatbuffers` | 25.12.19 | Apache 2.0 | 补充：`licenses/python-packages/upstream/flatbuffers.txt` |
| `fonttools` | 4.62.1 | MIT | `fonttools-4.62.1.dist-info/licenses/LICENSE`<br>`fonttools-4.62.1.dist-info/licenses/LICENSE.external` |
| `gast` | 0.4.0 | BSD 3-Clause | `gast-0.4.0.dist-info/LICENSE` |
| `google-auth` | 2.50.0 | Apache 2.0 | `google_auth-2.50.0.dist-info/licenses/LICENSE` |
| `google-auth-oauthlib` | 1.0.0 | Apache 2.0 | `google_auth_oauthlib-1.0.0.dist-info/LICENSE` |
| `google-pasta` | 0.2.0 | Apache 2.0 | `google_pasta-0.2.0.dist-info/LICENSE` |
| `grpcio` | 1.74.0 | Apache License 2.0 | `grpcio-1.74.0.dist-info/LICENSE` |
| `h5py` | 3.16.0 | BSD-3-Clause | `h5py-3.16.0.dist-info/licenses/LICENSE`<br>`h5py-3.16.0.dist-info/licenses/licenses/license.txt`<br>`h5py-3.16.0.dist-info/licenses/lzf/LICENSE.txt` |
| `idna` | 3.4 | BSD License | `idna-3.4.dist-info/LICENSE.md` |
| `ImageIO` | 2.37.3 | BSD-2-Clause | `imageio-2.37.3.dist-info/licenses/LICENSE` |
| `inaSpeechSegmenter` | 0.7.14 | MIT | `inaSpeechSegmenter-0.7.14.dist-info/LICENSE`<br>`inaSpeechSegmenter/sidekit_mfcc.py`<br>`inaSpeechSegmenter/features_vbx.py`<br>`inaSpeechSegmenter/pyannote_viterbi.py` |
| `keras` | 2.13.1 | Apache 2.0 | 补充：`licenses/python-packages/upstream/keras.txt` |
| `kiwisolver` | 1.5.0 | BSD License | `kiwisolver-1.5.0.dist-info/licenses/LICENSE` |
| `lazy-loader` | 0.5 | BSD-3-Clause | `lazy_loader-0.5.dist-info/licenses/LICENSE.md` |
| `libclang` | 18.1.1 | Apache License 2.0 | `libclang-18.1.1.dist-info/LICENSE.TXT` |
| `Markdown` | 3.10.2 | BSD-3-Clause | `markdown-3.10.2.dist-info/licenses/LICENSE.md` |
| `MarkupSafe` | 3.0.3 | BSD-3-Clause | `markupsafe-3.0.3.dist-info/licenses/LICENSE.txt` |
| `matplotlib` | 3.10.9 | Python Software Foundation License | `matplotlib-3.10.9.dist-info/LICENSE`<br>`matplotlib/mpl-data/fonts/ttf/LICENSE_DEJAVU`<br>`matplotlib/mpl-data/fonts/ttf/LICENSE_STIX` |
| `networkx` | 3.6.1 | BSD-3-Clause | `networkx-3.6.1.dist-info/licenses/LICENSE.txt`<br>`networkx/algorithms/bipartite/matching.py` |
| `numpy` | 1.24.3 | BSD-3-Clause | `numpy-1.24.3.dist-info/LICENSE.txt`<br>`numpy-1.24.3.dist-info/LICENSES_bundled.txt`<br>`numpy/LICENSE.txt` |
| `oauthlib` | 3.3.1 | BSD-3-Clause | `oauthlib-3.3.1.dist-info/licenses/LICENSE` |
| `onnxruntime-gpu` | 1.25.1 | MIT License | `onnxruntime/LICENSE`<br>`onnxruntime/ThirdPartyNotices.txt` |
| `opt_einsum` | 3.4.0 | MIT | `opt_einsum-3.4.0.dist-info/licenses/LICENSE` |
| `packaging` | 26.2 | Apache-2.0 OR BSD-2-Clause | `packaging-26.2.dist-info/licenses/LICENSE`<br>`packaging-26.2.dist-info/licenses/LICENSE.APACHE`<br>`packaging-26.2.dist-info/licenses/LICENSE.BSD` |
| `pandas` | 2.3.3 | BSD License | `pandas-2.3.3.dist-info/LICENSE` |
| `pillow` | 12.2.0 | MIT-CMU | `pillow-12.2.0.dist-info/licenses/LICENSE` |
| `protobuf` | 4.24.3 | 3-Clause BSD License | `protobuf-4.24.3.dist-info/LICENSE` |
| `psutil` | 5.9.5 | BSD-3-Clause | `psutil-5.9.5.dist-info/LICENSE` |
| `pyannote.core` | 5.0.0 | MIT License | `pyannote.core-5.0.0.dist-info/LICENSE` |
| `pyasn1` | 0.6.3 | BSD-2-Clause | `pyasn1-0.6.3.dist-info/licenses/LICENSE.rst` |
| `pyasn1_modules` | 0.4.2 | BSD | `pyasn1_modules-0.4.2.dist-info/licenses/LICENSE.txt` |
| `pycparser` | 2.21 | BSD | `pycparser-2.21.dist-info/LICENSE` |
| `pyparsing` | 3.3.2 | MIT | `pyparsing-3.3.2.dist-info/licenses/LICENSE` |
| `pytextgrid` | 0.1.4 | MIT | `pytextgrid-0.1.4.dist-info/LICENSE` |
| `python-dateutil` | 2.9.0.post0 | Dual License | `python_dateutil-2.9.0.post0.dist-info/LICENSE` |
| `pytz` | 2026.2 | MIT | `pytz-2026.2.dist-info/LICENSE.txt` |
| `requests` | 2.31.0 | Apache 2.0 | `requests-2.31.0.dist-info/LICENSE` |
| `requests-oauthlib` | 2.0.0 | ISC | `requests_oauthlib-2.0.0.dist-info/LICENSE` |
| `scikit-image` | 0.26.0 | BSD License | `scikit_image-0.26.0.dist-info/LICENSE.txt` |
| `scipy` | 1.15.3 | BSD License | `scipy-1.15.3.dist-info/LICENSE.txt`<br>`scipy/_lib/_uarray/LICENSE`<br>`scipy/fft/_pocketfft/LICENSE.md`<br>`scipy/sparse/linalg/_eigen/arpack/COPYING`<br>`scipy/spatial/qhull_src/COPYING.txt` |
| `serpent` | 1.42 | MIT | `serpent-1.42.dist-info/licenses/LICENSE` |
| `setuptools` | 65.5.0 | MIT License | `setuptools-65.5.0.dist-info/LICENSE` |
| `six` | 1.16.0 | MIT | `six-1.16.0.dist-info/LICENSE` |
| `sortedcontainers` | 2.4.0 | Apache 2.0 | `sortedcontainers-2.4.0.dist-info/LICENSE` |
| `soundfile` | 0.13.1 | BSD 3-Clause License | `soundfile-0.13.1.dist-info/LICENSE`<br>`_soundfile_data/COPYING` |
| `tensorboard` | 2.13.0 | Apache 2.0 | `tensorboard-2.13.0.dist-info/LICENSE` |
| `tensorboard-data-server` | 0.7.2 | Apache 2.0 | 补充：`licenses/python-packages/upstream/tensorboard-data-server.txt` |
| `tensorflow` | 2.13.1 | Apache 2.0 | 补充：`licenses/python-packages/upstream/tensorflow.txt` |
| `tensorflow-estimator` | 2.13.0 | Apache 2.0 | 补充：`licenses/python-packages/upstream/tensorflow-estimator.txt` |
| `tensorflow-intel` | 2.13.1 | Apache 2.0 | `tensorflow_intel-2.13.1.dist-info/LICENSE` |
| `tensorflow-io-gcs-filesystem` | 0.31.0 | Apache Software License | `tensorflow_io_gcs_filesystem-0.31.0.dist-info/LICENSE` |
| `termcolor` | 3.3.0 | MIT | `termcolor-3.3.0.dist-info/licenses/COPYING.txt` |
| `tifffile` | 2026.3.3 | BSD-3-Clause | `tifffile-2026.3.3.dist-info/licenses/LICENSE` |
| `typing_extensions` | 4.5.0 | Python Software Foundation License | `typing_extensions-4.5.0.dist-info/LICENSE` |
| `tzdata` | 2026.2 | Apache-2.0 | `tzdata-2026.2.dist-info/licenses/LICENSE`<br>`tzdata-2026.2.dist-info/licenses/licenses/LICENSE_APACHE` |
| `urllib3` | 2.0.4 | MIT License | `urllib3-2.0.4.dist-info/licenses/LICENSE.txt` |
| `Werkzeug` | 3.1.8 | BSD-3-Clause | `werkzeug-3.1.8.dist-info/licenses/LICENSE.txt` |
| `wheel` | 0.47.0 | MIT | `wheel-0.47.0.dist-info/licenses/LICENSE.txt` |
| `wrapt` | 2.1.2 | BSD-2-Clause | `wrapt-2.1.2.dist-info/licenses/LICENSE` |

## 独立工具和模型

Node.js 24.24.0 原版运行时，未预装 npm 模块。仅经用户授权时按需获取 ncm-audio-recognize@1.3.0。FFmpeg 和 FFprobe 版本 n8.1.4-49-gaa9f7a5289-20261225。下列摘要用于核对原版，允许替换的库不受此表限制。

## 关键文件指纹

以下是对 ZIP 中对应文件计算的 SHA-256，用于确认复核的是同一份文件，不是授权凭证。

| 包内相对路径 | SHA-256 |
| --- | --- |
| `bin/ffmpeg.exe` | `e54a23bd04378cb34755e025c146e67f4660ee5ab516038cfa5b11957bb218dc` |
| `bin/ffprobe.exe` | `3fb40bcc307a1a93bad821b9692ef187f4c71db6f7cb490ed91cd99da4738820` |
| `bin/node.exe` | `48d1892809ac34d21aed7b21b3fbf6d6a4273b34a6637215e02f2d8fcefcb38e` |
| `python/python.exe` | `5be4ea9f930ff31f567d0505d76fe86ad6ffe8ee50f81e2739a142829f19a10d` |
| `models/ced-tiny/model.onnx` | `3890f227660be71886ff48633d11a731993e0206db8a486781412c28a0873435` |
| `models/ced-tiny/config.json` | `3a060c57c28b8138cf66bbab2c0dcab79f07c871b600f52a06f2652bf3cad2bd` |
| `python/Lib/site-packages/inaSpeechSegmenter/models/keras_speech_music_cnn.hdf5` | `14379ba71352d8981bc24a15c069c84cf6f78ff2ffe7377d43b32465ebd06e01` |
| `python/Lib/site-packages/inaSpeechSegmenter/remote_utils.py` | `4ffddf232210822b4fb81666e93bdc919b7e2c6fdf4944f64a47583ab01bdfee` |
| `licenses/node-LICENSE.txt` | `64baf6633cdbe45fcb8c0cabcb9c278b325b1ff1f828b51481d4e4e2b4c8c7c6` |
| `licenses/FFmpeg-GPLv3.txt` | `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903` |
