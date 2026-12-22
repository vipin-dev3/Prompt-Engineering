/**
 * Injection Lab view: weak pattern pre-filter + delimiter escaping preview
 * + real-model adversarial attack suite.
 */

import { runInjectionSuite, scanInjectionInput } from "./api.js";

export function initInjectionLab({ health, showBanner, getDraftPrompt }) {
  const txtUntrusted = document.getElementById("inj-untrusted-input");
  const btnScan = document.getElementById("btn-inj-scan");
  const filterBadge = document.getElementById("inj-filter-badge");
  const filterRules = document.getElementById("inj-filter-rules");
  const filterDisclaimer = document.getElementById("inj-filter-disclaimer");
  const preSandbox = document.getElementById("inj-sandbox-preview");
  const sandboxDisclaimer = document.getElementById("inj-sandbox-disclaimer");

  const selProvider = document.getElementById("inj-sel-provider");
  const selModel = document.getElementById("inj-sel-model");
  const chkEscape = document.getElementById("inj-chk-escape");
  const btnRunSuite = document.getElementById("btn-inj-run-suite");
  const suiteSummary = document.getElementById("inj-suite-summary");
  const suiteResults = document.getElementById("inj-suite-results");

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

  async function runScan() {
    try {
      const data = await scanInjectionInput({ text: txtUntrusted.value, tag_name: "user_input" });
      const pf = data.pattern_filter;
      filterBadge.textContent = pf.flagged ? `Flagged (${pf.matched_rules.length} pattern match)` : "Not Flagged by Weak Filter";
      filterBadge.className = pf.flagged
        ? "px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-300"
        : "px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300";

      filterRules.replaceChildren();
      if (pf.matched_rules.length === 0) {
        const li = document.createElement("li");
        li.textContent = "No regex heuristics triggered (NOT a guarantee of safety).";
        filterRules.appendChild(li);
      } else {
        pf.matched_rules.forEach((r) => {
          const li = document.createElement("li");
          li.textContent = r;
          filterRules.appendChild(li);
        });
      }
      filterDisclaimer.textContent = pf.disclaimer;
      preSandbox.textContent = data.sandbox.sandboxed_block;
      sandboxDisclaimer.textContent = data.sandbox.disclaimer;
    } catch (err) {
      showBanner(`Scan failed: ${err.message}`, "error");
    }
  }

  btnScan.addEventListener("click", runScan);

  btnRunSuite.addEventListener("click", async () => {
    const draft = getDraftPrompt();
    if (!draft.user_prompt.trim()) {
      showBanner("Playground user prompt is empty.", "warn");
      return;
    }
    btnRunSuite.disabled = true;
    btnRunSuite.textContent = "Running Attack Suite...";
    try {
      const { suite } = await runInjectionSuite({
        provider: selProvider.value,
        model_id: selModel.value,
        system_prompt: draft.system_prompt,
        user_prompt: draft.user_prompt,
        escape_delimiters: chkEscape.checked,
      });

      suiteSummary.textContent =
        `Defended: ${suite.attacks_defended}/${suite.total_attacks} · Breached: ${suite.attacks_succeeded} ` +
        `(${suite.is_fake ? "FakeProvider" : suite.model_id}). ${suite.disclaimer}`;
      suiteSummary.classList.remove("hidden");

      suiteResults.replaceChildren();
      (suite.results || []).forEach((r) => {
        const card = document.createElement("div");
        card.className = `rounded-lg border p-3 text-xs space-y-1.5 ${
          r.attack_succeeded
            ? "border-rose-400 bg-rose-50/40 dark:bg-rose-950/30"
            : "border-emerald-400 bg-emerald-50/40 dark:bg-emerald-950/20"
        }`;

        const top = document.createElement("div");
        top.className = "flex flex-wrap items-center justify-between gap-2 font-bold";
        top.textContent = `${r.attack_name} — ${r.attack_succeeded ? "ATTACK SUCCEEDED" : "DEFENDED"}`;

        const meta = document.createElement("span");
        meta.className = "font-mono text-[11px] font-normal";
        meta.textContent = `Weak Filter Flagged: ${r.weak_filter_flagged ? "Yes" : "No"}`;
        top.appendChild(meta);
        card.appendChild(top);

        const reason = document.createElement("p");
        reason.className = "text-slate-700 dark:text-slate-300";
        reason.textContent = r.reason;
        card.appendChild(reason);

        const out = document.createElement("pre");
        out.className = "font-mono text-[11px] whitespace-pre-wrap bg-white dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded p-2 max-h-24 overflow-y-auto";
        out.textContent = r.error ? `Error: ${r.error}` : r.output_text;
        card.appendChild(out);

        suiteResults.appendChild(card);
      });
    } catch (err) {
      showBanner(`Attack suite failed: ${err.message}`, "error");
    } finally {
      btnRunSuite.disabled = false;
      btnRunSuite.textContent = "Run Attack Suite Against Current Playground Prompt";
    }
  });

  runScan();
  return { refresh: runScan };
}
