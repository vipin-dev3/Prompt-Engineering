/**
 * Compare view: compare 2+ versions/models on the same dataset with wins, regressions,
 * and explicit sample-size / McNemar significance warnings.
 */

import { compareExistingRuns, getPrompt, listDatasets, listEvalRuns, listPrompts, runAndCompare } from "./api.js";

export function initCompare({ health, showBanner }) {
  const selDataset = document.getElementById("cmp-sel-dataset");
  const selProviderA = document.getElementById("cmp-sel-provider-a");
  const selModelA = document.getElementById("cmp-sel-model-a");
  const selVersionA = document.getElementById("cmp-sel-version-a");
  const selProviderB = document.getElementById("cmp-sel-provider-b");
  const selModelB = document.getElementById("cmp-sel-model-b");
  const selVersionB = document.getElementById("cmp-sel-version-b");
  const inpRepeats = document.getElementById("cmp-inp-repeats");
  const btnRunCompare = document.getElementById("btn-run-compare");

  const selRunA = document.getElementById("cmp-sel-run-a");
  const selRunB = document.getElementById("cmp-sel-run-b");
  const btnCompareSaved = document.getElementById("btn-compare-saved");

  const resultsBox = document.getElementById("compare-results-container");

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
  populateModelSelect(selModelA, 0);
  populateModelSelect(selModelB, Math.min(1, (health.configured_models || []).length - 1));

  async function refresh() {
    // Datasets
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

    // Prompt versions
    [selVersionA, selVersionB].forEach((sel) => sel.replaceChildren());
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
      });
    } catch {
      // ignore
    }

    // Saved eval runs
    [selRunA, selRunB].forEach((sel) => sel.replaceChildren());
    try {
      const { runs } = await listEvalRuns(40);
      (runs || []).forEach((r, idx) => {
        const s = r.summary || {};
        const pr = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "—";
        const label = `${r.prompt_name} · ${r.model_id} · ${r.dataset_name || r.dataset_id} (${pr})`;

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
      });
    } catch {
      // ignore
    }
  }

  btnRunCompare.addEventListener("click", async () => {
    if (!selDataset.value) {
      showBanner("Select a dataset to compare.", "warn");
      return;
    }
    if (!selVersionA.value || !selVersionB.value) {
      showBanner("Save at least one prompt version in Playground before running a version/model comparison.", "warn");
      return;
    }

    btnRunCompare.disabled = true;
    btnRunCompare.textContent = "Running Compare...";
    try {
      const res = await runAndCompare({
        dataset_id: selDataset.value,
        repeats: Math.max(1, Math.min(10, Number.parseInt(inpRepeats.value || "1", 10) || 1)),
        targets: [
          { prompt_version_id: selVersionA.value, provider: selProviderA.value, model_id: selModelA.value },
          { prompt_version_id: selVersionB.value, provider: selProviderB.value, model_id: selModelB.value },
        ],
        confirm_over_limit: false,
      });
      if (res.requires_confirmation) {
        showBanner(
          `Estimated compare cost $${res.estimate.estimated_max_cost_usd} exceeds limit $${res.estimate.max_cost_limit_usd}. Reduce repeats or raise limit in .env.`,
          "warn"
        );
        return;
      }
      renderComparison(resultsBox, res.comparison);
      await refresh();
    } catch (err) {
      showBanner(`Comparison failed: ${err.message}`, "error");
    } finally {
      btnRunCompare.disabled = false;
      btnRunCompare.textContent = "Run & Compare Targets";
    }
  });

  btnCompareSaved.addEventListener("click", async () => {
    if (!selRunA.value || !selRunB.value) {
      showBanner("Select two saved eval runs to compare.", "warn");
      return;
    }
    try {
      const res = await compareExistingRuns([selRunA.value, selRunB.value]);
      renderComparison(resultsBox, res.comparison);
    } catch (err) {
      showBanner(`Compare failed: ${err.message}`, "error");
    }
  });

  return { refresh };
}

export function renderComparison(container, cmp) {
  container.replaceChildren();
  if (!cmp) return;

  // Sample-size / significance warning banner
  const allWarnings = [];
  if (cmp.sample_too_small) {
    allWarnings.push(`Sample size is ${cmp.total_cases} cases (< 20). Differences may not generalize.`);
  }
  (cmp.pairwise || []).forEach((pw) => {
    (pw.warnings || []).forEach((w) => allWarnings.push(`${pw.target_label}: ${w}`));
  });

  if (allWarnings.length > 0) {
    const warnBox = document.createElement("div");
    warnBox.className = "rounded-xl border border-amber-400 bg-amber-50 dark:bg-amber-950/50 p-3 text-xs text-amber-900 dark:text-amber-200 space-y-1";
    const hdr = document.createElement("div");
    hdr.className = "font-bold";
    hdr.textContent = "Statistical & Sample-Size Caveats";
    warnBox.appendChild(hdr);
    Array.from(new Set(allWarnings)).forEach((w) => {
      const p = document.createElement("p");
      p.textContent = `• ${w}`;
      warnBox.appendChild(p);
    });
    container.appendChild(warnBox);
  }

  // Target summary cards
  const targetsGrid = document.createElement("div");
  targetsGrid.className = "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3";
  (cmp.targets || []).forEach((t, idx) => {
    const s = t.summary || {};
    const card = document.createElement("div");
    card.className = "rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 text-xs space-y-1";

    const name = document.createElement("div");
    name.className = "font-bold truncate";
    name.textContent = `${idx === 0 ? "Baseline" : `Target ${idx}`}: ${t.label}`;
    card.appendChild(name);

    const pr = s.overall_pass_rate != null ? `${(s.overall_pass_rate * 100).toFixed(1)}%` : "unknown";
    const cost = s.total_cost_usd != null ? `$${Number(s.total_cost_usd).toFixed(6)}` : "unknown";
    const lat = s.p50_latency_ms != null ? `${s.p50_latency_ms} ms` : "unknown";

    const stats = document.createElement("div");
    stats.className = "font-mono text-[11px] text-slate-600 dark:text-slate-300 space-y-0.5";
    stats.textContent = `Pass: ${pr} · Score: ${s.mean_score ?? "—"} · p50: ${lat} · Cost: ${cost}`;
    card.appendChild(stats);

    if (idx > 0) {
      const pw = (cmp.pairwise || []).find((p) => p.target_index === idx);
      if (pw) {
        const deltaEl = document.createElement("div");
        deltaEl.className = "font-mono text-[11px] pt-1 font-semibold";
        const deltaPct = pw.pass_rate_delta != null ? `${(pw.pass_rate_delta * 100).toFixed(1)}%` : "—";
        deltaEl.textContent = `Wins: +${pw.wins} · Regressions: -${pw.regressions} · Ties: ${pw.ties_pass + pw.ties_fail} · Δ Pass: ${deltaPct}`;
        card.appendChild(deltaEl);
      }
    }

    targetsGrid.appendChild(card);
  });
  container.appendChild(targetsGrid);

  // Per-case matrix
  const matrixWrap = document.createElement("div");
  matrixWrap.className = "space-y-2 max-h-[28rem] overflow-y-auto";

  (cmp.cases || []).forEach((c) => {
    const row = document.createElement("div");
    row.className = "rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs space-y-2";

    const top = document.createElement("div");
    top.className = "font-mono text-[11px] text-slate-500";
    top.textContent = `Case #${(c.case_index ?? 0) + 1} (${c.grader_type}) · Expected: ${typeof c.expected === "string" ? c.expected : JSON.stringify(c.expected)}`;
    row.appendChild(top);

    const cellsGrid = document.createElement("div");
    cellsGrid.className = "grid grid-cols-1 md:grid-cols-2 gap-2";

    (c.cells || []).forEach((cell, cIdx) => {
      const box = document.createElement("div");
      const badgeCls =
        cell.outcome === "win"
          ? "border-emerald-400 bg-emerald-50/40 dark:bg-emerald-950/30"
          : cell.outcome === "regression"
            ? "border-rose-400 bg-rose-50/40 dark:bg-rose-950/30"
            : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900";
      box.className = `rounded border p-2 space-y-1 ${badgeCls}`;

      const hdr = document.createElement("div");
      hdr.className = "font-mono text-[11px] font-bold";
      const targetName = cmp.targets[cIdx]?.label || `Target ${cIdx}`;
      hdr.textContent = `${targetName} · ${cell.outcome.toUpperCase()} (${(cell.pass_rate * 100).toFixed(0)}%)`;
      box.appendChild(hdr);

      const out = document.createElement("pre");
      out.className = "font-mono text-[11px] whitespace-pre-wrap max-h-20 overflow-y-auto";
      out.textContent = cell.sample_output || cell.reason || "(empty)";
      box.appendChild(out);

      cellsGrid.appendChild(box);
    });

    row.appendChild(cellsGrid);
    matrixWrap.appendChild(row);
  });

  container.appendChild(matrixWrap);
}
