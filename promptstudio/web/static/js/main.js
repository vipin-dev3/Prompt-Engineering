/**
 * PromptStudio frontend bootstrap: sidebar, mobile drawer, Ctrl/Cmd+K palette, and views.
 */

import { fetchHealth } from "./api.js?v=3";
import { initOptimizer } from "./optimizer.js?v=3";
import { initTheme, toggleTheme } from "./theme.js?v=3";
import { initCodeWrapToggles, showToast } from "./ui.js?v=3";

function createBannerController() {
  const banner = document.getElementById("banner-status");
  const textEl = document.getElementById("banner-status-text");
  const dismissBtn = document.getElementById("btn-banner-dismiss");

  dismissBtn.addEventListener("click", () => {
    banner.classList.add("hidden");
  });

  return function showBanner(message, level = "info") {
    if (level === "info") {
      showToast(message, "info");
      return;
    }
    textEl.textContent = message;
    banner.classList.remove("hidden");
    banner.className =
      level === "error"
        ? "ps-alert ps-alert-error flex items-start justify-between gap-4"
        : "ps-alert ps-alert-warn flex items-start justify-between gap-4";
  };
}

function initSidebarAndDrawer() {
  const sidebar = document.getElementById("app-sidebar");
  const btnCollapse = document.getElementById("btn-sidebar-toggle");
  const btnDrawer = document.getElementById("btn-mobile-drawer");
  const btnDrawerClose = document.getElementById("btn-drawer-close");
  const btnMobileMore = document.getElementById("btn-mobile-more");
  const backdrop = document.getElementById("mobile-drawer-backdrop");

  const collapsedSaved = localStorage.getItem("promptstudio_sidebar_collapsed") === "true";
  if (collapsedSaved) {
    sidebar.classList.add("is-collapsed");
    btnCollapse.setAttribute("aria-expanded", "false");
  }

  function toggleCollapse() {
    const collapsed = sidebar.classList.toggle("is-collapsed");
    localStorage.setItem("promptstudio_sidebar_collapsed", String(collapsed));
    btnCollapse.setAttribute("aria-expanded", String(!collapsed));
  }

  function openDrawer() {
    sidebar.classList.add("is-drawer-open");
    backdrop.classList.add("is-open");
    btnDrawer.setAttribute("aria-expanded", "true");
    if (btnMobileMore) btnMobileMore.setAttribute("aria-expanded", "true");
  }

  function closeDrawer() {
    sidebar.classList.remove("is-drawer-open");
    backdrop.classList.remove("is-open");
    btnDrawer.setAttribute("aria-expanded", "false");
    if (btnMobileMore) btnMobileMore.setAttribute("aria-expanded", "false");
  }

  btnCollapse.addEventListener("click", toggleCollapse);
  btnDrawer.addEventListener("click", () => {
    if (sidebar.classList.contains("is-drawer-open")) closeDrawer();
    else openDrawer();
  });
  if (btnDrawerClose) btnDrawerClose.addEventListener("click", closeDrawer);
  if (btnMobileMore) {
    btnMobileMore.addEventListener("click", () => {
      if (sidebar.classList.contains("is-drawer-open")) closeDrawer();
      else openDrawer();
    });
  }
  backdrop.addEventListener("click", closeDrawer);

  return { toggleCollapse, closeDrawer };
}

function initMobileKeyboardGuard() {
  const isField = (el) => el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT");
  document.addEventListener("focusin", (e) => {
    if (window.innerWidth < 768 && isField(e.target)) {
      document.body.classList.add("ps-keyboard-open");
    }
  });
  document.addEventListener("focusout", () => {
    window.setTimeout(() => {
      if (!isField(document.activeElement)) {
        document.body.classList.remove("ps-keyboard-open");
      }
    }, 60);
  });
}

function initNavigation(hooks, { closeDrawer }) {
  const navButtons = document.querySelectorAll(".nav-tab");
  const mobileTabButtons = document.querySelectorAll("[data-mobile-nav]");
  const mainContent = document.getElementById("main-content");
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
    about: document.getElementById("view-about"),
  };

  function activateTab(target) {
    if (!views[target]) return;
    navButtons.forEach((b) => {
      const active = b.dataset.nav === target;
      b.setAttribute("aria-selected", String(active));
      b.setAttribute("tabindex", active ? "0" : "-1");
    });
    mobileTabButtons.forEach((b) => {
      const active = b.dataset.mobileNav === target;
      b.classList.toggle("is-active", active);
      if (active) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    Object.entries(views).forEach(([key, section]) => {
      section.classList.toggle("hidden", key !== target);
    });
    mainContent.classList.toggle("is-narrow", target === "optimizer" || target === "history" || target === "about");
    closeDrawer();

    if (target === "optimizer") {
      hooks.ensure("optimizer").then((mod) => mod && mod.refreshHistory());
    } else if (target === "history") {
      hooks.loadHistory();
    } else if (target !== "about") {
      hooks.ensure(target).then((mod) => mod && mod.refresh && mod.refresh());
    }
  }

  mobileTabButtons.forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.mobileNav));
  });

  const tabsArr = Array.from(navButtons);
  tabsArr.forEach((btn, idx) => {
    btn.setAttribute("tabindex", btn.getAttribute("aria-selected") === "true" ? "0" : "-1");
    btn.addEventListener("click", () => activateTab(btn.dataset.nav));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") nextIdx = (idx + 1) % tabsArr.length;
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") nextIdx = (idx - 1 + tabsArr.length) % tabsArr.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabsArr.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        tabsArr[nextIdx].focus();
        activateTab(tabsArr[nextIdx].dataset.nav);
      }
    });
  });

  document.getElementById("btn-refresh-history").addEventListener("click", () => hooks.loadHistory());
  return activateTab;
}

function initCommandPalette({ activateTab, toggleSidebar, themeBtn }) {
  const dialog = document.getElementById("cmd-palette-dialog");
  const input = document.getElementById("cmd-palette-input");
  const listEl = document.getElementById("cmd-palette-list");
  const btnOpenDesktop = document.getElementById("btn-cmd-palette");
  const btnOpenMobile = document.getElementById("btn-mobile-cmd");
  const btnClose = document.getElementById("btn-cmd-close");

  const commands = [
    { id: "nav-optimizer", label: "Optimize — Prompt Optimizer", group: "Author", action: () => activateTab("optimizer") },
    { id: "nav-playground", label: "Playground — Run & Version Prompts", group: "Author", action: () => activateTab("playground") },
    { id: "nav-templates", label: "Templates — YAML Blueprints", group: "Author", action: () => activateTab("templates") },
    { id: "nav-assistant", label: "Assistant — Structure Checks & Rewrite", group: "Author", action: () => activateTab("assistant") },
    { id: "nav-datasets", label: "Datasets — Test Cases & CSV/JSONL", group: "Measure", action: () => activateTab("datasets") },
    { id: "nav-evals", label: "Evaluations — Run Grader Suites", group: "Measure", action: () => activateTab("evals") },
    { id: "nav-compare", label: "Compare — Version & Model Matrix", group: "Measure", action: () => activateTab("compare") },
    { id: "nav-labs", label: "Technique Labs — Few-Shot, CoT & Chains", group: "Experiment", action: () => activateTab("labs") },
    { id: "nav-injection", label: "Injection Lab — Adversarial Attack Suite", group: "Security", action: () => activateTab("injection") },
    { id: "nav-history", label: "Run History — Past Playground Runs", group: "Measure", action: () => activateTab("history") },
    { id: "nav-about", label: "About — Architecture & Portfolio Notes", group: "Project", action: () => activateTab("about") },
    { id: "act-theme", label: "Toggle Light / Dark Theme", group: "Preferences", action: () => toggleTheme(themeBtn) },
    { id: "act-sidebar", label: "Toggle Collapsible Sidebar", group: "Preferences", action: () => toggleSidebar() },
  ];

  let filtered = commands.slice();
  let focusIdx = 0;

  function render() {
    listEl.replaceChildren();
    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "px-3 py-4 text-center text-[13px] text-[var(--ps-text-muted)]";
      empty.textContent = "No matching commands.";
      listEl.appendChild(empty);
      return;
    }
    filtered.forEach((cmd, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `ps-cmd-item ${idx === focusIdx ? "is-focused" : ""}`;
      const lbl = document.createElement("span");
      lbl.textContent = cmd.label;
      const grp = document.createElement("span");
      grp.className = "ps-kbd";
      grp.textContent = cmd.group;
      btn.appendChild(lbl);
      btn.appendChild(grp);
      btn.addEventListener("click", () => {
        close();
        cmd.action();
      });
      listEl.appendChild(btn);
    });
  }

  function open() {
    dialog.classList.remove("hidden");
    input.value = "";
    filtered = commands.slice();
    focusIdx = 0;
    render();
    input.focus();
  }

  function close() {
    dialog.classList.add("hidden");
  }

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    filtered = commands.filter((c) => c.label.toLowerCase().includes(q) || c.group.toLowerCase().includes(q));
    focusIdx = 0;
    render();
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (filtered.length) focusIdx = (focusIdx + 1) % filtered.length;
      render();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (filtered.length) focusIdx = (focusIdx - 1 + filtered.length) % filtered.length;
      render();
    } else if (e.key === "Enter" && filtered[focusIdx]) {
      e.preventDefault();
      const target = filtered[focusIdx];
      close();
      target.action();
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  });

  btnOpenDesktop.addEventListener("click", open);
  btnOpenMobile.addEventListener("click", open);
  btnClose.addEventListener("click", close);
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) close();
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (dialog.classList.contains("hidden")) open();
      else close();
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  const themeBtn = document.getElementById("btn-theme-toggle");
  initTheme(themeBtn);
  initCodeWrapToggles();
  initMobileKeyboardGuard();
  const showBanner = createBannerController();
  const { toggleCollapse, closeDrawer } = initSidebarAndDrawer();
  const hooks = {};
  const activateTab = initNavigation(hooks, { closeDrawer });
  initCommandPalette({ activateTab, toggleSidebar: toggleCollapse, themeBtn });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeDrawer();
      const banner = document.getElementById("banner-status");
      if (banner && !banner.classList.contains("hidden")) banner.classList.add("hidden");
    }
  });

  try {
    const health = await fetchHealth();
    const providerBadge = document.getElementById("provider-mode-badge");
    if (providerBadge) {
      if (health.is_demo) {
        providerBadge.textContent = "PUBLIC DEMO";
        providerBadge.className = "ps-badge ps-badge-accent";
      } else if (health.fake_provider_enabled && !health.has_gemini_key) {
        providerBadge.textContent = "FAKE PROVIDER";
        providerBadge.className = "ps-badge ps-badge-warn";
      } else if (!health.has_gemini_key) {
        providerBadge.textContent = "NO API KEY";
        providerBadge.className = "ps-badge ps-badge-error";
      } else {
        providerBadge.textContent = "GEMINI LIVE";
        providerBadge.className = "ps-badge ps-badge-success";
      }
    }
    if (health.is_demo) {
      showBanner(
        "Public portfolio demo (read-only): browsing recorded runs from demo_data/. Run locally to try this with your own key.",
        "warn"
      );
    } else if (!health.has_gemini_key && !health.fake_provider_enabled) {
      showBanner(
        "GEMINI_API_KEY is not configured in promptstudio/.env. Real Gemini runs will fail until a key is added.",
        "warn"
      );
    } else if (health.fake_provider_enabled && !health.has_gemini_key) {
      showBanner(
        "Running with FakeProvider enabled (PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true). Outputs, token counts, and latencies are test fixtures.",
        "warn"
      );
    }

    const loaders = {};
    const instances = {};

    function readDraftFromDom() {
      const sys = document.getElementById("txt-system-prompt");
      const usr = document.getElementById("txt-user-prompt");
      return {
        system_prompt: sys ? sys.value : "",
        user_prompt: usr ? usr.value : "",
      };
    }

    function applyToPlayground(vals) {
      ensure("playground").then((pg) => pg && pg.setDraftPrompt(vals));
    }

    function ensure(name) {
      if (instances[name]) return Promise.resolve(instances[name]);
      if (loaders[name]) return loaders[name];
      const map = {
        playground: async () => {
          const mod = await import("./playground.js?v=3");
          instances.playground = mod.initPlayground({ health, showBanner });
          instances._playgroundMod = mod;
          return instances.playground;
        },
        datasets: async () => {
          const mod = await import("./datasets.js?v=3");
          instances.datasets = mod.initDatasets({
            health,
            showBanner,
            onDatasetsChanged: () => instances.evals && instances.evals.refresh(),
          });
          return instances.datasets;
        },
        evals: async () => {
          const mod = await import("./evals.js?v=3");
          instances.evals = mod.initEvals({
            health,
            showBanner,
            getDraftPrompt: readDraftFromDom,
          });
          return instances.evals;
        },
        compare: async () => {
          const mod = await import("./compare.js?v=3");
          instances.compare = mod.initCompare({ health, showBanner });
          return instances.compare;
        },
        labs: async () => {
          const mod = await import("./labs.js?v=3");
          instances.labs = mod.initLabs({ health, showBanner });
          return instances.labs;
        },
        assistant: async () => {
          const mod = await import("./assistant.js?v=3");
          instances.assistant = mod.initAssistant({
            health,
            showBanner,
            getDraftPrompt: readDraftFromDom,
            applyToPlayground,
          });
          return instances.assistant;
        },
        injection: async () => {
          const mod = await import("./injection.js?v=3");
          instances.injection = mod.initInjectionLab({
            health,
            showBanner,
            getDraftPrompt: readDraftFromDom,
          });
          return instances.injection;
        },
        templates: async () => {
          const mod = await import("./templates_view.js?v=3");
          instances.templates = mod.initTemplatesView({
            health,
            showBanner,
            applyToPlayground,
            switchToPlayground: () => activateTab("playground"),
          });
          return instances.templates;
        },
      };
      if (!map[name]) return Promise.resolve(null);
      loaders[name] = map[name]();
      return loaders[name];
    }

    hooks.ensure = ensure;
    hooks.loadHistory = async () => {
      await ensure("playground");
      const pgMod = instances._playgroundMod;
      if (pgMod) {
        pgMod.loadRunHistory({
          isDemo: Boolean(health.is_demo),
          openInPlayground: (systemPrompt, userPrompt) => {
            applyToPlayground({ system_prompt: systemPrompt, user_prompt: userPrompt });
            activateTab("playground");
          },
        });
      }
    };

    instances.optimizer = initOptimizer({
      health,
      showBanner,
      applyToPlayground,
      switchToPlayground: () => activateTab("playground"),
    });
    const initialTab = window.location.pathname === "/about" ? "about" : "optimizer";
    activateTab(initialTab);
  } catch (err) {
    showBanner(`Failed to initialize PromptStudio: ${err.message}`, "error");
  }
});
