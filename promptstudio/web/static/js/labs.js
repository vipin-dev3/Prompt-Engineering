/**
 * Technique Labs view: Few-Shot & Ordering, Direct vs Step-by-Step, Self-Consistency, Prompt Chaining.
 * All labs execute real model/eval runs — zero simulated results.
 */

import {
  fetchLabDefaults,
  listDatasets,
  runChainLab,
  runCotLab,
  runFewShotLab,
  runSelfConsistencyLab,
} from "./api.js";
import { renderComparison } from "./compare.js";

export function initLabs({ health, showBanner }) {
  const selProvider = document.getElementById("labs-sel-provider");
  const selModel = document.getElementById("labs-sel-model");
  const subTabs = document.querySelectorAll(".lab-subtab");
  const subPanels = {
    fewshot: document.getElementById("lab-panel-fewshot"),
    cot: document.getElementById("lab-panel-cot"),
    consistency: document.getElementById("lab-panel-consistency"),
    chain: document.getElementById("lab-panel-chain"),
  };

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

  subTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.labTab;
      subTabs.forEach((b) => {
        const active = b.dataset.labTab === target;
        b.className = active
          ? "lab-subtab px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 text-white"
          : "lab-subtab px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 dark:border-slate-700";
      });
      Object.entries(subPanels).forEach(([k, el]) => el.classList.toggle("hidden", k !== target));
    });
  });

  // Lab 1: Few-Shot & Ordering
  const fsSelDataset = document.getElementById("lab-fs-dataset");
  const fsInpLimit = document.getElementById("lab-fs-limit");
  const fsChkReverse = document.getElementById("lab-fs-reverse");
  const btnRunFs = document.getElementById("btn-lab-run-fewshot");
  const fsResults = document.getElementById("lab-fs-results");

  btnRunFs.addEventListener("click", async () => {
    if (!fsSelDataset.value) return;
    btnRunFs.disabled = true;
    btnRunFs.textContent = "Running Few-Shot Lab...";
    try {
      const limitVal = fsInpLimit.value.trim();
      const res = await runFewShotLab({
        dataset_id: fsSelDataset.value,
        provider: selProvider.value,
        model_id: selModel.value,
        include_reversed: fsChkReverse.checked,
        case_limit: limitVal ? Number.parseInt(limitVal, 10) : null,
      });
      if (res.requires_confirmation) {
        showBanner(
          `Estimated cost $${res.estimate.estimated_max_cost_usd} exceeds limit $${res.estimate.max_cost_limit_usd}. Lower Case Limit to test fewer cases.`,
          "warn"
        );
        return;
      }
      renderComparison(fsResults, res.comparison);
      if (res.note) {
        const noteEl = document.createElement("p");
        noteEl.className = "text-xs text-slate-600 dark:text-slate-300 font-medium";
        noteEl.textContent = res.note;
        fsResults.prepend(noteEl);
      }
    } catch (err) {
      showBanner(`Few-Shot Lab failed: ${err.message}`, "error");
    } finally {
      btnRunFs.disabled = false;
      btnRunFs.textContent = "Run Few-Shot Comparison";
    }
  });

  // Lab 2: Direct vs Step-by-Step
  const cotSelDataset = document.getElementById("lab-cot-dataset");
  const cotInpLimit = document.getElementById("lab-cot-limit");
  const btnRunCot = document.getElementById("btn-lab-run-cot");
  const cotResults = document.getElementById("lab-cot-results");

  btnRunCot.addEventListener("click", async () => {
    if (!cotSelDataset.value) return;
    btnRunCot.disabled = true;
    btnRunCot.textContent = "Running CoT Lab...";
    try {
      const limitVal = cotInpLimit.value.trim();
      const res = await runCotLab({
        dataset_id: cotSelDataset.value,
        provider: selProvider.value,
        model_id: selModel.value,
        case_limit: limitVal ? Number.parseInt(limitVal, 10) : null,
      });
      if (res.requires_confirmation) {
        showBanner(
          `Estimated cost $${res.estimate.estimated_max_cost_usd} exceeds limit $${res.estimate.max_cost_limit_usd}. Lower Case Limit.`,
          "warn"
        );
        return;
      }
      renderComparison(cotResults, res.comparison);
      if (res.note) {
        const noteEl = document.createElement("p");
        noteEl.className = "text-xs text-slate-600 dark:text-slate-300 font-medium";
        noteEl.textContent = res.note;
        cotResults.prepend(noteEl);
      }
    } catch (err) {
      showBanner(`CoT Lab failed: ${err.message}`, "error");
    } finally {
      btnRunCot.disabled = false;
      btnRunCot.textContent = "Run Direct vs Step-by-Step";
    }
  });

  // Lab 3: Self-Consistency
  const scPrompt = document.getElementById("lab-sc-prompt");
  const scSamples = document.getElementById("lab-sc-samples");
  const scTemp = document.getElementById("lab-sc-temp");
  const scExpected = document.getElementById("lab-sc-expected");
  const btnRunSc = document.getElementById("btn-lab-run-sc");
  const scResults = document.getElementById("lab-sc-results");

  btnRunSc.addEventListener("click", async () => {
    if (!scPrompt.value.trim()) {
      showBanner("Enter a reasoning prompt for Self-Consistency.", "warn");
      return;
    }
    btnRunSc.disabled = true;
    btnRunSc.textContent = "Sampling...";
    try {
      const expRaw = scExpected.value.trim();
      const expected = expRaw === "" ? null : Number(expRaw);
      const { result } = await runSelfConsistencyLab({
        provider: selProvider.value,
        model_id: selModel.value,
        user_prompt: scPrompt.value,
        num_samples: Number.parseInt(scSamples.value || "5", 10),
        temperature: Number(scTemp.value || "0.7"),
        expected: Number.isNaN(expected) ? expRaw : expected,
        grader_type: Number.isNaN(expected) ? "exact_match" : "numeric_tolerance",
      });
      renderSelfConsistency(scResults, result);
    } catch (err) {
      showBanner(`Self-Consistency failed: ${err.message}`, "error");
    } finally {
      btnRunSc.disabled = false;
      btnRunSc.textContent = "Run N Samples";
    }
  });

  // Lab 4: Prompt Chaining
  const chainInput = document.getElementById("lab-chain-input");
  const chainStepsJson = document.getElementById("lab-chain-steps-json");
  const btnRunChain = document.getElementById("btn-lab-run-chain");
  const chainResults = document.getElementById("lab-chain-results");

  btnRunChain.addEventListener("click", async () => {
    let steps;
    try {
      steps = JSON.parse(chainStepsJson.value);
    } catch (err) {
      showBanner(`Invalid chain JSON: ${err.message}`, "error");
      return;
    }
    btnRunChain.disabled = true;
    btnRunChain.textContent = "Running Chain...";
    try {
      const { result } = await runChainLab({
        provider: selProvider.value,
        model_id: selModel.value,
        steps,
        initial_vars: { input: chainInput.value },
        escape_delimiters: true,
      });
      renderChainResult(chainResults, result);
    } catch (err) {
      showBanner(`Prompt Chain failed: ${err.message}`, "error");
    } finally {
      btnRunChain.disabled = false;
      btnRunChain.textContent = "Run Prompt Chain";
    }
  });

  async function refresh() {
    try {
      const { datasets } = await listDatasets();
      [fsSelDataset, cotSelDataset].forEach((sel) => {
        sel.replaceChildren();
        (datasets || []).forEach((ds) => {
          const opt = document.createElement("option");
          opt.value = ds.id;
          opt.textContent = `${ds.name} (${ds.case_count} cases)`;
          if (sel === cotSelDataset && ds.name === "multi_step_reasoning") opt.selected = true;
          sel.appendChild(opt);
        });
      });
    } catch {
      // ignore
    }

    if (!chainStepsJson.value.trim()) {
      try {
        const defs = await fetchLabDefaults();
        chainStepsJson.value = JSON.stringify(defs.default_chain, null, 2);
      } catch {
        // ignore
      }
    }
  }

  return { refresh };
}

function renderSelfConsistency(container, res) {
  container.replaceChildren();
  const hdr = document.createElement("div");
  hdr.className = "rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 text-xs space-y-1";
  const title = document.createElement("div");
  title.className = "font-bold";
  const fakeTag = res.is_fake ? " [FakeProvider]" : "";
  title.textContent = `Majority Winner: ${res.winner_answer || "(none)"} (${res.winner_votes}/${res.num_samples} votes, ${(res.agreement_ratio * 100).toFixed(1)}% agreement)${fakeTag}`;
  hdr.appendChild(title);

  const meta = document.createElement("div");
  meta.className = "font-mono text-[11px] text-slate-500";
  const costStr = res.total_cost_usd != null ? `$${Number(res.total_cost_usd).toFixed(6)}` : "unknown";
  meta.textContent = `Tokens: ${res.total_input_tokens} in / ${res.total_output_tokens} out · Mean Latency: ${res.mean_latency_ms ?? "unknown"} ms · Cost: ${costStr}`;
  hdr.appendChild(meta);

  if (res.baseline_sample_grade && res.consensus_grade) {
    const gr = document.createElement("div");
    gr.className = "font-mono text-[11px] font-semibold";
    gr.textContent = `Sample #1: ${res.baseline_sample_grade.passed ? "PASS" : "FAIL"} · Majority Consensus: ${res.consensus_grade.passed ? "PASS" : "FAIL"}`;
    hdr.appendChild(gr);
  }
  container.appendChild(hdr);

  const list = document.createElement("div");
  list.className = "grid grid-cols-1 md:grid-cols-2 gap-2";
  (res.samples || []).forEach((s) => {
    const card = document.createElement("div");
    card.className = "rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs space-y-1";
    const h = document.createElement("div");
    h.className = "font-mono text-[11px] font-bold";
    h.textContent = `Sample #${s.sample_index} -> Answer: ${s.extracted_answer || "(error)"}`;
    card.appendChild(h);

    const out = document.createElement("pre");
    out.className = "font-mono text-[11px] whitespace-pre-wrap max-h-28 overflow-y-auto";
    out.textContent = s.error ? `Error: ${s.error}` : s.raw_output;
    card.appendChild(out);
    list.appendChild(card);
  });
  container.appendChild(list);
}

function renderChainResult(container, res) {
  container.replaceChildren();
  const hdr = document.createElement("div");
  hdr.className = "rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 text-xs font-mono";
  const costStr = res.total_cost_usd != null ? `$${Number(res.total_cost_usd).toFixed(6)}` : "unknown";
  hdr.textContent = `Chain Completed (${res.steps.length} steps${res.is_fake ? ", FakeProvider" : ""}) · Tokens: ${res.total_input_tokens} in / ${res.total_output_tokens} out · Total Latency: ${res.total_latency_ms} ms · Cost: ${costStr}`;
  container.appendChild(hdr);

  (res.steps || []).forEach((st) => {
    const card = document.createElement("div");
    card.className = "rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 text-xs space-y-1.5";
    const title = document.createElement("div");
    title.className = "font-bold";
    title.textContent = `Step ${st.step_index}: ${st.name} (${st.latency_ms} ms)`;
    card.appendChild(title);

    const out = document.createElement("pre");
    out.className = "font-mono text-[11px] whitespace-pre-wrap bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded p-2 max-h-40 overflow-y-auto";
    out.textContent = st.output_text;
    card.appendChild(out);
    container.appendChild(card);
  });
}
