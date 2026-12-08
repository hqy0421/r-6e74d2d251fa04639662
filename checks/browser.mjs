import {spawn} from "node:child_process";
import {once} from "node:events";
import {mkdtemp, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const directory = await mkdtemp(join(tmpdir(), "leafprofile-browser-"));

async function until(work, name) {
  for (let i = 0; i < 120; i++) {
    if (await work()) return;
    await delay(75);
  }
  throw new Error("Timed out: " + name);
}

async function remote(browser) {
  let startup = "";
  browser.stderr.on("data", chunk => {startup += chunk;});
  await until(() => startup.includes("DevTools listening on"), "browser opened");
  const port = /127[.]0[.]0[.]1:(\d+)\/devtools/.exec(startup)[1];
  const tabs = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
  const socket = new WebSocket(tabs.find(item => item.type === "page").webSocketDebuggerUrl);
  await once(socket, "open");
  let next = 0;
  const handlers = new Map();
  socket.addEventListener("message", event => {
    const reply = JSON.parse(event.data);
    handlers.get(reply.id)?.(reply);
  });
  function send(method, params = {}) {
    const id = ++next;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        handlers.delete(id);
        reject(new Error("Browser request timed out: " + method));
      }, 8000);
      handlers.set(id, reply => {
        clearTimeout(timer);
        handlers.delete(id);
        if (reply.error) reject(new Error(reply.error.message));
        else resolve(reply.result);
      });
      socket.send(JSON.stringify({id, method, params}));
    });
  }
  return {
    send,
    close() {socket.close();},
    async evaluate(action, ...args) {
      const payload = "(" + action.toString() + ")(..." + JSON.stringify(args) + ")";
      const reply = await send("Runtime.evaluate", {
        expression: payload, awaitPromise: true, returnByValue: true,
      });
      if (reply.exceptionDetails) {
        throw new Error(reply.exceptionDetails.exception?.description ?? reply.exceptionDetails.text);
      }
      return reply.result.value;
    },
  };
}

async function release(child) {
  if (child && child.exitCode === null && child.signalCode === null) {
    const closed = once(child, "close");
    child.kill();
    await closed;
  }
}

let server;
let browser;
let page;
try {
  const exe = process.platform === "win32" ? "py" : "python3";
  const version = process.platform === "win32" ? ["-3.12"] : [];
  server = spawn(exe, [...version, "-B", "-m", "leafprofile.web", "--port", "0", "--db", join(directory, "measure.sqlite")], {
    stdio: ["ignore", "pipe", "pipe"],
  });
  let address = "";
  server.stdout.on("data", data => {address += data;});
  await until(() => address.includes("LeafProfile http://"), "service opened");
  const origin = address.trim().split(" ").at(-1);
  browser = spawn(process.env.CHROMIUM_BIN ?? "chromium", [
    "--headless", "--disable-gpu", "--remote-debugging-port=0",
    "--remote-debugging-address=127.0.0.1", "--window-size=1280,960",
    "--user-data-dir=" + join(directory, "profile"), "about:blank",
  ], {stdio: ["ignore", "ignore", "pipe"]});
  page = await remote(browser);
  const run = page.evaluate;
  await page.send("Page.navigate", {url: origin});
  await until(() => run(() => document.getElementById("sample")?.options.length > 4), "original native matcher loaded");
  await run(() => {
    const option = document.getElementById("sample");
    option.value = "outside";
    option.dispatchEvent(new Event("change", {bubbles:true}));
    document.getElementById("submit").click();
  });
  await until(() => run(() => document.getElementById("outcome")?.textContent.includes("拒识")), "old judgement pipeline");
  await run(() => document.querySelector('a[href="/measurement/index.html"]').click());
  await until(() => run(() => document.querySelector("#query [name=first_key]")?.options.length > 4), "measurement source list");
  await run(() => {
    const fields = document.getElementById("query").elements;
    fields.first_key.value = "needle";
    fields.first_length.value = "120";
    fields.second_kind.value = "trial";
    fields.second_kind.dispatchEvent(new Event("change", {bubbles: true}));
    fields.second_key.value = "frost";
    fields.second_length.value = "150";
    fields.stations.value = "10,50,90";
    document.querySelector("#query button").click();
  });
  await until(() => run(() => document.querySelectorAll("#measure-pictures svg").length === 2), "two original specimens");
  await run(() => {
    document.getElementById("caliper").open = true;
    document.getElementById("caliper-axis").click();
  });
  await until(() => run(() => document.getElementById("caliper-info").textContent.includes("120 mm")), "physical probe");
  await run(() => {
    document.querySelector('[data-view="overlay"]').click();
    document.querySelector("#overlay-form select").value = "mm";
    document.querySelector("#overlay-form button").click();
  });
  await until(() => run(() => document.querySelector("#overlay-image svg")?.getAttribute("aria-label")?.includes("叠合")), "real overlay geometry");
  await run(() => {
    document.querySelector('[data-view="audit"]').click();
    document.querySelector("#sensitivity button").click();
  });
  await until(() => run(() => !document.getElementById("compare-intervals").hidden), "variation evidence on original");
  await run(() => {
    document.querySelector('[data-view="result"]').click();
    document.querySelector("#store-sheet input[name=title]").value = "面向展签的实尺复核";
    document.querySelector("#store-sheet button").click();
  });
  await until(() => run(() => document.getElementById("sheet-title")?.textContent.includes("实尺复核")), "saved measurement");
  await run(() => {
    document.querySelector("#record-note textarea").value = "核对左图尺度";
    document.querySelector("#record-note button[type=submit], #record-note button.primary").click();
  });
  await until(() => run(() => document.getElementById("sheet-notes").textContent.includes("核对左图尺度")), "saved observation");
  const report = await run(async () => {
    const link = document.getElementById("print-sheet").href;
    return (await fetch(link)).text();
  });
  if (!report.includes("120") || !report.includes("核对左图尺度")) throw new Error("Printable output did not use the saved report.");
  const archived = await run(async () => {
    const link = document.getElementById("record-json").href;
    return (await fetch(link)).json();
  });
  if (archived.recorded_revision !== 2 || archived.measurement.first.sketch.outline.length < 3 ||
      archived.measurement.first.scale_mm !== 120 || archived.notes[0].text !== "核对左图尺度") {
    throw new Error("Saved JSON did not contain the exact sketch, calibration and note.");
  }
  await page.send("Page.reload");
  await until(() => run(() => Boolean(document.querySelector("#sheet-list button"))), "reopened archive");
  console.log("LeafProfile browser PASS: original recognition, measured sections, caliper, overlay, repeat measurements and archived exports.");
} catch (error) {
  if (page) console.error(await page.evaluate(() => document.body.innerText));
  throw error;
} finally {
  page?.close();
  await release(browser);
  await release(server);
  await rm(directory, {recursive: true, force: true, maxRetries: 10, retryDelay: 150});
}
