// SPDX-License-Identifier: MPL-2.0
// This is only the input contract for our own 48 kHz signed mono WAV samples.
export class AudioContext {
  decodeAudioData(bytes) {
    const tag = offset => bytes.toString("ascii", offset, offset + 4);
    if (bytes.length < 44 || tag(0) !== "RIFF" || tag(8) !== "WAVE") {
      throw new Error("Expected a RIFF/WAVE sample");
    }
    let pcm = false;
    for (let i = 12; i + 8 <= bytes.length;) {
      const size = bytes.readUInt32LE(i + 4);
      const start = i + 8, end = start + size;
      if (end > bytes.length) break;
      if (tag(i) === "fmt ") {
        pcm = size >= 16 && bytes.readUInt16LE(start) === 1 &&
          bytes.readUInt16LE(start + 2) === 1 && bytes.readUInt32LE(start + 4) === 48000 &&
          bytes.readUInt16LE(start + 12) === 2 && bytes.readUInt16LE(start + 14) === 16;
      } else if (tag(i) === "data" && pcm && size && !(size % 2)) {
        const samples = new Float32Array(size / 2);
        for (let n = 0; n < samples.length; n++) samples[n] = bytes.readInt16LE(start + n * 2) / 32768;
        return { sampleRate: 48000, getChannelData: () => samples };
      }
      i = end + (size % 2);
    }
    throw new Error("Expected 48 kHz mono PCM16");
  }
}
