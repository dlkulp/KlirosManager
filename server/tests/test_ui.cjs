const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function element() {
  return {
    children: [],
    append(child) { this.children.push(child); },
    setAttribute() {},
  };
}

function interactiveElement() {
  return {
    children: [],
    dataset: {},
    handlers: {},
    classList: { add() {} },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    setAttribute() {},
    removeAttribute() {},
    showModal() { this.open = true; },
    close() { this.open = false; },
    reset() { this.wasReset = true; },
  };
}

function setup(fetch) {
  const recent = element();
  const empty = { hidden: true };
  const document = {
    querySelector(selector) {
      return { "#recent-works": recent, "#home-empty-state": empty }[selector] || null;
    },
    createElement: element,
  };
  const context = vm.createContext({ document, fetch });
  const load = (name) => vm.runInContext(
    fs.readFileSync(path.join(__dirname, "..", "static", name), "utf8"), context
  );
  load("site.js");
  return { context, load, recent, empty };
}

test("home loads recent works from the latest API", async () => {
  const calls = [];
  const ui = setup(async (url) => {
    calls.push(url);
    return { ok: true, json: async () => ({ recent_works: [
      {
        title: "Work", OriginalName: "score.pdf", detail_url: "/library/1",
        metadata: { Composer: "A Composer", Tone: "2" },
      },
    ] }) };
  });
  ui.load("home.js");
  await new Promise(setImmediate);
  assert.deepEqual(calls, ["/api/latest"]);
  assert.equal(ui.recent.children.length, 1);
  assert.equal(ui.recent.children[0].children[1].textContent, "Work");
  assert.equal(
    ui.recent.children[0].children.find((child) => child.className === "search-result-metadata").textContent,
    "Composer: A Composer · Tone: 2"
  );
  assert.equal(ui.empty.hidden, true);
});

test("search cards display the formatted metadata map", () => {
  const ui = setup();
  const card = vm.runInContext(`createWorkCard({
    title: "Work", OriginalName: "score.pdf", detail_url: "/library/1",
    metadata: { Service: "Vespers", Language: "English", Composer: "Composer" }
  }, ["Service", "Language", "Composer"])`, ui.context);
  const summary = card.children.find((child) => child.className === "search-result-metadata");
  assert.equal(summary.textContent, "Service: Vespers · Language: English");
});

test("profile cards use metadata by default, skip blanks, and limit the summary", () => {
  const ui = setup();
  const card = vm.runInContext(`createWorkCard({
    title: "Work", OriginalName: "score.pdf", detail_url: "/library/1",
    metadata: { Composer: " ", Tone: "", Service: "Vespers", Language: "English", Tradition: "Chant" }
  })`, ui.context);
  const summary = card.children.find((child) => child.className === "search-result-metadata");
  assert.equal(summary.textContent, "Service: Vespers · Language: English");
});

test("cards with absent or empty metadata omit the summary", () => {
  const ui = setup();
  for (const metadata of [undefined, {}]) {
    ui.context.work = { title: "Work", detail_url: "/library/1", metadata };
    const card = vm.runInContext("createWorkCard(work)", ui.context);
    assert.equal(card.children.some((child) => child.className === "search-result-metadata"), false);
  }
});

test("import review uses the created resource and saves its metadata", async () => {
  const elements = new Map();
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, interactiveElement());
      return elements.get(selector);
    },
    createElement: interactiveElement,
  };
  const importForm = document.querySelector("#import-form");
  importForm.action = "/api/library/import/check";
  const metadataForm = document.querySelector("#metadata-form");
  metadataForm.querySelectorAll = () => [
    ...document.querySelector("#primary-metadata").children,
    ...document.querySelector("#additional-metadata").children,
  ].flatMap((wrapper) => wrapper.children.filter((child) => child.dataset.metadataName));

  const saved = [];
  const fetch = async (url, options) => {
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: true }) };
    if (url === "/api/site/metadata") return { ok: true, json: async () => ({
      metadata_fields: [{ id: 1, Name: "Tone Set", Type: "text", Core: true }],
    }) };
    if (url === "/api/library/import/check") return { ok: true, json: async () => ({
      status: "created",
      upload: {
        id: 17,
        OriginalName: "hymn.pdf",
        title: "Evening Hymn",
        metadata: { "Tone Set": "Byzantine" },
        thumbnail_url: "/api/library/17/thumbnail",
        detail_url: "/library/17",
      },
      debug: { ocr_text: "Evening Hymn" },
      matches: [],
      errors: [],
    }) };
    if (url === "/api/library/17") {
      saved.push({ url, options });
      return { ok: true, json: async () => ({ detail_url: "/library/17", matches: [] }) };
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const context = vm.createContext({ document, fetch, FormData: class FormData {} });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "static", "import.js"), "utf8"), context);
  await new Promise(setImmediate);

  await importForm.handlers.submit({ preventDefault() {} });
  assert.equal(document.querySelector("#review-original-name").textContent, "hymn.pdf");
  assert.equal(document.querySelector("#work-title").value, "Evening Hymn");
  assert.equal(document.querySelector("#recognized-text").textContent, "Evening Hymn");
  assert.equal(document.querySelector("#review-thumbnail").src, "/api/library/17/thumbnail/600");
  assert.equal(metadataForm.querySelectorAll()[0].value, "Byzantine");

  await metadataForm.handlers.submit({ preventDefault() {} });
  assert.equal(saved.length, 1);
  assert.equal(saved[0].options.method, "PATCH");
  assert.deepEqual(JSON.parse(saved[0].options.body), {
    DisplayName: "Evening Hymn",
    metadata: { "Tone Set": "Byzantine" },
  });
  assert.equal(document.querySelector("#finish-import-link").href, "/library/17");
});

async function setupDetailReporting(reportFetch) {
  const elements = new Map();
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, interactiveElement());
      return elements.get(selector);
    },
    createElement: interactiveElement,
  };
  const fetch = async (url, options) => {
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    if (url === "/api/site/metadata") return { ok: true, json: async () => ({ metadata_fields: [] }) };
    if (url === "/api/library/17") return { ok: true, json: async () => ({
      resource: { id: 17, title: "Score", UserID: 1 },
      original_name: "score.png", download_url: "/api/library/17/download",
      file_url: "/api/library/17/file", metadata: {}, uploader_initials: "LA",
      uploader: { Name: "Local Admin", JoinedAt: "" }, is_favorite: false,
    }) };
    return reportFetch(url, options);
  };
  const context = vm.createContext({
    document, fetch, window: { location: { pathname: "/library/17" } },
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "static", "detail.js"), "utf8"), context);
  await new Promise(setImmediate);
  return document;
}

test("anonymous score reporting loads reason codes and confirms only a stored report", async () => {
  const calls = [];
  const ui = await setupDetailReporting(async (url, options) => {
    calls.push({ url, options });
    if (url === "/api/flag-report-reasons") return { ok: true, json: async () => ({
      reasons: [{ Code: "copyright", DisplayMessage: "Copyright concern" }],
    }) };
    if (url === "/api/library/17/flags") return { ok: true, json: async () => ({ flag_report_id: 1 }) };
    throw new Error(`Unexpected request: ${url}`);
  });
  await ui.querySelector("#open-report-dialog").handlers.click();
  const reason = ui.querySelector("#report-reason");
  assert.equal(reason.children[1].value, "copyright");
  assert.equal(reason.children[1].textContent, "Copyright concern");
  reason.value = "copyright";
  ui.querySelector("#report-details").value = "Rights concern";
  await ui.querySelector("#report-form").handlers.submit({ preventDefault() {} });
  assert.equal(calls[1].url, "/api/library/17/flags");
  assert.equal(calls[1].options.method, "POST");
  assert.deepEqual(JSON.parse(calls[1].options.body), { reason: "copyright", notes: "Rights concern" });
  assert.equal(ui.querySelector("#report-thanks").hidden, false);
  assert.equal(ui.querySelector("#report-form").hidden, true);
  assert.equal(ui.querySelector("#report-form").wasReset, true);
});

test("failed reporting preserves the draft and does not show success", async () => {
  const ui = await setupDetailReporting(async (url) => {
    if (url === "/api/flag-report-reasons") return { ok: true, json: async () => ({
      reasons: [{ Code: "other", DisplayMessage: "Other" }],
    }) };
    return { ok: false, json: async () => ({ error: "Report could not be saved." }) };
  });
  await ui.querySelector("#open-report-dialog").handlers.click();
  ui.querySelector("#report-reason").value = "other";
  ui.querySelector("#report-details").value = "Keep my draft";
  await ui.querySelector("#report-form").handlers.submit({ preventDefault() {} });
  assert.equal(ui.querySelector("#report-thanks").hidden, true);
  assert.equal(ui.querySelector("#report-form").hidden, false);
  assert.equal(ui.querySelector("#report-form").wasReset, undefined);
  assert.equal(ui.querySelector("#report-details").value, "Keep my draft");
  assert.equal(ui.querySelector("#report-error").textContent, "Report could not be saved.");
  assert.equal(ui.querySelector("#report-submit").disabled, false);
});

test("failed reason loading disables submission and can be retried", async () => {
  let attempts = 0;
  const ui = await setupDetailReporting(async () => {
    attempts += 1;
    return attempts === 1
      ? { ok: false, json: async () => ({ error: "Reasons unavailable." }) }
      : { ok: true, json: async () => ({ reasons: [{ Code: "other", DisplayMessage: "Other" }] }) };
  });
  await ui.querySelector("#open-report-dialog").handlers.click();
  assert.equal(ui.querySelector("#report-submit").disabled, true);
  assert.equal(ui.querySelector("#report-error").textContent, "Reasons unavailable.");
  await ui.querySelector("#open-report-dialog").handlers.click();
  assert.equal(attempts, 2);
  assert.equal(ui.querySelector("#report-submit").disabled, false);
});

function setupPage(script, fetch) {
  const elements = new Map();
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, interactiveElement());
      return elements.get(selector);
    },
    createElement(tag) { return { ...interactiveElement(), tag }; },
  };
  const window = { location: { pathname: "/", reloaded: false, reload() { this.reloaded = true; } } };
  const context = vm.createContext({ document, fetch, window, encodeURIComponent });
  for (const name of ["site.js", script].filter(Boolean)) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "static", name), "utf8"), context);
  }
  return { context, document, window };
}

test("login posts the entered email and shows a failed lookup", async () => {
  const calls = [];
  const ui = setupPage(null, async (url, options) => {
    calls.push({ url, options });
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    return calls.length === 2
      ? { ok: false, json: async () => ({ error: "No account uses that email address." }) }
      : { ok: true, json: async () => ({ logged_in: true }) };
  });
  await new Promise(setImmediate);
  const form = ui.document.querySelector("#account-controls").children[0];
  const [email, , error] = form.children;
  email.value = "nobody@kliros.invalid";
  await form.handlers.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(calls[1].options.body), { email: "nobody@kliros.invalid" });
  assert.equal(error.textContent, "No account uses that email address.");
  assert.equal(ui.window.location.reloaded, false);
  email.value = "user@kliros.invalid";
  await form.handlers.submit({ preventDefault() {} });
  assert.equal(ui.window.location.reloaded, true);
});

test("moderators get a moderation link and regular users do not", async () => {
  for (const [userType, expected] of [["moderator", true], ["admin", true], ["regular", false]]) {
    const ui = setupPage(null, async () => ({ ok: true, json: async () => ({
      logged_in: true, user: { Name: "User", UserType: userType },
    }) }));
    await new Promise(setImmediate);
    const links = ui.document.querySelector("#account-controls").children.map((child) => child.href);
    assert.equal(links.includes("/moderation"), expected, userType);
  }
});

test("cards tag unapproved scores and do not link rejected or replaced ones", () => {
  const ui = setupPage(null, async () => ({ ok: true, json: async () => ({ logged_in: false }) }));
  ui.context.works = [
    { title: "Pending", detail_url: "/library/1", Status: "unmoderated", status_message: "Waiting for moderator review." },
    { title: "Rejected", detail_url: "/library/2", Status: "rejected", status_message: "Rejected: Other" },
    { title: "Public", detail_url: "/library/3", Status: "approved" },
  ];
  const [pending, rejected, approved] = vm.runInContext("works.map((work) => createWorkCard(work))", ui.context);
  assert.equal(pending.tag, "a");
  assert.equal(pending.href, "/library/1");
  assert.equal(pending.children.find((child) => child.className === "status-tag status-unmoderated").textContent, "Unmoderated");
  assert.equal(rejected.tag, "div");
  assert.equal(rejected.href, undefined);
  assert.equal(rejected.children.find((child) => child.className === "search-result-status").textContent, "Rejected: Other");
  assert.equal(approved.children.some((child) => String(child.className).startsWith("status-tag")), false);
});

test("moderation queue renders flags and approves with a corrected title", async () => {
  const calls = [];
  let queueLoads = 0;
  const ui = setupPage("moderation.js", async (url, options) => {
    calls.push({ url, options });
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    if (url === "/api/moderation/rejection-reasons") return { ok: true, json: async () => ({
      reasons: [{ Code: "poor_quality", DisplayMessage: "Unreadable" }],
    }) };
    if (url.startsWith("/api/moderation/queue")) {
      queueLoads += 1;
      return { ok: true, json: async () => ({ items: queueLoads > 1 ? [] : [{
        resource: { id: 5, title: "Hymn", OriginalName: "hymn.pdf", detail_url: "/library/5", Status: "unmoderated" },
        flags: [{ code: "near_duplicate", resource_ids: [2] }, { code: "no_text" }],
        uploader: { UserID: 3, Name: "Local User" },
        related_resources: [{ id: 2, title: "Old hymn", detail_url: "/library/2", Status: "approved" }],
        related_works: [],
        work: null,
      }] }) };
    }
    return { ok: true, json: async () => ({ resource: { id: 5 } }) };
  });
  await new Promise(setImmediate);
  const queue = ui.document.querySelector("#moderation-queue");
  assert.equal(queue.children.length, 1);
  const body = queue.children[0].children[1];
  const flags = body.children.find((child) => child.className === "moderation-flags");
  assert.deepEqual(flags.children.map((child) => child.textContent), ["First page looks like score #2.", "No text was recognized."]);
  const approve = body.children.find((child) => child.className === "moderation-action");
  approve.children[0].value = " Fixed hymn ";
  await approve.handlers.submit({ preventDefault() {} });
  const approveCall = calls.find((call) => call.url === "/api/moderation/resources/5/approve");
  assert.deepEqual(JSON.parse(approveCall.options.body), { DisplayName: "Fixed hymn" });
  assert.equal(ui.document.querySelector("#moderation-status").textContent, 'Approved "Fixed hymn".');
  assert.equal(ui.document.querySelector("#moderation-empty").hidden, false);
});

test("moderation page reports missing moderator access", async () => {
  const ui = setupPage("moderation.js", async (url) => url === "/api/session"
    ? { ok: true, json: async () => ({ logged_in: false }) }
    : { ok: false, json: async () => ({ error: "Moderator access is required." }) });
  await new Promise(setImmediate);
  assert.equal(ui.document.querySelector("#moderation-error").textContent, "Moderator access is required.");
  assert.equal(ui.document.querySelector("#moderation-error").hidden, false);
});

test("an exact duplicate the uploader cannot open shows only the message", async () => {
  const ui = setupPage("import.js", async (url) => {
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: true }) };
    if (url === "/api/site/metadata") return { ok: true, json: async () => ({ metadata_fields: [] }) };
    return { ok: true, json: async () => ({
      status: "duplicate", match_type: "sha256",
      message: "This file has already been uploaded and is not available to you.",
      debug: { file_hash: "abc", visual_hash: null, ocr_text: "" },
    }) };
  });
  const uploadStep = ui.document.querySelector("#upload-step");
  uploadStep.querySelector = () => interactiveElement();
  ui.context.FormData = function FormData() {};
  await new Promise(setImmediate);
  await ui.document.querySelector("#import-form").handlers.submit({ preventDefault() {} });
  assert.equal(ui.document.querySelector("#duplicate-result").hidden, false);
  assert.equal(ui.document.querySelector("#duplicate-title").textContent, "Already uploaded");
  assert.equal(
    ui.document.querySelector("#duplicate-reason").textContent,
    "This file has already been uploaded and is not available to you. No copy was stored.",
  );
  assert.equal(ui.document.querySelector("#duplicate-link").hidden, true);
});
test("only admins get a flags link", async () => {
  for (const [userType, expected] of [["admin", true], ["moderator", false], ["regular", false]]) {
    const ui = setupPage(null, async () => ({ ok: true, json: async () => ({
      logged_in: true, user: { Name: "User", UserType: userType },
    }) }));
    await new Promise(setImmediate);
    const links = ui.document.querySelector("#account-controls").children.map((child) => child.href);
    assert.equal(links.includes("/admin/flags"), expected, userType);
  }
});

function flagReport(overrides = {}) {
  return {
    id: 7, ResourceID: 5, UserID: null, ReasonCode: "metadata_mismatch", Notes: "Wrong composer",
    CreationDate: "2026-11-01 10:00:00", ResolutionDate: null, IsSustained: false,
    ResolutionUserID: null, ResolutionNotes: "Draft", reporter: null, resolver: null,
    reason: { Code: "metadata_mismatch", DisplayMessage: "Incorrect or mismatched metadata" },
    resource: {
      id: 5, title: "Hymn", OriginalName: "hymn.pdf", Status: "approved",
      detail_url: "/library/5", thumbnail_url: "/api/library/5/thumbnail", metadata: {},
    },
    ...overrides,
  };
}

function findByClass(node, className) {
  if (String(node.className || "").split(" ").includes(className)) return node;
  for (const child of node.children || []) {
    const match = typeof child === "object" && findByClass(child, className);
    if (match) return match;
  }
  return null;
}

test("flags page links to the score, saves draft notes and resolves", async () => {
  const calls = [];
  let pendingLoads = 0;
  const ui = setupPage("flags.js", async (url, options) => {
    calls.push({ url, options });
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    if (url === "/api/admin/flag-reports?status=pending") {
      pendingLoads += 1;
      return { ok: true, json: async () => ({ flag_reports: pendingLoads > 2 ? [] : [flagReport()] }) };
    }
    return { ok: true, json: async () => ({ flag_report: flagReport() }) };
  });
  await new Promise(setImmediate);
  const list = ui.document.querySelector("#flag-reports");
  assert.equal(list.children.length, 1);
  const card = list.children[0];
  const preview = findByClass(card, "moderation-preview");
  assert.equal(preview.href, "/library/5");
  assert.equal(preview.target, "_blank");
  assert.equal(preview.children[0].src, "/api/library/5/thumbnail");
  assert.match(findByClass(card, "flag-meta").textContent, /Incorrect or mismatched metadata · reported by Anonymous on 2026-11-01 10:00:00/);
  assert.equal(findByClass(card, "flag-notes").textContent, "Wrong composer");
  const form = findByClass(card, "flag-resolution");
  const [notes, save, sustain] = form.children;
  assert.equal(notes.value, "Draft");
  notes.value = "Fixed composer";
  await save.handlers.click();
  assert.equal(calls.at(-2).url, "/api/admin/flag-reports/7/notes");
  assert.equal(calls.at(-2).options.method, "PATCH");
  assert.deepEqual(JSON.parse(calls.at(-2).options.body), { resolution_notes: "Fixed composer" });
  assert.equal(ui.document.querySelector("#flags-status").textContent, 'Saved notes for "Hymn".');
  const refreshed = findByClass(ui.document.querySelector("#flag-reports").children[0], "flag-resolution");
  refreshed.children[0].value = "Fixed composer";
  await refreshed.children[2].handlers.click();
  const resolve = calls.find((call) => call.url === "/api/admin/flag-reports/7/resolve");
  assert.deepEqual(JSON.parse(resolve.options.body), { is_sustained: true, resolution_notes: "Fixed composer" });
  assert.equal(ui.document.querySelector("#flags-status").textContent, 'Sustained the flag on "Hymn".');
  assert.equal(ui.document.querySelector("#flags-empty").hidden, false);
});

test("flags page combines the flagged score into another and records it in the notes", async () => {
  const calls = [];
  const ui = setupPage("flags.js", async (url, options) => {
    calls.push({ url, options });
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    if (url === "/api/admin/flag-reports?status=pending") return { ok: true, json: async () => ({ flag_reports: [flagReport()] }) };
    return { ok: true, json: async () => ({}) };
  });
  await new Promise(setImmediate);
  const combine = findByClass(ui.document.querySelector("#flag-reports").children[0], "flag-combine");
  const [target, button] = combine.children;

  target.value = "abc";
  await button.handlers.click();
  assert.equal(ui.document.querySelector("#flags-error").textContent, "Enter the number of the score to keep.");
  assert.equal(calls.some((call) => call.url.includes("/replace")), false);

  target.value = "5";
  await button.handlers.click();
  assert.equal(ui.document.querySelector("#flags-error").textContent, "Choose a different score to keep.");

  const notes = findByClass(ui.document.querySelector("#flag-reports").children[0], "flag-resolution").children[0];
  notes.value = "Same edition";
  target.value = " 9 ";
  await button.handlers.click();
  const replace = calls.find((call) => call.url === "/api/moderation/resources/5/replace");
  assert.equal(replace.options.method, "POST");
  assert.deepEqual(JSON.parse(replace.options.body), { replacement_id: 9 });
  const saved = calls.find((call) => call.url === "/api/admin/flag-reports/7/notes");
  assert.deepEqual(JSON.parse(saved.options.body), { resolution_notes: "Same edition\nCombined into score #9." });
  assert.ok(calls.indexOf(replace) < calls.indexOf(saved));
  assert.equal(ui.document.querySelector("#flags-status").textContent, 'Combined "Hymn" into score #9.');
});

test("resolved tab shows the decision without actions", async () => {
  const ui = setupPage("flags.js", async (url) => {
    if (url === "/api/session") return { ok: true, json: async () => ({ logged_in: false }) };
    if (url === "/api/admin/flag-reports?status=resolved") return { ok: true, json: async () => ({ flag_reports: [flagReport({
      ResolutionDate: "2026-11-02 09:00:00", IsSustained: false, ResolutionUserID: 1, ResolutionNotes: "Metadata is right",
      reporter: { UserID: 3, Name: "Local User" }, resolver: { UserID: 1, Name: "Local Admin" },
    })] }) };
    return { ok: true, json: async () => ({ flag_reports: [] }) };
  });
  await new Promise(setImmediate);
  await ui.document.querySelector("#flags-tab-resolved").handlers.click();
  const card = ui.document.querySelector("#flag-reports").children[0];
  assert.match(findByClass(card, "flag-meta").textContent, /reported by Local User/);
  assert.equal(findByClass(card, "flag-decision").textContent, "Dismissed by Local Admin on 2026-11-02 09:00:00: Metadata is right");
  assert.equal(findByClass(card, "flag-resolution"), null);
});

test("flags page reports missing admin access", async () => {
  const ui = setupPage("flags.js", async (url) => url === "/api/session"
    ? { ok: true, json: async () => ({ logged_in: false }) }
    : { ok: false, json: async () => ({ error: "Admin access is required." }) });
  await new Promise(setImmediate);
  assert.equal(ui.document.querySelector("#flags-error").textContent, "Admin access is required.");
  assert.equal(ui.document.querySelector("#flags-error").hidden, false);
});
