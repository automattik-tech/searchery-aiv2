(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const els = {
    body: document.body,
    dropzone: $("#dropzone"), fileInput: $("#fileInput"), queue: $("#uploadQueue"),
    docList: $("#docList"), docCount: $("#docCount"), docFilter: $("#docFilter"),
    emptyLibrary: $("#emptyLibrary"), status: $("#status"), statusText: $("#statusText"),
    form: $("#queryForm"), input: $("#queryInput"), submit: $(".submit"),
    suggestions: $("#suggestions"), results: $("#results"),
    preview: $("#preview"), previewTitle: $("#previewTitle"), previewMeta: $("#previewMeta"),
    previewBody: $("#previewBody"), previewOpen: $("#previewOpen"), toasts: $("#toasts"),
  };

  const SUGGESTIONS = {
    ask: ["Who wrote this report?", "When is the deadline?", "How much does it cost?", "What is the main finding?"],
    search: ["budget", "project timeline", "contract terms", "meeting notes"],
  };
  const PLACEHOLDER = {
    ask: "Ask a question about your documents…",
    search: "Search across all your documents…",
  };

  let mode = "ask";
  let documents = [];

  // ------------------------------------------------------------ helpers
  const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

  function highlightTerms(text, terms) {
    const safe = escapeHtml(text);
    const usable = (terms || []).filter((t) => t.length > 1).map((t) => escapeRe(escapeHtml(t)));
    if (!usable.length) return safe;
    const re = new RegExp(`\\b(${usable.join("|")})\\w*`, "gi");
    return safe.replace(re, "<mark>$&</mark>");
  }

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  const fileUrl = (name) => `/files/${name.split("/").map(encodeURIComponent).join("/")}`;
  const docType = (name) => (name.split(".").pop() || "").toLowerCase();
  const icon = (name) => `<span class="doc-icon t-${escapeHtml(docType(name))}">${escapeHtml(docType(name))}</span>`;

  function toast(message, kind = "") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    els.toasts.append(el);
    setTimeout(() => el.remove(), 4200);
  }

  async function api(path, options = {}) {
    const res = await fetch(path, options);
    let data = null;
    try { data = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok && !(data && data.results)) {
      throw new Error((data && data.error) || `Request failed (${res.status})`);
    }
    return data;
  }

  // ------------------------------------------------------------ library
  function renderLibrary() {
    const filter = els.docFilter.value.trim().toLowerCase();
    const visible = documents.filter((d) => d.name.toLowerCase().includes(filter));
    els.docCount.textContent = documents.length;
    els.emptyLibrary.hidden = documents.length > 0;
    els.docFilter.hidden = documents.length < 6;

    els.docList.innerHTML = visible.map((d) => {
      const bits = [formatSize(d.size)];
      if (d.pages) bits.push(`${d.pages} page${d.pages > 1 ? "s" : ""}`);
      if (d.words) bits.push(`${d.words.toLocaleString()} words`);
      const warn = d.searchable ? "" : ` · <span class="warn">no text found</span>`;
      const inFolder = d.source === "folder";
      const slash = d.name.lastIndexOf("/");
      const shown = inFolder ? d.name.slice(slash + 1) : d.name;
      const where = inFolder ? `<div class="doc-meta doc-where">${escapeHtml(d.name.slice(0, slash))}</div>` : "";
      return `<li class="doc" data-name="${escapeHtml(d.name)}" title="${escapeHtml(d.name)}">
        ${icon(d.name)}
        <div><div class="doc-name">${escapeHtml(shown)}</div>${where}
             <div class="doc-meta">${bits.join(" · ")}${warn}</div></div>
        <button class="delete" ${inFolder ? "hidden" : ""} aria-label="Delete ${escapeHtml(d.name)}">
          <svg viewBox="0 0 24 24"><path d="M5 7h14M10 11v6m4-6v6M6 7l1 12a2 2 0 002 2h6a2 2 0 002-2l1-12M9 7V5a1 1 0 011-1h4a1 1 0 011 1v2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>
        </button></li>`;
    }).join("");
  }

  async function loadDocuments() {
    try {
      documents = await api("/api/documents");
      renderLibrary();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  els.docFilter.addEventListener("input", renderLibrary);
  els.docList.addEventListener("click", async (e) => {
    const item = e.target.closest(".doc");
    if (!item) return;
    const name = item.dataset.name;
    if (e.target.closest(".delete")) {
      if (!confirm(`Delete "${name}" from your library?`)) return;
      try {
        await api(`/api/documents/${encodeURIComponent(name)}`, { method: "DELETE" });
        item.style.opacity = ".3";
        toast(`Deleted ${name}`);
        await loadDocuments();
      } catch (err) { toast(err.message, "error"); }
      return;
    }
    window.open(fileUrl(name), "_blank", "noopener");
  });

  // ------------------------------------------------------------- upload
  async function upload(files) {
    files = [...files];
    if (!files.length) return;
    const rows = files.map((f) => {
      const row = document.createElement("div");
      row.className = "upload-item";
      row.innerHTML = `<span class="name"></span><span class="state">Indexing…</span>`;
      row.querySelector(".name").textContent = f.name;
      els.queue.append(row);
      return row;
    });

    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    try {
      const data = await api("/api/documents", { method: "POST", body: form });
      data.results.forEach((r, i) => {
        const row = rows[i];
        if (!row) return;
        row.classList.add(r.ok ? "ok" : "err");
        row.querySelector(".state").textContent = r.ok ? (r.warning ? "⚠ no text" : "✓ Ready") : "Failed";
        if (!r.ok) toast(`${r.name}: ${r.error}`, "error");
        else if (r.warning) toast(`${r.name}: ${r.warning}`);
      });
    } catch (err) {
      rows.forEach((row) => { row.classList.add("err"); row.querySelector(".state").textContent = "Failed"; });
      toast(err.message, "error");
    }
    await loadDocuments();
    setTimeout(() => rows.forEach((r) => r.remove()), 2500);
  }

  els.fileInput.addEventListener("change", () => { upload(els.fileInput.files); els.fileInput.value = ""; });
  els.dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); els.fileInput.click(); }
  });
  ["dragenter", "dragover"].forEach((t) => document.addEventListener(t, (e) => {
    e.preventDefault(); els.dropzone.classList.add("drag");
  }));
  ["dragleave", "drop"].forEach((t) => document.addEventListener(t, (e) => {
    e.preventDefault();
    if (t === "drop" || !e.relatedTarget) els.dropzone.classList.remove("drag");
  }));
  document.addEventListener("drop", (e) => upload(e.dataTransfer.files));

  // --------------------------------------------------------------- mode
  function setMode(next) {
    mode = next;
    document.querySelectorAll(".mode-btn").forEach((b) => {
      const on = b.dataset.mode === mode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on);
    });
    const active = document.querySelector(".mode-btn.active");
    const slider = document.querySelector(".mode-slider");
    slider.style.width = `${active.offsetWidth}px`;
    slider.style.transform = `translateX(${active.offsetLeft - 4}px)`;
    els.input.placeholder = PLACEHOLDER[mode];
    els.suggestions.innerHTML = SUGGESTIONS[mode]
      .map((s) => `<button type="button" class="chip">${escapeHtml(s)}</button>`).join("");
  }
  document.querySelectorAll(".mode-btn").forEach((b) => b.addEventListener("click", () => {
    setMode(b.dataset.mode);
    els.input.focus();
  }));
  els.suggestions.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    els.input.value = chip.textContent;
    els.form.requestSubmit();
  });

  // ------------------------------------------------------------- query
  function showLoading() {
    els.body.classList.add("has-results");
    const label = mode === "ask" ? "Reading your documents" : "Searching";
    els.results.innerHTML = `<div class="card"><div class="thinking"><b></b><b></b><b></b>${label}…</div>
      <div class="skeleton"><i></i><i></i><i></i></div></div>`;
  }

  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = els.input.value.trim();
    if (!text) { els.input.focus(); return; }
    if (!documents.length) { toast("Upload some documents first", "error"); return; }

    const url = new URL(location);
    url.searchParams.set("q", text);
    url.searchParams.set("mode", mode);
    history.replaceState(null, "", url);

    els.submit.disabled = true;
    showLoading();
    try {
      if (mode === "ask") {
        renderAnswers(await api("/api/ask", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: text }),
        }));
      } else {
        renderSearch(await api("/api/search", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: text, limit: 10 }),
        }));
      }
    } catch (err) {
      els.results.innerHTML = "";
      toast(err.message, "error");
    } finally {
      els.submit.disabled = false;
    }
  });

  const pageLabel = (p) => (p ? ` · p. ${p}` : "");
  const sourceButton = (doc, page, idx, kind) =>
    `<button class="source-link" data-kind="${kind}" data-idx="${idx}">${icon(doc)}
       ${escapeHtml(doc)}${pageLabel(page)}</button>`;
  const meter = (value, label) => `<span class="confidence">${label}
      <span class="meter"><i style="width:${Math.round(value * 100)}%"></i></span>${Math.round(value * 100)}%</span>`;

  // "0.42s", with where the time went in a tooltip.
  function timeLabel(data) {
    const secs = data.elapsed < 0.1 ? "&lt;0.1s" : `${data.elapsed}s`;
    if (data.cached) return `<span title="Asked before: answered from memory">${secs} · cached</span>`;
    const t = data.timings || {};
    const names = { search: "Search", rerank: "Re-rank", read: "Read" };
    const tip = Object.keys(names).filter((k) => k in t)
      .map((k) => `${names[k]} ${t[k].toFixed(2)}s`).join(" · ");
    return `<span title="${escapeHtml(tip)}">${secs}</span>`;
  }

  let lastAnswers = null;
  let lastSearch = null;

  function renderAnswers(data) {
    lastAnswers = data;
    const { answers, sources } = data;
    let html = "";

    if (answers.length) {
      const [best, ...rest] = answers;
      html += `<article class="card answer-main">
        <div class="answer-label"><svg viewBox="0 0 24 24"><path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z" fill="currentColor"/></svg>Answer</div>
        <p class="answer-text">${escapeHtml(best.answer)}</p>
        <blockquote class="context">${escapeHtml(best.before)}<mark>${escapeHtml(best.highlight)}</mark>${escapeHtml(best.after)}</blockquote>
        <div class="meta-row">${sourceButton(best.document, best.page, 0, "answer")}
          ${meter(best.confidence, "Confidence")}
          ${best.support > 1 ? `<span>Found in ${best.support} passages</span>` : ""}
          ${timeLabel(data)}</div>
      </article>`;
      if (rest.length) {
        html += `<h2 class="section-title">Other possible answers</h2><div class="alt-grid">`;
        html += rest.map((a, i) => `<article class="card answer-alt">
            <p class="answer-text">${escapeHtml(a.answer)}</p>
            <blockquote class="context">${escapeHtml(a.before)}<mark>${escapeHtml(a.highlight)}</mark>${escapeHtml(a.after)}</blockquote>
            <div class="meta-row">${sourceButton(a.document, a.page, i + 1, "answer")}${meter(a.confidence, "")}</div>
          </article>`).join("");
        html += `</div>`;
      }
    } else {
      html += `<article class="card no-answer"><span class="glyph">🔍</span><div>
        <h3>No exact answer found</h3>
        <p>${sources.length ? "These are the passages most related to your question." : "Nothing in your library matches this question yet."}</p>
      </div></article>`;
    }

    if (sources.length) {
      html += `<h2 class="section-title">Sources read</h2>`;
      html += sources.map((s, i) => `<article class="card">
          <p class="snippet">${highlightTerms(s.text.length > 360 ? s.text.slice(0, 360) + " …" : s.text, data.question.split(/\s+/).filter((w) => w.length > 3))}</p>
          <div class="meta-row">${sourceButton(s.document, s.page, i, "source")}${meter(s.score, "Relevance")}</div>
        </article>`).join("");
    }
    els.results.innerHTML = html;
  }

  function renderSearch(data) {
    lastSearch = data;
    const { results, terms } = data;
    if (!results.length) {
      els.results.innerHTML = `<div class="empty-state">
        <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M16 16l5 5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
        <p>No matching documents.</p></div>`;
      return;
    }
    els.results.innerHTML = `<div class="results-head"><h2>${results.length} document${results.length > 1 ? "s" : ""}</h2></div>` +
      results.map((r, i) => `<article class="card">
        <div class="result-title">${icon(r.document)}
          <button data-kind="search" data-idx="${i}" class="open-preview">${escapeHtml(r.document)}</button></div>
        <p class="snippet">${highlightTerms(r.snippet, terms)}</p>
        <div class="meta-row">${meter(r.score, "Relevance")}
          ${r.page ? `<span>Page ${r.page}</span>` : ""}
          ${r.matches > 1 ? `<span>${r.matches} relevant passages</span>` : ""}
          <a class="link" href="${fileUrl(r.document)}" target="_blank" rel="noopener">Open file ↗</a></div>
      </article>`).join("");
  }

  // ------------------------------------------------------------ preview
  function openPreview(title, page, bodyHtml) {
    els.previewTitle.textContent = title;
    els.previewMeta.textContent = page ? `Page ${page}` : "";
    els.previewBody.innerHTML = bodyHtml;
    els.previewOpen.href = fileUrl(title);
    els.preview.showModal();
    const mark = els.previewBody.querySelector("mark");
    if (mark) mark.scrollIntoView({ block: "center" });
  }

  els.results.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-kind]");
    if (!btn) return;
    const i = Number(btn.dataset.idx);
    if (btn.dataset.kind === "answer") {
      const a = lastAnswers.answers[i];
      openPreview(a.document, a.page,
        `${escapeHtml(a.before)}<mark>${escapeHtml(a.highlight)}</mark>${escapeHtml(a.after)}`);
    } else if (btn.dataset.kind === "source") {
      const s = lastAnswers.sources[i];
      openPreview(s.document, s.page, highlightTerms(s.text, lastAnswers.question.split(/\s+/).filter((w) => w.length > 3)));
    } else if (btn.dataset.kind === "search") {
      const r = lastSearch.results[i];
      openPreview(r.document, r.page, highlightTerms(r.snippet, lastSearch.terms));
    }
  });
  $("#previewClose").addEventListener("click", () => els.preview.close());
  els.preview.addEventListener("click", (e) => { if (e.target === els.preview) els.preview.close(); });

  // ------------------------------------------------------- mobile drawer
  $("#openLibrary").addEventListener("click", () => els.body.classList.add("library-open"));
  $("#closeLibrary").addEventListener("click", () => els.body.classList.remove("library-open"));
  document.addEventListener("click", (e) => {
    if (els.body.classList.contains("library-open") && !e.target.closest(".library, #openLibrary")) {
      els.body.classList.remove("library-open");
    }
  });

  // ---------------------------------------------------------- shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement.tagName !== "INPUT") {
      e.preventDefault(); els.input.focus();
    }
    if (e.key === "Escape" && document.activeElement === els.input && !els.input.value) {
      els.body.classList.remove("has-results"); els.results.innerHTML = "";
    }
  });

  // -------------------------------------------------------------- status
  async function pollStatus() {
    try {
      const s = await api("/api/status");
      const states = Object.values(s.models);
      let cls = "ready", text = `Ready · ${s.documents} docs · ${s.passages.toLocaleString()} passages`;
      if (s.indexing) { cls = "loading"; text = "Indexing your library…"; }
      else if (states.includes("error")) { cls = "error"; text = "A model failed to load (see server log)"; }
      else if (states.includes("loading")) { cls = "loading"; text = "Loading AI models…"; }
      els.status.className = `status ${cls}`;
      els.statusText.textContent = text;
      if (cls !== "ready" && cls !== "error") setTimeout(pollStatus, 2000);
      else setTimeout(pollStatus, 30000);
      if (s.documents !== documents.length) loadDocuments();
    } catch {
      els.status.className = "status error";
      els.statusText.textContent = "Server unreachable";
      setTimeout(pollStatus, 5000);
    }
  }

  // ----------------------------------------------------------------- init
  const params = new URLSearchParams(location.search);
  setMode(params.get("mode") === "search" ? "search" : "ask");
  window.addEventListener("resize", () => setMode(mode));
  loadDocuments().then(() => {
    if (params.get("q")) { els.input.value = params.get("q"); els.form.requestSubmit(); }
  });
  pollStatus();
})();
