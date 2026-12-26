# Windows x64 1.0.0 旧群测包：历史依赖及许可索引

**历史快照，不是当前版本清单。** 当前候选包复用原 Python 环境与模型，已替换 FFmpeg、FFprobe、Node 及对应许可，移除下表全部 82 个预装 npm 实例。当前运行时、指纹组件和分发材料见 [DISTRIBUTION.md](DISTRIBUTION.md)。

此表对应压缩包 SHA-256 `993dbdf6dd53043f9388a6ba21a9d2f9cdc3479b7e2c57cf2035dd79a7bf8e61`。仅记录包内的版本、项目声明及随附材料位置。**存在文件不代表许可完整，缺少独立文本也不等于没有许可**。文件级例外、样例数据和二进制组件另见[核查记录](RELEASE-AUDIT.md)。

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
| `flatbuffers` | 25.12.19 | Apache 2.0 | 未发现独立文本，见核查记录 |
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
| `keras` | 2.13.1 | Apache 2.0 | 未发现独立文本，见核查记录 |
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
| `tensorboard-data-server` | 0.7.2 | Apache 2.0 | 未发现独立文本，见核查记录 |
| `tensorflow` | 2.13.1 | Apache 2.0 | 未发现独立文本，见核查记录 |
| `tensorflow-estimator` | 2.13.0 | Apache 2.0 | 未发现独立文本，见核查记录 |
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

## Node：82 个安装实例

按 `music/node_modules/` 下的包目录和嵌套 `node_modules` 扫描，路径相对此目录。`safe-buffer` 安装两次，分别列出。两个用于模块模式切换的子目录清单不是独立包。声明来自实际 `package.json`，`README` 补充项单列；其中 `mp3` 声明 GPL v2、`aac` 声明 LGPL v3 或后续版本。

| 包名 | 版本 | 包声明 | 包内材料 |
| --- | --- | --- | --- |
| `@babel/runtime` | 7.23.7 | MIT | `@babel/runtime/LICENSE` |
| `aac` | 0.1.3 | LGPL | `aac/LICENSE`<br>`aac/README.md` |
| `abc` | 0.5.1 | 未声明 | 未发现独立文本，见核查记录 |
| `accepts` | 1.3.8 | MIT | `accepts/LICENSE` |
| `alac` | 0.1.0 | Apache-2.0 | `alac/README.md` |
| `array-flatten` | 1.1.1 | MIT | `array-flatten/LICENSE` |
| `automation-events` | 4.0.25 | MIT | `automation-events/LICENSE` |
| `av` | 0.4.9 | MIT | `av/README.md` |
| `body-parser` | 1.20.1 | MIT | `body-parser/LICENSE` |
| `bytes` | 3.1.2 | MIT | `bytes/LICENSE` |
| `call-bind` | 1.0.5 | MIT | `call-bind/LICENSE` |
| `coffee-script` | 1.7.1 | MIT | `coffee-script/LICENSE` |
| `coffeeify` | 0.6.0 | MIT | `coffeeify/LICENSE` |
| `safe-buffer` | 5.2.1 | MIT | `content-disposition/node_modules/safe-buffer/LICENSE` |
| `content-disposition` | 0.5.4 | MIT | `content-disposition/LICENSE` |
| `content-type` | 1.0.5 | MIT | `content-type/LICENSE` |
| `convert-source-map` | 0.3.5 | MIT | `convert-source-map/LICENSE` |
| `cookie-signature` | 1.0.6 | MIT | `cookie-signature/Readme.md` |
| `cookie` | 0.5.0 | MIT | `cookie/LICENSE` |
| `debug` | 2.6.9 | MIT | `debug/LICENSE` |
| `define-data-property` | 1.1.1 | MIT | `define-data-property/LICENSE` |
| `depd` | 2.0.0 | MIT | `depd/LICENSE` |
| `destroy` | 1.2.0 | MIT | `destroy/LICENSE` |
| `ee-first` | 1.1.1 | MIT | `ee-first/LICENSE` |
| `encodeurl` | 1.0.2 | MIT | `encodeurl/LICENSE` |
| `escape-html` | 1.0.3 | MIT | `escape-html/LICENSE` |
| `etag` | 1.8.1 | MIT | `etag/LICENSE` |
| `safe-buffer` | 5.2.1 | MIT | `express/node_modules/safe-buffer/LICENSE` |
| `express` | 4.18.2 | MIT | `express/LICENSE` |
| `finalhandler` | 1.2.0 | MIT | `finalhandler/LICENSE` |
| `flac` | 0.3.0 | 未声明 | 未发现独立文本，见核查记录 |
| `forwarded` | 0.2.0 | MIT | `forwarded/LICENSE` |
| `fresh` | 0.5.2 | MIT | `fresh/LICENSE` |
| `fsa` | 0.5.1 | 未声明 | 未发现独立文本，见核查记录 |
| `function-bind` | 1.1.2 | MIT | `function-bind/LICENSE` |
| `get-intrinsic` | 1.2.2 | MIT | `get-intrinsic/LICENSE` |
| `gopd` | 1.0.1 | MIT | `gopd/LICENSE` |
| `has-property-descriptors` | 1.0.1 | MIT | `has-property-descriptors/LICENSE` |
| `has-proto` | 1.0.1 | MIT | `has-proto/LICENSE` |
| `has-symbols` | 1.0.3 | MIT | `has-symbols/LICENSE` |
| `hasown` | 2.0.0 | MIT | `hasown/LICENSE` |
| `http-errors` | 2.0.0 | MIT | `http-errors/LICENSE` |
| `iconv-lite` | 0.4.24 | MIT | `iconv-lite/LICENSE` |
| `inherits` | 2.0.4 | ISC | `inherits/LICENSE` |
| `ipaddr.js` | 1.9.1 | MIT | `ipaddr.js/LICENSE` |
| `media-typer` | 0.3.0 | MIT | `media-typer/LICENSE` |
| `merge-descriptors` | 1.0.1 | MIT | `merge-descriptors/LICENSE` |
| `methods` | 1.1.2 | MIT | `methods/LICENSE` |
| `mime-db` | 1.52.0 | MIT | `mime-db/LICENSE` |
| `mime-types` | 2.1.35 | MIT | `mime-types/LICENSE` |
| `mime` | 1.6.0 | MIT | `mime/LICENSE` |
| `mkdirp` | 0.3.5 | MIT | `mkdirp/LICENSE` |
| `mp3` | 0.1.0 | GPL | `mp3/README.md` |
| `ms` | 2.0.0 | MIT | `ms/license.md` |
| `ncm-audio-recognize` | 1.3.0 | ISC | 未发现独立文本，见核查记录 |
| `negotiator` | 0.6.3 | MIT | `negotiator/LICENSE` |
| `object-inspect` | 1.13.1 | MIT | `object-inspect/LICENSE` |
| `on-finished` | 2.4.1 | MIT | `on-finished/LICENSE` |
| `parseurl` | 1.3.3 | MIT | `parseurl/LICENSE` |
| `path-to-regexp` | 0.1.7 | MIT | `path-to-regexp/LICENSE` |
| `proxy-addr` | 2.0.7 | MIT | `proxy-addr/LICENSE` |
| `qs` | 6.11.0 | BSD-3-Clause | `qs/LICENSE.md` |
| `range-parser` | 1.2.1 | MIT | `range-parser/LICENSE` |
| `raw-body` | 2.5.1 | MIT | `raw-body/LICENSE` |
| `regenerator-runtime` | 0.14.1 | MIT | `regenerator-runtime/LICENSE` |
| `safer-buffer` | 2.1.2 | MIT | `safer-buffer/LICENSE` |
| `ms` | 2.1.3 | MIT | `send/node_modules/ms/license.md` |
| `send` | 0.18.0 | MIT | `send/LICENSE` |
| `serve-static` | 1.15.0 | MIT | `serve-static/LICENSE` |
| `set-function-length` | 1.1.1 | MIT | `set-function-length/LICENSE` |
| `setprototypeof` | 1.2.0 | ISC | `setprototypeof/LICENSE` |
| `side-channel` | 1.0.4 | MIT | `side-channel/LICENSE` |
| `statuses` | 2.0.1 | MIT | `statuses/LICENSE` |
| `through` | 2.3.8 | MIT | `through/LICENSE.APACHE2`<br>`through/LICENSE.MIT` |
| `toidentifier` | 1.0.1 | MIT | `toidentifier/LICENSE` |
| `tslib` | 2.6.2 | 0BSD | `tslib/CopyrightNotice.txt`<br>`tslib/LICENSE.txt` |
| `type-is` | 1.6.18 | MIT | `type-is/LICENSE` |
| `unpipe` | 1.0.0 | MIT | `unpipe/LICENSE` |
| `utils-merge` | 1.0.1 | MIT | `utils-merge/LICENSE` |
| `vary` | 1.1.2 | MIT | `vary/LICENSE` |
| `web-audio-api-cjs` | 0.2.4 | MIT | `web-audio-api-cjs/LICENSE` |
| `web-audio-api` | 0.2.2 | MIT | `web-audio-api/LICENSE` |

## 关键文件指纹

以下是对 ZIP 中对应文件计算的 SHA-256，用于确认复核的是同一份文件，不是授权凭证。

| 包内相对路径 | SHA-256 |
| --- | --- |
| `bin/ffmpeg.exe` | `7b6c9796f3525653bbb85cbf6bf9db4f9c72efa955d8608c37e7e35189b1cc15` |
| `bin/ffprobe.exe` | `0790588776d433402ec504c948d8a69260904250cd601c175ee04c95d2721c9c` |
| `bin/node.exe` | `a49f9e852f80cfc00ddcd75dcfccbe2987672f78dcbf7f5454a832479c77f448` |
| `python/python.exe` | `5be4ea9f930ff31f567d0505d76fe86ad6ffe8ee50f81e2739a142829f19a10d` |
| `models/ced-tiny/model.onnx` | `3890f227660be71886ff48633d11a731993e0206db8a486781412c28a0873435` |
| `models/ced-tiny/config.json` | `3a060c57c28b8138cf66bbab2c0dcab79f07c871b600f52a06f2652bf3cad2bd` |
| `python/Lib/site-packages/inaSpeechSegmenter/models/keras_speech_music_cnn.hdf5` | `14379ba71352d8981bc24a15c069c84cf6f78ff2ffe7377d43b32465ebd06e01` |
| `music/node_modules/ncm-audio-recognize/src/afp.wasm` | `8064415bb66e45410e88877f07cd007a3ae62ebf463aac13c159a8f13e4c8fe8` |
| `music/node_modules/ncm-audio-recognize/src/sandbox.bundle.cjs` | `ac81ef0d783e9048c5eebcaac0b367d330149d72aa1a6d8f2f30fb99e3ad46b3` |
| `python/Lib/site-packages/inaSpeechSegmenter/remote_utils.py` | `4ffddf232210822b4fb81666e93bdc919b7e2c6fdf4944f64a47583ab01bdfee` |
| `licenses/node-LICENSE.txt` | `ba325815d3df8819bebaf37cad67d6e1f82271e1e4a1189b53abd28e261977d6` |
| `licenses/FFmpeg-GPLv3.txt` | `0b383d5a63da644f628d99c33976ea6487ed89aaa59f0b3257992deac1171e6b` |
