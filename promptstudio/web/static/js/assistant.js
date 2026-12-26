/**
 * Assistant view: static Structure Checks (findings only, no score)
 * + Prompt Optimizer reuse + "Run Both on Your Dataset" (never auto-accepted).
 */

import { checkStructure, listDatasets, requestRewrite, runAndCompare } from "./api.js?v=3";
import { renderComparison } from "./compare.js?v=3";
import {
  DEMO_DISABLED_MSG,
  appendDemoNotice,
  markDemoDisabled,
  renderHighlightedDiff,
  renderSkeletonRows,
} from "./ui.js?v=3";

export function initAssistant({ health, showBanner, getDraftPrompt, applyToPlayground }) {
  const txtSys = document.getElementById("asst-sys-prompt");
  const txtUser = document.getElementById("asst-user-prompt");
  const txtGoal = document.getElementById("asst-goal");
  const btnLoadDraft = document.getElementById("btn-asst-load-draft");
  const btnStructure = document.getElementById("btn-asst-check");
  const findingsBox = document.getElementById("asst-structure-findings");
  const structureNote = document.getElementById("asst-structure-note");

  const selProvider = document.getElementById("asst-sel-provider");
  const selModel = document.getElementById("asst-sel-model");
  const btnRewrite = document.getElementById("btn-asst-rewrite");

  const rewritePanel = document.getElementById("asst-rewrite-panel");
  const optMetaEl = document.getElementById("asst-optimizer-meta");
  const critiqueList = document.getElementById("asst-critique-list");
  const changesList = document.getElementById("asst-changes-list");
  const preDiff = document.getElementById("asst-diff-pre");
  const btnApplyRewrite = document.getElementById("btn-asst-apply");

  const selDataset = document.getElementById("asst-sel-dataset");
  const btnRunBoth = document.getElementById("btn-asst-run-both");
  const compareBox = document.getElementById("asst-compare-results");

  let latestRewrite = null;

  if (health.fake_provider_enabled) {
    const opt = document.createElement("option");
    opt.value = "fake";
    opt.textContent = "FakeProvider (Offline Test Only)";
    selProvider.appendChild(opt);
  }
  if (!health.has_gemini_key && health.fake_provider_enabled) {
    selProvider.value = "fake";
  }
  (health.configured_models || []).forEach((m) => {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    if (m === health.default_model) opt.selected = true;
    selModel.appendChild(opt);
  });

  function syncFromPlayground() {
    const draft = getDraftPrompt();
    txtSys.value = draft.system_prompt;
    txtUser.value = draft.user_prompt;
    if (!health.is_demo) runChecks();
  }

  btnLoadDraft.addEventListener("click", syncFromPlayground);
  btnStructure.addEventListener("click", runChecks);

  async function runChecks() {
    try {
      const data = await checkStructure({
        system_prompt: txtSys.value,
        user_prompt: txtUser.value,
      });
      findingsBox.replaceChildren();
      (data.findings || []).forEach((f) => {
        const row = document.createElement("div");
        row.className = "p-3 border-b border-[var(--ps-border)] last:border-b-0 space-y-1";

        const top = document.createElement("div");
        top.className = "flex items-center justify-between gap-2 text-[13px] font-semibold";

        const titleWrap = document.createElement("span");
        titleWrap.className = "flex items-center gap-2";
        const dot = document.createElement("span");
        dot.className = "inline-block w-2 h-2 rounded-full shrink-0";
        dot.style.backgroundColor =
          f.status === "present"
            ? "var(--ps-success)"
            : f.status === "missing"
              ? "var(--ps-warning)"
              : "var(--ps-text-faint)";
        const titleSpan = document.createElement("span");
        titleSpan.textContent = f.title;
        titleWrap.append(dot, titleSpan);

        const badge = document.createElement("span");
        badge.className =
          f.status === "present"
            ? "ps-badge ps-badge-success"
            : f.status === "missing"
              ? "ps-badge ps-badge-warn"
              : "ps-badge";
        badge.textContent = f.status;
        top.append(titleWrap, badge);

        const detail = document.createElement("p");
        detail.className = "text-[12px] text-[var(--ps-text-muted)] pl-4";
        detail.textContent = f.detail;

        row.append(top, detail);
        findingsBox.appendChild(row);
      });
      structureNote.textContent = data.note || "";
    } catch (err) {
      showBanner(`Structure check error: ${err.message}`, "error");
    }
  }

  btnRewrite.addEventListener("click", async () => {
    if (!txtUser.value.trim()) {
      showBanner("User prompt cannot be empty.", "warn");
      return;
    }
    btnRewrite.disabled = true;
    btnRewrite.textContent = "Critiquing…";
    try {
      const { rewrite } = await requestRewrite({
        provider: selProvider.value,
        model_id: selModel.value,
        system_prompt: txtSys.value,
        user_prompt: txtUser.value,
        goal: txtGoal.value,
      });
      latestRewrite = rewrite;
      rewritePanel.classList.remove("hidden");

      if (optMetaEl) {
        const tr = rewrite.token_report || {};
        const v = rewrite.verification || {};
        const pct = tr.token_change_pct != null ? `${tr.token_change_pct > 0 ? "+" : ""}${tr.token_change_pct}%` : "unknown";
        optMetaEl.textContent =
          `Optimizer Rewrite | Verification: ${v.passed ? "PASSED" : "FAILED"} | ` +
          `Tokens: ${tr.original_input_tokens ?? "unknown"} -> ${tr.rewritten_input_tokens ?? "unknown"} (${pct})`;
      }

      critiqueList.replaceChildren();
      (rewrite.critique || []).forEach((c) => {
        const li = document.createElement("li");
        li.textContent = c;
        critiqueList.appendChild(li);
      });

      changesList.replaceChildren();
      (rewrite.changes || []).forEach((ch) => {
        const li = document.createElement("li");
        li.textContent = `${ch.change} — ${ch.rationale}`;
        changesList.appendChild(li);
      });

      const diffs = [rewrite.system_diff, rewrite.user_diff].filter(Boolean).join("\n\n");
      renderHighlightedDiff(preDiff, diffs);
    } catch (err) {
      showBanner(`Model critique failed: ${err.message}`, "error");
    } finally {
      btnRewrite.disabled = false;
      btnRewrite.textContent = "Critique & Propose Rewrite";
    }
  });

  btnApplyRewrite.addEventListener("click", () => {
    if (!latestRewrite) return;
    applyToPlayground({
      system_prompt: latestRewrite.rewritten_system_prompt,
      user_prompt: latestRewrite.rewritten_user_prompt,
    });
    showBanner("Applied proposed rewrite to Playground draft (not saved until you save a version).", "info");
  });

  btnRunBoth.addEventListener("click", async () => {
    if (!latestRewrite || !selDataset.value) {
      showBanner("Generate a rewrite and select a dataset first.", "warn");
      return;
    }
    btnRunBoth.disabled = true;
    btnRunBoth.textContent = "Running Both…";
    renderSkeletonRows(compareBox, 4);
    try {
      const res = await runAndCompare({
        dataset_id: selDataset.value,
        repeats: 1,
        targets: [
          {
            label: "Original Prompt",
            system_prompt: txtSys.value,
            user_prompt: txtUser.value,
            provider: selProvider.value,
            model_id: selModel.value,
          },
          {
            label: "Proposed Rewrite",
            system_prompt: latestRewrite.rewritten_system_prompt,
            user_prompt: latestRewrite.rewritten_user_prompt,
            provider: selProvider.value,
            model_id: selModel.value,
          },
        ],
      });
      if (res.requires_confirmation) {
        showBanner(
          `Estimated cost $${res.estimate.estimated_max_cost_usd} exceeds limit $${res.estimate.max_cost_limit_usd}.`,
          "warn"
        );
        compareBox.replaceChildren();
        return;
      }
      renderComparison(compareBox, res.comparison);
    } catch (err) {
      showBanner(`Dataset comparison failed: ${err.message}`, "error");
    } finally {
      btnRunBoth.disabled = false;
      btnRunBoth.textContent = "Run Both on Your Dataset";
    }
  });

  async function refresh() {
    if (!txtUser.value.trim()) {
      syncFromPlayground();
    } else {
      runChecks();
    }
    selDataset.replaceChildren();
    try {
      const { datasets } = await listDatasets();
      (datasets || []).forEach((ds) => {
        const opt = document.createElement("option");
        opt.value = ds.id;
        opt.textContent = `${ds.name} (${ds.case_count} cases)`;
        selDataset.appendChild(opt);
      });
    } catch {
      // ignore
    }
  }

  if (health.is_demo) {
    markDemoDisabled(btnRewrite);
    markDemoDisabled(btnStructure);
    markDemoDisabled(btnRunBoth);
    structureNote.textContent = `Structure checks & rewrites disabled in public demo. ${DEMO_DISABLED_MSG}.`;
    appendDemoNotice(btnRewrite.parentElement, DEMO_DISABLED_MSG);
  }

  return { refresh };
}
