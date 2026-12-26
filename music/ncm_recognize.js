// SPDX-License-Identifier: MPL-2.0
import fs from "fs";
import { registerHooks } from "node:module";

const client = new URL("./optional/ncm-audio-recognize-1.3.0/src/lib.js", import.meta.url);
const pcm = new URL("./pcm.js", import.meta.url);
// Keep the upstream package unchanged; only this import consumes our FFmpeg sample.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (context.parentURL === client.href && specifier === "web-audio-api-cjs") {
      return { shortCircuit: true, url: pcm.href };
    }
    return nextResolve(specifier, context);
  },
});

async function main() {
  const filePath = process.argv[2];
  if (!filePath) {
    console.log(JSON.stringify({ success: false, error: "missing audio path" }));
    return;
  }

  try {
    const { default: ncmutils } = await import(client.href);
    const buffer = fs.readFileSync(filePath);
    const encoded = await ncmutils.encode(buffer);
    const result = await ncmutils.recognize(encoded);
    if (result && result.length > 0 && result[0].song) {
      const song = result[0].song;
      console.log(JSON.stringify({
        success: true,
        engine: "netease",
        title: song.name || "",
        artist: song.artists ? song.artists.map((artist) => artist.name).join(", ") : "",
        cover: song.album ? song.album.picUrl : "",
      }));
      return;
    }
    console.log(JSON.stringify({ success: false, error: "no match" }));
  } catch (error) {
    console.log(JSON.stringify({ success: false, error: String(error && error.stack ? error.stack : error) }));
  }
}

main();
