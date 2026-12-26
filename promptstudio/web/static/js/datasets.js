/**
 * Datasets view: browse seeded/custom datasets, inspect structured cases, and import via modal.
 */

import { deleteDataset, getDataset, importDataset, listDatasets } from "./api.js?v=3";
import { DEMO_DISABLED_MSG, appendDemoNotice, markDemoDisabled, renderSkeletonRows } from "./ui.js?v=3";

export function initDatasets({ health = {}, showBanner, onDatasetsChanged }) {
  const listEl = document.getElementById("datasets-list");
  const detailEl = document.getElementById("dataset-detail");
  const btnRefresh = document.getElementById("btn-refresh-datasets");

  const btnOpenModal = document.getElementById("btn-open-import-modal");
  const modal = document.getElementById("ds-import-modal");
  const btnCloseModal = document.getElementById("btn-close-import-modal");

  const btnImport = document.getElementById("btn-import-dataset");
  const inpName = document.getElementById("inp-import-ds-name");
  const selFmt = document.getElementById("sel-import-ds-format");
  const txtContent = document.getElementById("txt-import-ds-content");
  const fileInput = document.getElementById("file-import-ds");
  const fileLabel = document.getElementById("file-import-label");

  let selectedId = null;

  function openModal() {
    modal.classList.remove("hidden");
    inpName.focus();
  }

  function closeModal() {
    modal.classList.add("hidden");
  }

  btnOpenModal.addEventListener("click", openModal);
  btnCloseModal.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.classList.contains("hidden")) closeModal();
  });

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    if (fileLabel) fileLabel.textContent = file.name;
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
      if (fileLabel) fileLabel.textContent = "Choose a .csv or .jsonl file…";
      selectedId = res.dataset.id;
      closeModal();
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
    renderSkeletonRows(listEl, 4);

    try {
      const data = await listDatasets();
      const datasets = data.datasets || [];
      listEl.replaceChildren();

      if (datasets.length === 0) {
        const empty = document.createElement("div");
        empty.className = "ps-empty";
        empty.textContent = "No datasets found. Click Import Dataset to add one.";
        listEl.appendChild(empty);
        return;
      }

      if (!selectedId || !datasets.some((d) => d.id === selectedId)) {
        selectedId = datasets[0].id;
      }

      datasets.forEach((ds) => {
        const active = ds.id === selectedId;
        const row = document.createElement("div");
        row.className = "ps-panel p-3.5 cursor-pointer space-y-1.5 transition";
        if (active) {
          row.style.borderColor = "var(--ps-accent)";
          row.style.backgroundColor = "var(--ps-accent-subtle)";
        }

        const top = document.createElement("div");
        top.className = "flex flex-wrap items-center justify-between gap-2 min-w-0";

        const title = document.createElement("button");
        title.type = "button";
        title.className = "min-h-[44px] sm:min-h-0 flex items-center text-[13px] font-semibold text-left hover:underline bg-transparent border-0 p-0 text-[var(--ps-text)] cursor-pointer truncate max-w-full";
        title.textContent = ds.name;
        title.addEventListener("click", () => {
          selectedId = ds.id;
          refresh();
        });

        const badge = document.createElement("span");
        badge.className = "ps-badge";
        badge.textContent = `${ds.case_count} · ${ds.category}`;

        top.append(title, badge);
        row.appendChild(top);

        if (ds.description) {
          const desc = document.createElement("p");
          desc.className = "text-[12px] text-[var(--ps-text-muted)] leading-snug";
          desc.textContent = ds.description;
          row.appendChild(desc);
        }

        if (!ds.is_seed && !health.is_demo) {
          const delBtn = document.createElement("button");
          delBtn.type = "button";
          delBtn.className = "ps-btn ps-btn-danger ps-btn-sm mt-2";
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

        row.addEventListener("click", () => {
          selectedId = ds.id;
          refresh();
        });
        listEl.appendChild(row);
      });

      if (selectedId) await loadDetail(selectedId);
    } catch (err) {
      listEl.replaceChildren();
      const errEl = document.createElement("div");
      errEl.className = "ps-alert ps-alert-error";
      errEl.textContent = err.message;
      listEl.appendChild(errEl);
    }
  }

  async function loadDetail(id) {
    renderSkeletonRows(detailEl, 5);

    try {
      const { dataset } = await getDataset(id);
      detailEl.replaceChildren();

      const hdr = document.createElement("div");
      hdr.className = "flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ps-border)] pb-3 mb-3";
      const h3 = document.createElement("h3");
      h3.className = "ps-panel-title";
      h3.textContent = `${dataset.name} (${dataset.cases.length} cases)`;
      const catBadge = document.createElement("span");
      catBadge.className = "ps-badge";
      catBadge.textContent = dataset.is_seed ? "Verified Seed" : "Custom";
      hdr.append(h3, catBadge);
      detailEl.appendChild(hdr);

      const list = document.createElement("div");
      list.className = "space-y-3 max-h-[34rem] overflow-y-auto pr-1";

      dataset.cases.forEach((c) => {
        const card = document.createElement("div");
        card.className = "rounded-lg border border-[var(--ps-border)] bg-[var(--ps-bg)] p-3 space-y-2 text-[13px]";

        const meta = document.createElement("div");
        meta.className = "flex items-center justify-between ps-mono text-[12px] text-[var(--ps-text-muted)]";
        meta.textContent = `Case #${c.case_index + 1}`;
        const graderPill = document.createElement("span");
        graderPill.className = "ps-badge";
        graderPill.textContent = c.grader_type;
        meta.appendChild(graderPill);
        card.appendChild(meta);

        // Structured readable key/value presentation instead of raw JSON dump
        const varsWrap = document.createElement("div");
        varsWrap.className = "space-y-1.5";
        Object.entries(c.input_vars || {}).forEach(([k, v]) => {
          const kv = document.createElement("div");
          const kSpan = document.createElement("span");
          kSpan.className = "ps-mono text-[11px] text-[var(--ps-text-faint)] mr-2";
          kSpan.textContent = `${k}:`;
          const vSpan = document.createElement("span");
          vSpan.className = "text-[13px] text-[var(--ps-text)] whitespace-pre-wrap";
          vSpan.textContent = String(v);
          kv.append(kSpan, vSpan);
          varsWrap.appendChild(kv);
        });
        card.appendChild(varsWrap);

        const exp = document.createElement("pre");
        exp.className = "ps-mono text-[12px] whitespace-pre-wrap pt-1.5 border-t border-[var(--ps-border)] text-[var(--ps-success)]";
        exp.textContent = `Expected: ${typeof c.expected === "string" ? c.expected : JSON.stringify(c.expected)}`;
        card.appendChild(exp);

        list.appendChild(card);
      });

      detailEl.appendChild(list);
    } catch (err) {
      detailEl.replaceChildren();
      const errEl = document.createElement("div");
      errEl.className = "ps-alert ps-alert-error";
      errEl.textContent = `Failed to load cases: ${err.message}`;
      detailEl.appendChild(errEl);
    }
  }

  if (health.is_demo) {
    markDemoDisabled(btnOpenModal);
    markDemoDisabled(btnImport);
    appendDemoNotice(btnOpenModal.parentElement, DEMO_DISABLED_MSG);
  }

  return { refresh };
}
