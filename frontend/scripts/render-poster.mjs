/* global document, Image */
import { chromium } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";

const address = process.env.SCOUT_PREVIEW_URL ?? "http://127.0.0.1:8765";
const target = new URL("../src/assets/instrument.webp", import.meta.url);
const browser = await chromium.launch({
  channel: process.env.SCOUT_BROWSER_CHANNEL || "chrome",
  args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
});

try {
  const page = await browser.newPage({ viewport: { width: 1000, height: 760 } });
  await page.goto(address, { waitUntil: "networkidle" });
  const instrument = page.locator(".instrument");
  await instrument.getByRole("button", { name: "Explore in 3D" }).click();
  await page.mouse.move(5, 5);
  await instrument.getByRole("button", { name: "Inspect layers" }).waitFor();
  await page.addStyleTag({ content: `
    html, body { background: transparent !important; overflow: hidden !important; }
    .workspace > :not(.hero), .hero > :not(.instrument), .app-header, .app-footer { visibility: hidden; }
    .instrument { position: fixed !important; inset: 0 auto auto 0 !important; margin: 0 !important;
      width: 840px !important; height: 640px !important; z-index: 10; }
    .instrument-poster, .instrument-control, .instrument-cross, .instrument-grid { display: none !important; }
  ` });
  await page.waitForFunction(() => {
    const canvas = document.querySelector(".instrument canvas");
    return canvas?.clientWidth === 840 && canvas?.clientHeight === 640;
  });
  await page.locator(".instrument canvas").screenshot({ omitBackground: true }).then(async (pixels) => {
    const webp = await page.evaluate(async (encoded) => {
      const image = new Image();
      image.src = "data:image/png;base64," + encoded;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      canvas.getContext("2d").drawImage(image, 0, 0);
      return canvas.toDataURL("image/webp", 0.91).split(",")[1];
    }, pixels.toString("base64"));
    await mkdir(new URL(".", target), { recursive: true });
    await writeFile(target, Buffer.from(webp, "base64"));
  });
  console.log("Wrote the WebGL still to src/assets/instrument.webp.");
} finally {
  await browser.close();
}
