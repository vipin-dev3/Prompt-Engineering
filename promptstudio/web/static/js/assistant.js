/**
 * Assistant view: static Structure Checks (findings only, no score)
 * + Model-based critique & rewrite with diff + "Run Both on Your Dataset" (never auto-accepted).
 */

import { checkStructure, listDatasets, requestRewrite, runAndCompare } from "./api.js";
import { renderComparison } from "./compare.js";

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
    runChecks();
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
        const card = document.createElement("div");
        const color =
          f.status === "present"
            ? "border-emerald-300 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20"
            : f.status === "missing"
              ? "border-amber-300 dark:border-amber-800 bg-amber-50/40 dark:bg-amber-950/20"
              : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950";
        card.className = `rounded-lg border p-2.5 text-xs space-y-1 ${color}`;

        const top = document.createElement("div");
        top.className = "flex items-center justify-between font-bold";
        top.textContent = f.title;

        const badge = document.createElement("span");
        badge.className = "font-mono text-[10px] uppercase";
        badge.textContent = f.status;
        top.appendChild(badge);

        const detail = document.createElement("p");
        detail.className = "text-slate-600 dark:text-slate-300";
        detail.textContent = f.detail;

        card.appendChild(top);
        card.appendChild(detail);
        findingsBox.appendChild(card);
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
    btnRewrite.textContent = "Critiquing...";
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
      preDiff.textContent = diffs || "(No textual diff)";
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
    btnRunBoth.textContent = "Running Both...";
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

  return { refresh };
}
