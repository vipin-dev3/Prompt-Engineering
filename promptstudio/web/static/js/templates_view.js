/**
 * Templates view: YAML catalog with single-pass escaped variable rendering.
 */

import { listTemplates, renderTemplate } from "./api.js?v=3";
import { renderPreviewSinglePassClient } from "./ui.js?v=3";

export function initTemplatesView({ health = {}, showBanner, applyToPlayground, switchToPlayground }) {
  const listEl = document.getElementById("tpl-catalog-list");
  const titleEl = document.getElementById("tpl-active-title");
  const varsBox = document.getElementById("tpl-vars-box");
  const preSys = document.getElementById("tpl-rendered-system");
  const preUser = document.getElementById("tpl-rendered-user");
  const btnLoadPg = document.getElementById("btn-tpl-load-playground");

  let templates = [];
  let activeTpl = null;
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
      btn.className = "ps-panel w-full text-left p-3.5 text-[13px] space-y-1.5 cursor-pointer transition";
      if (isSelected) {
        btn.style.borderColor = "var(--ps-accent)";
        btn.style.backgroundColor = "var(--ps-accent-subtle)";
      }

      const top = document.createElement("div");
      top.className = "flex items-center justify-between gap-2 font-semibold";
      const titleSpan = document.createElement("span");
      titleSpan.textContent = t.title;
      const badge = document.createElement("span");
      badge.className = "ps-badge";
      badge.textContent = t.framework;
      top.append(titleSpan, badge);

      const desc = document.createElement("p");
      desc.className = "text-[12px] text-[var(--ps-text-muted)] leading-snug";
      desc.textContent = t.description;

      btn.append(top, desc);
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
      const lbl = document.createElement("label");
      lbl.className = "ps-label ps-mono";
      lbl.htmlFor = `tpl-var-${v}`;
      lbl.textContent = `{{${v}}}`;

      const ta = document.createElement("textarea");
      ta.id = `tpl-var-${v}`;
      ta.rows = 2;
      ta.className = "ps-textarea";
      ta.value = varState[v];
      ta.addEventListener("input", () => {
        varState[v] = ta.value;
        updateRender();
      });

      wrap.append(lbl, ta);
      varsBox.appendChild(wrap);
    });

    updateRender();
  }

  async function updateRender() {
    if (!activeTpl) return;
    try {
      if (health.is_demo) {
        preSys.textContent = renderPreviewSinglePassClient(activeTpl.system_prompt, varState, true).rendered_user_prompt;
        preUser.textContent = renderPreviewSinglePassClient(activeTpl.user_prompt, varState, true).rendered_user_prompt;
        return;
      }
      const rendered = await renderTemplate({
        template_id: activeTpl.id,
        variables: varState,
        escape_delimiters: true,
      });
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
