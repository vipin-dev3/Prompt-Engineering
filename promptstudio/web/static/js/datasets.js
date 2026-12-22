/**
 * Datasets view: browse seeded/custom datasets, inspect cases, and import CSV/JSONL.
 */

import { deleteDataset, getDataset, importDataset, listDatasets } from "./api.js";

export function initDatasets({ showBanner, onDatasetsChanged }) {
  const listEl = document.getElementById("datasets-list");
  const detailEl = document.getElementById("dataset-detail");
  const btnRefresh = document.getElementById("btn-refresh-datasets");
  const btnImport = document.getElementById("btn-import-dataset");
  const inpName = document.getElementById("inp-import-ds-name");
  const selFmt = document.getElementById("sel-import-ds-format");
  const txtContent = document.getElementById("txt-import-ds-content");
  const fileInput = document.getElementById("file-import-ds");

  let selectedId = null;

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    txtContent.value = await file.text();
    if (!inpName.value.trim()) {
      inpName.value = file.name.replace(/\.(csv|jsonl|json)$/i, "");
    }
    if (file.name.toLowerCase().endsWith(".csv")) selFmt.value = "csv";
    if (file.name.toLowerCase().endsWith(".jsonl")) selFmt.value = "jsonl";
  });

  btnImport.addEventListener("click", async () => {
    const name = inpName.value.trim();
    const content = txtContent.value.trim();
    if (!name || !content) {
      showBanner("Provide a dataset name and CSV/JSONL content to import.", "warn");
      return;
    }
    btnImport.disabled = true;
    try {
      const res = await importDataset({
        name,
        format: selFmt.value,
        content,
        category: "custom",
      });
      showBanner(`Imported dataset "${res.dataset.name}" (${res.dataset.cases.length} cases).`, "info");
      inpName.value = "";
      txtContent.value = "";
      selectedId = res.dataset.id;
      await refresh();
      if (onDatasetsChanged) onDatasetsChanged();
    } catch (err) {
      showBanner(`Dataset import failed: ${err.message}`, "error");
    } finally {
      btnImport.disabled = false;
    }
  });

  btnRefresh.addEventListener("click", refresh);

  async function refresh() {
    listEl.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "text-xs text-slate-500 font-mono";
    loading.textContent = "Loading datasets...";
    listEl.appendChild(loading);

    try {
      const data = await listDatasets();
      const datasets = data.datasets || [];
      listEl.replaceChildren();

      if (datasets.length === 0) {
        const empty = document.createElement("p");
        empty.className = "text-xs text-slate-500 py-4 text-center";
        empty.textContent = "No datasets found.";
        listEl.appendChild(empty);
        return;
      }

      if (!selectedId) {
        selectedId = datasets[0].id;
      }

      datasets.forEach((ds) => {
        const row = document.createElement("div");
        row.className = `rounded-lg border p-3 cursor-pointer transition ${
          ds.id === selectedId
            ? "border-indigo-500 bg-indigo-50/70 dark:bg-indigo-950/40"
            : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 hover:border-slate-400"
        }`;

        const top = document.createElement("div");
        top.className = "flex items-center justify-between gap-2";

        const title = document.createElement("button");
        title.type = "button";
        title.className = "text-xs font-bold text-left hover:underline";
        title.textContent = ds.name;
        title.addEventListener("click", () => {
          selectedId = ds.id;
          refresh();
        });

        const badge = document.createElement("span");
        badge.className = "text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300";
        badge.textContent = `${ds.case_count} cases · ${ds.category}`;

        top.appendChild(title);
        top.appendChild(badge);
        row.appendChild(top);

        if (ds.description) {
          const desc = document.createElement("p");
          desc.className = "text-[11px] text-slate-600 dark:text-slate-400 mt-1";
          desc.textContent = ds.description;
          row.appendChild(desc);
        }

        if (!ds.is_seed) {
          const delBtn = document.createElement("button");
          delBtn.type = "button";
          delBtn.className = "mt-2 text-[11px] text-rose-600 dark:text-rose-400 hover:underline";
          delBtn.textContent = "Delete dataset";
          delBtn.addEventListener("click", async (e) => {
            e.stopPropagation();
            try {
              await deleteDataset(ds.id);
              if (selectedId === ds.id) selectedId = null;
              await refresh();
              if (onDatasetsChanged) onDatasetsChanged();
            } catch (err) {
              showBanner(`Delete failed: ${err.message}`, "error");
            }
          });
          row.appendChild(delBtn);
        }

        listEl.appendChild(row);
      });

      if (selectedId) {
        await loadDetail(selectedId);
      }
    } catch (err) {
      listEl.replaceChildren();
      const errEl = document.createElement("p");
      errEl.className = "text-xs text-rose-500";
      errEl.textContent = err.message;
      listEl.appendChild(errEl);
    }
  }

  async function loadDetail(id) {
    detailEl.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "text-xs text-slate-500 font-mono";
    loading.textContent = "Loading cases...";
    detailEl.appendChild(loading);

    try {
      const { dataset } = await getDataset(id);
      detailEl.replaceChildren();

      const hdr = document.createElement("div");
      hdr.className = "flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-2";
      const h3 = document.createElement("h3");
      h3.className = "text-sm font-bold";
      h3.textContent = `${dataset.name} (${dataset.cases.length} cases)`;
      hdr.appendChild(h3);
      detailEl.appendChild(hdr);

      const list = document.createElement("div");
      list.className = "space-y-2 max-h-[32rem] overflow-y-auto pt-2";

      dataset.cases.forEach((c) => {
        const card = document.createElement("div");
        card.className = "rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs space-y-1";

        const meta = document.createElement("div");
        meta.className = "flex items-center justify-between font-mono text-[11px] text-slate-500";
        meta.textContent = `#${c.case_index + 1} · grader: ${c.grader_type}`;
        card.appendChild(meta);

        const inp = document.createElement("pre");
        inp.className = "font-mono text-[11px] whitespace-pre-wrap text-slate-700 dark:text-slate-300";
        inp.textContent = `Inputs: ${JSON.stringify(c.input_vars)}`;
        card.appendChild(inp);

        const exp = document.createElement("pre");
        exp.className = "font-mono text-[11px] whitespace-pre-wrap text-emerald-700 dark:text-emerald-400";
        exp.textContent = `Expected: ${typeof c.expected === "string" ? c.expected : JSON.stringify(c.expected)}`;
        card.appendChild(exp);

        list.appendChild(card);
      });

      detailEl.appendChild(list);
    } catch (err) {
      detailEl.replaceChildren();
      const errEl = document.createElement("p");
      errEl.className = "text-xs text-rose-500";
      errEl.textContent = err.message;
      detailEl.appendChild(errEl);
    }
  }

  return { refresh };
}
