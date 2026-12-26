/**
 * API client helpers for PromptStudio.
 */

export async function fetchHealth() {
  return requestJson("/api/health");
}

// Prompt Optimizer (Home Screen)
export async function fetchOptimizerSamples() {
  return requestJson("/api/optimizer/samples");
}

export async function runOptimizer(payload) {
  return requestJson("/api/optimizer/optimize", { method: "POST", body: JSON.stringify(payload) });
}

export async function runOptimizerBoth(payload) {
  return requestJson("/api/optimizer/run-both", { method: "POST", body: JSON.stringify(payload) });
}

export async function fetchOptimizerHistory(limit = 20) {
  return requestJson(`/api/optimizer/history?limit=${encodeURIComponent(limit)}`);
}

export async function fetchOptimizerRun(runId) {
  return requestJson(`/api/optimizer/history/${encodeURIComponent(runId)}`);
}

export async function renderPreview(payload) {
  return requestJson("/api/playground/render", { method: "POST", body: JSON.stringify(payload) });
}

export async function countTokens(payload) {
  return requestJson("/api/playground/count-tokens", { method: "POST", body: JSON.stringify(payload) });
}

export async function fetchHistory(limit = 20) {
  return requestJson(`/api/playground/history?limit=${encodeURIComponent(limit)}`);
}

// Prompts & immutable versions
export async function listPrompts() {
  return requestJson("/api/prompts");
}

export async function getPrompt(identifier) {
  return requestJson(`/api/prompts/${encodeURIComponent(identifier)}`);
}

export async function savePromptVersion(payload) {
  return requestJson("/api/prompts/versions", { method: "POST", body: JSON.stringify(payload) });
}

export async function diffPromptVersions(aId, bId) {
  return requestJson(`/api/prompts/diff?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`);
}

// Datasets
export async function listDatasets() {
  return requestJson("/api/datasets");
}

export async function getDataset(identifier) {
  return requestJson(`/api/datasets/${encodeURIComponent(identifier)}`);
}

export async function importDataset(payload) {
  return requestJson("/api/datasets/import", { method: "POST", body: JSON.stringify(payload) });
}

export async function deleteDataset(datasetId) {
  return requestJson(`/api/datasets/${encodeURIComponent(datasetId)}`, { method: "DELETE" });
}

// Evaluations
export async function listEvalRuns(limit = 30) {
  return requestJson(`/api/evals?limit=${encodeURIComponent(limit)}`);
}

export async function getEvalRun(runId) {
  return requestJson(`/api/evals/${encodeURIComponent(runId)}`);
}

export async function runEvaluation(payload) {
  return requestJson("/api/evals/run", { method: "POST", body: JSON.stringify(payload) });
}

// Compare
export async function compareExistingRuns(runIds) {
  const qs = runIds.map((id) => `run_ids=${encodeURIComponent(id)}`).join("&");
  return requestJson(`/api/compare/runs?${qs}`);
}

export async function runAndCompare(payload) {
  return requestJson("/api/compare/execute", { method: "POST", body: JSON.stringify(payload) });
}

// Technique Labs
export async function fetchLabDefaults() {
  return requestJson("/api/labs/defaults");
}

export async function runFewShotLab(payload) {
  return requestJson("/api/labs/few-shot", { method: "POST", body: JSON.stringify(payload) });
}

export async function runCotLab(payload) {
  return requestJson("/api/labs/cot", { method: "POST", body: JSON.stringify(payload) });
}

export async function runSelfConsistencyLab(payload) {
  return requestJson("/api/labs/self-consistency", { method: "POST", body: JSON.stringify(payload) });
}

export async function runChainLab(payload) {
  return requestJson("/api/labs/chain", { method: "POST", body: JSON.stringify(payload) });
}

// Assistant
export async function checkStructure(payload) {
  return requestJson("/api/assistant/structure-check", { method: "POST", body: JSON.stringify(payload) });
}

export async function requestRewrite(payload) {
  return requestJson("/api/assistant/rewrite", { method: "POST", body: JSON.stringify(payload) });
}

// Injection Lab
export async function scanInjectionInput(payload) {
  return requestJson("/api/injection/scan", { method: "POST", body: JSON.stringify(payload) });
}

export async function runInjectionSuite(payload) {
  return requestJson("/api/injection/run-suite", { method: "POST", body: JSON.stringify(payload) });
}

// Templates
export async function listTemplates() {
  return requestJson("/api/templates");
}

export async function renderTemplate(payload) {
  return requestJson("/api/templates/render", { method: "POST", body: JSON.stringify(payload) });
}

/**
 * Stream SSE events from POST /api/playground/stream.
 */
export async function streamPlaygroundRun(payload, { onChunk, onDone, onError }) {
  const resp = await fetch("/api/playground/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!resp.ok) {
    const detail = await safeErrorDetail(resp);
    throw new Error(detail);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIdx;
    while ((sepIdx = buffer.indexOf("\n\n")) !== -1) {
      const rawEvent = buffer.slice(0, sepIdx);
      buffer = buffer.slice(sepIdx + 2);
      dispatchSseEvent(rawEvent, { onChunk, onDone, onError });
    }
  }

  if (buffer.trim()) {
    dispatchSseEvent(buffer, { onChunk, onDone, onError });
  }
}

async function requestJson(url, options = {}) {
  const headers = options.body ? { "Content-Type": "application/json", ...(options.headers || {}) } : (options.headers || {});
  const resp = await fetch(url, { ...options, headers });
  if (!resp.ok) {
    throw new Error(await safeErrorDetail(resp));
  }
  return resp.json();
}

function dispatchSseEvent(rawEvent, { onChunk, onDone, onError }) {
  let eventName = "message";
  const dataLines = [];

  for (const line of rawEvent.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }

  if (dataLines.length === 0) return;
  let parsed;
  try {
    parsed = JSON.parse(dataLines.join("\n"));
  } catch {
    return;
  }

  if (eventName === "chunk" && onChunk) {
    onChunk(parsed);
  } else if (eventName === "done" && onDone) {
    onDone(parsed);
  } else if (eventName === "error" && onError) {
    onError(parsed);
  }
}

async function safeErrorDetail(resp) {
  try {
    const body = await resp.json();
    return body.detail || `Request failed (${resp.status})`;
  } catch {
    return `Request failed (${resp.status})`;
  }
}
