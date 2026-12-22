/**
 * Templates view: YAML catalog with single-pass escaped variable rendering.
 */

import { listTemplates, renderTemplate } from "./api.js";

export function initTemplatesView({ showBanner, applyToPlayground, switchToPlayground }) {
  const listEl = document.getElementById("tpl-catalog-list");
  const titleEl = document.getElementById("tpl-active-title");
  const varsBox = document.getElementById("tpl-vars-box");
  const preSys = document.getElementById("tpl-rendered-system");
  const preUser = document.getElementById("tpl-rendered-user");
  const btnLoadPg = document.getElementById("btn-tpl-load-playground");

  let templates = [];
  let activeTpl = null;
  let currentRendered = null;
  const varState = {};

  async function refresh() {
    try {
      const data = await listTemplates();
      templates = data.templates || [];
      if (!activeTpl && templates.length > 0) {
        selectTemplate(templates[0]);
      } else {
        renderCatalog();
      }
    } catch (err) {
      showBanner(`Failed to load templates: ${err.message}`, "error");
    }
  }

  function renderCatalog() {
    listEl.replaceChildren();
    templates.forEach((t) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const isSelected = activeTpl && activeTpl.id === t.id;
      btn.className = `w-full text-left rounded-lg border p-3 text-xs space-y-1 transition ${
        isSelected
          ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/40"
          : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 hover:border-slate-400"
      }`;

      const top = document.createElement("div");
      top.className = "flex items-center justify-between font-bold";
      top.textContent = t.title;
      const badge = document.createElement("span");
      badge.className = "font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800";
      badge.textContent = t.framework;
      top.appendChild(badge);

      const desc = document.createElement("p");
      desc.className = "text-slate-600 dark:text-slate-400";
      desc.textContent = t.description;

      btn.appendChild(top);
      btn.appendChild(desc);
      btn.addEventListener("click", () => selectTemplate(t));
      listEl.appendChild(btn);
    });
  }

  function selectTemplate(tpl) {
    activeTpl = tpl;
    titleEl.textContent = `${tpl.title} (${tpl.category})`;
    renderCatalog();

    varsBox.replaceChildren();
    (tpl.variables || []).forEach((v) => {
      varState[v] = (tpl.example_variables && tpl.example_variables[v]) || "";
      const wrap = document.createElement("div");
      wrap.className = "space-y-1";
      const lbl = document.createElement("label");
      lbl.className = "block text-[11px] font-mono font-semibold";
      lbl.htmlFor = `tpl-var-${v}`;
      lbl.textContent = `{{${v}}}`;

      const ta = document.createElement("textarea");
      ta.id = `tpl-var-${v}`;
      ta.rows = 2;
      ta.className = "w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2 text-xs font-mono";
      ta.value = varState[v];
      ta.addEventListener("input", () => {
        varState[v] = ta.value;
        updateRender();
      });

      wrap.appendChild(lbl);
      wrap.appendChild(ta);
      varsBox.appendChild(wrap);
    });

    updateRender();
  }

  async function updateRender() {
    if (!activeTpl) return;
    try {
      const rendered = await renderTemplate({
        template_id: activeTpl.id,
        variables: varState,
        escape_delimiters: true,
      });
      currentRendered = rendered;
      preSys.textContent = rendered.rendered_system_prompt;
      preUser.textContent = rendered.rendered_user_prompt;
    } catch (err) {
      showBanner(`Template render error: ${err.message}`, "error");
    }
  }

  btnLoadPg.addEventListener("click", () => {
    if (!activeTpl) return;
    applyToPlayground({
      system_prompt: activeTpl.system_prompt,
      user_prompt: activeTpl.user_prompt,
    });
    switchToPlayground();
    showBanner(`Loaded template "${activeTpl.title}" into Playground.`, "info");
  });

  return { refresh };
}
