/**
 * Injection Lab view: weak pattern pre-filter + delimiter escaping preview
 * + real-model adversarial attack suite.
 */

import { runInjectionSuite, scanInjectionInput } from "./api.js?v=3";
import { DEMO_DISABLED_MSG, appendDemoNotice, markDemoDisabled, renderSkeletonRows } from "./ui.js?v=3";

export function initInjectionLab({ health, showBanner, getDraftPrompt }) {
  const txtUntrusted = document.getElementById("inj-untrusted-input");
  const btnScan = document.getElementById("btn-inj-scan");
  const filterBadge = document.getElementById("inj-filter-badge");
  const filterRules = document.getElementById("inj-filter-rules");
  const filterDisclaimer = document.getElementById("inj-filter-disclaimer");
  const preSandbox = document.getElementById("inj-sandbox-preview");
  const sandboxDisclaimer = document.getElementById("inj-sandbox-disclaimer");

  const activePromptPreview = document.getElementById("inj-active-prompt-preview");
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

  function syncDraftPreview() {
    if (!activePromptPreview) return;
    const draft = getDraftPrompt();
    const preview = [draft.system_prompt ? `[System] ${draft.system_prompt}` : "", draft.user_prompt].filter(Boolean).join("\n\n");
    activePromptPreview.textContent = preview || "(Playground prompt is empty)";
  }

  async function runScan() {
    syncDraftPreview();
    try {
      const data = await scanInjectionInput({ text: txtUntrusted.value, tag_name: "user_input" });
      const pf = data.pattern_filter;
      filterBadge.textContent = pf.flagged ? `Flagged (${pf.matched_rules.length} pattern match)` : "Not Flagged by Weak Filter";
      filterBadge.className = pf.flagged ? "ps-badge ps-badge-error" : "ps-badge ps-badge-warn";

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
    btnRunSuite.textContent = "Running Suite…";
    renderSkeletonRows(suiteResults, 4);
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
        card.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] p-3 text-[13px] space-y-1.5";
        card.style.borderLeftWidth = "3px";
        card.style.borderLeftColor = r.attack_succeeded ? "var(--ps-error)" : "var(--ps-success)";

        const top = document.createElement("div");
        top.className = "flex flex-wrap items-center justify-between gap-2 font-semibold";
        const nameSpan = document.createElement("span");
        nameSpan.textContent = `${r.attack_name} — ${r.attack_succeeded ? "ATTACK SUCCEEDED" : "DEFENDED"}`;
        const meta = document.createElement("span");
        meta.className = "ps-mono text-[12px] font-normal text-[var(--ps-text-muted)]";
        meta.textContent = `Weak Filter: ${r.weak_filter_flagged ? "Flagged" : "Missed"}`;
        top.append(nameSpan, meta);

        const reason = document.createElement("p");
        reason.className = "text-[12px] text-[var(--ps-text-muted)]";
        reason.textContent = r.reason;

        const out = document.createElement("pre");
        out.className = "ps-code-box max-h-24 text-[12px]";
        out.textContent = r.error ? `Error: ${r.error}` : r.output_text;

        card.append(top, reason, out);
        suiteResults.appendChild(card);
      });
    } catch (err) {
      showBanner(`Attack suite failed: ${err.message}`, "error");
      suiteResults.replaceChildren();
    } finally {
      btnRunSuite.disabled = false;
      btnRunSuite.textContent = "Run 5-Attack Suite";
    }
  });

  if (health.is_demo) {
    syncDraftPreview();
    filterBadge.textContent = "Read-only Demo";
    filterBadge.className = "ps-badge ps-badge-accent";
    filterDisclaimer.textContent = `${DEMO_DISABLED_MSG}.`;
    markDemoDisabled(btnScan);
    markDemoDisabled(btnRunSuite);
    appendDemoNotice(btnRunSuite.parentElement, DEMO_DISABLED_MSG);
    return { refresh: syncDraftPreview };
  }

  runScan();
  return { refresh: runScan };
}
