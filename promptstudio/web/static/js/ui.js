/**
 * Shared pure-DOM UI helpers (diff highlighting, skeleton loaders, toasts, demo-mode helpers).
 * Security invariant: uses textContent & createElement only (never innerHTML).
 */

export const DEMO_DISABLED_MSG = "Run locally to try this with your own key";

export function formatIsoDate(iso) {
  if (!iso) return "unknown date";
  const str = String(iso);
  return str.length >= 10 ? str.slice(0, 10) : str;
}

export function createRecordedBadge(createdAt, modelId) {
  const badge = document.createElement("span");
  badge.className = "ps-badge ps-badge-accent";
  const datePart = formatIsoDate(createdAt);
  const modelPart = modelId || "unknown model";
  badge.textContent = `Recorded run · ${datePart} · ${modelPart}`;
  return badge;
}

export function markDemoDisabled(el) {
  if (!el) return;
  el.disabled = true;
  el.title = DEMO_DISABLED_MSG;
  el.setAttribute("aria-description", DEMO_DISABLED_MSG);
}

export function appendDemoNotice(container, text = DEMO_DISABLED_MSG) {
  if (!container) return;
  if (container.querySelector(".ps-demo-hint")) return;
  const note = document.createElement("span");
  note.className = "ps-demo-hint text-[12px] ps-mono text-[var(--ps-warning)]";
  note.textContent = text;
  container.appendChild(note);
}

export function renderPreviewSinglePassClient(template, variables = {}, escapeDelimiters = true) {
  const raw = template || "";
  const varRe = /\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g;
  const detected = [];
  const seen = new Set();
  for (const match of raw.matchAll(varRe)) {
    const name = match[1];
    if (!seen.has(name)) {
      seen.add(name);
      detected.push(name);
    }
  }
  const rendered = raw.replace(varRe, (full, name) => {
    if (!(name in variables)) return full;
    let val = String(variables[name] ?? "");
    if (escapeDelimiters) {
      val = val.replace(/<\/\s*([a-zA-Z0-9_-]+)\s*>/gi, "&lt;/$1&gt;");
    }
    return val;
  });
  return { detected_variables: detected, rendered_user_prompt: rendered };
}

export function renderHighlightedDiff(container, diffText) {
  if (!container) return;
  container.replaceChildren();
  const raw = (diffText || "").trimEnd();
  if (!raw) {
    const empty = document.createElement("div");
    empty.className = "ps-diff-line";
    empty.style.color = "var(--ps-text-muted)";
    empty.textContent = "(No textual differences)";
    container.appendChild(empty);
    return;
  }

  for (const line of raw.split(/\r?\n/)) {
    const div = document.createElement("div");
    if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("@@")) {
      div.className = "ps-diff-line ps-diff-hdr";
    } else if (line.startsWith("+")) {
      div.className = "ps-diff-line ps-diff-add";
    } else if (line.startsWith("-")) {
      div.className = "ps-diff-line ps-diff-del";
    } else {
      div.className = "ps-diff-line";
    }
    div.textContent = line || " ";
    container.appendChild(div);
  }
}

export function renderSkeletonRows(container, count = 3) {
  if (!container) return;
  container.replaceChildren();
  const wrap = document.createElement("div");
  wrap.className = "space-y-3 p-2";
  for (let i = 0; i < count; i++) {
    const bar = document.createElement("div");
    bar.className = "ps-skeleton";
    bar.style.width = i === count - 1 ? "68%" : "100%";
    wrap.appendChild(bar);
  }
  container.appendChild(wrap);
}

export function showToast(message, level = "info") {
  const stack = document.getElementById("ps-toast-stack");
  if (!stack) return;

  const toast = document.createElement("div");
  toast.className = "ps-toast";
  toast.setAttribute("role", level === "error" ? "alert" : "status");

  const text = document.createElement("span");
  text.textContent = message;

  const close = document.createElement("button");
  close.type = "button";
  close.className = "ps-icon-btn";
  close.setAttribute("aria-label", "Dismiss notification");
  close.textContent = "×";
  close.addEventListener("click", () => toast.remove());

  toast.appendChild(text);
  toast.appendChild(close);
  stack.appendChild(toast);

  window.setTimeout(() => {
    if (toast.isConnected) toast.remove();
  }, 4200);
}

export function initCodeWrapToggles() {
  document.querySelectorAll("[data-wrap-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-wrap-target");
      const target = targetId ? document.getElementById(targetId) : null;
      if (!target) return;
      const nowrap = target.classList.toggle("is-nowrap");
      btn.setAttribute("aria-pressed", String(!nowrap));
      btn.textContent = nowrap ? "Scroll" : "Wrap";
    });
  });
}
