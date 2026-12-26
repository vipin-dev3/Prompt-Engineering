/**
 * Compare view: compare 2+ versions/models on the same dataset with wins, regressions,
 * and explicit sample-size / McNemar significance warnings.
 */

import { compareExistingRuns, getPrompt, listDatasets, listEvalRuns, listPrompts, runAndCompare } from "./api.js?v=3";
import {
  DEMO_DISABLED_MSG,
  appendDemoNotice,
  createRecordedBadge,
  markDemoDisabled,
  renderSkeletonRows,
} from "./ui.js?v=3";

export function initCompare({ health, showBanner }) {
  const selDataset = document.getElementById("cmp-sel-dataset");
  const selProviderA = document.getElementById("cmp-sel-provider-a");
  const selModelA = document.getElementById("cmp-sel-model-a");
  const selVersionA = document.getElementById("cmp-sel-version-a");
  const selProviderB = document.getElementById("cmp-sel-provider-b");
  const selModelB = document.getElementById("cmp-sel-model-b");
  const selVersionB = document.getElementById("cmp-sel-version-b");
  const selProviderC = document.getElementById("cmp-sel-provider-c");
  const selModelC = document.getElementById("cmp-sel-model-c");
  const selVersionC = document.getElementById("cmp-sel-version-c");
  const inpRepeats = document.getElementById("cmp-inp-repeats");
  const btnRunCompare = document.getElementById("btn-run-compare");
  const confirmBox = document.getElementById("cmp-confirm-box");
  const confirmMsg = document.getElementById("cmp-confirm-msg");
  const btnConfirmYes = document.getElementById("btn-cmp-confirm-yes");
  const btnConfirmNo = document.getElementById("btn-cmp-confirm-no");

  const selRunA = document.getElementById("cmp-sel-run-a");
  const selRunB = document.getElementById("cmp-sel-run-b");
  const selRunC = document.getElementById("cmp-sel-run-c");
  const btnCompareSaved = document.getElementById("btn-compare-saved");

  const resultsBox = document.getElementById("compare-results-container");
  let pendingComparePayload = null;

  function populateProviderSelect(sel) {
    if (health.fake_provider_enabled) {
      const opt = document.createElement("option");
      opt.value = "fake";
      opt.textContent = "FakeProvider (Offline Test Only)";
      sel.appendChild(opt);
    }
    if (!health.has_gemini_key && health.fake_provider_enabled) {
      sel.value = "fake";
    }
  }

  function populateModelSelect(sel, defaultIdx = 0) {
    (health.configured_models || []).forEach((m, idx) => {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      if (idx === defaultIdx) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  populateProviderSelect(selProviderA);
  populateProviderSelect(selProviderB);
  if (selProviderC) populateProviderSelect(selProviderC);
  populateModelSelect(selModelA, 0);
  populateModelSelect(selModelB, Math.min(1, (health.configured_models || []).length - 1));
  if (selModelC) populateModelSelect(selModelC, 0);

  async function refresh() {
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

    [selVersionA, selVersionB, selVersionC].filter(Boolean).forEach((sel) => sel.replaceChildren());
    if (selVersionC) {
      const noneOpt = document.createElement("option");
      noneOpt.value = "";
      noneOpt.textContent = "None (compare 2)";
      selVersionC.appendChild(noneOpt);
    }
    try {
      const { prompts } = await listPrompts();
      const versions = [];
      for (const p of prompts || []) {
        const full = await getPrompt(p.id);
        for (const v of full.prompt.versions || []) {
          versions.push({ id: v.id, label: `${p.name} v${v.version_number} (${v.model_id})` });
        }
      }
      versions.forEach((v, idx) => {
        const o1 = document.createElement("option");
        o1.value = v.id;
        o1.textContent = v.label;
        if (idx === 0) o1.selected = true;
        selVersionA.appendChild(o1);

        const o2 = document.createElement("option");
        o2.value = v.id;
        o2.textContent = v.label;
        if (idx === Math.min(1, versions.length - 1)) o2.selected = true;
        selVersionB.appendChild(o2);

        if (selVersionC) {
          const o3 = document.createElement("option");
          o3.value = v.id;
          o3.textContent = v.label;
          selVersionC.appendChild(o3);
        }
      });
    } catch {
      // ignore
    }

    [selRunA, selRunB, selRunC].filter(Boolean).forEach((sel) => sel.replaceChildren());
    if (selRunC) {
      const noneRun = document.createElement("option");
      noneRun.value = "";
      noneRun.textContent = "None (compare 2 runs)";
      selRunC.appendChild(noneRun);
    }
    try {
      const { runs } = await listEvalRuns(40);
      (runs || []).forEach((r, idx) => {
        const s = r.summary || {};
        const pr = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "—";
        const dsLabel = r.dataset_name || "Deleted dataset";
        const label = `${r.prompt_name} · ${r.model_id} · ${dsLabel} (${pr})`;

        const o1 = document.createElement("option");
        o1.value = r.id;
        o1.textContent = label;
        if (idx === 0) o1.selected = true;
        selRunA.appendChild(o1);

        const o2 = document.createElement("option");
        o2.value = r.id;
        o2.textContent = label;
        if (idx === Math.min(1, runs.length - 1)) o2.selected = true;
        selRunB.appendChild(o2);

        if (selRunC) {
          const o3 = document.createElement("option");
          o3.value = r.id;
          o3.textContent = label;
          selRunC.appendChild(o3);
        }
      });
      if (health.is_demo && (runs || []).length >= 2) {
        btnCompareSaved.click();
      }
    } catch {
      // ignore
    }
  }

  async function executeCompare(payload) {
    btnRunCompare.disabled = true;
    btnRunCompare.textContent = "Running Compare…";
    if (confirmBox) confirmBox.classList.add("hidden");
    renderSkeletonRows(resultsBox, 5);

    try {
      const res = await runAndCompare(payload);
      if (res.requires_confirmation) {
        pendingComparePayload = { ...payload, confirm_over_limit: true };
        if (confirmBox && confirmMsg) {
          confirmMsg.textContent =
            `Estimated compare cost $${res.estimate.estimated_max_cost_usd.toFixed(4)} ` +
            `(${res.estimate.total_calls} calls) exceeds limit $${res.estimate.max_cost_limit_usd.toFixed(2)}. Proceed?`;
          confirmBox.classList.remove("hidden");
        } else {
          showBanner(
            `Estimated compare cost $${res.estimate.estimated_max_cost_usd} exceeds limit $${res.estimate.max_cost_limit_usd}.`,
            "warn"
          );
        }
        resultsBox.replaceChildren();
        return;
      }
      pendingComparePayload = null;
      renderComparison(resultsBox, res.comparison);
      await refresh();
    } catch (err) {
      showBanner(`Comparison failed: ${err.message}`, "error");
      resultsBox.replaceChildren();
    } finally {
      btnRunCompare.disabled = false;
      btnRunCompare.textContent = "Run & Compare Targets";
    }
  }

  btnRunCompare.addEventListener("click", async () => {
    if (!selDataset.value) {
      showBanner("Select a dataset to compare.", "warn");
      return;
    }
    if (!selVersionA.value || !selVersionB.value) {
      showBanner("Save at least one prompt version in Playground before running a comparison.", "warn");
      return;
    }
    const targets = [
      { prompt_version_id: selVersionA.value, provider: selProviderA.value, model_id: selModelA.value },
      { prompt_version_id: selVersionB.value, provider: selProviderB.value, model_id: selModelB.value },
    ];
    if (selVersionC && selVersionC.value) {
      targets.push({ prompt_version_id: selVersionC.value, provider: selProviderC.value, model_id: selModelC.value });
    }
    await executeCompare({
      dataset_id: selDataset.value,
      repeats: Math.max(1, Math.min(10, Number.parseInt(inpRepeats.value || "1", 10) || 1)),
      targets,
      confirm_over_limit: false,
    });
  });

  if (btnConfirmYes) {
    btnConfirmYes.addEventListener("click", () => {
      if (pendingComparePayload) executeCompare(pendingComparePayload);
    });
  }
  if (btnConfirmNo) {
    btnConfirmNo.addEventListener("click", () => {
      pendingComparePayload = null;
      if (confirmBox) confirmBox.classList.add("hidden");
    });
  }

  btnCompareSaved.addEventListener("click", async () => {
    if (!selRunA.value || !selRunB.value) {
      showBanner("Select two saved eval runs to compare.", "warn");
      return;
    }
    const runIds = [selRunA.value, selRunB.value];
    if (selRunC && selRunC.value) runIds.push(selRunC.value);
    try {
      const res = await compareExistingRuns(runIds);
      renderComparison(resultsBox, res.comparison);
    } catch (err) {
      showBanner(`Compare failed: ${err.message}`, "error");
    }
  });

  if (health.is_demo) {
    markDemoDisabled(btnRunCompare);
    appendDemoNotice(btnRunCompare.parentElement, `Live compare disabled · ${DEMO_DISABLED_MSG}`);
  }

  return { refresh };
}

export function renderComparison(container, cmp) {
  container.replaceChildren();
  if (!cmp) return;

  const allWarnings = [];
  if (cmp.sample_too_small) {
    allWarnings.push(`Sample size is ${cmp.total_cases} cases (< 20). Differences may not generalize.`);
  }
  (cmp.pairwise || []).forEach((pw) => {
    (pw.warnings || []).forEach((w) => allWarnings.push(`${pw.target_label}: ${w}`));
  });

  if (allWarnings.length > 0) {
    const warnBox = document.createElement("div");
    warnBox.className = "ps-alert ps-alert-warn space-y-1";
    const hdr = document.createElement("div");
    hdr.className = "font-semibold";
    hdr.textContent = "Statistical & Sample-Size Caveats";
    warnBox.appendChild(hdr);
    Array.from(new Set(allWarnings)).forEach((w) => {
      const p = document.createElement("p");
      p.textContent = `• ${w}`;
      warnBox.appendChild(p);
    });
    container.appendChild(warnBox);
  }

  const targetsGrid = document.createElement("div");
  targetsGrid.className = "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3";
  (cmp.targets || []).forEach((t, idx) => {
    const s = t.summary || {};
    const card = document.createElement("div");
    card.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] p-3.5 text-[13px] space-y-1.5";

    const name = document.createElement("div");
    name.className = "font-semibold truncate";
    name.textContent = `${idx === 0 ? "Baseline" : `Target ${idx}`}: ${t.label}`;
    card.appendChild(name);

    if (t.created_at || t.model_id) {
      const badgeWrap = document.createElement("div");
      badgeWrap.appendChild(createRecordedBadge(t.created_at, t.model_id));
      card.appendChild(badgeWrap);
    }

    const pr = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "unknown";
    const cost = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(6)}` : "unknown";
    const lat = s.p50_latency_ms != null ? `${s.p50_latency_ms} ms` : "unknown";

    const stats = document.createElement("div");
    stats.className = "ps-mono text-[12px] text-[var(--ps-text-muted)]";
    stats.textContent = `Pass: ${pr} · Score: ${s.mean_score ?? "—"} · p50: ${lat} · Cost: ${cost}`;
    card.appendChild(stats);

    if (idx > 0) {
      const pw = (cmp.pairwise || []).find((p) => p.target_index === idx);
      if (pw) {
        const deltaEl = document.createElement("div");
        deltaEl.className = "ps-mono text-[12px] pt-1 font-medium";
        const deltaPct = pw.pass_rate_delta != null ? `${(pw.pass_rate_delta * 100).toFixed(1)}%` : "—";
        deltaEl.textContent = `Wins: +${pw.wins} · Regressions: -${pw.regressions} · Ties: ${pw.ties_pass + pw.ties_fail} · Δ Pass: ${deltaPct}`;
        card.appendChild(deltaEl);
      }
    }

    targetsGrid.appendChild(card);
  });
  container.appendChild(targetsGrid);

  const matrixWrap = document.createElement("div");
  matrixWrap.className = "space-y-2.5 max-h-[28rem] overflow-y-auto pr-1";

  (cmp.cases || []).forEach((c) => {
    const row = document.createElement("div");
    row.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] p-3 text-[13px] space-y-2";

    const top = document.createElement("div");
    top.className = "ps-mono text-[12px] text-[var(--ps-text-muted)]";
    const caseNum = c.case_index != null ? `#${c.case_index + 1}` : "#?";
    const gType = c.grader_type || "grader";
    const expStr = c.expected === null || c.expected === undefined ? "—" : (typeof c.expected === "string" ? c.expected : JSON.stringify(c.expected));
    top.textContent = `Case ${caseNum} (${gType}) · Expected: ${expStr}`;
    row.appendChild(top);

    const cellsGrid = document.createElement("div");
    cellsGrid.className = "grid grid-cols-1 md:grid-cols-2 gap-2.5";

    (c.cells || []).forEach((cell, cIdx) => {
      const box = document.createElement("div");
      box.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-surface)] p-2.5 space-y-1";
      if (cell.outcome === "win") {
        box.style.borderLeftWidth = "3px";
        box.style.borderLeftColor = "var(--ps-success)";
      } else if (cell.outcome === "regression") {
        box.style.borderLeftWidth = "3px";
        box.style.borderLeftColor = "var(--ps-error)";
      }

      const hdr = document.createElement("div");
      hdr.className = "ps-mono text-[12px] font-semibold";
      const targetName = cmp.targets[cIdx]?.label || `Target ${cIdx}`;
      hdr.textContent = `${targetName} · ${cell.outcome.toUpperCase()} (${(cell.pass_rate * 100).toFixed(0)}%)`;
      box.appendChild(hdr);

      const out = document.createElement("pre");
      out.className = "ps-mono text-[12px] whitespace-pre-wrap max-h-24 overflow-y-auto text-[var(--ps-text-muted)]";
      out.textContent = cell.sample_output || cell.reason || "(empty)";
      box.appendChild(out);

      cellsGrid.appendChild(box);
    });

    row.appendChild(cellsGrid);
    matrixWrap.appendChild(row);
  });

  container.appendChild(matrixWrap);
}
