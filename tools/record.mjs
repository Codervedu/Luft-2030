// Record the README animation and preview image from the real page.
//
//   python -m http.server 8000 -d docs
//   npm install --no-save playwright-core
//   node tools/record.mjs http://localhost:8000 /usr/bin/google-chrome
//
// Needs ffmpeg. Writes docs/luft.gif and docs/preview.png.
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(join(process.cwd(), "package.json"))("playwright-core");
const [url, executablePath] = process.argv.slice(2);
const docs = fileURLToPath(new URL("../docs/", import.meta.url));
const browser = await chromium.launch({ executablePath, args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1100, height: 760 }, reducedMotion: "reduce" });
await page.goto(url);
await page.waitForFunction(() => document.querySelectorAll("#map circle").length > 300 && document.querySelector("#numbers dd"));
await page.waitForTimeout(300);

const folder = mkdtempSync(join(tmpdir(), "luft-"));
const list = [];
async function hold(seconds) {
  const file = join(folder, `${list.length}.png`);
  await page.screenshot({ path: file });
  list.push(`file '${file}'\nduration ${seconds}`);
  return file;
}
const press = (text) => page.locator("#map-pollutant button", { hasText: text }).click();
await page.click('[data-rule="now"]');
await hold(1.6);
await page.click('[data-rule="future"]');
const preview = await hold(2.6);
await press("PM2.5");
await hold(2.2);
await page.locator(".forecast").evaluate((node) => scrollTo(0, node.getBoundingClientRect().top + scrollY - 190));
await hold(2);
await page.click("#reveal");
const last = await hold(3);
await browser.close();

const index = join(folder, "list.txt");
writeFileSync(index, list.join("\n") + `\nfile '${last}'\n`);
const filter = "scale=900:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none";
execFileSync("ffmpeg", ["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", index, "-filter_complex", filter, "-fps_mode", "vfr", join(docs, "luft.gif")]);
execFileSync("ffmpeg", ["-y", "-v", "error", "-i", preview, join(docs, "preview.png")]);
