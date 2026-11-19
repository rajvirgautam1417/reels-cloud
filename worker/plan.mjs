// Load the reel's page once (as render.mjs does) and print its length: {"dur": s, "fps": n, "frames": N}.
// Also writes work/sfx<part>.json (the sound cues mix.py reads). node plan.mjs <project dir> <part>
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
const [P, part = "1"] = process.argv.slice(2);
const SRC = path.join(P, "src");
const { chromium } = await import(pathToFileURL(path.join(SRC, "node_modules/playwright-core/index.mjs")).href);
const b = await chromium.launch({ executablePath: process.env.CHROME, headless: true,
  args: ["--allow-file-access-from-files", "--font-render-hinting=none", "--disable-lcd-text", "--force-color-profile=srgb"] });
const page = await b.newPage({ viewport: { width: 1080, height: 1920 } });
await page.goto(pathToFileURL(path.join(SRC, "index.html")).href + `?part=${part}`);
await page.waitForFunction(() => window.__ready !== undefined, null, { timeout: 60000 }); await page.evaluate(() => window.__ready);
const [dur, fps, sfx] = await page.evaluate(() => [window.__duration, window.__fps, window.__sfx]);
await b.close();
mkdirSync(path.join(P, "work"), { recursive: true });
writeFileSync(path.join(P, "work", `sfx${part}.json`), JSON.stringify(sfx));
console.log(JSON.stringify({ dur, fps, frames: Math.round(dur * fps) }));
