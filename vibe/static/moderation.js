const queueContainer = document.querySelector("#moderation-queue");
const flagFilter = document.querySelector("#moderation-flag-filter");
const moderationError = document.querySelector("#moderation-error");
const moderationStatus = document.querySelector("#moderation-status");
const moderationEmpty = document.querySelector("#moderation-empty");
const REPLACEABLE_STATUSES = ["unmoderated", "approved"];
let rejectionReasons = [];

flagFilter.addEventListener("change", loadQueue);
loadModeration();

async function loadModeration() {
  try {
    rejectionReasons = (await requestJson("/api/moderation/rejection-reasons")).reasons || [];
    await loadQueue();
  } catch (error) {
    showError(error);
  }
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The request failed.");
  return payload;
}

function sendJson(url, method, body) {
  return requestJson(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function loadQueue() {
  moderationError.hidden = true;
  const query = flagFilter.value ? `?flag=${encodeURIComponent(flagFilter.value)}` : "";
  try {
    const items = (await requestJson(`/api/moderation/queue${query}`)).items || [];
    queueContainer.replaceChildren(...items.map(renderItem));
    moderationEmpty.hidden = items.length > 0;
  } catch (error) {
    showError(error);
  }
}

async function moderate(action, message) {
  moderationError.hidden = true;
  try {
    await action();
    moderationStatus.textContent = message;
    await loadQueue();
  } catch (error) {
    showError(error);
  }
}

function showError(error) {
  moderationError.textContent = error instanceof Error ? error.message : "The request failed.";
  moderationError.hidden = false;
}

function formatIds(ids, prefix) {
  return (ids || []).map((id) => `${prefix} #${id}`).join(", ");
}

function describeFlag(flag) {
  switch (flag.code) {
    case "not_sheet_music":
      return `May not be sheet music: closest reference ${flag.reference_image} is ${flag.hamming_distance} bits away.`;
    case "near_duplicate":
      return `First page looks like ${formatIds(flag.resource_ids, "score")}.`;
    case "no_text":
      return "No text was recognized.";
    case "title_match":
      return `Title matches ${[formatIds(flag.resource_ids, "score"), formatIds(flag.work_ids, "work")].filter(Boolean).join(", ")}.`;
    default:
      return flag.code;
  }
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(text, onClick) {
  const element = textElement("button", text, "account-button");
  element.type = "button";
  element.addEventListener("click", onClick);
  return element;
}

function renderItem(item) {
  const resource = item.resource;
  const article = document.createElement("article");
  article.className = "moderation-item";
  const preview = document.createElement("a");
  preview.href = resource.detail_url;
  preview.className = "moderation-preview";
  if (resource.thumbnail_url) {
    const image = document.createElement("img");
    image.src = resource.thumbnail_url;
    image.alt = "";
    image.loading = "lazy";
    preview.append(image);
  } else {
    preview.textContent = "Open score";
  }
  const body = document.createElement("div");
  body.className = "moderation-body";
  body.append(
    textElement("h2", resource.title || resource.OriginalName || "Untitled"),
    textElement("p", `${resource.OriginalName || ""} · uploaded by ${item.uploader.Name || `user #${item.uploader.UserID}`}`, "muted-copy"),
  );
  if (item.flags.length) {
    const flags = document.createElement("ul");
    flags.className = "moderation-flags";
    for (const flag of item.flags) flags.append(textElement("li", describeFlag(flag)));
    body.append(flags);
  }
  body.append(
    renderApprove(item),
    renderReject(item),
    renderRelated(item),
    renderWork(item),
  );
  article.append(preview, body);
  return article;
}

function renderApprove(item) {
  const form = document.createElement("form");
  form.className = "moderation-action";
  const title = document.createElement("input");
  title.value = item.resource.title || "";
  title.maxLength = 255;
  title.required = true;
  title.setAttribute("aria-label", "Title");
  const submit = textElement("button", "Approve", "account-button");
  submit.type = "submit";
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    return moderate(
      () => sendJson(`/api/moderation/resources/${item.resource.id}/approve`, "POST", { DisplayName: title.value.trim() }),
      `Approved "${title.value.trim()}".`,
    );
  });
  form.append(title, submit);
  return form;
}

function renderReject(item) {
  const form = document.createElement("form");
  form.className = "moderation-action";
  const reason = document.createElement("select");
  reason.required = true;
  reason.setAttribute("aria-label", "Rejection reason");
  const placeholder = textElement("option", "Reject because…");
  placeholder.value = "";
  reason.append(placeholder);
  for (const row of rejectionReasons) {
    const option = textElement("option", row.DisplayMessage);
    option.value = row.Code;
    reason.append(option);
  }
  const notes = document.createElement("input");
  notes.placeholder = "Notes for the uploader";
  notes.maxLength = 2000;
  notes.setAttribute("aria-label", "Rejection notes");
  const submit = textElement("button", "Reject", "account-button");
  submit.type = "submit";
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    return moderate(
      () => sendJson(`/api/moderation/resources/${item.resource.id}/reject`, "POST", { reason: reason.value, notes: notes.value }),
      `Rejected "${item.resource.title || item.resource.OriginalName}".`,
    );
  });
  form.append(reason, notes, submit);
  return form;
}

function renderRelated(item) {
  const section = document.createElement("div");
  const related = item.related_resources.filter((row) => REPLACEABLE_STATUSES.includes(row.Status));
  if (!related.length) return section;
  section.className = "moderation-related";
  section.append(textElement("h3", "Similar scores"));
  for (const row of related) {
    const line = document.createElement("p");
    const link = textElement("a", `#${row.id} ${row.title || row.OriginalName}`);
    link.href = row.detail_url;
    line.append(
      link,
      button("This upload is a better copy", () => moderate(
        () => sendJson(`/api/moderation/resources/${row.id}/replace`, "POST", { replacement_id: item.resource.id }),
        `Score #${row.id} was replaced by #${item.resource.id}.`,
      )),
      button("Keep existing copy", () => moderate(
        () => sendJson(`/api/moderation/resources/${item.resource.id}/replace`, "POST", { replacement_id: row.id }),
        `Score #${item.resource.id} was replaced by #${row.id}.`,
      )),
    );
    section.append(line);
  }
  return section;
}

function renderWork(item) {
  const form = document.createElement("form");
  form.className = "moderation-action";
  const linkUrl = `/api/moderation/resources/${item.resource.id}/work`;
  const current = item.work ? `Work: ${item.work.Name}` : "Not linked to a work";
  form.append(textElement("span", current, "muted-copy"));
  const choice = document.createElement("select");
  choice.setAttribute("aria-label", "Work");
  const newOption = textElement("option", "New work named…");
  newOption.value = "";
  choice.append(newOption);
  for (const work of item.related_works) {
    const option = textElement("option", work.Name);
    option.value = String(work.id);
    choice.append(option);
  }
  const name = document.createElement("input");
  name.placeholder = "Work name";
  name.maxLength = 255;
  name.value = item.resource.title || "";
  name.setAttribute("aria-label", "New work name");
  const submit = textElement("button", "Link work", "account-button");
  submit.type = "submit";
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    return moderate(async () => {
      let workId = Number(choice.value);
      if (!workId) workId = (await sendJson("/api/works", "POST", { name: name.value.trim() })).work.id;
      await sendJson(linkUrl, "PUT", { work_id: workId });
    }, "Linked the score to a work.");
  });
  form.append(choice, name, submit);
  if (item.work) {
    form.append(button("Unlink", () => moderate(
      () => sendJson(linkUrl, "PUT", { work_id: null }), "Unlinked the score.",
    )));
  }
  return form;
}
