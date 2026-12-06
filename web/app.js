/* Genie Dark — interface no navegador (JavaScript puro). */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const fmt = n => Number(n || 0).toLocaleString("pt-BR");
const money = n => Number(n || 0).toLocaleString("pt-BR", {style: "currency", currency: "BRL"});
const enc = p => p ? p.split("/").map(encodeURIComponent).join("/").replace(/%2F/g, "/") : p;
let S = {status: null, meta: null, molds: [], channels: []};

async function api(method, path, body, raw) {
  const opt = {method, headers: {}};
  if (body !== undefined) {
    if (raw) { opt.body = body; Object.assign(opt.headers, raw); }
    else { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Erro ${r.status}`);
  return data;
}
function toast(msg, kind = "") {
  const t = document.createElement("div");
  t.className = "toast " + kind; t.textContent = msg; $("#toasts").append(t);
  setTimeout(() => t.remove(), 4500);
}
async function act(btn, fn) {
  if (btn) btn.disabled = true;
  try { return await fn(); } catch (e) { toast(e.message, "err"); } finally { if (btn) btn.disabled = false; }
}
function modal(html) { $("#modalBox").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal").addEventListener("click", e => { if (e.target.id === "modal") closeModal(); });
const formData = el => Object.fromEntries($$("[name]", el).map(i => [i.name, i.type === "checkbox" ? (i.checked ? 1 : 0) : i.value]));
const opts = (list, val, label = x => x, key = x => x) =>
  list.map(x => `<option value="${esc(key(x))}" ${String(key(x)) === String(val) ? "selected" : ""}>${esc(label(x))}</option>`).join("");
const scoreBadge = s => `<span class="badge ${s >= 10 ? "fire" : s >= 5 ? "hot" : "warm"}">${s}x</span>`;
const ST = {ready: "pronto", producing: "produzindo", error: "erro", pending: "pendente", uploading: "enviando",
  done: "concluído", canceled: "cancelado", running: "rodando", waiting: "aguardando"};
const stl = x => ST[x] || x;
const nowPlus = h => { const d = new Date(Date.now() + h * 36e5); return d.toISOString().slice(0, 10) + " " + d.toTimeString().slice(0, 5); };

async function openExternal(url) {
  if (S.status && S.status.native_window) await api("POST", "/api/system/open_url", {url});
  else window.open(url, "_blank");
}
async function connectYouTube() {
  const r = await api("GET", "/api/oauth/start");
  if (S.status && S.status.native_window) {
    await openExternal(r.redirect);
    toast("Conclua a conexão no navegador. O canal aparece aqui sozinho.", "ok");
    const before = S.channels.length;
    for (let i = 0; i < 60; i++) {
      await new Promise(res => setTimeout(res, 3000));
      const ch = await api("GET", "/api/channels").catch(() => S.channels);
      if (ch.length > before) { S.channels = ch; toast("Canal conectado!", "ok"); render(); return; }
    }
  } else location.href = r.redirect;
}
const openFolder = body => api("POST", "/api/system/open_folder", body).catch(e => toast(e.message, "err"));
async function refreshStatus() {
  S.status = await api("GET", "/api/status");
  const st = S.status;
  $("#demoToggle").checked = st.demo;
  $("#quitApp").hidden = !(st.desktop && !st.native_window);
  const p = (ok, txt) => `<span class="pill ${ok ? "on" : "off"}">${txt}</span>`;
  $("#pills").innerHTML = (st.demo ? `<span class="pill" style="color:var(--acc)">DEMONSTRAÇÃO</span>` : "") +
    p(st.claude, st.claude ? "Claude ativo" : "Claude offline") + p(st.ffmpeg, "ffmpeg") + p(st.edge_tts, "edge-tts") +
    `<span class="pill">Fila: ${st.counts.queue} pendentes${st.scheduler.next_check ? " · próxima verificação " + st.scheduler.next_check.slice(11, 16) : ""}</span>`;
}
async function loadCommon() {
  [S.meta, S.molds, S.channels] = await Promise.all([api("GET", "/api/meta"), api("GET", "/api/molds"), api("GET", "/api/channels")]);
}
$("#demoToggle").addEventListener("change", async e => {
  await api("POST", "/api/settings", {demo: e.target.checked ? "1" : "0"});
  if (e.target.checked) { await api("POST", "/api/demo/seed"); toast("Modo demonstração ligado com dados de exemplo.", "ok"); }
  else toast("Modo real ligado. Use suas chaves em Configurações.");
  await refreshStatus(); render();
});

// =============================================================== CAÇADA
const TABS = {};
TABS.cacada = async el => {
  const hist = await api("GET", "/api/hunts");
  el.innerHTML = `<h1>🎯 Caçada</h1><p class="sub">Busca vídeos do nicho que tiveram muito mais views que a média do canal (outliers).</p>
  <div class="card"><div class="row" id="hf">
    <label class="f" style="flex:2">Nicho ou palavra-chave<input name="niche" placeholder="ex.: mistérios do oceano" value="${esc(sessionStorage.lastNiche || "")}"></label>
    <label class="f">Período<select name="days">${opts([7, 14, 30, 90, 365], 30, d => `últimos ${d} dias`)}</select></label>
    <label class="f">Mínimo<select name="min_score">${opts([1.5, 2, 3, 5, 10], 3, s => `${s}x a média`)}</select></label>
    <label class="f">Idioma<select name="language">${opts(["", "pt", "en", "es", "fr", "de", "it"], "", l => l || "qualquer")}</select></label>
    <label class="f">Tipo<select name="video_type">${opts(["any", "short", "long"], "any", t => ({any: "todos", short: "Shorts", long: "longos"})[t])}</select></label>
    <label class="f">Views mín.<input name="min_views" type="number" value="1000"></label>
    <button class="shrink" id="huntBtn">Caçar</button></div>
    ${S.status.demo || !S.status.settings.youtube_api_key_set ? `<div class="hint">Sem chave da YouTube Data API: resultados de demonstração. Cadastre a chave em Configurações para dados reais.</div>` : ""}
  </div>
  <div id="hres"></div>
  <h2>Caçadas anteriores</h2>
  <div class="card">${hist.length ? `<table><tr><th>Nicho</th><th>Resultados</th><th>Melhor</th><th>Data</th><th></th></tr>${hist.map(h => `<tr>
    <td>${esc(h.niche)}</td><td>${h.count}</td><td>${h.top[0] ? scoreBadge(h.top[0].score) + " " + esc(h.top[0].title) : "-"}</td>
    <td class="muted small">${new Date(h.created_at * 1000).toLocaleString("pt-BR")}</td>
    <td class="right"><button class="ghost small" data-h="${h.id}">Abrir</button></td></tr>`).join("")}</table>` : `<div class="empty">Nenhuma caçada ainda.</div>`}</div>`;
  const show = res => {
    $("#hres").innerHTML = `<h2>${res.results.length} outliers para “${esc(res.niche)}”</h2>` + (res.results.length ? `<div class="card"><table>
      <tr><th></th><th>Vídeo</th><th>Outlier</th><th>Views</th><th>Média do canal</th><th>Views/inscrito</th><th>Publicado</th><th></th></tr>
      ${res.results.map((r, i) => `<tr><td>${r.thumb ? `<img class="thumb" src="${esc(r.thumb)}">` : `<div class="thumb"></div>`}</td>
      <td><b>${esc(r.title)}</b><div class="muted small">${esc(r.channel)} · ${fmt(r.channel_subs)} inscritos · ${Math.round(r.duration / 60)} min</div></td>
      <td>${scoreBadge(r.score)}</td><td>${fmt(r.views)}</td><td>${fmt(r.channel_avg)}</td><td>${r.views_per_sub}</td>
      <td class="small muted">${(r.published_at || "").slice(0, 10)}</td>
      <td class="right"><div class="btns"><button class="small" data-use="${i}">Usar tema</button><a class="small" target="_blank" href="${esc(r.url)}">abrir</a></div></td></tr>`).join("")}</table></div>`
      : `<div class="empty">Nada acima do mínimo. Tente outro período ou um múltiplo menor.</div>`);
    $$("[data-use]").forEach(b => b.onclick = () => {
      const r = res.results[+b.dataset.use];
      sessionStorage.prefill = JSON.stringify({topic: r.title, reference: `${r.title} (${fmt(r.views)} views, ${r.score}x)`});
      location.hash = "#produzir";
    });
  };
  $("#huntBtn").onclick = e => act(e.target, async () => {
    const d = formData($("#hf")); sessionStorage.lastNiche = d.niche;
    show(await api("POST", "/api/hunt", d));
  });
  $$("[data-h]").forEach(b => b.onclick = async () => show(await api("GET", "/api/hunts/" + b.dataset.h)));
};

// =============================================================== MOLDES
function moldForm(m = {}) {
  const lang = m.language || "pt-BR";
  const voices = S.meta.voices[lang] || Object.values(S.meta.voices).flat();
  return `<h3>${m.id ? "Editar molde" : "Novo molde"}</h3><div id="mf" class="grid g2" style="margin-top:12px">
    <label class="f">Nome<input name="name" value="${esc(m.name)}" placeholder="ex.: Mistérios"></label>
    <label class="f">Nicho<input name="niche" value="${esc(m.niche)}" placeholder="ex.: casos não resolvidos"></label>
    <label class="f">Tom<input name="tone" value="${esc(m.tone)}" placeholder="ex.: sombrio, curioso, direto"></label>
    <label class="f">Idioma<select name="language" id="mlang">${opts(Object.keys(S.meta.voices), lang)}</select></label>
    <label class="f">Voz (edge-tts)<select name="voice" id="mvoice">${opts(voices, m.voice)}</select></label>
    <label class="f">Estilo de edição<select name="style">${opts(S.meta.styles, m.style || "documentario", s => s.name, s => s.key)}</select></label>
    <label class="f">Estilo da thumbnail<select name="thumb_style">${opts(Object.entries(S.meta.thumb_styles), m.thumb_style || "impacto", x => x[1], x => x[0])}</select></label>
    <label class="f">Produto / afiliado<input name="product" value="${esc(m.product)}" placeholder="opcional"></label>
    <label class="f">Canal do YouTube<select name="channel_id"><option value="">— escolher na hora —</option>${opts(S.channels, m.channel_id, c => c.title, c => c.id)}</select></label>
    <label class="f">Horários de publicação<input name="schedule_times" value="${esc((m.schedule_times || ["12:00", "18:00"]).join(", "))}" placeholder="09:00, 18:00"></label>
    <label class="f">Formato<select name="format">${opts(["long", "short"], m.format || "long", f => f === "long" ? "Longo (16:9)" : "Shorts (9:16)")}</select></label>
    <label class="f">Duração (minutos)<input name="duration_min" type="number" step="0.25" value="${m.duration_min ?? 3}"></label>
    <label class="f">Vídeos por dia (piloto)<input name="videos_per_day" type="number" value="${m.videos_per_day ?? 1}"></label>
    <label class="f" style="flex-direction:row;align-items:center;gap:8px;margin-top:22px"><input type="checkbox" name="autopilot" ${m.autopilot ? "checked" : ""}> Piloto automático diário</label>
    <label class="f" style="grid-column:1/-1">Notas para o roteirista<textarea name="notes">${esc(m.notes)}</textarea></label>
  </div><div class="btns" style="margin-top:14px"><button id="msave">Salvar</button><button class="ghost" onclick="closeModal()">Cancelar</button></div>`;
}
function openMold(m, after) {
  modal(moldForm(m));
  $("#mlang").onchange = e => $("#mvoice").innerHTML = opts(S.meta.voices[e.target.value] || [], "");
  $("#msave").onclick = e => act(e.target, async () => {
    const d = formData($("#mf"));
    await api(m.id ? "PUT" : "POST", m.id ? `/api/molds/${m.id}` : "/api/molds", d);
    closeModal(); toast("Molde salvo.", "ok"); await loadCommon(); after && after();
  });
}
TABS.moldes = async el => {
  el.innerHTML = `<h1>🧩 Moldes</h1><p class="sub">O perfil de cada canal: nicho, tom, idioma, estilo, thumbnail, produto, voz, canal e horários.</p>
  <div class="btns"><button id="newMold">+ Novo molde</button></div><div class="grid auto" style="margin-top:14px">
  ${S.molds.map(m => `<div class="card"><h3>${esc(m.name)}</h3><div class="kv" style="margin:8px 0">
    <span>Nicho</span><b>${esc(m.niche)}</b><span>Tom</span><b>${esc(m.tone || "-")}</b>
    <span>Idioma/voz</span><b>${esc(m.language)} · ${esc(m.voice)}</b>
    <span>Estilo</span><b>${esc((S.meta.styles.find(s => s.key === m.style) || {}).name || m.style)}</b>
    <span>Thumbnail</span><b>${esc(S.meta.thumb_styles[m.thumb_style] || m.thumb_style)}</b>
    <span>Produto</span><b>${esc(m.product || "-")}</b>
    <span>Canal</span><b>${esc((S.channels.find(c => c.id === m.channel_id) || {}).title || "-")}</b>
    <span>Horários</span><b>${esc((m.schedule_times || []).join(", "))}</b>
    <span>Formato</span><b>${m.format === "short" ? "Shorts" : "Longo"} · ${m.duration_min} min</b>
    <span>Piloto</span><b>${m.autopilot ? `ligado (${m.videos_per_day}/dia)` : "desligado"}</b></div>
    <div class="btns"><button class="small" data-prod="${m.id}">Produzir</button><button class="ghost small" data-edit="${m.id}">Editar</button>
    <button class="danger small" data-del="${m.id}">Excluir</button></div></div>`).join("") || `<div class="empty">Crie seu primeiro molde.</div>`}</div>`;
  $("#newMold").onclick = () => openMold({}, render);
  $$("[data-edit]").forEach(b => b.onclick = () => openMold(S.molds.find(m => m.id == b.dataset.edit), render));
  $$("[data-prod]").forEach(b => b.onclick = () => { sessionStorage.prefill = JSON.stringify({mold_id: +b.dataset.prod}); location.hash = "#produzir"; });
  $$("[data-del]").forEach(b => b.onclick = () => confirm("Excluir este molde?") && act(b, async () => {
    await api("DELETE", "/api/molds/" + b.dataset.del); await loadCommon(); render();
  }));
};

// =============================================================== PRODUZIR
function watchJob(id, box, done) {
  const tick = async () => {
    const j = await api("GET", "/api/jobs/" + id).catch(() => null);
    if (!j) return;
    box.innerHTML = `<div class="row" style="align-items:center"><div style="flex:3"><div class="progress"><div style="width:${Math.round(j.progress * 100)}%"></div></div></div>
      <span class="shrink small">${Math.round(j.progress * 100)}%</span></div><div class="small ${j.status === "error" ? "" : "muted"}" style="margin-top:6px">${esc(j.message)}</div>`;
    if (j.status === "running") setTimeout(tick, 1500);
    else { toast(j.status === "done" ? j.message : "Falhou: " + j.message, j.status === "done" ? "ok" : "err"); done && done(j); }
  };
  tick();
}
function videoCard(v) {
  const q = v.queue && v.queue.status !== "canceled" ? v.queue : null;
  return `<div class="card vcard">
    ${v.video_url ? `<video controls preload="none" poster="${enc(v.thumb_url) || ""}" src="${enc(v.video_url)}"></video>` : `<div class="empty">${v.status === "producing" ? "Produzindo..." : "Sem vídeo"}</div>`}
    <div class="row" style="align-items:center"><b style="flex:3">${esc(v.title || v.topic)}</b><span class="st ${v.status} shrink">${stl(v.status)}</span></div>
    <div class="small muted">${v.duration ? Math.round(v.duration) + "s · " : ""}estilo ${esc(v.style)} · ${q ? `na fila: ${esc(q.publish_at)} (${stl(q.status)})` : `sugerido: ${esc(v.suggested_at || "-")}`}</div>
    <div class="btns">${v.status === "ready" && !(q && ["done", "uploading"].includes(q.status)) ? `<button class="small" data-sched="${v.id}">${q ? "Remarcar" : "Agendar"}</button>` : ""}
      <button class="ghost small" data-meta="${v.id}">Detalhes</button>
      ${v.video_url ? `<a class="small" download href="${enc(v.video_url)}">baixar vídeo</a> <a class="small" download href="${enc(v.thumb_url)}">thumbnail</a> <a class="small" download href="${enc(v.srt_url)}">legenda</a>` : ""}
      ${v.video_url && S.status.desktop ? `<button class="ghost small" data-folder="${v.id}">Abrir pasta</button>` : ""}
      <button class="danger small" data-vdel="${v.id}">Excluir</button></div></div>`;
}
function scheduleModal(vid, after) {
  api("GET", "/api/videos/" + vid).then(v => {
    modal(`<h3>Agendar upload</h3><p class="sub">${esc(v.title)}</p><div id="sf" class="grid g3">
      <label class="f">Canal<select name="channel_id">${opts(S.channels, (S.molds.find(m => m.id === v.mold_id) || {}).channel_id, c => c.title, c => c.id)}</select></label>
      <label class="f">Publicar em<input name="publish_at" value="${esc(v.suggested_at || nowPlus(3))}" placeholder="AAAA-MM-DD HH:MM"></label>
      <label class="f">Visibilidade<select name="privacy">${opts(["public", "unlisted", "private"], "public", x => ({public: "Público", unlisted: "Não listado", private: "Privado"})[x])}</select></label></div>
      ${S.channels.length ? "" : `<div class="hint">Nenhum canal conectado. Conecte em Fila ou crie um canal demo.</div>`}
      <div class="btns" style="margin-top:14px"><button id="sgo">Colocar na fila</button><button class="ghost" onclick="closeModal()">Cancelar</button></div>`);
    $("#sgo").onclick = e => act(e.target, async () => {
      await api("POST", "/api/queue", Object.assign({video_id: vid}, formData($("#sf"))));
      closeModal(); toast("Agendado na fila.", "ok"); after && after();
    });
  });
}
function bindVideoCards(el, after) {
  $$("[data-sched]", el).forEach(b => b.onclick = () => scheduleModal(+b.dataset.sched, after));
  $$("[data-folder]", el).forEach(b => b.onclick = () => openFolder({video_id: +b.dataset.folder}));
  $$("[data-vdel]", el).forEach(b => b.onclick = () => confirm("Excluir vídeo e arquivos?") && act(b, async () => { await api("DELETE", "/api/videos/" + b.dataset.vdel); after(); }));
  $$("[data-meta]", el).forEach(b => b.onclick = async () => {
    const v = await api("GET", "/api/videos/" + b.dataset.meta);
    modal(`<h3>Detalhes do vídeo</h3><div id="vf" class="grid">
      <label class="f">Título<input name="title" value="${esc(v.title)}"></label>
      <label class="f">Descrição<textarea name="description" style="min-height:130px">${esc(v.description)}</textarea></label>
      <label class="f">Tags (separadas por vírgula)<input name="tags" value="${esc((v.tags || []).join(", "))}"></label>
      <label class="f">Horário sugerido<input name="suggested_at" value="${esc(v.suggested_at || "")}"></label></div>
      <div class="btns" style="margin:12px 0"><button id="vsave">Salvar</button><button class="ghost" onclick="closeModal()">Fechar</button></div>
      ${v.thumb_url ? `<img src="${enc(v.thumb_url)}" style="width:100%;border-radius:10px">` : ""}
      <h2>Roteiro</h2><pre>${esc((v.script.scenes || []).map((s, i) => `${i + 1}. ${s.narration}\n   [${s.visual}]`).join("\n"))}</pre>
      <h2>Log da produção</h2><pre>${esc(v.log)}</pre>`);
    $("#vsave").onclick = e => act(e.target, async () => { await api("PUT", "/api/videos/" + v.id, formData($("#vf"))); toast("Salvo.", "ok"); closeModal(); after(); });
  });
}
TABS.produzir = async el => {
  const pre = JSON.parse(sessionStorage.prefill || "{}"); delete sessionStorage.prefill;
  const vids = await api("GET", "/api/videos");
  const moldSel = id => `<select name="mold_id">${opts(S.molds, id, m => m.name, m => m.id)}</select>`;
  el.innerHTML = `<h1>🎬 Produzir</h1><p class="sub">Roteiro, narração (edge-tts), edição com ffmpeg, legendas, música, thumbnail, título, descrição, tags e horário.</p>
  ${S.molds.length ? "" : `<div class="hint">Crie um molde primeiro (aba Moldes).</div>`}
  <div class="grid g2"><div class="card"><h3>Um vídeo</h3><div id="pf" class="grid" style="margin-top:10px">
    <div class="row"><label class="f">Molde${moldSel(pre.mold_id)}</label>
    <label class="f">Estilo (opcional)<select name="style"><option value="">do molde</option>${opts(S.meta.styles, "", s => s.name, s => s.key)}</select></label></div>
    <label class="f">Tema<input name="topic" value="${esc(pre.topic || "")}" placeholder="ex.: O navio que sumiu no Triângulo das Bermudas"></label>
    <label class="f">Referência (outlier que inspirou, opcional)<input name="reference" value="${esc(pre.reference || "")}"></label>
    <div class="btns"><button id="pgo">Produzir vídeo</button><button class="ghost" id="pprev">Prévia do roteiro</button></div><div id="pjob"></div></div></div>
  <div class="card"><h3>Lote</h3><div id="bf" class="grid" style="margin-top:10px">
    <label class="f">Molde${moldSel(pre.mold_id)}</label>
    <label class="f">Temas (um por linha)<textarea name="topics" placeholder="Tema 1&#10;Tema 2&#10;Tema 3"></textarea></label>
    <label class="f" style="flex-direction:row;gap:8px;align-items:center"><input type="checkbox" name="auto_schedule" checked> Agendar automaticamente nos horários do molde</label>
    <div class="btns"><button id="bgo">Produzir lote</button></div><div id="bjob"></div></div></div></div>
  <h2>Vídeos (${vids.length})</h2><div class="grid auto" id="vlist">${vids.map(videoCard).join("") || `<div class="empty">Nenhum vídeo produzido ainda.</div>`}</div>`;
  const reload = () => render();
  $("#pgo").onclick = e => act(e.target, async () => {
    const r = await api("POST", "/api/produce", formData($("#pf")));
    watchJob(r.job_id, $("#pjob"), reload);
  });
  $("#pprev").onclick = e => act(e.target, async () => {
    const s = await api("POST", "/api/script", formData($("#pf")));
    modal(`<h3>${esc(s.title)}</h3><p class="muted small">Origem: ${s.source === "claude" ? "Claude" : "gerador offline"} · Thumbnail: “${esc(s.thumbnail_text)}”</p>
      <pre>${esc(s.scenes.map((x, i) => `${i + 1}. ${x.narration}\n   [${x.visual}]`).join("\n"))}</pre>
      <h2>Descrição</h2><pre>${esc(s.description)}</pre><div>${(s.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join("")}</div>
      <div class="btns" style="margin-top:12px"><button onclick="closeModal()">Fechar</button></div>`);
  });
  $("#bgo").onclick = e => act(e.target, async () => {
    const r = await api("POST", "/api/batch", formData($("#bf")));
    watchJob(r.job_id, $("#bjob"), reload);
  });
  bindVideoCards(el, reload);
};

// =============================================================== FILA
TABS.fila = async el => {
  const q = await api("GET", "/api/queue");
  el.innerHTML = `<h1>⏱️ Fila</h1><p class="sub">Upload agendado em vários canais pela API oficial do YouTube (OAuth). A fila é verificada a cada ${esc(q.interval)} minutos;
   cada vídeo sobe ${esc(q.lead)}h antes do horário e o YouTube publica na hora marcada.</p>
  <div class="grid g2"><div class="card"><h3>Canais conectados</h3><table>${S.channels.map(c => `<tr><td><b>${esc(c.title)}</b>
     <div class="muted small">${c.demo ? "canal de demonstração" : esc(c.yt_channel_id)}</div></td>
     <td class="right"><button class="danger small" data-cdel="${c.id}">Remover</button></td></tr>`).join("") || `<tr><td class="muted">Nenhum canal.</td></tr>`}</table>
     <div class="btns" style="margin-top:10px"><button id="oauth">Conectar canal do YouTube</button><button class="ghost" id="cdemo">+ Canal demo</button></div></div>
   <div class="card"><h3>Verificação</h3><div class="kv" style="margin:8px 0"><span>Última</span><b>${esc(q.state.last_check || "-")}</b>
     <span>Próxima</span><b>${esc(q.state.next_check || "-")}</b><span>Intervalo</span><b>${esc(q.interval)} min</b></div>
     <button id="qrun">Verificar agora</button></div></div>
  <h2>Itens</h2><div class="card">${q.items.length ? `<table><tr><th>Vídeo</th><th>Canal</th><th>Publicar em</th><th>Status</th><th>YouTube</th><th></th></tr>
   ${q.items.map(i => `<tr><td>${esc(i.title)}</td><td>${esc(i.channel_title)}</td><td>${esc(i.publish_at)}</td>
    <td><span class="st ${i.status}">${stl(i.status)}</span>${i.error ? `<div class="small" style="color:var(--err)">${esc(i.error.slice(0, 140))}</div>` : ""}</td>
    <td>${i.yt_video_id ? (i.yt_video_id.startsWith("demo_") ? `<span class="muted small">${esc(i.yt_video_id)}</span>` : `<a target="_blank" href="https://youtu.be/${esc(i.yt_video_id)}">abrir</a>`) : "-"}</td>
    <td class="right">${["pending", "error"].includes(i.status) ? `<div class="btns"><button class="ghost small" data-qedit="${i.id}" data-at="${esc(i.publish_at)}">Remarcar</button><button class="danger small" data-qdel="${i.id}">Cancelar</button></div>` : ""}</td></tr>`).join("")}</table>`
    : `<div class="empty">Fila vazia. Agende vídeos prontos na aba Produzir.</div>`}</div>`;
  $("#oauth").onclick = e => act(e.target, connectYouTube);
  $("#cdemo").onclick = e => act(e.target, async () => { const t = prompt("Nome do canal demo:", "Canal demo"); if (!t) return; await api("POST", "/api/channels/demo", {title: t}); await loadCommon(); render(); });
  $("#qrun").onclick = e => act(e.target, async () => { const r = await api("POST", "/api/queue/run"); toast(`Enviados: ${r.uploaded} · falhas: ${r.failed}`, "ok"); render(); });
  $$("[data-cdel]").forEach(b => b.onclick = () => confirm("Remover canal?") && act(b, async () => { await api("DELETE", "/api/channels/" + b.dataset.cdel); await loadCommon(); render(); }));
  $$("[data-qdel]").forEach(b => b.onclick = () => act(b, async () => { await api("DELETE", "/api/queue/" + b.dataset.qdel); render(); }));
  $$("[data-qedit]").forEach(b => b.onclick = () => { const v = prompt("Novo horário (AAAA-MM-DD HH:MM):", b.dataset.at); v && act(b, async () => { await api("PUT", "/api/queue/" + b.dataset.qedit, {publish_at: v}); render(); }); });
};

// =============================================================== PAINEL
const COLORS = ["#f5c518", "#4ea8ff", "#3ddc97", "#ff5f1f", "#b388ff", "#ff5470"];
function lineChart(channels) {
  const days = [...new Set(channels.flatMap(c => c.series.map(s => s.day)))].sort();
  if (!days.length) return `<div class="empty">Sem dados. Clique em “Atualizar dados”.</div>`;
  const W = 900, H = 220, P = 36, max = Math.max(1, ...channels.flatMap(c => c.series.map(s => s.views)));
  const x = d => P + (days.indexOf(d) / Math.max(1, days.length - 1)) * (W - P * 1.5), y = v => H - 24 - (v / max) * (H - 40);
  const grid = [0, .5, 1].map(f => `<line x1="${P}" x2="${W}" y1="${y(max * f)}" y2="${y(max * f)}" stroke="#262c3d"/><text x="2" y="${y(max * f) + 4}" fill="#8b93a7" font-size="11">${fmt(Math.round(max * f))}</text>`).join("");
  const lines = channels.map((c, i) => `<polyline fill="none" stroke="${COLORS[i % COLORS.length]}" stroke-width="2.2" points="${c.series.map(s => `${x(s.day)},${y(s.views)}`).join(" ")}"><title>${esc(c.title)}</title></polyline>`).join("");
  const lab = [days[0], days[days.length - 1]].map((d, i) => `<text x="${i ? W - 70 : P}" y="${H - 4}" fill="#8b93a7" font-size="11">${d}</text>`).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Views por dia">${grid}${lines}${lab}</svg>
   <div class="legend">${channels.map((c, i) => `<span><i style="background:${COLORS[i % COLORS.length]}"></i>${esc(c.title)}</span>`).join("")}</div>`;
}
TABS.painel = async el => {
  const days = +(sessionStorage.days || 30);
  const d = await api("GET", "/api/dashboard?days=" + days);
  const t = d.totals;
  el.innerHTML = `<h1>📊 Painel</h1><p class="sub">Views, inscritos e AdSense por canal, mais vendas e parcerias lançadas à mão.</p>
  <div class="row" style="max-width:520px"><label class="f">Período<select id="pd">${opts([7, 30, 90, 365], days, x => `últimos ${x} dias`)}</select></label>
   <button class="shrink" id="pref">Atualizar dados</button></div>
  <div class="grid g4" style="margin-top:14px">
   <div class="card stat"><span>Views</span><b>${fmt(t.views)}</b></div><div class="card stat"><span>Inscritos</span><b>${fmt(t.subs)}</b></div>
   <div class="card stat"><span>AdSense</span><b>${money(t.adsense)}</b></div>
   <div class="card stat"><span>Receita total (AdSense + vendas + parcerias)</span><b style="color:var(--acc)">${money(t.revenue)}</b></div></div>
  <h2>Views por dia</h2><div class="card">${lineChart(d.channels)}</div>
  <h2>Por canal</h2><div class="card"><table><tr><th>Canal</th><th>Views</th><th>Inscritos</th><th>Novos</th><th>AdSense</th><th>Vendas</th><th>Parcerias</th><th>Vídeos enviados</th></tr>
   ${d.channels.map(c => `<tr><td>${esc(c.title)}</td><td>${fmt(c.views)}</td><td>${fmt(c.subs)}</td><td>+${fmt(c.subs_gained)}</td><td>${money(c.adsense)}</td><td>${money(c.sales)}</td><td>${money(c.partnerships)}</td><td>${c.videos}</td></tr>`).join("")}</table></div>
  <h2>Vendas e parcerias</h2><div class="card"><div class="row" id="if">
   <label class="f">Tipo<select name="kind"><option value="venda">Venda</option><option value="parceria">Parceria</option></select></label>
   <label class="f">Valor (R$)<input name="amount" type="number" step="0.01"></label>
   <label class="f" style="flex:2">Descrição<input name="description"></label>
   <label class="f">Canal<select name="channel_id"><option value="">geral</option>${opts(S.channels, "", c => c.title, c => c.id)}</select></label>
   <label class="f">Data<input name="day" type="date" value="${new Date().toISOString().slice(0, 10)}"></label>
   <button class="shrink" id="iadd">Lançar</button></div>
   <table style="margin-top:12px">${d.incomes.map(i => `<tr><td>${esc(i.day)}</td><td><span class="tag">${esc(i.kind)}</span></td><td>${esc(i.description)}</td>
    <td>${esc(i.channel_title || "geral")}</td><td>${money(i.amount)}</td><td class="right"><button class="danger small" data-idel="${i.id}">x</button></td></tr>`).join("")}</table></div>`;
  $("#pd").onchange = e => { sessionStorage.days = e.target.value; render(); };
  $("#pref").onclick = e => act(e.target, async () => { await api("POST", "/api/dashboard/refresh", {days}); toast("Dados atualizados.", "ok"); render(); });
  $("#iadd").onclick = e => act(e.target, async () => { await api("POST", "/api/incomes", formData($("#if"))); render(); });
  $$("[data-idel]").forEach(b => b.onclick = () => act(b, async () => { await api("DELETE", "/api/incomes/" + b.dataset.idel); render(); }));
};

// =============================================================== ESTILOS
const MOT = {zoom_in: "zoom in", zoom_out: "zoom out", pan: "pan lateral", shake: "tremor", none: "parado"};
TABS.estilos = async el => {
  const list = await api("GET", "/api/styles");
  el.innerHTML = `<h1>🎨 Estilos</h1><p class="sub">${list.filter(s => s.builtin).length} estilos de edição prontos. Também cria um estilo a partir de um vídeo de referência.</p>
  <div class="card"><h3>Criar estilo a partir de um vídeo</h3><p class="muted small">Mede ritmo de cortes, brilho, saturação, formato e cores, e monta um estilo parecido.</p>
   <div class="row"><label class="f" style="flex:2">Vídeo de referência<input type="file" id="rfile" accept="video/*"></label>
   <label class="f">Nome do estilo<input id="rname" placeholder="ex.: Estilo canal X"></label><button class="shrink" id="rgo">Analisar e criar</button></div></div>
  <div class="grid auto" style="margin-top:14px">${list.map(s => `<div class="card"><div class="row" style="align-items:center"><h3>${esc(s.name)}</h3>
    <div class="sw shrink">${s.palette.map(c => `<i style="background:${esc(c)}"></i>`).join("")}</div></div>
    <p class="muted small">${esc(s.desc)}</p><div class="kv"><span>Movimento</span><b>${MOT[s.motion] || s.motion}</b><span>Transição</span><b>${esc(s.transition)}</b>
    <span>Legenda</span><b>${s.sub.words} palavra(s) · ${s.sub.pos === "center" ? "centro" : "embaixo"}${s.sub.upper ? " · MAIÚSCULA" : ""}</b>
    <span>Cor</span><b>brilho ${s.grade.brightness} · contraste ${s.grade.contrast} · saturação ${s.grade.saturation}</b>
    <span>Efeitos</span><b>${[s.vignette && "vinheta", s.grain && "granulado", s.letterbox && "barras de cinema"].filter(Boolean).join(", ") || "-"}</b>
    <span>Música</span><b>${esc(s.music)} · voz ${esc(s.rate)}</b></div>
    ${s.builtin ? "" : `<div class="btns" style="margin-top:10px"><span class="tag">por referência</span><button class="danger small" data-sdel="${esc(s.key)}">Excluir</button></div>`}</div>`).join("")}</div>`;
  $("#rgo").onclick = e => act(e.target, async () => {
    const f = $("#rfile").files[0]; if (!f) throw new Error("Escolha um vídeo.");
    toast("Analisando vídeo...");
    const s = await api("POST", "/api/styles/reference", f, {"Content-Type": f.type || "video/mp4", "X-Filename": encodeURIComponent(f.name), "X-Style-Name": encodeURIComponent($("#rname").value || f.name)});
    toast(`Estilo “${s.name}” criado.`, "ok"); await loadCommon(); render();
  });
  $$("[data-sdel]").forEach(b => b.onclick = () => act(b, async () => { await api("DELETE", "/api/styles/" + b.dataset.sdel); await loadCommon(); render(); }));
};

// =============================================================== AGENTES
TABS.agentes = async el => {
  const a = await api("GET", "/api/agents");
  el.innerHTML = `<h1>🤖 Claude e Agentes</h1><p class="sub">Piloto automático com a chave da Anthropic: caça temas, escreve, desenha cenas em SVG, produz e agenda todo dia.</p>
  ${a.claude ? "" : `<div class="hint">${S.status.demo ? "Modo demonstração: o piloto usa geradores offline (roteiro e cenas modelo)." : "Sem chave da Anthropic: o piloto usa geradores offline. Cadastre a chave em Configurações."}</div>`}
  <div class="grid g2"><div class="card"><h3>Piloto automático</h3><div class="row" id="apf" style="margin-top:8px">
    <label class="f" style="flex-direction:row;gap:8px;align-items:center"><input type="checkbox" name="autopilot_enabled" ${a.enabled ? "checked" : ""}> Ligado</label>
    <label class="f">Horário diário<input name="autopilot_hour" value="${esc(a.hour)}"></label><button class="shrink" id="apsave">Salvar</button></div>
    <table style="margin-top:12px">${S.molds.map(m => `<tr><td><b>${esc(m.name)}</b><div class="muted small">${m.autopilot ? `piloto ligado · ${m.videos_per_day}/dia` : "piloto desligado neste molde"}</div></td>
     <td class="right"><div class="btns"><button class="ghost small" data-tog="${m.id}">${m.autopilot ? "Desligar" : "Ligar"}</button><button class="small" data-run="${m.id}">Rodar agora</button></div></td></tr>`).join("") || `<tr><td class="muted">Crie um molde.</td></tr>`}</table></div>
   <div class="card"><h3>Execuções</h3>${a.runs.length ? a.runs.slice(0, 8).map(r => `<details><summary><span class="st ${r.status}">${stl(r.status)}</span> ${esc(r.mold_name)} · ${esc(r.day)}</summary><pre>${esc(r.log)}</pre></details>`).join("") : `<div class="empty">Nenhuma execução ainda.</div>`}</div></div>
  <h2>Servidor MCP (${a.tools.length} ferramentas)</h2><p class="sub">Rode <code>python genie.py --mcp</code>. Copie a configuração do seu cliente:</p>
  <div class="grid g2">${a.mcp.map((c, i) => `<div class="card"><div class="row" style="align-items:center"><h3>${esc(c.client)}</h3><button class="ghost small shrink" data-copy="${i}">Copiar</button></div>
    <div class="muted small">${esc(c.where)}</div><pre>${esc(c.text)}</pre></div>`).join("")}</div>
  <h2>Ferramentas</h2><div class="card"><table>${a.tools.map(t => `<tr><td><code>${esc(t.name)}</code></td><td class="muted">${esc(t.description)}</td></tr>`).join("")}</table></div>`;
  $("#apsave").onclick = e => act(e.target, async () => { const d = formData($("#apf")); await api("POST", "/api/settings", {autopilot_enabled: String(d.autopilot_enabled), autopilot_hour: d.autopilot_hour}); toast("Piloto salvo.", "ok"); });
  $$("[data-tog]").forEach(b => b.onclick = () => act(b, async () => { const m = S.molds.find(x => x.id == b.dataset.tog); await api("PUT", "/api/molds/" + m.id, {autopilot: m.autopilot ? 0 : 1}); await loadCommon(); render(); }));
  $$("[data-run]").forEach(b => b.onclick = () => act(b, async () => { await api("POST", "/api/agents/run", {mold_id: +b.dataset.run}); toast("Piloto iniciado. Acompanhe em Execuções.", "ok"); setTimeout(render, 1500); }));
  $$("[data-copy]").forEach(b => b.onclick = () => { navigator.clipboard.writeText(a.mcp[+b.dataset.copy].text); toast("Copiado.", "ok"); });
};

// =============================================================== CONFIG
TABS.config = async el => {
  const s = S.status.settings;
  el.innerHTML = `<h1>⚙️ Configurações</h1><p class="sub">As chaves ficam só no seu computador (data/genie.db).</p>
  <div class="card"><div id="cf" class="grid g2">
   <label class="f">Chave da Anthropic (Claude)<input name="anthropic_key" type="password" value="${esc(s.anthropic_key)}" placeholder="sk-ant-..."></label>
   <label class="f">Modelo do Claude<input name="claude_model" value="${esc(s.claude_model)}"></label>
   <label class="f">Chave da YouTube Data API (Caçada)<input name="youtube_api_key" type="password" value="${esc(s.youtube_api_key)}"></label>
   <label class="f">Resolução<select name="resolution">${opts(["720", "1080"], s.resolution || "1080", r => r + "p")}</select></label>
   <label class="f">Google OAuth Client ID<input name="google_client_id" value="${esc(s.google_client_id)}"></label>
   <label class="f">Google OAuth Client Secret<input name="google_client_secret" type="password" value="${esc(s.google_client_secret)}"></label>
   <label class="f">Verificar fila a cada (min)<input name="queue_interval_min" type="number" value="${esc(s.queue_interval_min)}"></label>
   <label class="f">Subir quantas horas antes do horário<input name="upload_lead_hours" type="number" step="0.5" value="${esc(s.upload_lead_hours)}"></label></div>
   <div class="hint">No Google Cloud, crie um OAuth Client do tipo <b>Aplicativo da Web</b> com o redirecionamento <code>http://localhost:${esc(s.port)}/oauth/callback</code> e ative YouTube Data API v3 e YouTube Analytics API.</div>
   <div class="btns"><button id="csave">Salvar</button><button class="ghost" id="ctest">Testar Claude</button></div></div>
  <h2>Pastas</h2><div class="card"><div class="kv"><span>Dados, vídeos e banco</span><b>${esc(S.status.data_dir)}</b></div>
   ${S.status.desktop ? `<div class="btns" style="margin-top:10px"><button class="ghost" id="fdata">Abrir pasta de dados</button><button class="ghost" id="fmusic">Abrir pasta de músicas</button></div>` : ""}
   ${S.status.ffmpeg ? "" : `<div class="hint">ffmpeg não encontrado. No Mac, instale com <code>brew install ffmpeg</code> e abra o app de novo.</div>`}</div>`;
  if ($("#fdata")) { $("#fdata").onclick = () => openFolder({}); $("#fmusic").onclick = () => openFolder({which: "music"}); }
  $("#csave").onclick = e => act(e.target, async () => { await api("POST", "/api/settings", formData($("#cf"))); await refreshStatus(); toast("Salvo.", "ok"); });
  $("#ctest").onclick = e => act(e.target, async () => { const r = await api("POST", "/api/test/claude"); toast("Claude respondeu: " + r.reply, "ok"); });
};

// =============================================================== ASSISTENTE (7 etapas)
const WIZ = [
  {t: "Boas-vindas", b: () => `<p>O Genie Dark automatiza canais sem rosto: caça temas, produz vídeos e agenda uploads.</p>
    <p>Quer começar no <b>modo demonstração</b>? Ele funciona sem nenhuma chave, com dados de exemplo.</p>
    <div class="btns"><button id="wdemo">Usar modo demonstração</button><button class="ghost" id="wreal">Configurar de verdade</button></div>`,
   on: () => { $("#wdemo").onclick = async () => { await api("POST", "/api/settings", {demo: "1"}); await api("POST", "/api/demo/seed"); await loadCommon(); await refreshStatus(); wizGo(6); };
     $("#wreal").onclick = async () => { await api("POST", "/api/settings", {demo: "0"}); await refreshStatus(); wizGo(1); }; }},
  {t: "Chave da Anthropic", b: () => `<p>O Claude escreve roteiros, escolhe temas e desenha as cenas em SVG. Crie a chave em <a target="_blank" href="https://console.anthropic.com/settings/keys">console.anthropic.com</a>.</p>
    <label class="f">Chave<input id="wk" type="password" placeholder="sk-ant-... (pode pular)"></label>`,
   save: async () => { const v = $("#wk").value.trim(); if (v) await api("POST", "/api/settings", {anthropic_key: v}); }},
  {t: "YouTube Data API (Caçada)", b: () => `<p>Para caçar outliers reais, crie uma chave de API no Google Cloud e ative a <b>YouTube Data API v3</b>.</p>
    <label class="f">Chave da API<input id="wy" type="password" placeholder="AIza... (pode pular)"></label>`,
   save: async () => { const v = $("#wy").value.trim(); if (v) await api("POST", "/api/settings", {youtube_api_key: v}); }},
  {t: "Conectar o YouTube (OAuth)", b: () => `<p>Para subir vídeos, crie um OAuth Client (Aplicativo da Web) com o redirecionamento <code>http://localhost:${esc(S.status.settings.port)}/oauth/callback</code>.</p>
    <div class="grid g2"><label class="f">Client ID<input id="wci"></label><label class="f">Client Secret<input id="wcs" type="password"></label></div>
    <div class="btns" style="margin-top:10px"><button class="ghost" id="woauth">Salvar e conectar canal</button></div><p class="muted small">Você pode conectar depois na aba Fila.</p>`,
   on: () => $("#woauth").onclick = e => act(e.target, async () => { await api("POST", "/api/settings", {google_client_id: $("#wci").value, google_client_secret: $("#wcs").value}); await connectYouTube(); }),
   save: async () => { if ($("#wci").value) await api("POST", "/api/settings", {google_client_id: $("#wci").value, google_client_secret: $("#wcs").value}); }},
  {t: "Primeiro molde", b: () => `<p>O molde é o perfil do canal.</p><div class="grid g2" id="wm">
    <label class="f">Nome<input name="name" value="Meu canal"></label><label class="f">Nicho<input name="niche" placeholder="ex.: curiosidades do espaço"></label>
    <label class="f">Tom<input name="tone" value="curioso e envolvente"></label><label class="f">Formato<select name="format"><option value="long">Longo</option><option value="short">Shorts</option></select></label></div>`,
   save: async () => { const d = formData($("#wm")); if (d.niche) { d.duration_min = d.format === "short" ? 0.75 : 3; await api("POST", "/api/molds", d); await loadCommon(); } }},
  {t: "Estilo de edição", b: () => `<p>Escolha o estilo do primeiro molde (dá para mudar depois).</p><label class="f">Estilo<select id="wst">${opts(S.meta.styles, "documentario", s => s.name, s => s.key)}</select></label>`,
   save: async () => { const m = S.molds[S.molds.length - 1]; if (m) { await api("PUT", "/api/molds/" + m.id, {style: $("#wst").value}); await loadCommon(); } }},
  {t: "Tudo pronto", b: () => `<p>Próximos passos:</p><ol><li>Caçada: encontre temas que estão explodindo.</li><li>Produzir: gere o vídeo completo.</li><li>Fila: agende nos seus canais.</li><li>Claude e Agentes: ligue o piloto automático.</li></ol>`,
   save: async () => { await api("POST", "/api/settings", {wizard_done: "1"}); }},
];
let wizStep = 0;
function wizGo(i) {
  wizStep = i; const w = WIZ[i];
  modal(`<div class="muted small">Assistente de primeiros passos · etapa ${i + 1} de ${WIZ.length}</div><div class="steps">${WIZ.map((_, j) => `<i class="${j <= i ? "on" : ""}"></i>`).join("")}</div>
    <h3>${w.t}</h3><div style="margin:12px 0">${w.b()}</div>
    <div class="btns">${i ? `<button class="ghost" id="wback">Voltar</button>` : ""}${i ? `<button id="wnext">${i === WIZ.length - 1 ? "Concluir" : "Continuar"}</button>` : ""}
    <button class="ghost" id="wskip" style="margin-left:auto">Fechar</button></div>`);
  w.on && w.on();
  $("#wskip").onclick = async () => { await api("POST", "/api/settings", {wizard_done: "1"}); closeModal(); };
  if ($("#wback")) $("#wback").onclick = () => wizGo(i - 1);
  if ($("#wnext")) $("#wnext").onclick = e => act(e.target, async () => { w.save && await w.save(); if (i === WIZ.length - 1) { closeModal(); await refreshStatus(); location.hash = "#cacada"; render(); } else wizGo(i + 1); });
}
$("#openWizard").onclick = () => wizGo(0);
$("#quitApp").onclick = async () => {
  if (!confirm("Fechar o Genie Dark? Os uploads agendados só saem com o app aberto.")) return;
  await api("POST", "/api/system/quit").catch(() => {});
  document.body.innerHTML = '<div class="empty" style="margin:60px">Genie Dark fechado. Pode fechar esta aba.</div>';
};

// =============================================================== ROTEAMENTO
async function render() {
  const tab = (location.hash || "#cacada").slice(1);
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.tab === tab));
  const el = $("#main");
  try { await (TABS[tab] || TABS.cacada)(el); } catch (e) { el.innerHTML = `<div class="empty">Erro: ${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", render);
(async () => {
  await refreshStatus(); await loadCommon(); await render();
  if (S.status.settings.wizard_done !== "1") wizGo(0);
  setInterval(refreshStatus, 30000);
})();
