/**
 * Evaluations view: run evals against saved prompt versions or playground draft,
 * handle cost-limit confirmations, and inspect every raw output & grader reason.
 */

import { getEvalRun, getPrompt, listDatasets, listEvalRuns, listPrompts, runEvaluation } from "./api.js?v=3";
import {
  DEMO_DISABLED_MSG,
  appendDemoNotice,
  createRecordedBadge,
  markDemoDisabled,
  renderSkeletonRows,
} from "./ui.js?v=3";

function formatDatasetLabel(run) {
  return run.dataset_name || "Deleted custom dataset";
}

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
      // Ignore
    }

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
    btnRunEval.textContent = "Running Eval…";
    confirmBox.classList.add("hidden");
    renderSkeletonRows(detailEl, 6);

    try {
      const res = await runEvaluation(payload);
      if (res.requires_confirmation) {
        pendingPayload = { ...payload, confirm_over_limit: true };
        const est = res.estimate;
        confirmMsg.textContent =
          `Estimated worst-case cost $${est.estimated_max_cost_usd.toFixed(4)} (${est.total_calls} calls, ` +
          `${est.measured_input_tokens} input tokens) exceeds configured limit $${est.max_cost_limit_usd.toFixed(2)}. Proceed?`;
        confirmBox.classList.remove("hidden");
        detailEl.replaceChildren();
        return;
      }
      pendingPayload = null;
      await refreshRuns();
      if (res.run) renderRunDetail(res.run);
    } catch (err) {
      showBanner(`Evaluation failed: ${err.message}`, "error");
      detailEl.replaceChildren();
      const errDiv = document.createElement("div");
      errDiv.className = "ps-alert ps-alert-error";
      errDiv.textContent = err.message;
      detailEl.appendChild(errDiv);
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
    renderSkeletonRows(runsListEl, 3);
    try {
      const data = await listEvalRuns(25);
      const runs = data.runs || [];
      runsListEl.replaceChildren();

      if (runs.length === 0) {
        const empty = document.createElement("p");
        empty.className = "text-[13px] text-[var(--ps-text-muted)] py-4 text-center";
        empty.textContent = health.is_demo
          ? "No recorded evaluation runs exported yet."
          : "No evaluation runs yet.";
        runsListEl.appendChild(empty);
        return;
      }
      runs.forEach((r, idx) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "w-full text-left rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] hover:border-[var(--ps-border-strong)] p-3 text-[13px] space-y-1.5 cursor-pointer transition";
        const s = r.summary || {};
        const passPct = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "—";
        const fakeTag = s.is_fake ? " [FAKE]" : "";

        const top = document.createElement("div");
        top.className = "flex items-center justify-between gap-2 font-semibold";
        const titleSpan = document.createElement("span");
        titleSpan.className = "truncate";
        titleSpan.textContent = `${r.prompt_name} → ${formatDatasetLabel(r)}${fakeTag}`;
        const pctSpan = document.createElement("span");
        pctSpan.className = s.overall_pass_rate >= 0.8 ? "ps-badge ps-badge-success" : "ps-badge";
        pctSpan.textContent = passPct;
        top.append(titleSpan, pctSpan);

        const sub = document.createElement("div");
        sub.className = "ps-mono text-[12px] text-[var(--ps-text-muted)] flex flex-wrap items-center gap-2";
        const cost = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(5)}` : "unknown";
        if (health.is_demo) {
          sub.appendChild(createRecordedBadge(r.created_at, r.model_id));
        }
        const metaTxt = document.createElement("span");
        metaTxt.textContent = `${health.is_demo ? "" : `${r.model_id} · `}${r.repeats}x · ${cost}`;
        sub.appendChild(metaTxt);

        btn.append(top, sub);
        btn.addEventListener("click", async () => {
          try {
            renderSkeletonRows(detailEl, 5);
            const full = await getEvalRun(r.id);
            renderRunDetail(full.run);
          } catch (err) {
            showBanner(`Failed to load run details: ${err.message}`, "error");
          }
        });
        runsListEl.appendChild(btn);

        if (health.is_demo && idx === 0) {
          getEvalRun(r.id).then((full) => full.run && renderRunDetail(full.run)).catch(() => {});
        }
      });
    } catch (err) {
      runsListEl.textContent = err.message;
    }
  }

  function renderRunDetail(run) {
    detailEl.replaceChildren();
    const s = run.summary || {};

    const header = document.createElement("div");
    header.className = "border-b border-[var(--ps-border)] pb-3 space-y-2";

    const titleWrap = document.createElement("div");
    titleWrap.className = "flex flex-wrap items-center justify-between gap-2";
    const title = document.createElement("h3");
    title.className = "ps-panel-title";
    title.textContent = `${run.prompt_name} on ${formatDatasetLabel(run)} (${run.provider}/${run.model_id})${s.is_fake ? " — FAKE PROVIDER" : ""}`;
    titleWrap.appendChild(title);
    if (health.is_demo) {
      titleWrap.appendChild(createRecordedBadge(run.created_at, run.model_id));
    }
    header.appendChild(titleWrap);

    const stats = document.createElement("div");
    stats.className = "flex flex-wrap gap-4 ps-mono text-[12px] text-[var(--ps-text-muted)]";
    const passPct = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "unknown";
    const costStr = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(6)}` : "unknown";
    const p50Str = s.p50_latency_ms != null ? `${s.p50_latency_ms} ms` : "unknown";
    stats.textContent = `Pass: ${passPct} (${s.passed_executions}/${s.total_executions}) · Mean: ${s.mean_score} ± ${s.score_stddev} · p50: ${p50Str} · Cost: ${costStr}`;
    header.appendChild(stats);
    detailEl.appendChild(header);

    const list = document.createElement("div");
    list.className = "space-y-2.5 max-h-[30rem] overflow-y-auto pt-3 pr-1";

    (run.results || []).forEach((res) => {
      const card = document.createElement("div");
      card.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] p-3 text-[13px] space-y-1.5";
      card.style.borderLeftWidth = "3px";
      card.style.borderLeftColor = res.passed ? "var(--ps-success)" : "var(--ps-error)";

      const rowTop = document.createElement("div");
      rowTop.className = "flex flex-wrap items-center justify-between gap-2 ps-mono text-[12px]";
      const statusSpan = document.createElement("span");
      statusSpan.className = res.passed ? "font-semibold text-[var(--ps-success)]" : "font-semibold text-[var(--ps-error)]";
      const caseNumLabel = res.case_index != null ? `#${res.case_index + 1}` : "#?";
      statusSpan.textContent = `Case ${caseNumLabel} (repeat ${res.repeat_index + 1}) · ${res.passed ? "PASS" : "FAIL"} (${res.score})`;

      const metaSpan = document.createElement("span");
      metaSpan.className = "text-[var(--ps-text-muted)]";
      const rLat = res.latency_ms != null ? `${res.latency_ms} ms` : "unknown";
      const rCost = res.cost_usd != null ? `$${Number(res.cost_usd).toFixed(6)}` : "unknown";
      metaSpan.textContent = `${res.grader_type || "—"} · ${rLat} · ${rCost}`;

      rowTop.append(statusSpan, metaSpan);

      const reason = document.createElement("p");
      reason.className = "text-[var(--ps-text-muted)] text-[12px]";
      reason.textContent = `Reason: ${res.reason}`;

      const rawOut = document.createElement("pre");
      rawOut.className = "ps-code-box max-h-28 text-[12px]";
      rawOut.textContent = `Output: ${res.raw_output}`;

      card.append(rowTop, reason, rawOut);
      list.appendChild(card);
    });

    detailEl.appendChild(list);
  }

  async function refresh() {
    await Promise.all([refreshSelectors(), refreshRuns()]);
  }

  if (health.is_demo) {
    markDemoDisabled(btnRunEval);
    appendDemoNotice(btnRunEval.parentElement, `Disabled in demo · ${DEMO_DISABLED_MSG}`);
  }

  return { refresh };
}
