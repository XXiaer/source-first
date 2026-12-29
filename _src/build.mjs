import { build } from "esbuild";
import { createHash } from "node:crypto";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
const hash = (b) => createHash("sha256").update(b).digest("hex");
await mkdir(".cache", { recursive: true });
const bit = ".cache/Magnet.jsx";
const checksum =
  "f1651ba9a8470ba8f7ba9a90edd0fe3ad44d15016279203558a1e6e2672e5425";
let magnet = await readFile(bit).catch(() => null);
if (!magnet) {
  const source = execFileSync("curl", [
    "-fsSL",
    "https://reactbits.dev/r/Magnet-JS-CSS.json",
  ]);
  magnet = Buffer.from(JSON.parse(source).files[0].content);
}
if (hash(magnet) !== checksum)
  throw Error(
    "Review updated React Bits Magnet source before changing the checksum.",
  );
await writeFile(bit, magnet);
const options = {
  bundle: true,
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  legalComments: "inline",
  minify: true,
};
await build({
  ...options,
  entryPoints: ["app.jsx"],
  outfile: "../assets/app.js",
  target: "es2020",
});
await build({
  ...options,
  entryPoints: ["server.jsx"],
  outfile: ".cache/build.cjs",
  format: "cjs",
  platform: "node",
});
const { render } = await import(
  pathToFileURL(resolve(".cache/build.cjs"))
).then((m) => m.default);
const body = render();
const tag = hash(await readFile("../assets/app.js")).slice(0, 10);
const css = hash(await readFile("../style.css")).slice(0, 10);
const html = (await readFile("layout.html", "utf8"))
  .replace("<!--app-->", () => body)
  .replace("CSS_HASH", css)
  .replace("JS_HASH", tag);
await writeFile("../index.html", html);
const notices = await Promise.all(
  ["react", "react-dom", "scheduler"].map(
    async (lib) =>
      lib + "\n" + (await readFile("node_modules/" + lib + "/LICENSE", "utf8")),
  ),
);
await writeFile(
  "../assets/notices.txt",
  notices.join("\n") +
    "\nGSAP and @gsap/react · https://gsap.com/standard-license\nReact Bits Magnet · See react-bits-LICENSE.txt\nPublic Sans · OFL.txt\nNoto Serif SC · OFL-serif.txt\n",
);
console.log("Static site ready:", tag, css);
