// SPDX-License-Identifier: MPL-2.0
const assert = require("node:assert/strict");
const { AudioContext } = require("../music/pcm.js");
const sample = Buffer.alloc(50);
sample.write("RIFF"); sample.writeUInt32LE(42, 4);
sample.write("WAVEfmt ", 8); sample.writeUInt32LE(16, 16);
sample.writeUInt16LE(1, 20); sample.writeUInt16LE(1, 22);
sample.writeUInt32LE(48000, 24); sample.writeUInt32LE(96000, 28);
sample.writeUInt16LE(2, 32); sample.writeUInt16LE(16, 34);
sample.write("data", 36); sample.writeUInt32LE(6, 40);
sample.writeInt16LE(-32768, 44); sample.writeInt16LE(32767, 48);
const decode = bytes => new AudioContext().decodeAudioData(bytes);
assert.deepEqual([...decode(sample).getChannelData(0)], [-1, 0, 32767 / 32768]);
assert.throws(() => decode(sample.subarray(0, 49)));
sample.writeUInt16LE(2, 22);
assert.throws(() => decode(sample));
