/**
 * Playground view controller.
 * Security invariant: never insert model outputs, variables, or error text via innerHTML.
 */

import { countTokens, diffPromptVersions, fetchHistory, getPrompt, listPrompts, renderPreview, savePromptVersion, streamPlaygroundRun } from "./api.js";

export function initPlayground({ health, showBanner }) {
  const txtSystem = document.getElementById("txt-system-prompt");
  const txtUser = document.getElementById("txt-user-prompt");
  const chkEscape = document.getElementById("chk-escape-delimiters");
  const txtSchema = document.getElementById("txt-response-schema");
  const varContainer = document.getElementById("variables-container");
  const lblVarCount = document.getElementById("lbl-var-count");
  const preRendered = document.getElementById("pre-rendered-preview");

  const selProvider = document.getElementById("sel-provider");
  const selModel = document.getElementById("sel-model");
  const inpTemp = document.getElementById("inp-temperature");
  const inpMaxTokens = document.getElementById("inp-max-tokens");
  const selThinking = document.getElementById("sel-thinking");

  const btnCountTokens = document.getElementById("btn-count-tokens");
  const preflightInfo = document.getElementById("preflight-token-info");
  const btnRun = document.getElementById("btn-run-stream");
  const btnCopy = document.getElementById("btn-copy-output");

  const lblRunState = document.getElementById("lbl-run-state");
  const errBox = document.getElementById("output-error-box");
  const emptyState = document.getElementById("output-empty-state");
  const preOutput = document.getElementById("pre-model-output");
  const detailsThinking = document.getElementById("details-thinking");
  const preThinking = document.getElementById("pre-thinking-output");

  const metricIn = document.getElementById("metric-input-tokens");
  const metricOut = document.getElementById("metric-output-tokens");
  const metricThink = document.getElementById("metric-thinking-tokens");
  const metricTotal = document.getElementById("metric-total-tokens");
  const metricLatency = document.getElementById("metric-latency");
  const metricCost = document.getElementById("metric-cost");

  const providerBadge = document.getElementById("provider-mode-badge");

  // State for variable values across edits
  const variableValues = {
    message: "Oh great, my package arrived 3 days late and soaked in rain. Truly stellar delivery.",
  };
  let previewTimer = null;
  let isRunning = false;

  // Populate providers & models from /api/health
  if (health.fake_provider_enabled) {
    const fakeOpt = document.createElement("option");
    fakeOpt.value = "fake";
    fakeOpt.textContent = "FakeProvider (Offline Test Only)";
    selProvider.appendChild(fakeOpt);
  }
  if (!health.has_gemini_key && health.fake_provider_enabled) {
    selProvider.value = "fake";
  }

  const models = health.configured_models || [];
  models.forEach((m) => {
    const opt = document.createElement("option");
    opt.value = m;
    const priceInfo = health.pricing && health.pricing[m];
    opt.textContent = priceInfo ? `${m} ($${priceInfo.input_per_1m}/$${priceInfo.output_per_1m} per 1M)` : `${m} (pricing unknown)`;
    if (m === health.default_model) {
      opt.selected = true;
    }
    selModel.appendChild(opt);
  });

  function updateProviderBadge() {
    if (selProvider.value === "fake") {
      providerBadge.textContent = "FAKE PROVIDER ACTIVE";
      providerBadge.className = "px-2 py-0.5 text-[11px] font-mono font-semibold rounded-full bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300 border border-amber-400";
    } else if (!health.has_gemini_key) {
      providerBadge.textContent = "NO GEMINI API KEY";
      providerBadge.className = "px-2 py-0.5 text-[11px] font-mono font-semibold rounded-full bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-300 border border-rose-400";
    } else {
      providerBadge.textContent = "GEMINI LIVE";
      providerBadge.className = "px-2 py-0.5 text-[11px] font-mono font-semibold rounded-full bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-400";
    }
  }
  updateProviderBadge();
  selProvider.addEventListener("change", updateProviderBadge);

  async function refreshPreview() {
    try {
      const data = await renderPreview({
        user_prompt: txtUser.value,
        variables: variableValues,
        escape_delimiters: chkEscape.checked,
      });
      syncVariableInputs(data.detected_variables);
      preRendered.textContent = data.rendered_user_prompt;
    } catch (err) {
      preRendered.textContent = `Preview error: ${err.message}`;
    }
  }

  function syncVariableInputs(varNames) {
    lblVarCount.textContent = `${varNames.length} detected`;
    // Preserve focus if user is currently typing in one of the variable inputs
    const activeName = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.varName : null;

    if (varNames.length === 0) {
      varContainer.replaceChildren();
      const emptyMsg = document.createElement("p");
      emptyMsg.className = "text-xs text-slate-500 dark:text-slate-400";
      emptyMsg.textContent = "No {{variables}} detected in the user prompt.";
      varContainer.appendChild(emptyMsg);
      return;
    }

    // Only rebuild DOM if the variable name list actually changed
    const existingNames = Array.from(varContainer.querySelectorAll("[data-var-name]")).map((el) => el.dataset.varName);
    const unchanged =
      existingNames.length === varNames.length &&
      existingNames.every((name, idx) => name === varNames[idx]);
    if (unchanged) return;

    varContainer.replaceChildren();
    varNames.forEach((name) => {
      const wrapper = document.createElement("div");
      wrapper.className = "space-y-1";

      const label = document.createElement("label");
      label.className = "block text-[11px] font-mono font-semibold text-slate-700 dark:text-slate-300";
      label.htmlFor = `var-input-${name}`;
      label.textContent = `{{${name}}}`;

      const input = document.createElement("textarea");
      input.id = `var-input-${name}`;
      input.rows = 2;
      input.dataset.varName = name;
      input.className = "w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2 text-xs font-mono";
      input.placeholder = `Value for ${name}...`;
      input.value = variableValues[name] ?? "";
      input.addEventListener("input", () => {
        variableValues[name] = input.value;
        schedulePreview();
      });
      input.addEventListener("keydown", handleShortcut);

      wrapper.appendChild(label);
      wrapper.appendChild(input);
      varContainer.appendChild(wrapper);

      if (activeName === name) {
        input.focus();
      }
    });
  }

  function schedulePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(refreshPreview, 120);
  }

  txtUser.addEventListener("input", schedulePreview);
  chkEscape.addEventListener("change", refreshPreview);

  function parseOptionalSchema() {
    const raw = txtSchema.value.trim();
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw);
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
        throw new Error("Response schema must be a JSON object.");
      }
      return parsed;
    } catch (err) {
      throw new Error(`Invalid JSON Schema: ${err.message}`);
    }
  }

  function buildPayload() {
    const schema = parseOptionalSchema();
    const tempVal = inpTemp.value.trim();
    const maxTokVal = inpMaxTokens.value.trim();
    return {
      provider: selProvider.value,
      model_id: selModel.value,
      system_prompt: txtSystem.value,
      user_prompt: txtUser.value,
      variables: { ...variableValues },
      escape_delimiters: chkEscape.checked,
      temperature: tempVal === "" ? null : Number(tempVal),
      max_output_tokens: maxTokVal === "" ? null : Number.parseInt(maxTokVal, 10),
      thinking_level: selThinking.value || null,
      response_schema: schema,
    };
  }

  btnCountTokens.addEventListener("click", async () => {
    preflightInfo.textContent = "Counting input tokens...";
    try {
      const res = await countTokens({
        provider: selProvider.value,
        model_id: selModel.value,
        system_prompt: txtSystem.value,
        user_prompt: txtUser.value,
        variables: { ...variableValues },
        escape_delimiters: chkEscape.checked,
      });
      if (!res.measured) {
        preflightInfo.textContent = `Pre-flight input tokens: unavailable (${res.reason})`;
        return;
      }
      const costStr =
        res.estimated_input_cost_usd === null
          ? "unknown"
          : `$${res.estimated_input_cost_usd.toFixed(6)}`;
      const fakeTag = res.is_fake ? " [FakeProvider]" : "";
      preflightInfo.textContent = `Pre-flight input tokens: ${res.input_tokens} (est. input cost: ${costStr})${fakeTag}`;
    } catch (err) {
      preflightInfo.textContent = `Pre-flight token check failed: ${err.message}`;
    }
  });

  function resetMetrics() {
    metricIn.textContent = "—";
    metricOut.textContent = "—";
    metricThink.textContent = "—";
    metricTotal.textContent = "—";
    metricLatency.textContent = "—";
    metricCost.textContent = "—";
  }

  function formatMetricValue(val) {
    return val === null || val === undefined ? "unknown" : String(val);
  }

  async function runPrompt() {
    if (isRunning) return;
    errBox.classList.add("hidden");
    errBox.textContent = "";

    let payload;
    try {
      payload = buildPayload();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      return;
    }

    if (!payload.user_prompt.trim()) {
      errBox.textContent = "User prompt cannot be empty.";
      errBox.classList.remove("hidden");
      return;
    }

    isRunning = true;
    btnRun.disabled = true;
    btnRun.textContent = "Running...";
    lblRunState.textContent = "Streaming...";
    emptyState.classList.add("hidden");
    preOutput.classList.remove("hidden");
    preOutput.textContent = "";
    detailsThinking.classList.add("hidden");
    preThinking.textContent = "";
    btnCopy.classList.add("hidden");
    resetMetrics();

    try {
      await streamPlaygroundRun(payload, {
        onChunk: ({ delta_text, delta_thinking }) => {
          if (delta_text) {
            preOutput.textContent += delta_text;
          }
          if (delta_thinking) {
            detailsThinking.classList.remove("hidden");
            preThinking.textContent += delta_thinking;
          }
        },
        onDone: ({ response }) => {
          preOutput.textContent = response.text;
          if (response.thinking_text) {
            detailsThinking.classList.remove("hidden");
            preThinking.textContent = response.thinking_text;
          }
          const u = response.usage || {};
          metricIn.textContent = formatMetricValue(u.input_tokens);
          metricOut.textContent = formatMetricValue(u.output_tokens);
          metricThink.textContent = formatMetricValue(u.thinking_tokens);
          metricTotal.textContent = formatMetricValue(u.total_tokens);
          metricLatency.textContent = response.latency_ms != null ? `${response.latency_ms.toFixed(1)} ms` : "unknown";
          metricCost.textContent =
            u.estimated_cost_usd === null || u.estimated_cost_usd === undefined
              ? "unknown"
              : `$${u.estimated_cost_usd.toFixed(6)}`;
          lblRunState.textContent = response.is_fake ? "Done (FakeProvider)" : "Done";
          btnCopy.classList.remove("hidden");
        },
        onError: ({ error }) => {
          errBox.textContent = error || "Stream error occurred.";
          errBox.classList.remove("hidden");
          lblRunState.textContent = "Error";
        },
      });
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      lblRunState.textContent = "Error";
      if (!preOutput.textContent) {
        preOutput.classList.add("hidden");
        emptyState.classList.remove("hidden");
      }
    } finally {
      isRunning = false;
      btnRun.disabled = false;
      btnRun.textContent = "Run Prompt";
    }
  }

  btnRun.addEventListener("click", runPrompt);

  function handleShortcut(event) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      runPrompt();
    }
  }
  txtSystem.addEventListener("keydown", handleShortcut);
  txtUser.addEventListener("keydown", handleShortcut);

  btnCopy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(preOutput.textContent);
      showBanner("Output copied to clipboard.", "info");
    } catch {
      showBanner("Clipboard copy failed. Select text manually.", "error");
    }
  });

  // Initial render
  refreshPreview();

  // ---- Versioning & Diff Controls ----
  const selSavedPrompt = document.getElementById("sel-saved-prompt");
  const inpSaveName = document.getElementById("inp-save-prompt-name");
  const inpSaveNotes = document.getElementById("inp-save-version-notes");
  const btnSaveVersion = document.getElementById("btn-save-version");
  const versionsListEl = document.getElementById("prompt-versions-list");
  const selDiffA = document.getElementById("sel-diff-a");
  const selDiffB = document.getElementById("sel-diff-b");
  const btnRunDiff = document.getElementById("btn-run-diff");
  const preDiffOutput = document.getElementById("pre-version-diff");

  async function refreshPromptsList(selectName = null) {
    try {
      const data = await listPrompts();
      const prompts = data.prompts || [];
      selSavedPrompt.replaceChildren();
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = prompts.length ? "Select saved prompt..." : "No saved prompts yet";
      selSavedPrompt.appendChild(placeholder);

      prompts.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.name;
        opt.textContent = `${p.name} (${p.version_count} versions)`;
        if (selectName && p.name === selectName) opt.selected = true;
        selSavedPrompt.appendChild(opt);
      });

      if (selectName) {
        await loadPromptVersions(selectName);
      }
    } catch {
      // Non-fatal on initial load
    }
  }

  async function loadPromptVersions(promptName) {
    versionsListEl.replaceChildren();
    selDiffA.replaceChildren();
    selDiffB.replaceChildren();
    if (!promptName) return;

    try {
      const { prompt } = await getPrompt(promptName);
      const versions = prompt.versions || [];
      versions.forEach((v, idx) => {
        const row = document.createElement("div");
        row.className = "flex items-center justify-between gap-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs";

        const label = document.createElement("span");
        label.className = "font-mono truncate";
        label.textContent = `v${v.version_number} · ${v.model_id}${v.notes ? " — " + v.notes : ""}`;

        const loadBtn = document.createElement("button");
        loadBtn.type = "button";
        loadBtn.className = "px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-800 hover:bg-indigo-600 hover:text-white font-semibold shrink-0";
        loadBtn.textContent = "Load";
        loadBtn.addEventListener("click", () => {
          txtSystem.value = v.system_prompt;
          txtUser.value = v.user_prompt;
          inpSaveName.value = prompt.name;
          if (v.model_id) selModel.value = v.model_id;
          refreshPreview();
          showBanner(`Loaded ${prompt.name} v${v.version_number} (immutable).`, "info");
        });

        row.appendChild(label);
        row.appendChild(loadBtn);
        versionsListEl.appendChild(row);

        const optA = document.createElement("option");
        optA.value = v.id;
        optA.textContent = `v${v.version_number}`;
        if (idx === Math.min(1, versions.length - 1)) optA.selected = true;
        selDiffA.appendChild(optA);

        const optB = document.createElement("option");
        optB.value = v.id;
        optB.textContent = `v${v.version_number}`;
        if (idx === 0) optB.selected = true;
        selDiffB.appendChild(optB);
      });
    } catch (err) {
      showBanner(`Failed to load prompt versions: ${err.message}`, "error");
    }
  }

  selSavedPrompt.addEventListener("change", () => {
    if (selSavedPrompt.value) {
      inpSaveName.value = selSavedPrompt.value;
      loadPromptVersions(selSavedPrompt.value);
    }
  });

  btnSaveVersion.addEventListener("click", async () => {
    const name = inpSaveName.value.trim();
    if (!name) {
      showBanner("Enter a prompt name before saving a version.", "warn");
      return;
    }
    if (!txtUser.value.trim()) {
      showBanner("User prompt cannot be empty.", "warn");
      return;
    }
    btnSaveVersion.disabled = true;
    try {
      const { version } = await savePromptVersion({
        name,
        system_prompt: txtSystem.value,
        user_prompt: txtUser.value,
        model_id: selModel.value,
        params: {
          temperature: inpTemp.value.trim() === "" ? null : Number(inpTemp.value),
          max_output_tokens: inpMaxTokens.value.trim() === "" ? null : Number.parseInt(inpMaxTokens.value, 10),
          thinking_level: selThinking.value || null,
        },
        notes: inpSaveNotes.value.trim(),
      });
      inpSaveNotes.value = "";
      showBanner(`Saved immutable version ${version.prompt_name} v${version.version_number}.`, "info");
      await refreshPromptsList(version.prompt_name);
    } catch (err) {
      showBanner(`Failed to save version: ${err.message}`, "error");
    } finally {
      btnSaveVersion.disabled = false;
    }
  });

  btnRunDiff.addEventListener("click", async () => {
    if (!selDiffA.value || !selDiffB.value) {
      showBanner("Select two versions to diff.", "warn");
      return;
    }
    try {
      const diff = await diffPromptVersions(selDiffA.value, selDiffB.value);
      const parts = [];
      if (diff.system_diff) parts.push(diff.system_diff);
      if (diff.user_diff) parts.push(diff.user_diff);
      if (diff.model_changed) {
        parts.push(`Model: ${diff.version_a.model_id} -> ${diff.version_b.model_id}`);
      }
      preDiffOutput.textContent = parts.length ? parts.join("\n\n") : "No differences between selected versions.";
      preDiffOutput.classList.remove("hidden");
    } catch (err) {
      showBanner(`Diff failed: ${err.message}`, "error");
    }
  });

  refreshPromptsList();

  return {
    getDraftPrompt: () => ({
      system_prompt: txtSystem.value,
      user_prompt: txtUser.value,
    }),
    setDraftPrompt: ({ system_prompt, user_prompt }) => {
      if (system_prompt !== undefined) txtSystem.value = system_prompt;
      if (user_prompt !== undefined) txtUser.value = user_prompt;
      refreshPreview();
    },
  };
}

export async function loadRunHistory() {
  const container = document.getElementById("history-list");
  container.replaceChildren();
  const loading = document.createElement("p");
  loading.className = "text-slate-500 font-mono";
  loading.textContent = "Loading run history...";
  container.appendChild(loading);

  try {
    const data = await fetchHistory(25);
    const runs = data.runs || [];
    container.replaceChildren();

    if (runs.length === 0) {
      const empty = document.createElement("p");
      empty.className = "text-slate-500 dark:text-slate-400 py-4 text-center";
      empty.textContent = "No playground runs recorded yet.";
      container.appendChild(empty);
      return;
    }

    runs.forEach((run) => {
      const card = document.createElement("article");
      card.className = "rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 space-y-1.5";

      const header = document.createElement("div");
      header.className = "flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]";

      const left = document.createElement("span");
      left.className = "font-bold";
      left.textContent = `${run.model_id} (${run.provider}) · ${run.status.toUpperCase()}`;

      const right = document.createElement("span");
      right.className = "text-slate-500";
      const cost = run.estimated_cost_usd == null ? "unknown" : `$${Number(run.estimated_cost_usd).toFixed(6)}`;
      const lat = run.latency_ms == null ? "unknown" : `${Number(run.latency_ms).toFixed(1)} ms`;
      const tok = run.total_tokens == null ? "unknown" : `${run.total_tokens} tok`;
      right.textContent = `${tok} · ${lat} · ${cost}`;

      header.appendChild(left);
      header.appendChild(right);
      card.appendChild(header);

      const promptPreview = document.createElement("p");
      promptPreview.className = "font-mono text-slate-600 dark:text-slate-400 truncate";
      promptPreview.textContent = `Prompt: ${run.rendered_user_prompt}`;
      card.appendChild(promptPreview);

      const body = document.createElement("pre");
      body.className = "font-mono whitespace-pre-wrap text-slate-800 dark:text-slate-200 max-h-28 overflow-y-auto";
      body.textContent = run.status === "error" ? `Error: ${run.error_message || "Unknown error"}` : run.output_text;
      card.appendChild(body);

      container.appendChild(card);
    });
  } catch (err) {
    container.replaceChildren();
    const errEl = document.createElement("p");
    errEl.className = "text-rose-600 dark:text-rose-400";
    errEl.textContent = `Failed to load history: ${err.message}`;
    container.appendChild(errEl);
  }
}
