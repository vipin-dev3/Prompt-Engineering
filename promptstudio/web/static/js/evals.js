/**
 * Evaluations view: run evals against saved prompt versions or playground draft,
 * handle cost-limit confirmations, and inspect every raw output & grader reason.
 */

import { getEvalRun, listDatasets, listEvalRuns, listPrompts, getPrompt, runEvaluation } from "./api.js";

export function initEvals({ health, showBanner, getDraftPrompt }) {
  const selPromptSource = document.getElementById("eval-sel-prompt");
  const selDataset = document.getElementById("eval-sel-dataset");
  const selProvider = document.getElementById("eval-sel-provider");
  const selModel = document.getElementById("eval-sel-model");
  const inpRepeats = document.getElementById("eval-inp-repeats");
  const btnRunEval = document.getElementById("btn-run-eval");

  const confirmBox = document.getElementById("eval-confirm-box");
  const confirmMsg = document.getElementById("eval-confirm-msg");
  const btnConfirmYes = document.getElementById("btn-eval-confirm-yes");
  const btnConfirmNo = document.getElementById("btn-eval-confirm-no");

  const runsListEl = document.getElementById("eval-runs-list");
  const detailEl = document.getElementById("eval-run-detail");

  let pendingPayload = null;

  if (health.fake_provider_enabled) {
    const fakeOpt = document.createElement("option");
    fakeOpt.value = "fake";
    fakeOpt.textContent = "FakeProvider (Offline Test Only)";
    selProvider.appendChild(fakeOpt);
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

  async function refreshSelectors() {
    // Load prompt versions
    selPromptSource.replaceChildren();
    const draftOpt = document.createElement("option");
    draftOpt.value = "__draft__";
    draftOpt.textContent = "Current Playground Draft";
    selPromptSource.appendChild(draftOpt);

    try {
      const pData = await listPrompts();
      for (const p of pData.prompts || []) {
        const full = await getPrompt(p.id);
        for (const v of full.prompt.versions || []) {
          const opt = document.createElement("option");
          opt.value = v.id;
          opt.textContent = `${p.name} — v${v.version_number} (${v.model_id})`;
          selPromptSource.appendChild(opt);
        }
      }
    } catch {
      // Ignore if prompts empty
    }

    // Load datasets
    selDataset.replaceChildren();
    try {
      const dData = await listDatasets();
      for (const ds of dData.datasets || []) {
        const opt = document.createElement("option");
        opt.value = ds.id;
        opt.textContent = `${ds.name} (${ds.case_count} cases)`;
        selDataset.appendChild(opt);
      }
    } catch (err) {
      showBanner(`Failed to load datasets: ${err.message}`, "error");
    }
  }

  async function executeEvalRequest(payload) {
    btnRunEval.disabled = true;
    btnRunEval.textContent = "Running Eval...";
    confirmBox.classList.add("hidden");

    try {
      const res = await runEvaluation(payload);
      if (res.requires_confirmation) {
        pendingPayload = { ...payload, confirm_over_limit: true };
        const est = res.estimate;
        confirmMsg.textContent =
          `Estimated worst-case cost $${est.estimated_max_cost_usd.toFixed(4)} (${est.total_calls} calls, ` +
          `${est.measured_input_tokens} input tokens) exceeds configured limit $${est.max_cost_limit_usd.toFixed(2)}. Proceed?`;
        confirmBox.classList.remove("hidden");
        return;
      }
      pendingPayload = null;
      await refreshRuns();
      if (res.run) {
        renderRunDetail(res.run);
      }
    } catch (err) {
      showBanner(`Evaluation failed: ${err.message}`, "error");
    } finally {
      btnRunEval.disabled = false;
      btnRunEval.textContent = "Run Evaluation";
    }
  }

  btnRunEval.addEventListener("click", () => {
    const datasetId = selDataset.value;
    if (!datasetId) {
      showBanner("Select a dataset first.", "warn");
      return;
    }
    const sourceVal = selPromptSource.value;
    const repeats = Math.max(1, Math.min(20, Number.parseInt(inpRepeats.value || "1", 10) || 1));

    const payload = {
      dataset_id: datasetId,
      provider: selProvider.value,
      model_id: selModel.value,
      repeats,
      confirm_over_limit: false,
    };
    if (sourceVal === "__draft__") {
      const draft = getDraftPrompt();
      if (!draft.user_prompt.trim()) {
        showBanner("Playground draft user prompt is empty.", "warn");
        return;
      }
      payload.system_prompt = draft.system_prompt;
      payload.user_prompt = draft.user_prompt;
    } else {
      payload.prompt_version_id = sourceVal;
    }
    executeEvalRequest(payload);
  });

  btnConfirmYes.addEventListener("click", () => {
    if (pendingPayload) executeEvalRequest(pendingPayload);
  });
  btnConfirmNo.addEventListener("click", () => {
    pendingPayload = null;
    confirmBox.classList.add("hidden");
  });

  async function refreshRuns() {
    runsListEl.replaceChildren();
    try {
      const data = await listEvalRuns(25);
      const runs = data.runs || [];
      if (runs.length === 0) {
        const empty = document.createElement("p");
        empty.className = "text-xs text-slate-500 py-3 text-center";
        empty.textContent = "No evaluation runs yet.";
        runsListEl.appendChild(empty);
        return;
      }
      runs.forEach((r) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "w-full text-left rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs hover:border-indigo-500 space-y-1";
        const s = r.summary || {};
        const passPct = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "—";
        const fakeTag = s.is_fake ? " [FAKE]" : "";

        const top = document.createElement("div");
        top.className = "flex items-center justify-between font-bold";
        top.textContent = `${r.prompt_name} -> ${r.dataset_name || r.dataset_id}${fakeTag}`;

        const sub = document.createElement("div");
        sub.className = "font-mono text-[11px] text-slate-500";
        const cost = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(5)}` : "unknown";
        sub.textContent = `Pass: ${passPct} · Model: ${r.model_id} · Repeats: ${r.repeats} · Cost: ${cost}`;

        btn.appendChild(top);
        btn.appendChild(sub);
        btn.addEventListener("click", async () => {
          try {
            const full = await getEvalRun(r.id);
            renderRunDetail(full.run);
          } catch (err) {
            showBanner(`Failed to load run details: ${err.message}`, "error");
          }
        });
        runsListEl.appendChild(btn);
      });
    } catch (err) {
      runsListEl.textContent = err.message;
    }
  }

  function renderRunDetail(run) {
    detailEl.replaceChildren();
    const s = run.summary || {};

    const header = document.createElement("div");
    header.className = "border-b border-slate-200 dark:border-slate-800 pb-3 space-y-1";

    const title = document.createElement("h3");
    title.className = "text-sm font-bold";
    title.textContent = `${run.prompt_name} on ${run.dataset_name || run.dataset_id} (${run.provider}/${run.model_id})${s.is_fake ? " — FAKE PROVIDER" : ""}`;
    header.appendChild(title);

    const stats = document.createElement("div");
    stats.className = "flex flex-wrap gap-3 font-mono text-xs text-slate-600 dark:text-slate-300";
    const passPct = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "unknown";
    const costStr = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(6)}` : "unknown";
    const p50Str = s.p50_latency_ms != null ? `${s.p50_latency_ms} ms` : "unknown";
    stats.textContent = `Pass Rate: ${passPct} (${s.passed_executions}/${s.total_executions}) · Mean Score: ${s.mean_score} ± ${s.score_stddev} · p50 Latency: ${p50Str} · Total Cost: ${costStr}`;
    header.appendChild(stats);
    detailEl.appendChild(header);

    const list = document.createElement("div");
    list.className = "space-y-2 max-h-[30rem] overflow-y-auto pt-3";

    (run.results || []).forEach((res) => {
      const card = document.createElement("div");
      card.className = `rounded-lg border p-2.5 text-xs space-y-1 ${
        res.passed
          ? "border-emerald-300 dark:border-emerald-800/70 bg-emerald-50/40 dark:bg-emerald-950/20"
          : "border-rose-300 dark:border-rose-800/70 bg-rose-50/40 dark:bg-rose-950/20"
      }`;

      const rowTop = document.createElement("div");
      rowTop.className = "flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]";
      const statusSpan = document.createElement("span");
      statusSpan.className = res.passed ? "font-bold text-emerald-700 dark:text-emerald-400" : "font-bold text-rose-700 dark:text-rose-400";
      const caseNumLabel = res.case_index != null ? `#${res.case_index + 1}` : "#?";
      statusSpan.textContent = `Case ${caseNumLabel} (repeat ${res.repeat_index + 1}) · ${res.passed ? "PASS" : "FAIL"} (${res.score})`;

      const metaSpan = document.createElement("span");
      metaSpan.className = "text-slate-500";
      const rLat = res.latency_ms != null ? `${res.latency_ms} ms` : "unknown";
      const rCost = res.cost_usd != null ? `$${Number(res.cost_usd).toFixed(6)}` : "unknown";
      metaSpan.textContent = `${res.grader_type || "—"} · ${rLat} · ${rCost}`;

      rowTop.appendChild(statusSpan);
      rowTop.appendChild(metaSpan);
      card.appendChild(rowTop);

      const reason = document.createElement("p");
      reason.className = "text-slate-700 dark:text-slate-300";
      reason.textContent = `Reason: ${res.reason}`;
      card.appendChild(reason);

      const rawOut = document.createElement("pre");
      rawOut.className = "font-mono text-[11px] whitespace-pre-wrap bg-white dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded p-2 max-h-28 overflow-y-auto";
      rawOut.textContent = `Output: ${res.raw_output}`;
      card.appendChild(rawOut);

      list.appendChild(card);
    });

    detailEl.appendChild(list);
  }

  async function refresh() {
    await Promise.all([refreshSelectors(), refreshRuns()]);
  }

  return { refresh };
}
