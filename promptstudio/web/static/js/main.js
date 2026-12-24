/**
 * PromptStudio frontend bootstrap.
 */

import { fetchHealth } from "./api.js";
import { initAssistant } from "./assistant.js";
import { initCompare } from "./compare.js";
import { initDatasets } from "./datasets.js";
import { initEvals } from "./evals.js";
import { initInjectionLab } from "./injection.js";
import { initLabs } from "./labs.js";
import { initOptimizer } from "./optimizer.js";
import { initPlayground, loadRunHistory } from "./playground.js";
import { initTemplatesView } from "./templates_view.js";
import { initTheme } from "./theme.js";

function createBannerController() {
  const banner = document.getElementById("banner-status");
  const textEl = document.getElementById("banner-status-text");
  const dismissBtn = document.getElementById("btn-banner-dismiss");

  dismissBtn.addEventListener("click", () => {
    banner.classList.add("hidden");
  });

  return function showBanner(message, level = "info") {
    textEl.textContent = message;
    banner.classList.remove("hidden");
    const base = "rounded-xl border px-4 py-3 text-xs flex items-start justify-between gap-3 ";
    if (level === "error") {
      banner.className = base + "border-rose-300 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/60 text-rose-900 dark:text-rose-200";
    } else if (level === "warn") {
      banner.className = base + "border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60 text-amber-900 dark:text-amber-200";
    } else {
      banner.className = base + "border-indigo-300 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/60 text-indigo-900 dark:text-indigo-200";
    }
  };
}

function initNavigation(hooks) {
  const navButtons = document.querySelectorAll(".nav-tab");
  const views = {
    optimizer: document.getElementById("view-optimizer"),
    playground: document.getElementById("view-playground"),
    datasets: document.getElementById("view-datasets"),
    evals: document.getElementById("view-evals"),
    compare: document.getElementById("view-compare"),
    labs: document.getElementById("view-labs"),
    assistant: document.getElementById("view-assistant"),
    injection: document.getElementById("view-injection"),
    templates: document.getElementById("view-templates"),
    history: document.getElementById("view-history"),
  };

  function activateTab(target) {
    navButtons.forEach((b) => {
      const active = b.dataset.nav === target;
      b.setAttribute("aria-selected", String(active));
      b.setAttribute("tabindex", active ? "0" : "-1");
      b.className = active
        ? "nav-tab shrink-0 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 text-white"
        : "nav-tab shrink-0 px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800";
    });
    Object.entries(views).forEach(([key, section]) => {
      section.classList.toggle("hidden", key !== target);
    });
    if (target === "optimizer" && hooks.optimizer) hooks.optimizer.refreshHistory();
    if (target === "history") loadRunHistory();
    if (target === "datasets" && hooks.datasets) hooks.datasets.refresh();
    if (target === "evals" && hooks.evals) hooks.evals.refresh();
    if (target === "compare" && hooks.compare) hooks.compare.refresh();
    if (target === "labs" && hooks.labs) hooks.labs.refresh();
    if (target === "assistant" && hooks.assistant) hooks.assistant.refresh();
    if (target === "injection" && hooks.injection) hooks.injection.refresh();
    if (target === "templates" && hooks.templates) hooks.templates.refresh();
  }

  const tabsArr = Array.from(navButtons);
  tabsArr.forEach((btn, idx) => {
    btn.setAttribute("tabindex", btn.getAttribute("aria-selected") === "true" ? "0" : "-1");
    btn.addEventListener("click", () => activateTab(btn.dataset.nav));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabsArr.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabsArr.length) % tabsArr.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabsArr.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        tabsArr[nextIdx].focus();
        activateTab(tabsArr[nextIdx].dataset.nav);
      }
    });
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const banner = document.getElementById("banner-status");
      if (banner && !banner.classList.contains("hidden")) {
        banner.classList.add("hidden");
      }
    }
  });

  document.getElementById("btn-refresh-history").addEventListener("click", loadRunHistory);
  return activateTab;
}

document.addEventListener("DOMContentLoaded", async () => {
  initTheme(document.getElementById("btn-theme-toggle"));
  const showBanner = createBannerController();
  const hooks = {};
  const activateTab = initNavigation(hooks);

  try {
    const health = await fetchHealth();
    if (!health.has_gemini_key && !health.fake_provider_enabled) {
      showBanner(
        "GEMINI_API_KEY is not configured in promptstudio/.env. Real Gemini runs will fail until a key is added. Never use fake data — configure your key in .env and restart.",
        "warn"
      );
    } else if (health.fake_provider_enabled && !health.has_gemini_key) {
      showBanner(
        "Running with FakeProvider enabled (PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true). Outputs, token counts, and latencies below are test fixtures, not real Gemini responses.",
        "warn"
      );
    }

    const pg = initPlayground({ health, showBanner });
    hooks.optimizer = initOptimizer({
      health,
      showBanner,
      applyToPlayground: pg.setDraftPrompt,
      switchToPlayground: () => activateTab("playground"),
    });
    hooks.datasets = initDatasets({
      showBanner,
      onDatasetsChanged: () => hooks.evals && hooks.evals.refresh(),
    });
    hooks.evals = initEvals({
      health,
      showBanner,
      getDraftPrompt: pg.getDraftPrompt,
    });
    hooks.compare = initCompare({ health, showBanner });
    hooks.labs = initLabs({ health, showBanner });
    hooks.assistant = initAssistant({
      health,
      showBanner,
      getDraftPrompt: pg.getDraftPrompt,
      applyToPlayground: pg.setDraftPrompt,
    });
    hooks.injection = initInjectionLab({
      health,
      showBanner,
      getDraftPrompt: pg.getDraftPrompt,
    });
    hooks.templates = initTemplatesView({
      showBanner,
      applyToPlayground: pg.setDraftPrompt,
      switchToPlayground: () => activateTab("playground"),
    });
  } catch (err) {
    showBanner(`Failed to initialize PromptStudio: ${err.message}`, "error");
  }
});
