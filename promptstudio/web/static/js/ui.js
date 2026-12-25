/**
 * Shared pure-DOM UI helpers (diff highlighting, skeleton loaders, toasts).
 * Security invariant: uses textContent & createElement only (never innerHTML).
 */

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
