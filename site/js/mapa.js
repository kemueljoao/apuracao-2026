"use strict";
/* Página Mapa Eleitoral: estados e municípios (malhas do IBGE) coloridos com os dados oficiais do TSE, e o
   ranking da apuração. O mapa colore; o ranking ordena e filtra. Os dois seguem o mesmo filtro de território
   (região e estado, na URL, compartilhado com as outras páginas) e nunca usam a projeção.
   Clicar num município o destaca sem mudar o filtro: quem percorre o ranking do Brasil continua nele. */
(() => {
  const A = Apuracao;
  const { $, el, sv, ok, pct, pp, inteiro, clamp, corLado, milhoes, semAcento, titulo, st } = A;

  const MODOS = { placar: "Placar parcial", variacao: "Variação", apuracao: "Apuração" };
  const PASSO = 50;
  const SIGLA_EST = { concluido: "concl", andamento: "andam", nao_iniciado: "zero", indisponivel: "sem" };
  const ROTULO_COMP = { x: "exata", e: "estimada", i: "indisponível" };
  const celular = () => matchMedia("(max-width: 760px)").matches;
  const semAnimacao = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  const loc = {
    modo: preferencia("mapa-modo", "placar", Object.keys(MODOS)),
    rank: { modo: "pct", estagio: "todos", busca: "", limite: PASSO },  // percentual apurado é o padrão
    sel: null,                                   // município destacado {uf, cd}
    geoBR: null, geoUF: {}, munUF: {}, munPedido: {}, nacional: null, nacionalPedido: 0, nacionalErro: false,
    vista: null, anima: 0, ocupado: 0, pendente: false,
  };

  function preferencia(chave, padrao, validos) {
    try { const v = localStorage.getItem(chave); return validos.includes(v) ? v : padrao; } catch (e) { return padrao; }
  }
  function guardar(chave, v) { try { localStorage.setItem(chave, v); } catch (e) { /* sem armazenamento local */ } }

  // ------------------------------------------------------------------ território
  const ufsResumo = () => st.resumo?.uf || [];
  const ufInfo = (uf) => ufsResumo().find((u) => u.uf === uf);
  const regiaoDe = (uf) => ufInfo(uf)?.regiao || (uf === "zz" ? "EX" : null);
  const nomeUF = (uf) => ufInfo(uf)?.nome || (uf === "zz" ? "Exterior" : (uf || "").toUpperCase());
  const idMun = (uf, cd) => uf + String(cd).padStart(5, "0");
  const ufMalha = () => loc.sel?.uf || st.uf;    // estado cuja malha municipal está no mapa
  const geoMun = (s) => (s ? loc.geoUF[s.uf]?.municipios.find((m) => m.cd === s.cd) : null);
  const dadoMun = (s) => (s ? loc.munUF[s.uf]?.municipios.find((m) => m.cd === s.cd) : null)
    || (s && loc.nacional ? loc.nacional.linhasObj.find((m) => m.uf === s.uf && m.cd === s.cd) : null);
  const nomeMun = (s) => dadoMun(s)?.nome || titulo(geoMun(s)?.nome || "") || "Município";
  const rotuloCen = (k) => st.resumo?.eleicao?.cenarios?.[k] || k || "";
  function escopoTexto() {
    if (st.uf) return nomeUF(st.uf);
    if (st.reg) return st.reg === "EX" ? "Exterior" : `Região ${A.REGIOES[st.reg]}`;
    return "Brasil";
  }

  // ------------------------------------------------------------------ dados (tudo oficial, nada projetado)
  async function carregarBR() {
    loc.geoBR = await A.getJSON("geo/brasil.json");
    desenharUFs();
    $("m-carregando").remove();
    enquadrar({ animar: false });
    pintar();
    if (ufMalha()) desenharMunicipios().then(() => enquadrar({ animar: false }));
  }
  async function carregarGeoUF(uf) {
    if (!loc.geoUF[uf]) loc.geoUF[uf] = await A.getJSON(`geo/${uf}.json`);
    return loc.geoUF[uf];
  }
  // Arquivo do estado: dados oficiais por município. Só busca de novo quando o resumo mudou de ciclo.
  async function carregarMunUF(uf, forcar = false) {
    if (!uf) return;
    const atual = loc.munUF[uf];
    if (!forcar && atual && atual.atualizado_em === st.resumo?.atualizado_em) return;
    if (!forcar && Date.now() - (loc.munPedido[uf] || 0) < 8000) return;
    loc.munPedido[uf] = Date.now();
    try {
      const d = await A.buscarAtual(`mun-${uf}`, `data/municipios/${uf}.json`);
      if (d && Array.isArray(d.municipios)) loc.munUF[uf] = d;
    } catch (e) { return; }
    pintar();
    renderPainel();
    if (st.uf === uf) renderRanking(true);
  }
  // Ranking do Brasil: um arquivo compacto por ciclo, lido no máximo a cada 30 s (só no escopo Brasil/região).
  async function carregarNacional(forcar = false) {
    const atual = loc.nacional;
    if (!forcar && atual && atual.atualizado_em === st.resumo?.atualizado_em) return;
    if (!forcar && atual && Date.now() - loc.nacionalPedido < 30000) return;
    loc.nacionalPedido = Date.now();
    try {
      const d = await A.buscarAtual("ranking", "data/ranking_municipios.json");
      if (!d || !Array.isArray(d.linhas) || !Array.isArray(d.campos)) throw new Error("ranking inválido");
      const ix = Object.fromEntries(d.campos.map((k, i) => [k, i]));
      d.linhasObj = d.linhas.map((r) => ({
        id: idMun(r[ix.uf], r[ix.cd]), uf: r[ix.uf], cd: r[ix.cd], nome: r[ix.nome], st: r[ix.st], ts: r[ix.ts],
        v13: r[ix.v13], v22: r[ix.v22], estagio: d.estagios[r[ix.estagio]], ordem_pct: r[ix.ordem_pct],
        ordem_votos: r[ix.ordem_votos], comp: r[ix.comparacao],
      }));
      loc.nacional = d;
      loc.nacionalErro = false;
    } catch (e) {
      if (String(e.message).includes("descartada")) return;
      loc.nacionalErro = !loc.nacional;
    }
    if (!st.uf) renderRanking(true);
    renderPainel();
  }

  // comparação histórica do município no cenário escolhido: x exata · e estimada · i indisponível · - sem votos
  function comparacaoDe(m) {
    if (typeof m.comp === "string" && loc.nacional) {
      const i = loc.nacional.cenarios.indexOf(st.cen);
      return i >= 0 ? m.comp.charAt(i) || "-" : "-";
    }
    if (!(m.st > 0)) return "-";
    if (!ok(m.base?.[st.cen])) return "i";
    return m.completo ? "x" : "e";
  }

  // ------------------------------------------------------------------ cores (o ranking não mexe nelas)
  const mistura = (cor, t) => `color-mix(in srgb, var(${cor}) ${Math.round(10 + 85 * clamp(t, 0, 1))}%, var(--mapa-base))`;
  function corPlacar(f) {
    if (!ok(f)) return "var(--mapa-base)";
    const t = (f - 0.5) / 0.2;  // 30% a 70% dos votos válidos apurados
    return mistura(t >= 0 ? "--pt" : "--pl", Math.abs(t));
  }
  function corVariacao(d) {
    if (!ok(d)) return "var(--mapa-base)";
    return mistura(d >= 0 ? "--pt" : "--pl", Math.abs(d) / 8);  // ±8 p.p., como no mapa da página inicial
  }
  function corApuracao(m) {
    const e = A.estagio(m);
    if (e === "indisponivel") return "url(#hachura)";
    if (e === "concluido") return "color-mix(in srgb, var(--confirma) 80%, var(--mapa-base))";
    if (e === "nao_iniciado") return "var(--mapa-base)";
    return `color-mix(in srgb, var(--tinta-2) ${Math.round(14 + 56 * A.fracApurada(m))}%, var(--mapa-base))`;
  }
  function corMun(m) {
    if (loc.modo === "apuracao") return corApuracao(m);
    if (loc.modo === "variacao") return corVariacao(m.delta?.[st.cen]);
    return corPlacar(A.fatia(m.v13, m.v22));
  }
  function corUF(u) {
    if (loc.modo === "apuracao") return corApuracao({ st: u.st, ts: u.ts });
    if (loc.modo === "variacao") return corVariacao(u.delta?.[st.cen]);
    return corPlacar(u.fatia_pt);
  }

  // ------------------------------------------------------------------ mapa SVG
  const svg = sv("svg", { class: "geo", preserveAspectRatio: "xMidYMid meet", role: "img", "aria-label": "Mapa eleitoral" });
  const padrao = sv("pattern", { id: "hachura", patternUnits: "userSpaceOnUse", width: 8, height: 8, patternTransform: "rotate(45)" });
  const fundoHachura = sv("rect", { class: "hachura-fundo", width: 8, height: 8 });
  const linhaHachura = sv("path", { class: "hachura-linha", d: "M0 0V8" });
  padrao.append(fundoHachura, linhaHachura);
  const camadas = { uf: sv("g", { class: "c-uf" }), mun: sv("g", { class: "c-mun" }), borda: sv("g", { class: "c-borda" }), sel: sv("g", { class: "c-sel" }) };
  svg.append(sv("defs"), camadas.uf, camadas.mun, camadas.borda, camadas.sel);
  svg.firstChild.append(padrao);

  function desenharUFs() {
    camadas.uf.replaceChildren(...loc.geoBR.ufs.map((u) => sv("path", { d: u.d, class: "uf", "data-uf": u.uf })));
    camadas.borda.replaceChildren(...loc.geoBR.ufs.map((u) => sv("path", { d: u.d })));
  }
  async function desenharMunicipios() {
    const uf = ufMalha() && ufMalha() !== "zz" ? ufMalha() : "";
    if (camadas.mun.dataset.uf === uf) { pintar(); desenharSelecao(); return; }
    camadas.mun.replaceChildren();
    camadas.mun.dataset.uf = "";
    if (uf) {
      let g;
      try { g = await carregarGeoUF(uf); } catch (e) { return; }
      if (uf !== ufMalha()) return;  // a seleção mudou enquanto a malha chegava
      camadas.mun.replaceChildren(...g.municipios.map((m) => sv("path", { d: m.d, class: "mun", "data-uf": uf, "data-cd": m.cd })));
      camadas.mun.dataset.uf = uf;
    }
    pintar();
    desenharSelecao();
  }
  function pintar() {
    if (!loc.geoBR) return;
    const comMalha = camadas.mun.dataset.uf || "";
    for (const p of camadas.uf.children) {
      const uf = p.dataset.uf, u = ufInfo(uf);
      const fora = (st.reg && regiaoDe(uf) !== st.reg) || (comMalha && uf !== comMalha);
      p.style.fill = uf === comMalha ? "var(--mapa-base)" : fora || !u ? "var(--mapa-contexto)" : corUF(u);
      p.classList.toggle("fora", !!fora);
    }
    const d = comMalha ? loc.munUF[comMalha] : null;
    const porCd = d ? new Map(d.municipios.map((m) => [m.cd, m])) : null;
    for (const p of camadas.mun.children) {
      const m = porCd?.get(Number(p.dataset.cd));
      p.style.fill = m ? corMun(m) : "var(--mapa-base)";
    }
    svg.setAttribute("aria-label", `Mapa eleitoral: ${MODOS[loc.modo].toLowerCase()} em ${escopoTexto()}${loc.sel ? `, ${nomeMun(loc.sel)} em destaque` : ""}. O ranking ao lado traz os mesmos dados em lista.`);
  }
  function desenharSelecao() {
    camadas.sel.replaceChildren();
    const m = geoMun(loc.sel);
    if (!m) return;
    camadas.sel.append(sv("path", { class: "sel-contorno", d: m.d }), sv("circle", { class: "sel-anel", cx: m.c[0], cy: m.c[1], r: 1 }));
    ajustarEscala();
  }
  // espessuras e marcadores em pixels de tela, qualquer que seja o zoom
  function ajustarEscala() {
    if (!loc.vista) return;
    const px = loc.vista[2] / Math.max(tamanhoSVG().width, 1);
    const lado = 7 * px;
    for (const [k, v] of [["width", lado], ["height", lado]]) { padrao.setAttribute(k, v.toFixed(2)); fundoHachura.setAttribute(k, v.toFixed(2)); }
    linhaHachura.setAttribute("d", `M0 0V${lado.toFixed(2)}`);
    linhaHachura.setAttribute("stroke-width", (1.2 * px).toFixed(2));
    const anel = camadas.sel.querySelector(".sel-anel"), m = geoMun(loc.sel);
    if (anel && m) {
      const tam = Math.max(m.caixa[2] - m.caixa[0], m.caixa[3] - m.caixa[1]) / px;
      anel.setAttribute("r", (13 * px).toFixed(1));
      anel.style.display = tam < 16 ? "" : "none";  // município pequeno demais para ver o contorno
    }
  }

  // ------------------------------------------------------------------ enquadramento, zoom e arrasto
  const tamanhoSVG = () => svg.getBoundingClientRect();
  function aspecto() { const r = tamanhoSVG(); return Math.max(r.width, 1) / Math.max(r.height, 1); }
  function caixaParaVista(c, margem) {
    let w = (c[2] - c[0]) * (1 + 2 * margem), h = (c[3] - c[1]) * (1 + 2 * margem);
    const cx = (c[0] + c[2]) / 2, cy = (c[1] + c[3]) / 2, r = aspecto();
    if (w / h < r) w = h * r; else h = w / r;
    return [cx - w / 2, cy - h / 2, w, h];
  }
  function caixaAlvo() {
    const m = geoMun(loc.sel);
    if (m) {
      const [x0, y0, x1, y1] = m.caixa, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      const meia = Math.max(x1 - x0, y1 - y0, 320) / 2;  // municípios pequenos: mostra os vizinhos
      return { caixa: [cx - meia, cy - meia, cx + meia, cy + meia], margem: 0.45 };
    }
    const uf = st.uf && st.uf !== "zz" ? st.uf : null;
    if (uf) return { caixa: loc.geoUF[uf]?.caixa || loc.geoBR.ufs.find((u) => u.uf === uf)?.caixa || loc.geoBR.caixa, margem: 0.04 };
    if (st.reg && st.reg !== "EX") {
      const cs = loc.geoBR.ufs.filter((u) => regiaoDe(u.uf) === st.reg).map((u) => u.caixa);
      if (cs.length) return { caixa: [Math.min(...cs.map((c) => c[0])), Math.min(...cs.map((c) => c[1])), Math.max(...cs.map((c) => c[2])), Math.max(...cs.map((c) => c[3]))], margem: 0.04 };
    }
    return { caixa: loc.geoBR.caixa, margem: 0.02 };
  }
  function enquadrar({ animar = true } = {}) {
    if (!loc.geoBR || !tamanhoSVG().width) return;
    const { caixa, margem } = caixaAlvo();
    animarVista(caixaParaVista(caixa, margem), animar);
  }
  function definirVista(v) {
    loc.vista = v;
    svg.setAttribute("viewBox", v.map((x) => x.toFixed(1)).join(" "));
    ajustarEscala();
  }
  function animarVista(alvo, animar) {
    cancelAnimationFrame(loc.anima);
    const ini = loc.vista;
    if (!ini || !animar || semAnimacao()) { definirVista(alvo); return; }
    const t0 = performance.now(), dur = 480;
    const c0 = [ini[0] + ini[2] / 2, ini[1] + ini[3] / 2], c1 = [alvo[0] + alvo[2] / 2, alvo[1] + alvo[3] / 2];
    const quadro = (agora) => {
      const t = Math.min(1, (agora - t0) / dur), e = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
      const w = ini[2] * (alvo[2] / ini[2]) ** e, h = ini[3] * (alvo[3] / ini[3]) ** e;  // zoom em escala log
      const cx = c0[0] + (c1[0] - c0[0]) * e, cy = c0[1] + (c1[1] - c0[1]) * e;
      definirVista([cx - w / 2, cy - h / 2, w, h]);
      if (t < 1) loc.anima = requestAnimationFrame(quadro);
    };
    loc.anima = requestAnimationFrame(quadro);
  }
  function paraMapa(x, y) {
    const r = svg.getBoundingClientRect(), [vx, vy, vw, vh] = loc.vista;
    return [vx + ((x - r.left) / r.width) * vw, vy + ((y - r.top) / r.height) * vh];
  }
  function zoomEm([mx, my], fator) {
    if (!loc.vista || !loc.geoBR) return;
    const [x, y, w, h] = loc.vista, larguraBR = loc.geoBR.caixa[2] - loc.geoBR.caixa[0];
    const nw = clamp(w * fator, 120, larguraBR * 1.8), f = nw / w;
    definirVista([mx - (mx - x) * f, my - (my - y) * f, w * f, h * f]);
  }
  function arrastar(dx, dy) {
    const r = svg.getBoundingClientRect(), [x, y, w, h] = loc.vista;
    definirVista([x - (dx / r.width) * w, y - (dy / r.height) * h, w, h]);
  }

  const toques = new Map();
  let gesto = null;
  function aoApertar(e) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (!loc.vista) return;
    try { svg.setPointerCapture(e.pointerId); } catch (erro) { /* ponteiro já liberado */ }
    toques.set(e.pointerId, [e.clientX, e.clientY]);
    cancelAnimationFrame(loc.anima);
    if (toques.size === 1) gesto = { ini: [e.clientX, e.clientY], moveu: false, multi: false };
    else if (gesto) gesto.multi = true;
    esconderDica();
  }
  function aoMover(e) {
    if (!toques.has(e.pointerId)) { if (e.pointerType === "mouse") mostrarDica(e); return; }
    const ant = toques.get(e.pointerId), atual = [e.clientX, e.clientY];
    if (toques.size === 1 && gesto) {
      if (Math.hypot(atual[0] - gesto.ini[0], atual[1] - gesto.ini[1]) > 6) gesto.moveu = true;
      if (gesto.moveu) arrastar(atual[0] - ant[0], atual[1] - ant[1]);
    } else if (toques.size === 2) {
      const outro = [...toques.entries()].find(([id]) => id !== e.pointerId)[1];
      const d0 = Math.hypot(ant[0] - outro[0], ant[1] - outro[1]), d1 = Math.hypot(atual[0] - outro[0], atual[1] - outro[1]);
      const m0 = [(ant[0] + outro[0]) / 2, (ant[1] + outro[1]) / 2], m1 = [(atual[0] + outro[0]) / 2, (atual[1] + outro[1]) / 2];
      if (d0 > 0 && d1 > 0) zoomEm(paraMapa(...m0), d0 / d1);
      arrastar(m1[0] - m0[0], m1[1] - m0[1]);
      if (gesto) gesto.moveu = true;
    }
    toques.set(e.pointerId, atual);
  }
  function aoSoltar(e) {
    const eraUnico = toques.size === 1;
    toques.delete(e.pointerId);
    if (e.type === "pointerup" && eraUnico && gesto && !gesto.moveu && !gesto.multi) tocar(e.clientX, e.clientY);
    if (!toques.size) gesto = null;
  }
  function tocar(x, y) {
    const alvo = document.elementFromPoint(x, y);
    if (!alvo || !svg.contains(alvo)) return;
    if (alvo.classList.contains("mun")) selecionar({ uf: alvo.dataset.uf, cd: Number(alvo.dataset.cd) }, "mapa");
    else if (alvo.classList.contains("uf")) escolherUF(alvo.dataset.uf);
  }

  // dica ao passar o mouse
  function textoValor(m, eUF) {
    const e = A.estagio(m), f = eUF ? m.fatia_pt : A.fatia(m.v13, m.v22);
    if (loc.modo === "apuracao") return e === "indisponivel" ? "sem informação de seções" : `${pct(A.fracApurada(m), 0)} das seções`;
    if (loc.modo === "variacao") { const d = m.delta?.[st.cen]; return ok(d) ? `${pp(d)} sobre o PT no ${rotuloCen(st.cen)}` : "sem comparação ainda"; }
    if (!ok(f)) return "sem votos apurados";
    const n = A.nomes();
    return f >= 0.5 ? `${A.curto(n.pt)} ${pct(f)} dos válidos apurados` : `${A.curto(n.pl)} ${pct(1 - f)} dos válidos apurados`;
  }
  function mostrarDica(e) {
    const dica = $("m-dica"), alvo = e.target;
    let txt = null;
    if (alvo.classList?.contains("mun")) {
      const s = { uf: alvo.dataset.uf, cd: Number(alvo.dataset.cd) }, m = loc.munUF[s.uf]?.municipios.find((x) => x.cd === s.cd);
      txt = [nomeMun(s), m ? textoValor(m, false) : "carregando…"];
    } else if (alvo.classList?.contains("uf")) {
      const u = ufInfo(alvo.dataset.uf);
      if (u && !alvo.classList.contains("fora")) txt = [u.nome, textoValor(u, true)];
      else if (u) txt = [u.nome, "clique para abrir o estado"];
    }
    if (!txt) { esconderDica(); return; }
    dica.replaceChildren(el("b", { text: txt[0] }), el("span", { text: txt[1] }));
    dica.hidden = false;
    const caixa = $("m-mapa").getBoundingClientRect();
    let x = e.clientX - caixa.left + 14, y = e.clientY - caixa.top + 14;
    if (x + dica.offsetWidth > caixa.width - 8) x = e.clientX - caixa.left - dica.offsetWidth - 14;
    if (y + dica.offsetHeight > caixa.height - 8) y = e.clientY - caixa.top - dica.offsetHeight - 14;
    dica.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
  }
  function esconderDica() { $("m-dica").hidden = true; }

  // ------------------------------------------------------------------ seleção e filtros (estado compartilhado)
  function sincronizarURL() {
    // o município só entra na URL quando é do estado filtrado: é assim que as outras páginas o entendem
    A.setFiltro({ mun: loc.sel && loc.sel.uf === st.uf ? loc.sel.cd : null, zona: null, secao: null });
  }
  function selecionar(s, origem) {
    loc.sel = s;
    sincronizarURL();
    carregarMunUF(s.uf);
    desenharMunicipios().then(() => enquadrar());
    renderTrilha();
    renderPainel();
    renderRanking();
    if (celular()) gaveta(false);  // mostra o mapa; o resumo do município fica na alça da gaveta
    if (origem === "mapa" && !celular()) {
      const item = document.querySelector(`.r-lista [data-id="${idMun(s.uf, s.cd)}"]`);
      if (item) item.scrollIntoView({ block: "nearest", behavior: semAnimacao() ? "auto" : "smooth" });
    }
  }
  function mudarFiltro(mud) {
    loc.sel = null;
    loc.rank.limite = PASSO;
    A.setFiltro({ ...mud, mun: null, zona: null, secao: null });
    if (st.uf) carregarMunUF(st.uf, true); else carregarNacional(true);
    desenharMunicipios().then(() => enquadrar());
    renderTudo();
  }
  const escolherUF = (uf) => mudarFiltro({ uf, reg: uf ? regiaoDe(uf) : st.reg });
  const escolherRegiao = (reg) => mudarFiltro({ reg, uf: null });

  function renderTrilha() {
    const itens = [["Brasil", st.reg || st.uf || loc.sel ? () => escolherRegiao(null) : null]];
    if (st.reg) itens.push([A.REGIOES[st.reg], st.uf || loc.sel ? () => escolherRegiao(st.reg) : null]);
    if (st.uf) itens.push([nomeUF(st.uf), loc.sel ? () => escolherUF(st.uf) : null]);
    if (loc.sel) itens.push([`${nomeMun(loc.sel)}${loc.sel.uf !== st.uf ? ` (${loc.sel.uf.toUpperCase()})` : ""}`, null]);
    const nos = [];
    itens.forEach(([nome, ir], i) => {
      if (i) nos.push(el("span", { class: "trilha-sep", "aria-hidden": "true", text: "›" }));
      const b = el("button", { type: "button", class: "trilha-item", text: nome, "aria-current": ir ? null : "location" });
      if (ir) b.addEventListener("click", ir);
      nos.push(b);
    });
    $("m-trilha").replaceChildren(...nos);
  }
  // só reconstrói as opções quando mudam (não fecha a lista aberta a cada atualização)
  function preencher(sel, opcoes, valor, rotuloVazio) {
    const todas = rotuloVazio === null ? opcoes : [["", rotuloVazio], ...opcoes];
    const atual = [...sel.options].map((o) => `${o.value}|${o.textContent}`).join(";");
    if (atual !== todas.map(([v, t]) => `${v}|${t}`).join(";")) sel.replaceChildren(...todas.map(([v, t]) => el("option", { value: v, text: t })));
    sel.value = valor ?? "";
  }
  function renderFiltros() {
    preencher($("m-reg"), A.ORDEM_REGIOES.map((r) => [r, A.REGIOES[r]]), st.reg, "Brasil");
    const ufs = ufsResumo().filter((u) => !st.reg || u.regiao === st.reg).sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
    preencher($("m-uf"), ufs.map((u) => [u.uf, u.nome]), st.uf, st.reg ? `Todos de ${A.REGIOES[st.reg]}` : "Todos");
    const cen = st.resumo?.eleicao?.cenarios || {};
    preencher($("m-cen"), Object.entries(cen), st.cen, null);
  }
  function renderModo() {
    for (const b of $("m-modo").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.modo === loc.modo));
    renderLegenda();
  }
  function renderLegenda() {
    const n = A.nomes(), leg = $("m-legenda");
    const amostra = (cls, txt) => el("span", { class: "leg-item" }, el("i", { class: `leg-amostra ${cls}` }), el("span", { text: txt }));
    const grad = (esq, dir) => el("span", { class: "leg-item" }, el("span", { text: esq }), el("i", { class: `leg-grad ${loc.modo}` }), el("span", { text: dir }));
    if (loc.modo === "apuracao") {
      leg.replaceChildren(amostra("a-zero", "0%"), el("span", { class: "leg-item" }, el("span", { text: "1%" }), el("i", { class: "leg-grad apuracao" }), el("span", { text: "99%" })),
        amostra("a-cheio", "100% apurado"), amostra("a-sem", "sem informação"));
    } else if (loc.modo === "variacao") {
      leg.replaceChildren(grad(`${A.curto(n.pl)} avança −8 p.p.`, `+8 p.p. ${A.curto(n.pt)} avança`), amostra("a-zero", "sem comparação"),
        el("span", { class: "leg-nota", text: `Lula hoje − PT no ${rotuloCen(st.cen)}, nas mesmas cidades` }));
    } else {
      leg.replaceChildren(grad(`${A.curto(n.pl)} 70%`, `70% ${A.curto(n.pt)}`), amostra("a-zero", "sem votos apurados"),
        el("span", { class: "leg-nota", text: "% dos votos válidos já apurados; não é projeção" }));
    }
  }

  // ------------------------------------------------------------------ painel do território ou município
  function linhaPlacar(v13, v22) {
    const n = A.nomes(), tot = v13 + v22, f = tot > 0 ? v13 / tot : null;
    const barra = el("div", { class: "barra-votos m-barra", role: "img", "aria-label": tot ? `${n.pt} ${pct(f)}, ${n.pl} ${pct(1 - f)}` : "Sem votos apurados" },
      el("i", { class: "pt" }), el("i", { class: "pl" }), el("span", { class: "marca-50", "aria-hidden": "true" }));
    barra.children[0].style.width = tot ? `${(100 * f).toFixed(2)}%` : "0%";
    barra.children[1].style.width = tot ? `${(100 * (1 - f)).toFixed(2)}%` : "0%";
    const lado = (cls, nome, v, fr) => el("div", { class: `m-cand ${cls}` }, el("span", { class: "m-cand-nome", text: nome }),
      el("b", { class: `${cls}-t`, text: tot ? pct(fr) : "—" }), el("small", { text: `${inteiro(v)} votos` }));
    return el("div", { class: "m-placar" }, el("div", { class: "m-cands" }, lado("pt", A.curto(n.pt), v13, f), lado("pl", A.curto(n.pl), v22, tot ? 1 - f : null)), barra);
  }
  const metrica = (rot, valor, sub, cls) => el("div", { class: "metrica" }, el("dt", { text: rot }),
    el("dd", { class: cls || null, text: valor }), sub ? el("dd", { class: "metrica-sub", text: sub }) : null);
  function etiquetaEstagio(e) {
    return el("span", { class: `etiqueta est-${SIGLA_EST[e]}`, text: A.ROTULO_ESTAGIO[e] });
  }
  function etiquetaComp(c) {
    if (!ROTULO_COMP[c]) return null;
    return el("span", { class: `etiqueta${c === "x" ? " exato" : c === "i" ? " indisp" : ""}`, text: ROTULO_COMP[c] });
  }

  function renderPainel() {
    const cont = $("m-detalhe");
    if (!st.resumo) return;
    const n = A.nomes();
    let blocos;
    if (loc.sel) {
      const s = loc.sel, m = dadoMun(s);
      renderCartao(s, m);
      const cab = el("div", { class: "m-cab" },
        el("p", { class: "sobretitulo", text: `Município · ${nomeUF(s.uf)}` }), el("h2", { class: "m-nome", text: nomeMun(s) }));
      if (!m) { cont.replaceChildren(cab, el("p", { class: "vazio", text: "Carregando os resultados do município…" })); atualizarAlca(); return; }
      const e = A.estagio(m), c = comparacaoDe(m), d = m.delta?.[st.cen], hist = m.base?.[st.cen];
      cab.append(el("div", { class: "m-selos" }, etiquetaEstagio(e)));
      const href = `index.html?reg=${regiaoDe(s.uf) || ""}&uf=${s.uf}&mun=${s.cd}`;
      blocos = [cab, linhaPlacar(m.v13 || 0, m.v22 || 0),
        el("dl", { class: "m-metricas" },
          metrica("Seções totalizadas", e === "indisponivel" ? "sem informação" : `${inteiro(m.st)} de ${inteiro(m.ts)}`, e === "indisponivel" ? "o TSE ainda não informou o total de seções" : pct(A.fracApurada(m), 1)),
          metrica("Votos válidos apurados", inteiro(A.votosApurados(m)), `${A.curto(n.pt)} + ${A.curto(n.pl)}, já totalizados`),
          metrica(`PT no ${rotuloCen(st.cen)}`, pct(hist), "mesmo município"),
          el("div", { class: "metrica" }, el("dt", { text: "Variação de Lula" }), el("dd", { class: corLado(d), text: ok(d) ? pp(d) : "—" }),
            el("dd", { class: "metrica-sub" }, etiquetaComp(c) || el("span", { text: "sem votos ainda" })))),
        el("p", { class: "nota-lateral", text: c === "x" ? "Município 100% apurado: compara o total do município nas duas eleições. Não é uma comparação seção a seção." :
          c === "e" ? "Município parcial: o histórico é proporcional ao eleitorado já apurado, porque o TSE não informa quais seções chegaram." :
            c === "i" ? "Sem dado comparável deste município no cenário escolhido." : "" }),
        s.uf === "zz" ? el("p", { class: "nota-lateral", text: "Cidade do exterior: não aparece no mapa." }) : null,
        el("a", { class: "link-discreto", href, text: "Ver zonas e seções na página de apuração →" })];
    } else if (st.uf) {
      renderCartao(null);
      const u = ufInfo(st.uf);
      if (!u) { cont.replaceChildren(el("p", { class: "vazio", text: "Carregando…" })); return; }
      const cu = (st.resumo.comparacoes?.cenarios?.[st.cen]?.uf || []).find((x) => x.uf === st.uf);
      const e = A.estagio({ st: u.st, ts: u.ts }), d = u.delta?.[st.cen];
      const c = !cu ? ((u.st || 0) > 0 ? "i" : "-") : cu.exato ? "x" : "e";
      blocos = [el("div", { class: "m-cab" }, el("p", { class: "sobretitulo", text: `Estado · ${A.REGIOES[u.regiao] || ""}` }),
        el("h2", { class: "m-nome", text: u.nome }), el("div", { class: "m-selos" }, etiquetaEstagio(e))),
      linhaPlacar(u.votos_pt || 0, u.votos_pl || 0),
      el("dl", { class: "m-metricas" },
        metrica("Seções totalizadas", `${inteiro(u.st)} de ${inteiro(u.ts)}`, pct(u.pct_secoes, 1)),
        metrica("Votos válidos apurados", inteiro((u.votos_pt || 0) + (u.votos_pl || 0)), "soma dos municípios já lidos"),
        metrica(`PT no ${rotuloCen(st.cen)}`, pct(cu?.cen_fatia_pt), "mesmos municípios"),
        el("div", { class: "metrica" }, el("dt", { text: "Variação de Lula" }), el("dd", { class: corLado(d), text: ok(d) ? pp(d) : "—" }),
          el("dd", { class: "metrica-sub" }, etiquetaComp(c) || el("span", { text: "sem votos ainda" })))),
      el("a", { class: "link-discreto", href: `index.html?reg=${u.regiao}&uf=${u.uf}`, text: "Ver municípios e comparações na página de apuração →" })];
    } else {
      renderCartao(null);
      const lista = ufsResumo().filter((u) => !st.reg || u.regiao === st.reg);
      const tse = st.resumo.tse || {};
      const nacional = !st.reg && ok(tse.votos_pt);
      const v13 = nacional ? tse.votos_pt : lista.reduce((a, u) => a + (u.votos_pt || 0), 0);
      const v22 = nacional ? tse.votos_pl : lista.reduce((a, u) => a + (u.votos_pl || 0), 0);
      const s = nacional ? tse.secoes_totalizadas : lista.reduce((a, u) => a + (u.st || 0), 0);
      const ts = nacional ? tse.secoes_total : lista.reduce((a, u) => a + (u.ts || 0), 0);
      blocos = [el("div", { class: "m-cab" }, el("p", { class: "sobretitulo", text: nacional ? "Total oficial do TSE" : "Soma dos estados" }),
        el("h2", { class: "m-nome", text: escopoTexto() })),
      linhaPlacar(v13 || 0, v22 || 0),
      el("dl", { class: "m-metricas" },
        metrica("Seções totalizadas", `${inteiro(s)} de ${inteiro(ts)}`, pct(ts ? s / ts : null, 2)),
        metrica("Votos válidos apurados", inteiro((v13 || 0) + (v22 || 0)), `${A.curto(n.pt)} + ${A.curto(n.pl)}`)),
      el("p", { class: "nota-lateral", text: "Clique num estado do mapa ou escolha acima para ver os municípios." })];
    }
    cont.replaceChildren(...blocos.filter(Boolean));
    atualizarAlca();
  }
  // cartão sobre o mapa com o resultado do município destacado (no celular, a alça da gaveta faz esse papel)
  function renderCartao(s, m) {
    const c = $("m-cartao");
    if (!s) { c.hidden = true; return; }
    const n = A.nomes();
    const fechar = el("button", { type: "button", class: "mc-fechar", "aria-label": "Tirar o destaque", text: "×" });
    fechar.addEventListener("click", desmarcar);
    const cab = el("div", { class: "mc-cab" }, el("div", null,
      el("p", { class: "sobretitulo", text: `Município · ${s.uf === "zz" ? "Exterior" : s.uf.toUpperCase()}` }), el("b", { class: "mc-nome", text: nomeMun(s) })), fechar);
    if (!m) { c.replaceChildren(cab, el("p", { class: "nota-lateral", text: "Carregando os resultados…" })); c.hidden = false; return; }
    const e = A.estagio(m), f = A.fatia(m.v13, m.v22), d = m.delta?.[st.cen];
    const detalhes = el("button", { type: "button", class: "link-discreto mc-mais", text: "Ver detalhes" });
    detalhes.addEventListener("click", () => $("m-detalhe").scrollIntoView({ behavior: semAnimacao() ? "auto" : "smooth", block: "start" }));
    c.replaceChildren(cab,
      el("div", { class: "mc-linha" }, etiquetaEstagio(e),
        el("span", { text: e === "indisponivel" ? "sem informação de seções" : `${inteiro(m.st)} de ${inteiro(m.ts)} seções · ${inteiro(A.votosApurados(m))} votos` })),
      el("div", { class: "mc-placar" }, el("span", { class: "pt-t", text: `${A.curto(n.pt)} ${ok(f) ? pct(f) : "—"}` }),
        el("span", { class: "pl-t", text: `${ok(f) ? pct(1 - f) : "—"} ${A.curto(n.pl)}` })),
      ok(d) ? el("p", { class: "mc-var" }, el("span", { class: corLado(d), text: pp(d) }), ` sobre o PT no ${rotuloCen(st.cen)} `, etiquetaComp(comparacaoDe(m))) : null,
      detalhes);
    c.hidden = false;
  }
  function desmarcar() {
    if (!loc.sel) return;
    loc.sel = null;
    sincronizarURL();
    desenharMunicipios().then(() => enquadrar());
    renderTrilha();
    renderPainel();
    renderRanking();
  }

  function atualizarAlca() {
    const t = $("m-alca-txt");
    if (loc.sel) {
      const m = dadoMun(loc.sel);
      t.textContent = m ? `${nomeMun(loc.sel)} · ${A.estagio(m) === "indisponivel" ? "sem informação" : pct(A.fracApurada(m), 0) + " apurado"} · ver detalhes` : nomeMun(loc.sel);
    } else {
      t.textContent = `Ranking da apuração · ${escopoTexto()}`;
    }
  }
  function gaveta(abrir) {
    $("m-painel").classList.toggle("aberto", abrir);
    $("m-alca").setAttribute("aria-expanded", String(abrir));
  }

  // ------------------------------------------------------------------ ranking da apuração
  function linhasDoEscopo() {
    if (st.uf) {
      const d = loc.munUF[st.uf];
      return d ? d.municipios.map((m) => ({ ...m, uf: st.uf, id: idMun(st.uf, m.cd) })) : null;
    }
    if (!loc.nacional) return null;
    const todas = loc.nacional.linhasObj;
    return st.reg ? todas.filter((m) => regiaoDe(m.uf) === st.reg) : todas;
  }
  function renderIndicadores(linhas) {
    $("r-escopo").textContent = `Municípios · ${escopoTexto()}`;
    const dl = $("r-indicadores");
    if (!linhas) { dl.replaceChildren(); return; }
    const cont = { concluido: 0, andamento: 0, nao_iniciado: 0, indisponivel: 0 };
    for (const m of linhas) cont[A.estagio(m)] += 1;
    const com = linhas.length - cont.indisponivel;
    dl.replaceChildren(
      metrica("100% apurados", inteiro(cont.concluido), null, "r-ind-concl"),
      metrica("Em andamento", inteiro(cont.andamento)),
      metrica("Não iniciados", inteiro(cont.nao_iniciado)),
      metrica("Com dados", `${inteiro(com)} de ${inteiro(linhas.length)}`, cont.indisponivel ? `${inteiro(cont.indisponivel)} sem informação de progresso` : null));
    const semInfo = $("r-estagio").querySelector('[data-estagio="indisponivel"]');
    semInfo.hidden = !cont.indisponivel && loc.rank.estagio !== "indisponivel";
  }
  function listaOcupada() {
    const l = $("r-lista");
    return Date.now() - loc.ocupado < 3500 || l.matches(":hover") || l.contains(document.activeElement);
  }
  function aplicarPendente() {
    if (!loc.pendente) return;
    if (listaOcupada()) { setTimeout(aplicarPendente, 1500); return; }
    renderRanking();
  }
  const versaoDoEscopo = () => (st.uf ? loc.munUF[st.uf]?.atualizado_em : loc.nacional?.atualizado_em) || null;
  // dadosNovos: veio de uma atualização automática; se a pessoa está mexendo na lista, não reordena sob o dedo
  function renderRanking(dadosNovos = false) {
    const versao = versaoDoEscopo();
    if (dadosNovos && versao && versao === loc.versaoLista) return;  // nada mudou desde a última lista
    const linhas = linhasDoEscopo();
    renderIndicadores(linhas);
    for (const b of $("r-modo").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.modo === loc.rank.modo));
    for (const b of $("r-estagio").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.estagio === loc.rank.estagio));
    $("r-explica").textContent = loc.rank.modo === "votos"
      ? "Mais votos válidos já contabilizados primeiro; empate pelo percentual de seções e depois pelo nome."
      : "Maior percentual de seções totalizadas primeiro; entre os 100% apurados, quem contabilizou mais votos vem antes.";
    if (dadosNovos && listaOcupada() && $("r-lista").querySelector("[data-id]")) {
      loc.pendente = true;
      $("r-novo").hidden = false;
      return;
    }
    loc.versaoLista = versao;
    loc.pendente = false;
    $("r-novo").hidden = true;
    const ol = $("r-lista");
    if (!linhas) {
      const erro = !st.uf && loc.nacionalErro;
      ol.replaceChildren(el("li", { class: "vazio", text: erro ? "Não foi possível carregar o ranking. A página tenta de novo sozinha." : "Carregando o ranking…" }));
      $("r-mais").hidden = true;
      return;
    }
    const q = semAcento(loc.rank.busca.trim());
    const fil = linhas.filter((m) => (loc.rank.estagio === "todos" || A.estagio(m) === loc.rank.estagio) && (!q || semAcento(m.nome).includes(q)));
    A.ordenarApuracao(fil, loc.rank.modo);
    const visiveis = fil.slice(0, loc.rank.limite);
    const selId = loc.sel ? idMun(loc.sel.uf, loc.sel.cd) : null;
    const itens = visiveis.map((m, i) => itemRanking(m, i + 1, m.id === selId));
    if (selId && !visiveis.some((m) => m.id === selId)) {
      const j = fil.findIndex((m) => m.id === selId);
      if (j >= 0) itens.unshift(itemRanking(fil[j], j + 1, true, true));
    }
    if (!itens.length) {
      itens.push(el("li", { class: "vazio", text: q ? "Nenhum município com esse nome neste filtro." :
        loc.rank.estagio === "concluido" ? "Nenhum município 100% apurado ainda." : "Nenhum município neste estágio da apuração." }));
    }
    ol.replaceChildren(...itens);
    const resto = fil.length - visiveis.length;
    $("r-mais").hidden = resto <= 0;
    $("r-mais").textContent = `Mostrar mais ${inteiro(Math.min(PASSO, resto))} de ${inteiro(resto)}`;
  }
  function itemRanking(m, pos, sel, fixado) {
    const e = A.estagio(m), f = A.fracApurada(m), v = A.votosApurados(m), comp = e === "concluido" ? comparacaoDe(m) : null;
    const porVotos = loc.rank.modo === "votos";
    const progTxt = e === "indisponivel" ? "sem informação" : `${pct(f, f > 0 && f < 0.01 ? 1 : 0)} das seções`;
    const barra = el("span", { class: "r-barra", "aria-hidden": "true" }, el("i"));
    barra.firstChild.style.width = `${(100 * Math.max(f, 0)).toFixed(1)}%`;
    const meta = el("small", null, el("span", { text: `${m.uf === "zz" ? "Exterior" : m.uf.toUpperCase()} · ${porVotos ? progTxt : `${inteiro(v)} votos`}` }));
    if (e === "concluido") meta.append(el("span", { class: "r-check", text: " ✓" }));
    if (comp && ROTULO_COMP[comp]) meta.append(" ", etiquetaComp(comp));
    const botao = el("button", { type: "button", class: "r-botao", "aria-current": sel ? "true" : null },
      el("span", { class: "r-pos", text: inteiro(pos) }),
      el("span", { class: "r-nome" }, el("b", { text: m.nome }), meta),
      el("span", { class: "r-valor" }, el("b", { text: porVotos ? milhoesOuInteiro(v) : e === "indisponivel" ? "—" : pct(f, f > 0 && f < 0.01 ? 1 : 0) }), barra));
    botao.addEventListener("click", () => selecionar({ uf: m.uf, cd: m.cd }, "lista"));
    return el("li", { class: `r-item est-${SIGLA_EST[e]}${sel ? " sel" : ""}${fixado ? " fixado" : ""}`, "data-id": m.id },
      fixado ? el("span", { class: "r-fixado", text: "Selecionado" }) : null, botao);
  }
  const milhoesOuInteiro = (v) => (v >= 1e5 ? milhoes(v) : inteiro(v));

  // ------------------------------------------------------------------ ciclo
  function renderTudo() {
    renderFiltros();
    renderTrilha();
    renderModo();
    pintar();
    renderPainel();
    renderRanking();
  }
  function render() {
    if (!st.resumo) return;
    if (!loc.selIniciada) {  // município vindo da URL (outra página ou link compartilhado)
      loc.selIniciada = true;
      if (st.uf && st.mun) loc.sel = { uf: st.uf, cd: st.mun };
      if (loc.geoBR) desenharMunicipios().then(() => enquadrar({ animar: false }));
    }
    renderFiltros();
    renderTrilha();
    renderModo();
    pintar();
    renderPainel();
    renderRanking(true);
    const uf = ufMalha();
    if (uf) carregarMunUF(uf);
    if (st.uf && st.uf !== uf) carregarMunUF(st.uf);
    if (!st.uf) carregarNacional();
  }

  function aoIniciar() {
    const caixa = $("m-mapa");
    caixa.prepend(svg);
    svg.addEventListener("pointerdown", aoApertar);
    svg.addEventListener("pointermove", aoMover);
    svg.addEventListener("pointerup", aoSoltar);
    svg.addEventListener("pointercancel", aoSoltar);
    svg.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") esconderDica(); });
    svg.addEventListener("wheel", (e) => {
      if (!loc.vista) return;
      e.preventDefault();
      cancelAnimationFrame(loc.anima);
      zoomEm(paraMapa(e.clientX, e.clientY), Math.exp(clamp(e.deltaY, -120, 120) * (e.ctrlKey ? 0.012 : 0.0022)));
    }, { passive: false });
    const centro = () => { const r = svg.getBoundingClientRect(); return paraMapa(r.left + r.width / 2, r.top + r.height / 2); };
    $("m-mais").addEventListener("click", () => zoomEm(centro(), 0.6));
    $("m-menos").addEventListener("click", () => zoomEm(centro(), 1.6));
    $("m-enquadrar").addEventListener("click", () => enquadrar());

    $("m-modo").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-modo]");
      if (!b) return;
      loc.modo = b.dataset.modo;
      guardar("mapa-modo", loc.modo);
      renderModo();
      pintar();
    });
    $("m-reg").addEventListener("change", (e) => escolherRegiao(e.target.value || null));
    $("m-uf").addEventListener("change", (e) => { const uf = e.target.value || null; mudarFiltro({ uf, reg: uf ? regiaoDe(uf) : st.reg }); });
    $("m-cen").addEventListener("change", (e) => { A.setFiltro({ cen: e.target.value }); renderTudo(); });

    $("r-modo").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-modo]");
      if (!b) return;
      loc.rank.modo = b.dataset.modo;
      loc.rank.limite = PASSO;
      renderRanking();
    });
    $("r-estagio").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-estagio]");
      if (!b) return;
      loc.rank.estagio = b.dataset.estagio;
      loc.rank.limite = PASSO;
      renderRanking();
    });
    $("r-busca").addEventListener("input", (e) => { loc.rank.busca = e.target.value; loc.rank.limite = PASSO; renderRanking(); });
    $("r-mais").addEventListener("click", () => { loc.rank.limite += PASSO; renderRanking(); });
    $("r-reordenar").addEventListener("click", () => { loc.ocupado = 0; renderRanking(); });
    const lista = $("r-lista");
    for (const ev of ["pointerdown", "pointermove", "wheel", "touchstart", "focusin"]) {
      lista.addEventListener(ev, () => { loc.ocupado = Date.now(); }, { passive: true });
    }
    lista.addEventListener("pointerleave", () => setTimeout(aplicarPendente, 1200));
    lista.addEventListener("focusout", () => setTimeout(aplicarPendente, 1200));

    $("m-alca").addEventListener("click", () => gaveta(!$("m-painel").classList.contains("aberto")));
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if ($("m-painel").classList.contains("aberto")) gaveta(false); else desmarcar();
    });
    const topo = () => document.documentElement.style.setProperty("--altura-topo", `${$("barra-topo").offsetHeight}px`);
    topo();
    window.addEventListener("resize", topo);

    renderModo();
    carregarBR().catch(() => { $("m-carregando").textContent = "Não foi possível carregar o mapa. Recarregue a página."; });
  }

  function aoRedimensionar() {
    if (!loc.vista) return;
    const [x, y, w, h] = loc.vista, cx = x + w / 2, cy = y + h / 2, r = aspecto();
    const nw = Math.max(w, h * r), nh = nw / r;
    definirVista([cx - nw / 2, cy - nh / 2, nw, nh]);
  }

  A.iniciar({ render, aoIniciar, aoRedimensionar });
})();
