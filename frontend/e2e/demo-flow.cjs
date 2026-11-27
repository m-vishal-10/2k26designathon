/*
 * Browser end-to-end smoke test of the demo flow (requires API on :8000 and UI on :5173).
 * Usage: SENTINEL_TOKEN=senior-demo-token node e2e/demo-flow.cjs [outDir]
 * Runs scenarios A and C through the wizard (C with a simulated challenge),
 * opens the investigation view and downloads the PDF report.
 */
const { chromium } = require("playwright");
const path = require("node:path");
const fs = require("node:fs");

const BASE = process.env.SENTINEL_UI ?? "http://127.0.0.1:5173";
const TOKEN = process.env.SENTINEL_TOKEN ?? "senior-demo-token";
const OUT = process.argv[2] ?? path.join(__dirname, "out");

async function runScenario(page, id, title) {
  await page.goto(`${BASE}/verify`);
  await page.getByRole("button", { name: new RegExp(`${id}\\s*${title}`) }).click();
  await page.getByText(`Scenario ${id}:`).waitFor();
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: /Continue/ }).click();
  await page.getByRole("button", { name: /Start verification/ }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("View explainable results") || document.body.innerText.includes("Adaptive liveness challenge"),
    null,
    { timeout: 90_000 },
  );
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto(`${BASE}/login`);
  await page.fill("#token", TOKEN);
  await page.click("button[type=submit]");
  await page.waitForURL(`${BASE}/`);

  // Scenario A — genuine
  await runScenario(page, "A", "Genuine applicant");
  await page.screenshot({ path: path.join(OUT, "A_run.png"), fullPage: true });
  const aText = await page.innerText("main");
  console.log("A decision:", /Approve/.test(aText) ? "approve" : "UNEXPECTED");
  await page.getByRole("button", { name: /View explainable results/ }).click();
  await page.getByText("Why this decision").waitFor();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: path.join(OUT, "A_results.png"), fullPage: true });

  // Scenario C — replay → challenge → simulated pass
  await runScenario(page, "C", "Replay attack");
  await page.getByText("Adaptive liveness challenge").waitFor();
  await page.screenshot({ path: path.join(OUT, "C_challenge.png"), fullPage: true });
  await page.getByRole("button", { name: /Simulate pass/ }).click();
  await page.getByRole("button", { name: /View explainable results/ }).waitFor({ timeout: 60_000 });
  console.log("C decision after simulated pass:", (await page.innerText("main")).includes("Human review") ? "human_review" : "UNEXPECTED");
  await page.getByRole("button", { name: /View explainable results/ }).click();
  await page.getByText("Why this decision").waitFor();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: path.join(OUT, "C_results.png"), fullPage: true });

  // Investigation + PDF report
  await page.getByRole("link", { name: /Investigation view/ }).click();
  await page.getByText("Original document vs ELA heatmap").waitFor();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT, "C_investigation.png"), fullPage: true });
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /PDF report/ }).click()]);
  const pdfPath = path.join(OUT, await download.suggestedFilename());
  await download.saveAs(pdfPath);
  console.log("PDF saved:", pdfPath, fs.statSync(pdfPath).size, "bytes");

  console.log("page errors:", errors.length ? errors : "none");
  await browser.close();
  process.exit(errors.length ? 1 : 0);
})();
