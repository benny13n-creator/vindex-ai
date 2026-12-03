// N10: real V2 /app + actual FastAPI routes, isolated synthetic state/provider adapters.
// Run from frontend-v2-ng: npm run -s e2e:n10-profile-ui
const { chromium } = await import(process.env.VX_PLAYWRIGHT_MODULE || "playwright");
import { spawn, spawnSync } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
import http from "node:http";
import net from "node:net";

const require = createRequire(import.meta.url);

const REPO = fileURLToPath(new URL("../..", import.meta.url));
async function freeLoopbackPort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) => socket.once("error", reject).listen(0, "127.0.0.1", resolve));
  const port = socket.address().port;
  await new Promise((resolve, reject) => socket.close(error => error ? reject(error) : resolve()));
  return port;
}
const PORT = await freeLoopbackPort();
const RUN_ID = randomUUID();
const BASE = `http://127.0.0.1:${PORT}`;
const AUTH_KEY = "sb-czsxymueizfqrbbgqqob-auth-token";
const PY = process.env.VX_PYTHON || "python";
const SHOTS = process.env.VX_N10_SCREENSHOTS || join(REPO, "n10-artifacts", "profile-ui");
await mkdir(SHOTS, { recursive: true });

async function keepReviewedDownload(file, name, exactText) {
  if (await file.failure()) throw new Error("DOCX download failed");
  await file.saveAs(join(SHOTS,name));
  await writeFile(join(SHOTS,name+".expected.txt"),exactText,"utf8");
}

const PASS = (name, detail = "") => console.log(`PASS  ${name}${detail ? ` — ${detail}` : ""}`);
const FAIL = (name, err) => { console.error(`FAIL  ${name} — ${String(err).slice(0, 500)}`); process.exitCode = 1; };
const req = (path, method = "GET") => new Promise(resolve => {
  const q = http.request(BASE + path, { method }, res => {
    let body = ""; res.setEncoding("utf8"); res.on("data", chunk => body += chunk);
    res.on("end", () => resolve({ status: res.statusCode, body }));
  });
  q.on("error", () => resolve({ status: 0, body: "" })); q.end();
});

// Only OS/runtime plumbing and explicit synthetic settings reach Python.
const env = {};
for (const key of ["PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "TIKTOKEN_CACHE_DIR", "PYTHONDONTWRITEBYTECODE", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "COMSPEC", "PATHEXT", "CONDA_PREFIX"]) {
  if (process.env[key]) env[key] = process.env[key];
}
Object.assign(env, {
  PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", PYTHON_DOTENV_DISABLED: "1",
  OPENAI_API_KEY: "sk-n10-synthetic-no-network", PINECONE_API_KEY: "n10-synthetic-disabled",
  PINECONE_HOST: "https://n10.invalid", SUPABASE_URL: `http://127.0.0.1:${PORT}`,
  SUPABASE_SERVICE_KEY: "n10-synthetic-disabled", SUPABASE_ANON_KEY: "n10-synthetic-disabled",
  SUPABASE_JWT_SECRET: "n10-synthetic-jwt-secret-only-no-network", FIELD_ENCRYPTION_KEY: "a".repeat(64),
  FOUNDER_EMAILS: "n10@example.invalid", VINDEX_V2_NG_PRIMARY_ENABLED: "1", GIT_SHA: "n10-synthetic-local-only",
  VX_SPRINT09:process.env.VX_SPRINT09||'',VX_TEST_ARTIFACTS:process.env.VX_TEST_ARTIFACTS||'artifacts/sprint08',
  VX_S14_HOLD:process.env.VX_S14_HOLD||'',
  VX_S15_GATE:process.env.VX_S15_GATE||'',
  // The upgrade scenario reuses the existing actual-app voice fixture. Only
  // the Python fixture selector is mapped; the browser gate remains distinct.
  VX_S16_GATE:process.env.VX_S16_GATE==='beni.upgrade'?'voice.htmlaudio':process.env.VX_S16_GATE||'',VX_S16_DB:process.env.VX_S16_DB||'',
  N10_RUN_ID: RUN_ID, VX_SPRINT08: process.env.VX_SPRINT08 || "", VX_SPRINT07: process.env.VX_SPRINT07 || "", S07_OUTPUT_DIR: SHOTS, VX_SPRINT06: process.env.VX_SPRINT06 || "", VX_SPRINT05: process.env.VX_SPRINT05 || "", VX_SPRINT04: process.env.VX_SPRINT04 === "1" ? "1" : "",
});
const pyVersion = spawnSync(PY, ["--version"], { cwd: REPO, env, encoding: "utf8" });
if (pyVersion.status !== 0) throw new Error(`Python runtime unavailable: ${pyVersion.stderr || pyVersion.error}`);
console.log(`RUNTIME  ${pyVersion.stdout.trim() || pyVersion.stderr.trim()} · Node ${process.version} · Playwright ${process.env.VX_PLAYWRIGHT_MODULE || require("playwright/package.json").version}`);

const server = spawn(PY, ["tests/n10_profile_browser_server.py", String(PORT), RUN_ID], {
  cwd: REPO, env, stdio: ["ignore", "pipe", "pipe"], windowsHide: true,
});
let serverOutput = "";
if(process.env.VX_S15_RESOURCE_RECORD)await writeFile(process.env.VX_S15_RESOURCE_RECORD,JSON.stringify({run_id:RUN_ID,server_pid:server.pid,port:PORT,state:'RUNNING',temp:env.TEMP},null,2));
server.stdout.on("data", b => serverOutput += b.toString("utf8"));
server.stderr.on("data", b => serverOutput += b.toString("utf8"));
let browser, activePage;
let delayedOptions = false, releaseDelayed, heldOptions, heldReadyResolve, deliveredDelayed = false;
const heldReady = new Promise(resolve => { heldReadyResolve = resolve; });
const delayedGate = new Promise(resolve => { releaseDelayed = resolve; });
const external = [];
const jsErrors = [];
const apiRequests = [];

try {
  let ready = false;
  for (let i = 0; i < 240 && !ready; i++) {
    if(server.exitCode!==null)throw new Error(`Synthetic server exited ${server.exitCode}. ${serverOutput.slice(-5000)}`);
    ready = (await req("/__n10/fixture")).status === 200;
    if (!ready) await new Promise(resolve => setTimeout(resolve, 250));
  }
  if (!ready) throw new Error(`Synthetic FastAPI server did not start. ${serverOutput.slice(-1200)}`);
  const fixtureResponse = await req("/__n10/fixture");
  const fixture = JSON.parse(fixtureResponse.body);
  if (fixture.run_id !== RUN_ID || !fixture.predmet_id || fixture.odobrenih_primera < 3) {
    throw new Error("Synthetic fixture precondition or process identity check failed.");
  }
  PASS("fixture uses existing approved synthetic N06 responses and an existing synthetic matter", `${fixture.odobrenih_primera} examples`);

  browser = await chromium.launch({ headless: true, ...(process.env.VX_BROWSER_CHANNEL ? {channel:process.env.VX_BROWSER_CHANNEL}:{}), ...(process.env.VX_BROWSER_DOWNLOADS ? {downloadsPath:process.env.VX_BROWSER_DOWNLOADS}:{}), args: ["--disable-background-networking", "--disable-component-update", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, reducedMotion: "reduce" });
  await context.route("**/*", async route => {
    const u = new URL(route.request().url());
    if (u.hostname !== "127.0.0.1" && u.hostname !== "localhost") { external.push(u.hostname); return route.abort(); }
    if (u.pathname.startsWith("/api/")) {
      let safeProfileId = null;
      if (["POST", "PATCH"].includes(route.request().method())) {
        try { safeProfileId = route.request().postDataJSON()?.profil_stila_odgovora_id || null; } catch {}
      }
      apiRequests.push({ method: route.request().method(), path: u.pathname, profileIdPresent: !!safeProfileId });
    }
    if (u.pathname === "/api/style/profil/odgovor-klijentu/opcije" && delayedOptions) {
      delayedOptions = false;
      const realResponse = await route.fetch(); // Execute the actual FastAPI endpoint, then hold its real response.
      heldOptions = { status: realResponse.status(), body: await realResponse.body(), headers: realResponse.headers() };
      heldReadyResolve();
      await delayedGate;
      await route.fulfill({ status: heldOptions.status, headers: heldOptions.headers, body: heldOptions.body });
      deliveredDelayed = true;
      return;
    }
    await route.continue();
  });
  const expiry = Math.floor(Date.now() / 1000) + 3600;
  await context.addInitScript(([key, expires]) => {
    if (!sessionStorage.getItem("n10-auth-fixture-seeded")) {
      localStorage.setItem(key, JSON.stringify({ access_token: "tok-A", refresh_token: "n10-synthetic", expires_at: expires, user: { id: "uid-A" } }));
      sessionStorage.setItem("n10-auth-fixture-seeded", "1");
    }
  }, [AUTH_KEY, expiry]);
  const page = await context.newPage(); activePage=page;
  page.setDefaultTimeout(10000);
  page.on("pageerror", error => jsErrors.push(String(error)));
  page.on("requestfailed", request => { if (request.url().startsWith(BASE)) apiRequests.push({ failed: true, path: new URL(request.url()).pathname }); });

  await page.goto(`${BASE}/app#/predmeti/${fixture.predmet_id}`);
  await page.locator("#tab-pitanje").waitFor({ state: "visible" });
  await page.locator("#tab-pitanje").click();
  if (process.env.VX_SPRINT04 === "1" && process.env.VX_SPRINT07 !== "1" && !process.env.VX_SPRINT08 && !['voice.htmlaudio','beni.upgrade'].includes(process.env.VX_S16_GATE)) {
    const inputs=process.env.VX_SPRINT06==="1" ? [{name:"s06-synthetic-notice.pdf",base64:fixture.s04_pdf_base64},{name:"s06-synthetic-material.pdf",base64:fixture.s05_pdf_base64}] : process.env.VX_SPRINT05==="1" ? [{name:"s05-nalaz.pdf",base64:fixture.s04_pdf_base64},{name:"s05-dokaz.pdf",base64:fixture.s05_pdf_base64}] : [{name:"s04-synthetic.pdf",base64:fixture.s04_pdf_base64}];
    for(const input of inputs){
    const pdf=Buffer.from(input.base64,"base64");
    await page.locator("#tab-prijem").click();
    if (process.env.VX_S14_EVIDENCE) await page.screenshot({path:join(SHOTS,'14.3-manual-start.png'),fullPage:true});
    await page.locator("#pd-fajlovi").setInputFiles({name:input.name,mimeType:"application/pdf",buffer:pdf});
    const uploaded=page.waitForResponse(r=>r.url().endsWith("/api/smart-intake/documents") && r.request().method()==="POST");
    await page.locator("#pd-otpremi").click();
    const uploadResponse=await uploaded; console.log("S04_UPLOAD_RESULT",await uploadResponse.text()); if(uploadResponse.status()!==202)throw new Error("S04 upload was not accepted");
    const processed=await req("/__s04/process", "POST");
    console.log("S04_WORKER",processed.body);
    if(processed.status!==200)throw new Error("S04 worker did not complete");
    const reviewed=page.locator("button").filter({hasText:/^Potvrđujem pregled$/});
    const attach=page.locator("button").filter({hasText:/^Prikači ovom predmetu$/});
    await Promise.any([reviewed.waitFor({state:"attached",timeout:25000}),attach.waitFor({state:"attached",timeout:25000})]);
    if(await reviewed.count())await reviewed.scrollIntoViewIfNeeded();
    if(await reviewed.isVisible())await reviewed.click();
    await attach.waitFor({state:"visible"});
    const finalized=page.waitForResponse(r=>r.url().endsWith("/finalize") && r.request().method()==="POST");
    await attach.click();
    if((await finalized).status()!==200)throw new Error("S04 explicit attach failed");
    PASS("S04 real UI upload, worker, explicit review/attachment to known matter");
    if (process.env.VX_S14_EVIDENCE) await page.screenshot({path:join(SHOTS,'14.3-manual-linked.png'),fullPage:true});
    }
    await page.locator("#tab-pitanje").click();
  }

  if(process.env.VX_S16_GATE){
    const {runBeni}=await import('./sprint16-beni.mjs');
    await runBeni({page,context,browser,chromium,AUTH_KEY,fixture,BASE,SHOTS,external,jsErrors,gate:process.env.VX_S16_GATE,kind:process.env.VX_S15_KIND});
  } else if(process.env.VX_S15_GATE){
    const {runRules}=await import('./sprint15-rules.mjs');
    await runRules({page,context,browser,fixture,BASE,SHOTS,external,jsErrors,gate:process.env.VX_S15_GATE,kind:process.env.VX_S15_KIND});
  } else if(process.env.VX_S14_CONTINUATION){
    const {runContinuation}=await import('./sprint14-continuation.mjs');
    await runContinuation({page,fixture,BASE,SHOTS,external,jsErrors,gate:process.env.VX_S14_CONTINUATION,kind:process.env.VX_S14_PURPOSE});
  } else if(process.env.VX_SPRINT09==='1') {
    const {runP09}=await import('./sprint09-policy-scenario.mjs');await runP09({page,fixture,BASE,SHOTS,external,jsErrors});
  } else if(process.env.VX_SPRINT08) {
    const {runOffice}=await import('./sprint08-office-scenarios.mjs');
    await runOffice({page,fixture,BASE,SHOTS,gate:process.env.VX_SPRINT08,apiRequests,external,jsErrors});
  } else if(process.env.VX_SPRINT07==="1") {
    let checked=0;const verify=(v,why)=>{checked++;if(!v)throw new Error("S07 "+why);};
    verify(fixture.s07?.status==="COMPLETED"&&fixture.s07.jobs===2&&fixture.s07.source==="email"&&fixture.s07.without_browser,"background email preparation not established");
    await page.getByText("LOKALNI SINTETIČKI TEST",{exact:false}).waitFor({state:"visible"});
    await page.locator("#tab-nacrt").click();
    await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await page.locator("#nc-tekst").waitFor({state:"visible"});
    verify(!(await page.locator("#nc-odobri").isVisible()),"real approval exposed");
    const initial=await page.locator("#nc-tekst").inputValue();verify(initial.includes("S05 nalaz navodi")&&initial.includes("S05 prilog navodi"),"email sources missing");
    await page.locator("#nc-n06-poredjenje summary").click();
    const additions=[" Advokat: proveriti email priloge."," Advokat: sačuvati pitanje; ništa ne slati."];
    for(const addition of additions){
      const saved=await page.locator("#nc-tekst").inputValue();verify(await page.locator("#nc-n06-poredjenje pre").innerText()===saved,"comparison differs");
      await page.locator("#nc-tekst").fill(saved+addition);
      const response=page.waitForResponse(r=>r.request().method()==="PATCH"&&r.url().endsWith("/tekst"));
      await page.locator("#nc-sacuvaj").click();verify((await response).status()===200,"save failed");
    }
    await page.reload();await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();await page.locator("#nc-tekst").waitFor({state:"visible"});
    verify(await page.locator("#nc-tekst").inputValue()===initial+additions.join(""),"reload lost edits");
    const downloaded=page.waitForEvent("download");await page.locator("#nc-docx").click();const file=await downloaded;verify(!(await file.failure()),"export failed");await file.saveAs(join(SHOTS,"s07-email-review.docx"));
    verify(!apiRequests.some(r=>/kalendar|rocista/.test(r.path))&&!external.length&&!jsErrors.length,"unexpected effects/errors");
    await page.locator("#nc-tekst").scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,"s07-email-review.png"),fullPage:true});
    console.log(`S07 explicit assertions: ${checked}; API requests observed: ${apiRequests.length}`);
    PASS("S07 browser reads actual background email draft; two sources, edit x2, compare/reload/DOCX; intake review explicitly simulated, no legal approval");
  } else if(process.env.VX_SPRINT06==="1") {
    let checked=0;
    const verify=(value,reason)=>{checked++;if(!value)throw new Error("S06 "+reason);};
    await page.getByText("LOKALNI SINTETIČKI TEST",{exact:false}).waitFor({state:"visible"});
    await page.locator("#ag-forma").waitFor({state:"visible"});
    await page.locator("#ag-court").check();
    await page.locator("#ag-court-document option").filter({hasText:"s06-synthetic-notice.pdf"}).waitFor({state:"attached"});
    await page.locator("#ag-court-document").selectOption({label:"s06-synthetic-notice.pdf"});
    await page.locator("#ag-zadatak").fill("Pregledaj SINTETICKI S06 poziv i prateci materijal. Odvoji datume, izvore, dostavu i neizracunati rok. Bez upisa ili slanja.");
    const prepared=page.waitForResponse(r=>r.url().endsWith("/api/agents/run")&&r.request().method()==="POST");
    await page.locator("#ag-posalji").click();const response=await prepared;
    verify(response.status()===200,"preparation failed: "+await response.text());
    const result=await response.json();const meta=result.court_notice;
    verify(meta.dostava.izvor===null && meta.rok.krajnji_datum===null,"invented service/deadline");
    verify(meta.kalendar.upisano===false && meta.kalendar.status==="PREDLOG_ZA_PROVERU","calendar must be proposal only");
    verify(meta.kalendar.termini[0].citat==="Termin: 03.04.2030. u 09:30.","date/time formatting changed");
    await page.locator("#ag-otvori-nacrt").click();
    await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await page.locator("#nc-tekst").waitFor({state:"visible"});
    verify(!(await page.locator("#nc-odobri").isVisible()),"real approval exposed");
    const initial=await page.locator("#nc-tekst").inputValue();
    verify(initial.includes("NEIZRAČUNATO")&&initial.includes("celi tekst / bez pouzdanog broja strane"),"uncertainty/sources missing");
    await page.locator("#nc-n06-poredjenje summary").click();
    const additions=[" Advokat: proveriti potvrdu dostave."," Advokat: proveriti da li je termin izmenjen."];
    for(const addition of additions){
      const saved=await page.locator("#nc-tekst").inputValue();
      verify(await page.locator("#nc-n06-poredjenje pre").innerText()===saved,"saved comparison mismatch");
      await page.locator("#nc-tekst").fill(saved+addition);
      const patched=page.waitForResponse(r=>r.request().method()==="PATCH"&&r.url().endsWith("/tekst"));
      await page.locator("#nc-sacuvaj").click();verify((await patched).status()===200,"edit failed");
    }
    await page.reload();await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await page.locator("#nc-tekst").waitFor({state:"visible"});
    verify(await page.locator("#nc-tekst").inputValue()===initial+additions.join(""),"reload lost exact lawyer text");
    const downloaded=page.waitForEvent("download");await page.locator("#nc-docx").click();const file=await downloaded;
    verify(!(await file.failure()),"DOCX failed");await keepReviewedDownload(file,"s06-browser-final.docx",await page.locator("#nc-tekst").inputValue());
    verify(!apiRequests.some(x=>/kalendar|rocista/.test(x.path)),"calendar API invoked");
    verify(!external.length&&!jsErrors.length,"browser egress/errors");
    await page.locator("#nc-tekst").scrollIntoViewIfNeeded();
    await page.screenshot({path:join(SHOTS,"s06-review-edits.png"),fullPage:true});
    console.log(`S06 explicit assertions: ${checked}; API requests observed: ${apiRequests.length}`);
    PASS("S06 real UI/API: two uploads, explicit attachment/task, literal dates/sources, unknown delivery and uncalculated deadline, proposal only, edits x2, compare/reload/DOCX");
  } else if(process.env.VX_SPRINT05==="1") {
    await page.getByText("LOKALNI SINTETIČKI TEST",{exact:false}).waitFor({state:"visible"});
    await page.locator("#ag-forma").waitFor({state:"visible"});
    await page.locator("#ag-expert").check();
    await page.locator("#ag-expert-report option").filter({hasText:"s05-nalaz.pdf"}).waitFor({state:"attached"});
    await page.locator("#ag-expert-report").selectOption({label:"s05-nalaz.pdf"});
    await page.locator("#ag-zadatak").fill("Pregledaj nalaz i povezane dokaze; izdvoji navode, pitanja i neproverenu metodu, bez primedaba.");
    const prepared=page.waitForResponse(r=>r.url().endsWith("/api/agents/run") && r.request().method()==="POST");
    await page.locator("#ag-posalji").click();
    const response=await prepared;if(response.status()!==200)throw new Error("S05 preparation failed: "+await response.text());
    const draft=await response.json();if(draft.expert_review.structured.primedbe.length)throw new Error("S05 unrequested objections");
    await page.locator("#ag-otvori-nacrt").click();
    await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await page.locator("#nc-tekst").waitFor({state:"visible"});
    if(await page.locator("#nc-odobri").isVisible())throw new Error("S05 production approval exposed");
    const initial=await page.locator("#nc-tekst").inputValue();
    if(!initial.includes("celi tekst / bez pouzdanog broja strane") || !initial.includes("Koji postupak merenja"))throw new Error("S05 sources/questions missing");
    await page.locator("#nc-n06-poredjenje summary").click();
    for(const addition of [" Advokat traži potvrdu kalibracije."," Advokat traži izvornu tabelu podataka."]){
      const saved=await page.locator("#nc-tekst").inputValue();
      if(await page.locator("#nc-n06-poredjenje pre").innerText()!==saved)throw new Error("S05 comparison mismatch");
      await page.locator("#nc-tekst").fill(saved+addition);
      const patched=page.waitForResponse(r=>r.request().method()==="PATCH"&&r.url().endsWith("/tekst"));
      await page.locator("#nc-sacuvaj").click();if((await patched).status()!==200)throw new Error("S05 save failed");
    }
    await page.reload();await page.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await page.locator("#nc-tekst").waitFor({state:"visible"});
    if(await page.locator("#nc-tekst").inputValue()!==initial+" Advokat traži potvrdu kalibracije. Advokat traži izvornu tabelu podataka.")throw new Error("S05 reload lost lawyer text");
    const downloaded=page.waitForEvent("download");await page.locator("#nc-docx").click();const file=await downloaded;if(await file.failure())throw new Error("S05 DOCX download failed");await keepReviewedDownload(file,"s12-expert-final.docx",await page.locator("#nc-tekst").inputValue());
    await page.locator("#nc-tekst").scrollIntoViewIfNeeded();
    await page.screenshot({path:join(SHOTS,"s05-expert-review-edits.png"),fullPage:true});
    if(external.length||jsErrors.length)throw new Error("S05 browser errors/egress");
    PASS("S05 complete existing UI/API expert vertical: two actual uploads, review/attach, explicit task, sources/questions, edit x2, saved comparison, reload and DOCX; approval blocked");
  } else {
  await page.locator("#ag-forma").waitFor({ state: "visible" });
  if (await page.locator("#ag-n10-profile").isVisible()) throw new Error("N10 panel appeared without explicit client-reply intent.");
  await page.locator("#ag-odgovor-klijentu").check();
  await page.locator("#ag-n10-profile").waitFor({ state: "visible" });
  await page.locator("#ag-n10-manage").focus();
  await page.keyboard.press("Enter");
  await page.locator("#ag-n10-panel").waitFor({ state: "visible" });
  await page.locator("#ag-n10-examples input[type=checkbox]").first().waitFor({ state: "visible" });
  const exampleCount = await page.locator("#ag-n10-examples input[type=checkbox]").count();
  if (exampleCount !== 3) throw new Error(`Expected three selectable synthetic examples, received ${exampleCount}.`);
  PASS("visible /app journey and keyboard-accessible profile controls", "normal question tab → client reply → profile panel");
  await page.screenshot({ path: join(SHOTS, "01-examples-and-proposal-start.png"), fullPage: true });

  for (let i = 0; i < exampleCount; i++) await page.locator("#ag-n10-examples input[type=checkbox]").nth(i).check();
  await page.locator("#ag-n10-propose").click();
  await page.waitForFunction(() => {
    const e = document.getElementById("ag-n10-editor-meta");
    return e && !document.getElementById("ag-n10-editor").hidden && e.textContent.includes("verzija 1");
  });
  if (!/Predlog nije potvrđen/.test(await page.locator("#ag-n10-editor-meta").innerText())) throw new Error("Proposal was not visibly marked inactive.");
  await page.screenshot({ path: join(SHOTS, "02-inactive-proposal.png"), fullPage: true });
  PASS("real N09 proposal route returns an inactive personal proposal", "no profile was seeded by the fixture");

  await page.locator("#ag-n10-tone").selectOption("formalan");
  await page.locator("#ag-n10-sentence").selectOption("srednja");
  await page.locator("#ag-n10-list-style").selectOption("bullets");
  await page.locator("#ag-n10-save").click();
  await page.waitForFunction(() => document.getElementById("ag-n10-editor-meta")?.textContent.includes("verzija 2"));
  const editedMeta = await page.locator("#ag-n10-editor-meta").innerText();
  if (!editedMeta.includes("Predlog nije potvrđen")) throw new Error("Editing did not keep the profile inactive.");
  await page.locator("#ag-n10-confirm").click();
  await page.waitForFunction(() => document.getElementById("ag-n10-editor-meta")?.textContent.includes("Potvrđen lični profil"));
  await page.waitForFunction(() => document.getElementById("ag-n10-editor-meta")?.textContent.includes("verzija 2"));
  await page.screenshot({ path: join(SHOTS, "03-confirmed-version-2.png"), fullPage: true });
  PASS("supported edit creates a new inactive version; exact version 2 is confirmed and re-read");

  // Reload must obtain profile state again from the application routes, not DOM memory.
  await page.reload();
  await page.locator("#tab-pitanje").waitFor({ state: "visible" });
  await page.locator("#tab-pitanje").click();
  await page.locator("#ag-forma").waitFor({ state: "visible" });
  await page.locator("#ag-odgovor-klijentu").check();
  await page.locator("#ag-n10-manage").click();
  await page.locator("#ag-n10-profiles").getByText("Potvrđen lični profil · verzija 2").waitFor({ state: "visible" });
  await page.locator("#ag-n10-profiles").getByRole("button", { name: "Pregledaj" }).click();
  await page.waitForFunction(() => document.getElementById("ag-n10-editor-meta")?.textContent.includes("Potvrđen lični profil"));
  const profileOption = page.locator("#ag-n10-profile-choice option").filter({ hasText: "Moj potvrđeni stil — verzija 2" });
  if (await profileOption.count() !== 1) throw new Error("Reload did not provide the confirmed profile from the server projection.");
  const profileId = await profileOption.getAttribute("value");
  if (!profileId) throw new Error("Confirmed profile option has no internal identifier.");
  PASS("reload reconstructs confirmed profile from server read, not browser persistence");

  const task = "Pripremi kratak odgovor na sintetičku poruku klijenta i traži samo potrebnu dopunu.";
  const message = "Molim odgovor o sledećem koraku. Sintetička oznaka N10-NEW-TASK-91.";
  await page.locator("#ag-zadatak").fill(task);
  await page.locator("#ag-poruka-klijenta").fill(message);
  await page.locator("#ag-n10-profile-choice").selectOption("basic");
  await page.locator("#ag-posalji").click();
  await page.locator("#ag-odgovor").waitFor({ state: "visible" });
  await page.waitForFunction(() => document.getElementById("ag-odgovor-klijentu-stanje")?.textContent.includes("bez ličnog profila"));
  const firstStage = await page.locator("#ag-otvori-nacrt").getAttribute("href");
  if (!firstStage) throw new Error("Basic reply did not link to the existing review route.");
  PASS("explicit basic mode works and saved draft provenance confirms no personal profile");
  if (process.env.VX_SPRINT04 === "1") {
    const review=await context.newPage();
    await review.goto(new URL(firstStage,BASE+"/app").href);
    await review.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await review.locator("#nc-tekst").waitFor({state:"visible"});
    const initial=await review.locator("#nc-tekst").inputValue();
    await review.locator("#nc-n06-poredjenje summary").click();
    if(await review.locator("#nc-n06-poredjenje pre").innerText()!==initial)throw new Error("Saved comparison is not the server-loaded revision");
    for (const addition of [" S04-LAWYER-EDIT-ONE", " S04-LAWYER-EDIT-TWO"]) {
      const current=await review.locator("#nc-tekst").inputValue();
      await review.locator("#nc-tekst").fill(current+addition);
      if(await review.locator("#nc-n06-poredjenje pre").innerText()!==current)throw new Error("Typing overwrote saved comparison");
      const saved=review.waitForResponse(r=>r.request().method()==="PATCH" && r.url().includes("/api/staging/") && r.url().endsWith("/tekst"));
      await review.locator("#nc-sacuvaj").click();
      const result=await saved;
      if(result.status()!==200)throw new Error("S04 saved edit failed");
    }
    await review.reload();
    await review.locator("#nc-overa-lista button").filter({hasText:"Otvori i pregledaj"}).first().click();
    await review.locator("#nc-tekst").waitFor({state:"visible"});
    const final=await review.locator("#nc-tekst").inputValue();
    if(final!==initial+" S04-LAWYER-EDIT-ONE S04-LAWYER-EDIT-TWO")throw new Error("S04 edit/reload overwrote lawyer text");
    const downloaded=review.waitForEvent("download");await review.locator("#nc-docx").click();await keepReviewedDownload(await downloaded,"s12-client-final.docx",final);
    await review.locator("#nc-tekst").scrollIntoViewIfNeeded();
    await review.screenshot({path:join(SHOTS,"s04-review-edited-reloaded.png"),fullPage:true});
    await review.close();
    PASS("S04 real review UI saves consecutive lawyer edits and reloads exact text; approval remains synthetic-only");
  }


  await page.locator("#ag-n10-profile-choice").selectOption({ label: "Moj potvrđeni stil — verzija 2" });
  await page.locator("#ag-posalji").click();
  await page.waitForFunction(() => /serverov sačuvani trag potvrđuje upotrebu/i.test(document.getElementById("ag-odgovor-klijentu-stanje")?.textContent || ""));
  const appliedText = await page.locator("#ag-odgovor-klijentu-stanje").innerText();
  if (!appliedText.includes("verzija 2")) throw new Error("Saved provenance did not identify the selected version.");
  await page.screenshot({ path: join(SHOTS, "04-profile-explicitly-applied.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  const profileNarrow = await page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }));
  if (profileNarrow.scroll > profileNarrow.width) throw new Error(`Profile controls overflow the supported narrow viewport: ${JSON.stringify(profileNarrow)}`);
  await page.screenshot({ path: join(SHOTS, "06-mobile-profile-controls.png"), fullPage: true });
  PASS("profile controls and applied state fit the supported narrow viewport", `${profileNarrow.width}px viewport`);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const serverState = JSON.parse((await req("/__n10/state")).body);
  if (serverState.provider_calls.length !== 2) throw new Error(`Expected two N06 provider calls, got ${serverState.provider_calls.length}.`);
  const [baseCall, profileCall] = serverState.provider_calls;
  if (baseCall.normalized_user_sha256 !== profileCall.normalized_user_sha256
      || !baseCall.has_target_source || !profileCall.has_target_source
      || baseCall.has_old_example_marker || profileCall.has_old_example_marker
      || baseCall.has_profile_block || !profileCall.has_profile_block
      || !profileCall.has_expected_style) throw new Error(`Provider-bound request mismatch: ${JSON.stringify({same_user: baseCall.normalized_user_sha256 === profileCall.normalized_user_sha256, base: {source: baseCall.has_target_source, old_marker: baseCall.has_old_example_marker, profile: baseCall.has_profile_block}, personalized: {source: profileCall.has_target_source, old_marker: profileCall.has_old_example_marker, profile: profileCall.has_profile_block, style: profileCall.has_expected_style}, profileRequest: apiRequests.filter(x => x.path === "/api/agents/run").map(x => x.profileIdPresent)})}`);
  if (serverState.client_reply_drafts < 2) throw new Error("The actual N06 route did not persist both synthetic replies.");
  if (!apiRequests.some(x => x.method === "POST" && x.path === "/api/agents/run" && !x.profileIdPresent)
      || !apiRequests.some(x => x.method === "POST" && x.path === "/api/agents/run" && x.profileIdPresent)) {
    throw new Error("The explicit basic and profile choices did not reach the actual N06 API route.");
  }
  PASS("real provider boundary and N06 API keep the same task/source; only confirmed style and provenance differ");

  await page.locator("#ag-n10-profiles").getByText("Potvrđen lični profil · verzija 2").waitFor({ state: "visible" });
  await page.locator("#ag-n10-profiles").getByRole("button", { name: "Pregledaj" }).click();
  await page.locator("#ag-n10-revoke").click();
  await page.waitForFunction(() => document.getElementById("ag-n10-editor-meta")?.textContent.includes("Opozvan profil"));
  const revokedState = JSON.parse((await req("/__n10/state")).body);
  if (!revokedState.profiles.some(p => p.uid === "uid-A" && p.status === "REVOKED" && p.version === 2)) throw new Error("Synthetic application state did not record the UI revocation.");
  await page.screenshot({ path: join(SHOTS, "05-revoked-profile.png"), fullPage: true });
  PASS("UI revoke is confirmed by the existing profile route; history remains and future choice is removed");

  // After revocation the user can explicitly continue with the basic path.
  await page.locator("#ag-n10-profile-choice").selectOption("basic");
  await page.locator("#ag-zadatak").fill(task + " Drugo sintetičko izvršenje.");
  await page.locator("#ag-poruka-klijenta").fill(message + " N10-POST-REVOKE.");
  await page.locator("#ag-posalji").click();
  await page.waitForFunction(() => document.getElementById("ag-odgovor-klijentu-stanje")?.textContent.includes("bez ličnog profila"));
  const afterRevokeState = JSON.parse((await req("/__n10/state")).body);
  if (afterRevokeState.provider_calls.length !== 3 || afterRevokeState.provider_calls[2].has_profile_block) throw new Error("A post-revocation basic task used the old profile.");
  PASS("a new post-revoke task uses the explicitly selected basic mode");

  // Let a real A-owned read finish after the same-origin session changes to B.
  // The response body comes from the real route; it is delayed only at delivery.
  delayedOptions = true;
  await page.locator("#ag-n10-refresh").click();
  await heldReady;
  const switcher = await context.newPage();
  await switcher.goto(`${BASE}/app`);
  await switcher.evaluate(([key, expires]) => localStorage.setItem(key, JSON.stringify({
    access_token: "tok-B", refresh_token: "n10-synthetic-b", expires_at: expires, user: { id: "uid-B" },
  })), [AUTH_KEY, expiry]);
  await page.waitForFunction(() => window.VxSesija && window.VxSesija.stanje().korisnik === "uid-B");
  const deliveredResponse = page.waitForResponse(response => response.url().includes("/api/style/profil/odgovor-klijentu/opcije") && response.status() === 200);
  releaseDelayed();
  await deliveredResponse;
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => resolve())));
  if (!deliveredDelayed) await new Promise((resolve, reject) => {
    const start = Date.now(); const check = () => deliveredDelayed ? resolve() : Date.now() - start > 5000 ? reject(new Error("Delayed real response was not delivered.")) : setTimeout(check, 25); check();
  });
  const staleUi = await page.evaluate(() => ({
    user: window.VxSesija.stanje().korisnik,
    examples: document.querySelectorAll("#ag-n10-examples input[type=checkbox]").length,
    profiles: document.querySelectorAll("#ag-n10-profiles > li").length,
    messageHidden: document.getElementById("ag-n10-state").hidden,
    panelHidden: document.getElementById("ag-n10-panel").hidden,
  }));
  if (staleUi.user !== "uid-B" || staleUi.examples !== 0 || staleUi.profiles !== 0 || !staleUi.messageHidden || !staleUi.panelHidden) {
    throw new Error(`A delayed A response repopulated B's view: ${JSON.stringify(staleUi)}`);
  }
  PASS("a real delayed A options response was delivered after same-origin session changed to B; callback did not restore A state");

  await page.setViewportSize({ width: 390, height: 844 });
  const narrow = await page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }));
  if (narrow.scroll > narrow.width) throw new Error(`Profile controls overflow the supported narrow viewport: ${JSON.stringify(narrow)}`);
  await page.screenshot({ path: join(SHOTS, "07-mobile-session-cleared.png"), fullPage: true });
  PASS("narrow viewport has no horizontal overflow after session cleanup", `${narrow.width}px viewport`);

  const finalState = JSON.parse((await req("/__n10/state")).body);
  if (finalState.run_id !== RUN_ID) throw new Error("Connected to a different local run than the child fixture server.");
  if (finalState.external_attempts.length || external.length) throw new Error("External egress was attempted by browser or test app.");
  if (jsErrors.length) throw new Error(`Browser JS errors: ${jsErrors.slice(0, 3).join(" | ")}`);
  if (!apiRequests.some(x => x.path === "/api/style/profil/odgovor-klijentu/opcije")
      || !apiRequests.some(x => x.path.endsWith("/potvrdi")) || !apiRequests.some(x => x.path.endsWith("/opozovi"))) {
    throw new Error("Expected existing N09 profile endpoints were not exercised.");
  }
  PASS("browser/server egress remained loopback-only and no JavaScript errors were observed");
  console.log(`API requests observed: ${apiRequests.length}; profile N09 routes: options, proposal, profile read, patch, confirm, revoke; N06 route: POST /api/agents/run.`);
  console.log(`Synthetic profile artifacts: ${SHOTS}`);
  }
  if(process.env.VX_S15_GATE){
    const state=JSON.parse((await req('/__n10/state')).body);
    if(state.run_id!==RUN_ID||state.external_attempts.length||external.length||jsErrors.length)throw Error('S15 runtime identity, outbound or JavaScript error boundary failed');
    await writeFile(join(SHOTS,'runtime-safety.json'),JSON.stringify({run_id:RUN_ID,external_attempts:state.external_attempts,browser_external_attempts:external,javascript_errors:jsErrors,api_request_count:apiRequests.length},null,2));
  }
} catch (err) {
  if(activePage&&!activePage.isClosed()){await activePage.screenshot({path:join(SHOTS,"s04-failure.png"),fullPage:true}).catch(()=>{});console.log("S04_FAILURE_DOM",(await activePage.locator("body").innerText()).slice(-5500));}
  FAIL("N10 connected profile UI scenario", err);
} finally {
  let browserClosed = !browser;
  if (browser) { try { await browser.close(); browserClosed=true; } catch (error) { FAIL("browser cleanup",error); } }
  releaseDelayed?.();
  if (server && server.exitCode === null) {
    server.kill();
    await new Promise(resolve => { const timer = setTimeout(resolve, 1500); server.once("exit", () => { clearTimeout(timer); resolve(); }); });
  }
  if (process.exitCode) console.error(serverOutput.slice(-1800));
  if(process.env.VX_S15_RESOURCE_RECORD) {
    const portClosed = await new Promise(resolve=>{const s=net.connect(PORT,"127.0.0.1");s.once("connect",()=>{s.destroy();resolve(false)});s.once("error",()=>resolve(true));});
    const resources={run_id:RUN_ID,server_pid:server.pid,server_exit_code:server.exitCode,server_signal:server.signalCode,server_exited:server.exitCode!==null||server.signalCode!==null,browser_closed:browserClosed,port:PORT,port_closed:portClosed,temp:env.TEMP,tmp:env.TMP,tmpdir:env.TMPDIR};
    await writeFile(process.env.VX_S15_RESOURCE_RECORD,JSON.stringify(resources,null,2));
    if(!resources.server_exited||!browserClosed||!portClosed)FAIL("owned resource cleanup",JSON.stringify(resources));
  }
}

if (process.exitCode) process.exit(process.exitCode);
