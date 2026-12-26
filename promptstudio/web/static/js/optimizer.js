/**
 * Prompt Optimizer Home View Controller (7-step workflow).
 * Security invariant: never insert model outputs, prompts, or errors via innerHTML.
 */

import {
  fetchOptimizerHistory,
  fetchOptimizerRun,
  fetchOptimizerSamples,
  renderPreview,
  runOptimizer,
  runOptimizerBoth,
} from "./api.js?v=3";
import {
  DEMO_DISABLED_MSG,
  appendDemoNotice,
  createRecordedBadge,
  formatIsoDate,
  markDemoDisabled,
  renderHighlightedDiff,
  renderPreviewSinglePassClient,
} from "./ui.js?v=3";

function formatCost(cost) {
  if (cost === null || cost === undefined) return "unknown";
  return `$${Number(cost).toFixed(6)}`;
}

function formatNum(val, suffix = "") {
  if (val === null || val === undefined) return "unknown";
  return `${val}${suffix}`;
}

export function initOptimizer({ health, showBanner, applyToPlayground, switchToPlayground }) {
  const selSample = document.getElementById("opt-sel-sample");
  const txtPrompt = document.getElementById("opt-txt-prompt");
  const selProvider = document.getElementById("opt-sel-provider");
  const selModel = document.getElementById("opt-sel-model");
  const modelSummary = document.getElementById("opt-model-summary");
  const btnOptimize = document.getElementById("opt-btn-run");
  const lblStatus = document.getElementById("opt-lbl-status");
  const errorBox = document.getElementById("opt-error-box");

  const emptyState = document.getElementById("opt-empty-state");
  const skeletonBox = document.getElementById("opt-skeleton-box");
  const resultsBox = document.getElementById("opt-results-box");

  const questionCard = document.getElementById("opt-question-card");
  const questionText = document.getElementById("opt-question-text");
  const inpConflictAnswer = document.getElementById("opt-inp-conflict-answer");
  const btnReoptimizeAnswer = document.getElementById("opt-btn-reoptimize");

  const assumptionsCard = document.getElementById("opt-assumptions-card");
  const assumptionsList = document.getElementById("opt-assumptions-list");

  const verifyBadge = document.getElementById("opt-verify-badge");
  const verifySummary = document.getElementById("opt-verify-summary");
  const verifyDetails = document.getElementById("opt-verify-details");

  const metricOrigTok = document.getElementById("opt-metric-orig-tok");
  const metricNewTok = document.getElementById("opt-metric-new-tok");
  const metricDelta = document.getElementById("opt-metric-delta");
  const metricSelfCost = document.getElementById("opt-metric-self-cost");
  const lblExplanation = document.getElementById("opt-lbl-explanation");

  const preOriginal = document.getElementById("opt-pre-original");
  const preRewrite = document.getElementById("opt-pre-rewrite");
  const diffContainer = document.getElementById("opt-pre-diff");
  const btnCopyRewrite = document.getElementById("opt-btn-copy");
  const btnSendPlayground = document.getElementById("opt-btn-send-playground");

  const analysisList = document.getElementById("opt-analysis-list");
  const intentList = document.getElementById("opt-intent-list");

  const proveVarsBox = document.getElementById("opt-prove-vars-box");
  const btnRunBoth = document.getElementById("opt-btn-run-both");
  const proveResults = document.getElementById("opt-prove-results");
  const proveOrigOut = document.getElementById("opt-prove-orig-out");
  const proveOrigMeta = document.getElementById("opt-prove-orig-meta");
  const proveNewOut = document.getElementById("opt-prove-new-out");
  const proveNewMeta = document.getElementById("opt-prove-new-meta");
  const proveDeltas = document.getElementById("opt-prove-deltas");

  const historyList = document.getElementById("opt-history-list");

  let samples = [];
  let lastResult = null;
  let isBusy = false;
  const proveVarValues = {};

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
    const priceInfo = health.pricing && health.pricing[m];
    opt.textContent = priceInfo ? `${m} ($${priceInfo.input_per_1m}/$${priceInfo.output_per_1m})` : `${m} (pricing unknown)`;
    if (m === health.default_model) {
      opt.selected = true;
    }
    selModel.appendChild(opt);
  });

  function updateModelSummary() {
    if (!modelSummary) return;
    const pLabel = selProvider.value === "fake" ? "FakeProvider" : "Gemini";
    modelSummary.textContent = `${pLabel} · ${selModel.value}`;
  }
  updateModelSummary();
  selProvider.addEventListener("change", updateModelSummary);
  selModel.addEventListener("change", updateModelSummary);

  async function loadSamples() {
    try {
      const data = await fetchOptimizerSamples();
      samples = data.samples || [];
      selSample.replaceChildren();
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = `Load sample (${samples.length})…`;
      selSample.appendChild(placeholder);
      samples.forEach((s) => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.title} (${s.category})`;
        selSample.appendChild(opt);
      });
    } catch {
      // Non-fatal
    }
  }

  async function refreshHistory() {
    try {
      const data = await fetchOptimizerHistory(10);
      historyList.replaceChildren();
      const runs = data.runs || [];
      if (runs.length === 0) {
        const row = document.createElement("div");
        row.className = "ps-list-row text-[13px] text-[var(--ps-text-muted)]";
        row.textContent = health.is_demo
          ? "No recorded optimizer runs exported yet. Run locally to try this with your own key."
          : "No optimizer runs recorded yet. Paste a draft above to run your first comparison.";
        historyList.appendChild(row);
        return;
      }
      runs.forEach((r, idx) => {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "ps-list-row w-full text-left cursor-pointer";

        const snippet = document.createElement("span");
        snippet.className = "ps-mono text-[13px] text-[var(--ps-text)] truncate w-full md:w-auto md:flex-1 min-w-0";
        snippet.textContent = (r.original_prompt || "").replace(/\s+/g, " ");

        const meta = document.createElement("span");
        meta.className = "flex flex-wrap items-center gap-x-3 gap-y-1 ps-mono text-[12px] text-[var(--ps-text-muted)] max-w-full min-w-0 md:shrink-0";

        if (health.is_demo) {
          meta.appendChild(createRecordedBadge(r.created_at, r.model_id));
        } else {
          const modelSpan = document.createElement("span");
          modelSpan.textContent = r.model_id;
          meta.appendChild(modelSpan);
        }

        const tokSpan = document.createElement("span");
        tokSpan.textContent = `${formatNum(r.original_input_tokens)} → ${formatNum(r.rewritten_input_tokens)} tok`;

        const pctSpan = document.createElement("span");
        if (r.token_change_pct !== null && r.token_change_pct !== undefined) {
          const sign = r.token_change_pct > 0 ? "+" : "";
          pctSpan.textContent = `${sign}${r.token_change_pct}%`;
          if (r.token_change_pct < 0) pctSpan.style.color = "var(--ps-success)";
        } else {
          pctSpan.textContent = "unknown";
        }

        const verSpan = document.createElement("span");
        verSpan.textContent = r.verification_passed ? "verified" : "failed";
        verSpan.style.color = r.verification_passed ? "var(--ps-success)" : "var(--ps-error)";

        meta.append(tokSpan, pctSpan, verSpan);
        row.append(snippet, meta);

        row.addEventListener("click", async () => {
          txtPrompt.value = r.original_prompt || "";
          try {
            const full = await fetchOptimizerRun(r.id);
            if (full.run && full.run.result) {
              renderResult(full.run.result, { recordedRun: r, skipHistoryRefresh: true });
            }
          } catch {
            txtPrompt.focus();
          }
          showBanner(
            health.is_demo
              ? `Viewing recorded run (${formatIsoDate(r.created_at)} · ${r.model_id}).`
              : "Loaded past prompt draft into editor.",
            "info"
          );
        });
        historyList.appendChild(row);

        if (health.is_demo && idx === 0 && !lastResult) {
          txtPrompt.value = r.original_prompt || "";
          fetchOptimizerRun(r.id)
            .then((full) => {
              if (full.run && full.run.result) {
                renderResult(full.run.result, { recordedRun: r, skipHistoryRefresh: true });
              }
            })
            .catch(() => {});
        }
      });
    } catch {
      // Ignore history load error
    }
  }

  selSample.addEventListener("change", () => {
    const found = samples.find((s) => s.id === selSample.value);
    if (found) {
      txtPrompt.value = found.prompt.trimEnd();
      refreshProveVars();
    }
  });

  async function refreshProveVars() {
    try {
      const targetText = lastResult ? lastResult.rewritten_prompt : txtPrompt.value;
      const preview = health.is_demo
        ? renderPreviewSinglePassClient(targetText, proveVarValues, true)
        : await renderPreview({ user_prompt: targetText, variables: proveVarValues, escape_delimiters: true });
      const vars = preview.detected_variables || [];
      proveVarsBox.replaceChildren();
      if (vars.length === 0) return;

      const title = document.createElement("div");
      title.className = "text-[12px] font-medium text-[var(--ps-text-muted)]";
      title.textContent = "Sample {{variables}} for Run Both:";
      proveVarsBox.appendChild(title);

      const grid = document.createElement("div");
      grid.className = "grid grid-cols-1 sm:grid-cols-2 gap-3";
      vars.forEach((name) => {
        const wrap = document.createElement("div");
        const lbl = document.createElement("label");
        lbl.className = "ps-label ps-mono";
        lbl.textContent = `{{${name}}}`;
        const inp = document.createElement("input");
        inp.type = "text";
        inp.value = proveVarValues[name] || "";
        inp.placeholder = `Sample value for ${name}`;
        inp.className = "ps-input ps-mono";
        inp.addEventListener("input", () => {
          proveVarValues[name] = inp.value;
        });
        wrap.append(lbl, inp);
        grid.appendChild(wrap);
      });
      proveVarsBox.appendChild(grid);
    } catch {
      // Ignore
    }
  }

  function renderKvList(container, entries) {
    container.replaceChildren();
    entries.forEach(([label, items]) => {
      const li = document.createElement("li");
      const strong = document.createElement("strong");
      strong.className = "font-medium text-[var(--ps-text)]";
      strong.textContent = `${label}: `;
      const span = document.createElement("span");
      span.className = "text-[var(--ps-text-muted)]";
      span.textContent = items && items.length ? items.join("; ") : "none";
      li.append(strong, span);
      container.appendChild(li);
    });
  }

  function renderResult(res, opts = {}) {
    const { recordedRun = null, skipHistoryRefresh = false } = opts;
    lastResult = res;
    emptyState.classList.add("hidden");
    skeletonBox.classList.add("hidden");
    resultsBox.classList.remove("hidden");
    proveResults.classList.add("hidden");

    if (res.clarifying_question) {
      questionCard.classList.remove("hidden");
      questionText.textContent = res.clarifying_question;
    } else {
      questionCard.classList.add("hidden");
    }

    if (res.assumptions && res.assumptions.length > 0) {
      assumptionsCard.classList.remove("hidden");
      assumptionsList.replaceChildren();
      res.assumptions.forEach((a) => {
        const li = document.createElement("li");
        li.textContent = a;
        assumptionsList.appendChild(li);
      });
    } else {
      assumptionsCard.classList.add("hidden");
    }

    const v = res.verification || {};
    const mv = v.model_verify || {};
    const det = v.deterministic || {};
    if (v.passed) {
      verifyBadge.textContent = v.retried ? "VERIFIED (PASSED ON RETRY)" : "VERIFIED (MEANING PRESERVED)";
      verifyBadge.className = "ps-badge ps-badge-success";
    } else {
      verifyBadge.textContent = `VERIFICATION FAILED (${v.attempts || 1} ATTEMPTS)`;
      verifyBadge.className = "ps-badge ps-badge-error";
    }
    if (recordedRun && health.is_demo) {
      verifySummary.textContent = `Recorded run (${formatIsoDate(recordedRun.created_at)} · ${recordedRun.model_id})`;
    } else {
      verifySummary.textContent = mv.verdict_summary || "";
    }
    const missingItems = [
      ...(det.missing_variables || []).map((x) => `var:{{${x}}}`),
      ...(det.missing_urls || []).map((x) => `url:${x}`),
      ...(det.missing_numbers || []).map((x) => `num:${x}`),
      ...(det.missing_names || []).map((x) => `name:${x}`),
      ...(det.missing_code_blocks || []).map(() => "pasted code block altered"),
      ...(mv.lost_items || []).map((x) => `lost:${x}`),
      ...(mv.changed_items || []).map((x) => `changed:${x}`),
      ...(mv.added_requirements || []).map((x) => `added:${x}`),
    ];
    verifyDetails.textContent =
      missingItems.length > 0
        ? `Issues: ${missingItems.join(" | ")}`
        : "Deterministic checks (numbers, names, URLs, {{variables}}, pasted code) & model verification passed.";

    const tr = res.token_report || {};
    const usage = res.optimizer_usage || {};
    metricOrigTok.textContent = formatNum(tr.original_input_tokens);
    metricNewTok.textContent = formatNum(tr.rewritten_input_tokens);
    if (res.unchanged) {
      metricDelta.textContent = "0% (unchanged)";
      metricDelta.style.color = "var(--ps-text-muted)";
    } else if (tr.token_change_pct !== null && tr.token_change_pct !== undefined) {
      const sign = tr.token_change_pct > 0 ? "+" : "";
      metricDelta.textContent = `${sign}${tr.token_change_pct}% (${tr.token_delta > 0 ? "+" : ""}${tr.token_delta})`;
      metricDelta.style.color = tr.token_change_pct < 0 ? "var(--ps-success)" : "var(--ps-text)";
    } else {
      metricDelta.textContent = "unknown";
      metricDelta.style.color = "var(--ps-text-muted)";
    }
    metricSelfCost.textContent = `${formatNum(usage.total_tokens)} tok (${formatCost(usage.estimated_cost_usd)})`;
    lblExplanation.textContent = res.explanation_note || "";

    preOriginal.textContent = res.original_prompt;
    preRewrite.textContent = res.rewritten_prompt;
    renderHighlightedDiff(
      diffContainer,
      res.diff || (res.unchanged ? "(No diff — original prompt returned unchanged)" : "")
    );

    const an = res.analysis || {};
    renderKvList(analysisList, [
      ["Filler", an.filler],
      ["Repetition", an.repetition],
      ["Vague wording", an.vague_wording],
      ["Contradictions", an.contradictions],
      ["Missing info", an.missing_information],
    ]);
    const intent = res.intent || {};
    renderKvList(intentList, [
      ["Language", intent.language ? [intent.language] : []],
      ["Task", intent.task ? [intent.task] : []],
      ["Inputs", intent.inputs],
      ["Constraints", intent.constraints],
      ["Output format", intent.output_format ? [intent.output_format] : []],
      ["Negations", intent.negations],
      ["Details", [...(intent.names || []), ...(intent.numbers || []), ...(intent.dates || []), ...(intent.urls || [])]],
    ]);

    refreshProveVars();
    if (!skipHistoryRefresh) refreshHistory();
  }

  async function executeOptimize(conflictAnswer = "") {
    if (isBusy) return;
    const raw = txtPrompt.value;
    if (!raw.trim()) {
      errorBox.textContent = "Paste or enter a prompt before optimizing.";
      errorBox.classList.remove("hidden");
      return;
    }

    isBusy = true;
    btnOptimize.disabled = true;
    btnReoptimizeAnswer.disabled = true;
    errorBox.classList.add("hidden");
    emptyState.classList.add("hidden");
    resultsBox.classList.add("hidden");
    skeletonBox.classList.remove("hidden");
    lblStatus.textContent = "Analyzing, rewriting, and verifying meaning…";

    try {
      const sampleObj = samples.find((s) => s.prompt.trim() === raw.trim());
      const res = await runOptimizer({
        prompt: raw,
        provider: selProvider.value,
        model_id: selModel.value,
        conflict_answer: conflictAnswer,
        required_details: sampleObj ? sampleObj.required_details : null,
      });
      renderResult(res);
      lblStatus.textContent = `Done in ${res.optimizer_usage ? res.optimizer_usage.total_latency_ms : "?"} ms`;
    } catch (err) {
      skeletonBox.classList.add("hidden");
      if (!lastResult) emptyState.classList.remove("hidden");
      else resultsBox.classList.remove("hidden");
      errorBox.textContent = err.message || "Optimization failed.";
      errorBox.classList.remove("hidden");
      lblStatus.textContent = "Error";
    } finally {
      isBusy = false;
      btnOptimize.disabled = false;
      btnReoptimizeAnswer.disabled = false;
    }
  }

  btnOptimize.addEventListener("click", () => executeOptimize(""));
  btnReoptimizeAnswer.addEventListener("click", () => executeOptimize(inpConflictAnswer.value));

  txtPrompt.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      executeOptimize("");
    }
  });

  btnCopyRewrite.addEventListener("click", async () => {
    if (!lastResult) return;
    try {
      await navigator.clipboard.writeText(lastResult.rewritten_prompt);
      showBanner("Rewritten prompt copied to clipboard.", "info");
    } catch {
      showBanner("Clipboard copy unavailable in this browser context.", "warn");
    }
  });

  btnSendPlayground.addEventListener("click", () => {
    if (!lastResult) return;
    applyToPlayground({ user_prompt: lastResult.rewritten_prompt });
    switchToPlayground();
  });

  btnRunBoth.addEventListener("click", async () => {
    if (!lastResult || isBusy) return;
    isBusy = true;
    btnRunBoth.disabled = true;
    lblStatus.textContent = "Running both prompts on model…";
    errorBox.classList.add("hidden");
    try {
      const res = await runOptimizerBoth({
        original_prompt: lastResult.original_prompt,
        rewritten_prompt: lastResult.rewritten_prompt,
        provider: selProvider.value,
        model_id: selModel.value,
        variables: proveVarValues,
        optimizer_run_id: lastResult.run_id || null,
      });
      proveResults.classList.remove("hidden");
      proveOrigOut.textContent = res.original.output_text || "(empty)";
      proveOrigMeta.textContent =
        `Out: ${formatNum(res.original.output_tokens)} | Think: ${formatNum(res.original.thinking_tokens)} | ` +
        `Latency: ${formatNum(res.original.latency_ms, " ms")} | Cost: ${formatCost(res.original.estimated_cost_usd)}`;

      proveNewOut.textContent = res.rewritten.output_text || "(empty)";
      proveNewMeta.textContent =
        `Out: ${formatNum(res.rewritten.output_tokens)} | Think: ${formatNum(res.rewritten.thinking_tokens)} | ` +
        `Latency: ${formatNum(res.rewritten.latency_ms, " ms")} | Cost: ${formatCost(res.rewritten.estimated_cost_usd)}`;

      const d = res.deltas || {};
      proveDeltas.textContent =
        `Measured delta (Rewrite - Original): input ${d.input_tokens ?? "unknown"} tok | ` +
        `output ${d.output_tokens ?? "unknown"} tok | thinking ${d.thinking_tokens ?? "unknown"} tok | ` +
        `latency ${d.latency_ms ?? "unknown"} ms`;
      lblStatus.textContent = "Run Both complete";
    } catch (err) {
      errorBox.textContent = err.message || "Run Both failed.";
      errorBox.classList.remove("hidden");
      lblStatus.textContent = "Error";
    } finally {
      isBusy = false;
      btnRunBoth.disabled = false;
    }
  });

  if (health.is_demo) {
    markDemoDisabled(btnOptimize);
    markDemoDisabled(btnReoptimizeAnswer);
    markDemoDisabled(btnRunBoth);
    lblStatus.textContent = DEMO_DISABLED_MSG;
    appendDemoNotice(btnRunBoth.parentElement);
  }

  loadSamples();
  refreshHistory();

  return { refreshHistory };
}
