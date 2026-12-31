(() => {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const els = {
    body: document.body, form: $("#searchForm"), input: $("#searchInput"), fileInput: $("#fileInput"),
    progress: $("#progress"), progressFill: $("#progressFill"), progressText: $("#progressText"),
    head: $("#viewHead"), chips: $("#chips"), gallery: $("#gallery"), sentinel: $("#sentinel"),
    viewer: $("#viewer"), viewerImg: $("#viewerImg"), infoName: $("#infoName"), infoList: $("#infoList"),
    prev: $("#prevBtn"), next: $("#nextBtn"), similarBtn: $("#similarBtn"), downloadBtn: $("#downloadBtn"),
    deleteBtn: $("#deleteBtn"), toasts: $("#toasts"),
  };

  const SUGGESTIONS = ["beach", "sunset", "food", "dog", "cat", "snow", "people smiling", "flowers", "a car", "a receipt"];
  const UPLOAD_BATCH = 20;
  const RENDER_BATCH = 150;

  let view = { mode: "browse" };   // browse | search | similar
  let viewList = [];               // photos the viewer can step through
  let viewerIndex = -1;
  let photoCount = null;
  let lastStatus = null;

  // ------------------------------------------------------------ helpers
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const thumbUrl = (id) => `/thumb/${id}`;
  const photoUrl = (id) => `/photo/${id}`;

  function toast(message, kind = "", ms = 4200) {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    els.toasts.append(el);
    setTimeout(() => el.remove(), ms);
    return el;
  }

  async function api(path, options = {}) {
    const res = await fetch(path, options);
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
    return data;
  }

  const monthLabel = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" });
  const fullDate = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "long", timeStyle: "short" });
  const formatSize = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.round(b / 1024)} KB`);
  const plural = (n, one, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

  // ---------------------------------------------------------- rendering
  // Sections are rendered a batch at a time as you scroll, so libraries
  // with thousands of photos stay quick.
  let queue = [];
  const observer = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) renderMore();
  }, { rootMargin: "1200px" });
  observer.observe(els.sentinel);

  function tile(photo) {
    const r = Math.max(0.4, Math.min(3, (photo.width || 4) / (photo.height || 3)));
    const label = photo.date_is_taken ? new Date(photo.date).toLocaleDateString() : "";
    return `<button class="tile" style="--r:${r.toFixed(3)}" data-id="${photo.id}" title="${esc(photo.name)}">
      <img src="${thumbUrl(photo.id)}" loading="lazy" decoding="async" alt="${esc(photo.name)}">
      ${label ? `<span class="tag">${esc(label)}</span>` : ""}</button>`;
  }

  function setSections(sections) {
    els.gallery.innerHTML = "";
    queue = sections.map((s) => ({ ...s, offset: 0, grid: null }));
    viewList = sections.flatMap((s) => s.items);
    renderMore();
  }

  function addSection(section) {
    queue.push({ ...section, offset: 0, grid: null });
    viewList = viewList.concat(section.items);
    renderMore();
  }

  function renderMore() {
    let budget = RENDER_BATCH;
    for (const s of queue) {
      if (s.offset >= s.items.length) continue;
      if (!s.grid) {
        if (s.title) {
          const h = document.createElement("h3");
          h.className = "group-title";
          h.innerHTML = `${esc(s.title)}${s.note ? `<span>${esc(s.note)}</span>` : ""}`;
          els.gallery.append(h);
        }
        s.grid = document.createElement("div");
        s.grid.className = `grid${s.weak ? " weak" : ""}`;
        els.gallery.append(s.grid);
      }
      const slice = s.items.slice(s.offset, s.offset + budget);
      s.grid.insertAdjacentHTML("beforeend", slice.map(tile).join(""));
      s.offset += slice.length;
      budget -= slice.length;
      if (budget <= 0) return;
    }
  }

  function skeleton() {
    els.gallery.innerHTML = `<div class="skeleton-grid">${"<i></i>".repeat(8)}</div>`;
  }

  function setHead(html) { els.head.innerHTML = html; }

  function setChips(show) {
    els.chips.innerHTML = show
      ? SUGGESTIONS.map((s) => `<button type="button" class="chip">${esc(s)}</button>`).join("")
      : "";
  }

  // --------------------------------------------------------------- views
  async function showBrowse() {
    view = { mode: "browse" };
    history.replaceState(null, "", location.pathname);
    els.input.value = "";
    try {
      const photos = await api("/api/photos");
      if (view.mode !== "browse") return;
      photoCount = photos.length;
      if (!photos.length) return showEmptyLibrary();
      setHead(`<h1>All photos</h1><span class="sub">${plural(photos.length, "photo")}</span>`);
      setChips(true);
      const groups = [];
      for (const p of photos) {
        const label = monthLabel(p.date);
        if (!groups.length || groups[groups.length - 1].title !== label) groups.push({ title: label, items: [] });
        groups[groups.length - 1].items.push(p);
      }
      groups.forEach((g) => { g.note = plural(g.items.length, "photo"); });
      setSections(groups);
    } catch (err) { toast(err.message, "error"); }
  }

  function showEmptyLibrary() {
    setHead("");
    setChips(false);
    const folders = lastStatus && lastStatus.folders.length
      ? `Watching: ${lastStatus.folders.map(esc).join(", ")}`
      : `To search photos already on your computer without copying them, start the app with
         <code>SEARCHERY_PHOTO_FOLDERS=~/Pictures</code>.`;
    const indexing = lastStatus && lastStatus.indexing.running;
    els.gallery.innerHTML = `<div class="empty">
      <svg class="art" viewBox="0 0 64 64" aria-hidden="true"><rect x="6" y="12" width="44" height="36" rx="7" fill="none" stroke="currentColor" stroke-width="3.5"/><path d="M12 42l11-12 8 8 6-6 9 10" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/><circle cx="36" cy="23" r="3.5" fill="currentColor"/><circle cx="47" cy="45" r="9" fill="var(--bg)" stroke="currentColor" stroke-width="3.5"/><path d="M53.5 51.5l5 5" stroke="currentColor" stroke-width="4" stroke-linecap="round"/></svg>
      <h2>${indexing ? "Indexing your photos…" : "Find any photo by describing it"}</h2>
      <p>${indexing ? "Photos will appear here as they're processed."
        : "Add photos, then search for things like “dog on the beach” or “birthday cake”. No tags or captions needed."}</p>
      ${indexing ? "" : `<label class="upload-btn"><input type="file" multiple accept="image/*" class="empty-input">
        <svg viewBox="0 0 24 24"><path d="M12 16V4m0 0l-5 5m5-5l5 5M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        <span>Add photos</span></label>`}
      <small>Or drag photos anywhere onto this page. Everything stays on your computer.<br>${folders}</small>
    </div>`;
    const input = els.gallery.querySelector(".empty-input");
    if (input) input.addEventListener("change", () => upload(input.files));
  }

  async function showSearch(query) {
    view = { mode: "search", query };
    const url = new URL(location);
    url.searchParams.set("q", query);
    history.replaceState(null, "", url);
    setChips(false);
    setHead(`<button class="back" aria-label="Back to all photos">←</button>
      <h1>“${esc(query)}”</h1><span class="sub">Searching…</span>`);
    skeleton();
    try {
      const data = await api("/api/search", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query }),
      });
      if (view.mode !== "search" || view.query !== query) return;
      renderRanked(data, query);
    } catch (err) {
      els.gallery.innerHTML = "";
      toast(err.message, "error");
    }
  }

  function renderRanked(data, title, refPhoto) {
    const strong = data.results.slice(0, data.strong);
    const weak = data.results.slice(data.strong);
    const [one, many] = refPhoto ? ["similar photo", "similar photos"] : ["match", "matches"];
    const ref = refPhoto ? `<img class="ref" src="${thumbUrl(refPhoto.id)}" alt="">` : "";
    setHead(`<button class="back" aria-label="Back to all photos">←</button>${ref}
      <h1>${refPhoto ? "Similar photos" : `“${esc(title)}”`}</h1>
      <span class="sub">${strong.length ? plural(strong.length, one, many) : `No clear ${many}`}</span>`);
    if (!data.results.length) {
      els.gallery.innerHTML = `<div class="empty"><h2>No photos yet</h2><p>Add some photos to search them.</p></div>`;
      viewList = [];
      return;
    }
    setSections(strong.length ? [{ items: strong }] : []);
    if (!strong.length) {
      els.gallery.innerHTML = `<div class="empty"><h2>Nothing clearly matches</h2>
        <p>Try describing it differently, for example what's in the photo or where it was taken.</p></div>`;
    }
    if (weak.length) {
      const btn = document.createElement("button");
      btn.className = "more-btn";
      btn.textContent = `Show ${plural(weak.length, "more possible match", "more possible matches")}`;
      btn.addEventListener("click", () => {
        btn.remove();
        addSection({ title: "Possible matches", note: "less likely, best first", items: weak, weak: true });
      });
      els.gallery.append(btn);
    }
  }

  async function showSimilar(photo) {
    view = { mode: "similar", id: photo.id };
    setChips(false);
    setHead(`<button class="back" aria-label="Back to all photos">←</button><h1>Similar photos</h1>`);
    skeleton();
    try {
      const data = await api(`/api/similar/${photo.id}`);
      if (view.mode !== "similar" || view.id !== photo.id) return;
      renderRanked(data, "", data.photo);
    } catch (err) { toast(err.message, "error"); }
  }

  els.head.addEventListener("click", (e) => { if (e.target.closest(".back")) showBrowse(); });
  els.chips.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (chip) { els.input.value = chip.textContent; showSearch(chip.textContent); }
  });
  els.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = els.input.value.trim();
    if (!q) return showBrowse();
    if (photoCount === 0) return toast("Add some photos first", "error");
    showSearch(q);
  });
  els.input.addEventListener("search", () => { if (!els.input.value && view.mode !== "browse") showBrowse(); });

  // -------------------------------------------------------------- viewer
  function openViewer(index) {
    viewerIndex = index;
    const p = viewList[index];
    if (!p) return;
    els.viewerImg.src = photoUrl(p.id);
    els.viewerImg.alt = p.name;
    els.infoName.textContent = p.name;
    const rows = [
      [p.date_is_taken ? "Taken" : "File date", fullDate(p.date)],
      ["Camera", p.camera],
      ["Size", `${p.width} × ${p.height} · ${formatSize(p.size)}`],
      ["Where", p.source === "upload" ? "Uploaded to Searchery" : "In your photo folder"],
    ].filter(([, v]) => v);
    els.infoList.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
    els.downloadBtn.href = `${photoUrl(p.id)}?download=1`;
    els.deleteBtn.hidden = p.source !== "upload";
    els.prev.disabled = index === 0;
    els.next.disabled = index === viewList.length - 1;
    [index - 1, index + 1].forEach((i) => { if (viewList[i]) new Image().src = photoUrl(viewList[i].id); });
    if (!els.viewer.open) els.viewer.showModal();
  }

  els.gallery.addEventListener("click", (e) => {
    const t = e.target.closest(".tile");
    if (t) openViewer(viewList.findIndex((p) => p.id === t.dataset.id));
  });
  els.prev.addEventListener("click", () => openViewer(viewerIndex - 1));
  els.next.addEventListener("click", () => openViewer(viewerIndex + 1));
  $("#closeViewer").addEventListener("click", () => els.viewer.close());
  els.viewer.addEventListener("close", () => { els.viewerImg.removeAttribute("src"); });
  els.similarBtn.addEventListener("click", () => {
    const p = viewList[viewerIndex];
    els.viewer.close();
    els.input.value = "";
    showSimilar(p);
  });
  els.deleteBtn.addEventListener("click", async () => {
    const p = viewList[viewerIndex];
    if (!confirm(`Delete "${p.name}"? This removes the uploaded file.`)) return;
    try {
      await api(`/api/photos/${p.id}`, { method: "DELETE" });
      els.viewer.close();
      toast(`Deleted ${p.name}`);
      document.querySelectorAll(`.tile[data-id="${p.id}"]`).forEach((t) => t.remove());
      viewList = viewList.filter((x) => x.id !== p.id);
      queue.forEach((s) => { s.items = s.items.filter((x) => x.id !== p.id); s.offset = Math.min(s.offset, s.items.length); });
      if (photoCount) photoCount -= 1;
    } catch (err) { toast(err.message, "error"); }
  });

  // -------------------------------------------------------------- upload
  async function upload(fileList) {
    const files = [...fileList].filter((f) => f.type.startsWith("image/") || /\.(heic|heif|tiff?)$/i.test(f.name));
    if (!files.length) return toast("Those don't look like photos", "error");
    const note = toast(`Uploading ${plural(files.length, "photo")}…`, "", 600000);
    let saved = 0;
    try {
      for (let i = 0; i < files.length; i += UPLOAD_BATCH) {
        const form = new FormData();
        files.slice(i, i + UPLOAD_BATCH).forEach((f) => form.append("files", f));
        const data = await api("/api/photos", { method: "POST", body: form });
        saved += data.saved.length;
        note.textContent = `Uploading… ${Math.min(i + UPLOAD_BATCH, files.length)} of ${files.length}`;
      }
      toast(`Added ${plural(saved, "photo")}. They'll appear as they're indexed.`);
    } catch (err) {
      toast(saved ? `Added ${saved}, then: ${err.message}` : err.message, "error");
    } finally {
      note.remove();
    }
    pollStatus();
  }
  els.fileInput.addEventListener("change", () => { upload(els.fileInput.files); els.fileInput.value = ""; });

  let dragDepth = 0;
  document.addEventListener("dragenter", (e) => {
    if (![...e.dataTransfer.types].includes("Files")) return;
    dragDepth += 1; els.body.classList.add("dragging");
  });
  document.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) els.body.classList.remove("dragging");
  });
  document.addEventListener("dragover", (e) => e.preventDefault());
  document.addEventListener("drop", (e) => {
    e.preventDefault(); dragDepth = 0; els.body.classList.remove("dragging");
    if (e.dataTransfer.files.length) upload(e.dataTransfer.files);
  });

  // --------------------------------------------------------- keyboard
  document.addEventListener("keydown", (e) => {
    if (els.viewer.open) {
      if (e.key === "ArrowLeft" && viewerIndex > 0) openViewer(viewerIndex - 1);
      if (e.key === "ArrowRight" && viewerIndex < viewList.length - 1) openViewer(viewerIndex + 1);
      return;
    }
    if (e.key === "/" && document.activeElement !== els.input) { e.preventDefault(); els.input.focus(); }
    if (e.key === "Escape" && view.mode !== "browse") showBrowse();
  });

  // -------------------------------------------------------------- status
  let pollTimer = null;
  let lastRefresh = 0;
  async function pollStatus() {
    clearTimeout(pollTimer);
    let busy = false;
    try {
      const s = await api("/api/status");
      lastStatus = s;
      const ix = s.indexing;
      busy = ix.running || s.model === "loading";
      if (ix.running && ix.total) {
        els.progress.hidden = false;
        els.progressFill.style.width = `${(100 * ix.done) / ix.total}%`;
        els.progressText.textContent = `Indexing photos… ${ix.done.toLocaleString()} of ${ix.total.toLocaleString()}`
          + (ix.failed ? ` · ${ix.failed} couldn't be read` : "");
      } else if (s.model === "loading") {
        els.progress.hidden = false;
        els.progressFill.style.width = "0";
        els.progressText.textContent = "Loading the AI model… (the first time, this downloads about 600 MB)";
      } else if (s.model === "error") {
        els.progress.hidden = false;
        els.progressText.textContent = "The AI model failed to load. See the terminal for details.";
      } else {
        els.progress.hidden = true;
      }
      // While browsing, show newly indexed photos as they arrive.
      if (view.mode === "browse" && s.photos !== photoCount && Date.now() - lastRefresh > 4000) {
        lastRefresh = Date.now();
        showBrowse();
      }
    } catch {
      busy = true;
    }
    pollTimer = setTimeout(pollStatus, busy ? 1500 : 15000);
  }

  // ---------------------------------------------------------------- init
  const q = new URLSearchParams(location.search).get("q");
  pollStatus().then(() => {
    if (q) { els.input.value = q; showSearch(q); } else showBrowse();
  });
})();
