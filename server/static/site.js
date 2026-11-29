const accountControls = document.querySelector("#account-controls");
const STATUS_LABELS = { unmoderated: "Unmoderated", rejected: "Rejected", replaced: "Replaced" };
const MODERATOR_TYPES = ["moderator", "admin"];

function createWorkCard(work, metadataFields = Object.keys(work.metadata || {})) {
  // Rejected and replaced scores can't be opened, so their cards are not links.
  const openable = !["rejected", "replaced"].includes(work.Status);
  const link = document.createElement(openable ? "a" : "div");
  link.className = "search-result-card";
  if (openable) link.href = work.detail_url;
  if (work.thumbnail_url) {
    const image = document.createElement("img");
    image.src = work.thumbnail_url;
    image.srcset = work.thumbnail_srcset || "";
    image.sizes = "(max-width: 600px) 45vw, (max-width: 900px) 30vw, 300px";
    image.alt = "";
    image.loading = "lazy";
    image.width = 232;
    image.height = 300;
    link.append(image);
  } else {
    const placeholder = document.createElement("span");
    placeholder.className = "search-result-placeholder";
    placeholder.setAttribute("aria-hidden", "true");
    placeholder.textContent = "♫";
    link.append(placeholder);
  }
  const title = document.createElement("strong");
  title.className = "search-result-title";
  title.textContent = work.title || work.OriginalName || "Untitled";
  link.append(title);
  const summary = [];
  for (const fieldName of metadataFields) {
    const value = work.metadata?.[fieldName]?.trim();
    if (value) summary.push(`${fieldName}: ${value}`);
    if (summary.length === 2) break;
  }
  if (summary.length) {
    const metadata = document.createElement("span");
    metadata.className = "search-result-metadata";
    metadata.textContent = summary.join(" · ");
    link.append(metadata);
  }
  const originalName = document.createElement("span");
  originalName.className = "search-result-original";
  originalName.textContent = work.OriginalName || "";
  link.append(originalName);
  if (STATUS_LABELS[work.Status]) {
    const tag = document.createElement("span");
    tag.className = `status-tag status-${work.Status}`;
    tag.textContent = STATUS_LABELS[work.Status];
    link.append(tag);
  }
  if (work.status_message) {
    const message = document.createElement("span");
    message.className = "search-result-status";
    message.textContent = work.status_message;
    link.append(message);
  }
  return link;
}

if (accountControls) {
  fetch("/api/session")
    .then((response) => response.json())
    .then(renderAccountControls)
    .catch(() => renderAccountControls({ logged_in: false }));
}

function renderAccountControls(session) {
  accountControls.replaceChildren();
  if (session.logged_in && session.user) {
    const profileLink = document.createElement("a");
    profileLink.className = "account-name";
    profileLink.href = "/profile";
    profileLink.textContent = session.user.Name;
    const logoutButton = document.createElement("button");
    logoutButton.className = "account-button";
    logoutButton.type = "button";
    logoutButton.textContent = "Log out";
    logoutButton.addEventListener("click", async () => {
      await fetch("/api/logout", { method: "POST" });
      window.location.reload();
    });
    accountControls.append(profileLink);
    if (MODERATOR_TYPES.includes(session.user.UserType)) {
      const moderationLink = document.createElement("a");
      moderationLink.className = "account-name";
      moderationLink.href = "/moderation";
      moderationLink.textContent = "Moderation";
      accountControls.append(moderationLink);
    }
    if (session.user.UserType === "admin") {
      const flagsLink = document.createElement("a");
      flagsLink.className = "account-name";
      flagsLink.href = "/admin/flags";
      flagsLink.textContent = "Flags";
      accountControls.append(flagsLink);
    }
    accountControls.append(logoutButton);
  } else {
    accountControls.append(createLoginForm());
  }
}

function createLoginForm() {
  const form = document.createElement("form");
  form.className = "login-form";
  const email = document.createElement("input");
  email.type = "email";
  email.name = "email";
  email.required = true;
  email.placeholder = "Email";
  email.autocomplete = "email";
  email.setAttribute("aria-label", "Email");
  const loginButton = document.createElement("button");
  loginButton.className = "account-button";
  loginButton.type = "submit";
  loginButton.textContent = "Log in";
  const error = document.createElement("span");
  error.className = "login-error";
  error.setAttribute("role", "alert");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.textContent = "";
    loginButton.disabled = true;
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.value }),
      });
      if (response.ok) {
        window.location.reload();
        return;
      }
      const payload = await response.json().catch(() => ({}));
      error.textContent = payload.error || "Login failed.";
    } catch {
      error.textContent = "Login failed.";
    } finally {
      loginButton.disabled = false;
    }
  });
  form.append(email, loginButton, error);
  return form;
}
