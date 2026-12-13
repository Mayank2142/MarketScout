"""Run with pytest from the repository root against the local reviewer emulator."""
import os
import subprocess
from pathlib import Path


def test_save_and_resume(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for name in ("GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.delenv(name, raising=False)
    pack = Path(os.environ["REVIEW_PACK"]).resolve()
    assert pack.is_file()
    code = r"""
const {chromium}=require("./frontend/node_modules/playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try {
   const p=await browser.newPage({viewport:{width:390,height:845}});
   p.setDefaultTimeout(7000);
   await p.goto("http://127.0.0.1:8921/labels/");
   const errors=[];
   p.on("pageerror",e=>errors.push(e.name));
   await p.route("**/*",route=>{errors.push("network after open");return route.abort()});
   await p.locator("#input").setInputFiles(process.env.REVIEW_PACK);
   await p.locator("#desk").waitFor();
   assert.equal(await p.locator("#jump option").count(),120);
   await p.locator("#outcome").selectOption("answered");
   await p.locator("details").first().locator("summary").click();
   await p.locator("details button").first().click();
   await p.locator("#reason").fill("Offline browser test only");
   assert.equal(await p.locator("#count").innerText(),"1 / 120 reviewed");
   const downloaded=p.waitForEvent("download");
   await p.locator("#save").click();
   const file=await (await downloaded).path();
   const data=JSON.parse(await fs.readFile(file,"utf-8"));
   assert.equal(data.final,false);
   assert.equal(data.answers[0].evidence[0],"A:observed_postings");
   await p.locator("#next").click();
   await p.locator("#load").setInputFiles(file);
   await p.locator("#count").waitFor();
   await p.locator("#finish").click();
   await p.getByText(/Finish all cases/).waitFor();
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert.deepEqual(errors,[]);
 } finally {await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,200));process.exitCode=1});
"""
    subprocess.run(["node", "-"], input=code, text=True, check=True, timeout=70)
