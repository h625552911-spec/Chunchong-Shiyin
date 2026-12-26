// SPDX-License-Identifier: MPL-2.0
import fs from "fs";
import http from "http";
import https from "https";
import { randomFillSync, webcrypto } from "crypto";

const cryptoShim = globalThis.crypto || webcrypto || {};
cryptoShim.getRandomValues = cryptoShim.getRandomValues || ((typedArray) => randomFillSync(typedArray));
Object.defineProperty(globalThis, "crypto", {
  value: cryptoShim,
  configurable: true,
  writable: true,
});
global.crypto = cryptoShim;
global.msCrypto = cryptoShim;
globalThis.msCrypto = cryptoShim;

if (!globalThis.fetch) {
  globalThis.fetch = (url, options = {}) => new Promise((resolve, reject) => {
    const target = new URL(url);
    const body = options.body ? Buffer.from(String(options.body)) : null;
    const headers = { ...(options.headers || {}) };
    if (body && !Object.keys(headers).some((key) => key.toLowerCase() === "content-length")) {
      headers["content-length"] = String(body.length);
    }
    const requestOptions = {
      method: options.method || "GET",
      hostname: target.hostname,
      port: target.port || (target.protocol === "https:" ? 443 : 80),
      path: `${target.pathname}${target.search}`,
      headers,
    };
    const client = target.protocol === "https:" ? https : http;
    const request = client.request(requestOptions, (response) => {
      const chunks = [];
      response.on("data", (chunk) => chunks.push(chunk));
      response.on("end", () => {
        const text = Buffer.concat(chunks).toString("utf-8");
        resolve({
          ok: response.statusCode >= 200 && response.statusCode < 300,
          status: response.statusCode,
          text: async () => text,
          json: async () => JSON.parse(text),
        });
      });
    });
    request.on("error", reject);
    if (body) request.write(body);
    request.end();
  });
}

async function main() {
  const filePath = process.argv[2];
  if (!filePath) {
    console.log(JSON.stringify({ success: false, error: "missing audio path" }));
    return;
  }

  try {
    const { default: ncmutils } = await import("ncm-audio-recognize");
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
