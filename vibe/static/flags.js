const reportsContainer = document.querySelector("#flag-reports");
const flagsError = document.querySelector("#flags-error");
const flagsStatus = document.querySelector("#flags-status");
const flagsEmpty = document.querySelector("#flags-empty");
const flagTabs = {
  pending: document.querySelector("#flags-tab-pending"),
  resolved: document.querySelector("#flags-tab-resolved"),
};
let currentStatus = "pending";

for (const [status, tab] of Object.entries(flagTabs)) {
  tab.addEventListener("click", () => {
    currentStatus = status;
    flagsStatus.textContent = "";
    return loadReports();
  });
}
loadReports();

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The request failed.");
  return payload;
}

function sendJson(url, body, method = "PATCH") {
  return requestJson(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function loadReports() {
  flagsError.hidden = true;
  for (const [status, tab] of Object.entries(flagTabs)) {
    tab.setAttribute("aria-selected", String(status === currentStatus));
  }
  try {
    const reports = (await requestJson(`/api/admin/flag-reports?status=${currentStatus}`)).flag_reports || [];
    reportsContainer.replaceChildren(...reports.map(renderReport));
    flagsEmpty.hidden = reports.length > 0;
  } catch (error) {
    showError(error);
  }
}

async function act(action, message) {
  flagsError.hidden = true;
  try {
    await action();
    flagsStatus.textContent = message;
    await loadReports();
  } catch (error) {
    showError(error);
  }
}

function showError(error) {
  flagsError.textContent = error instanceof Error ? error.message : "The request failed.";
  flagsError.hidden = false;
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function personName(person) {
  return person ? person.Name || `user #${person.UserID}` : "Anonymous";
}

function renderReport(report) {
  const resource = report.resource;
  const title = resource.title || resource.OriginalName || "Untitled";
  const article = document.createElement("article");
  article.className = "moderation-item";

  // Admins act on the score itself (edit or delete) from its detail page; combining is on the card.
  const preview = document.createElement("a");
  preview.href = resource.detail_url;
  preview.target = "_blank";
  preview.rel = "noopener";
  preview.className = "moderation-preview";
  if (resource.thumbnail_url) {
    const image = document.createElement("img");
    image.src = resource.thumbnail_url;
    image.alt = `First page of ${title}`;
    image.loading = "lazy";
    preview.append(image);
  } else {
    preview.textContent = "Open score";
  }

  const heading = document.createElement("h2");
  const titleLink = textElement("a", title);
  titleLink.href = resource.detail_url;
  titleLink.target = "_blank";
  titleLink.rel = "noopener";
  heading.append(titleLink);
  if (resource.Status && resource.Status !== "approved") {
    heading.append(" ", textElement(
      "span", STATUS_LABELS[resource.Status] || resource.Status, `status-tag status-${resource.Status}`,
    ));
  }

  const body = document.createElement("div");
  body.className = "moderation-body";
  body.append(
    heading,
    textElement(
      "p",
      `${report.reason.DisplayMessage} · reported by ${personName(report.reporter)} on ${report.CreationDate}`,
      "muted-copy flag-meta",
    ),
  );
  if (report.Notes) body.append(textElement("blockquote", report.Notes, "flag-notes"));
  body.append(report.ResolutionDate ? renderDecision(report) : renderResolution(report, title));
  article.append(preview, body);
  return article;
}

function renderDecision(report) {
  const decision = report.IsSustained ? "Sustained" : "Dismissed";
  const summary = `${decision} by ${personName(report.resolver)} on ${report.ResolutionDate}`;
  return textElement(
    "p",
    report.ResolutionNotes ? `${summary}: ${report.ResolutionNotes}` : summary,
    "flag-decision",
  );
}

function renderResolution(report, title) {
  const form = document.createElement("div");
  form.className = "flag-resolution";
  const notes = document.createElement("textarea");
  notes.value = report.ResolutionNotes || "";
  notes.maxLength = 2000;
  notes.rows = 2;
  notes.placeholder = "Admin notes: what you changed or why";
  notes.setAttribute("aria-label", "Admin notes");
  const base = `/api/admin/flag-reports/${report.id}`;
  const button = (text, onClick) => {
    const element = textElement("button", text, "account-button");
    element.type = "button";
    element.addEventListener("click", onClick);
    return element;
  };
  const resolve = (isSustained, verb) => act(
    () => sendJson(`${base}/resolve`, { is_sustained: isSustained, resolution_notes: notes.value }),
    `${verb} the flag on "${title}".`,
  );
  form.append(
    notes,
    button("Save notes", () => act(
      () => sendJson(`${base}/notes`, { resolution_notes: notes.value }),
      `Saved notes for "${title}".`,
    )),
    button("Sustain", () => resolve(true, "Sustained")),
    button("Dismiss", () => resolve(false, "Dismissed")),
    renderCombine(report, title, notes),
  );
  return form;
}

// Combining moves favorites and collection entries to the kept score and redirects links to it.
function renderCombine(report, title, notes) {
  const row = document.createElement("div");
  row.className = "flag-combine";
  const target = document.createElement("input");
  target.type = "text";
  target.inputMode = "numeric";
  target.placeholder = "Score # to keep";
  target.setAttribute("aria-label", `Score number to combine "${title}" into`);
  const combine = textElement("button", "Combine into score", "account-button");
  combine.type = "button";
  combine.addEventListener("click", () => {
    const value = String(target.value).trim();
    const replacementId = /^\d+$/.test(value) ? Number(value) : NaN;
    if (!Number.isSafeInteger(replacementId) || replacementId < 1) {
      return showError(new Error("Enter the number of the score to keep."));
    }
    if (replacementId === report.ResourceID) {
      return showError(new Error("Choose a different score to keep."));
    }
    const line = `Combined into score #${replacementId}.`;
    const draft = notes.value.trim();
    const combinedNotes = draft ? `${draft}\n${line}` : line;
    return act(async () => {
      await sendJson(
        `/api/moderation/resources/${report.ResourceID}/replace`, { replacement_id: replacementId }, "POST",
      );
      await sendJson(`/api/admin/flag-reports/${report.id}/notes`, {
        resolution_notes: combinedNotes.length <= 2000 ? combinedNotes : notes.value,
      });
    }, `Combined "${title}" into score #${replacementId}.`);
  });
  row.append(target, combine);
  return row;
}
