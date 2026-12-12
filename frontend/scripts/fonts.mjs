import { access, mkdir, writeFile } from "node:fs/promises";

const target = new URL("../src/assets/fonts/Satoshi.woff2", import.meta.url);
const source = "https://cdn.fontshare.com/wf/NWBQYJIM7GCZ5XWD7D26ARB3VDY55ZRT/K63EV2KZIGKLE7RANQ2U42S6SVHU5RJ7/X6XYTKIVDUW7GZTZPZNN4EUM5KH54KHF.woff2";

try {
  await access(target);
} catch {
  const response = await fetch(source, { signal: AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error(`Fontshare returned HTTP ${response.status}`);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (bytes.toString("ascii", 0, 4) !== "wOF2") throw new Error("Fontshare did not return a WOFF2 font.");
  await mkdir(new URL(".", target), { recursive: true });
  await writeFile(target, bytes);
  console.log("Satoshi downloaded from Fontshare.");
}
