"use strict";
/* Núcleo compartilhado pelas duas páginas (Apuração e Comparações / Projeções e Análises):
   carregamento dos JSON, estado, filtros na URL, formatação, cabeçalho e um único ciclo de atualização.
   Sem dependências externas; todo texto vindo dos dados entra por textContent (sem innerHTML). */
const Apuracao = (() => {
  const $ = (id) => document.getElementById(id);
  const NF0 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
  const NF1 = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const NF2 = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const ok = (x) => x !== null && x !== undefined && typeof x === "number" && !Number.isNaN(x);
  const pct = (x, d = 1) => (ok(x) ? (d === 0 ? NF0 : d === 2 ? NF2 : NF1).format(100 * x) + "%" : "—");
  const pctN = (x) => (ok(x) ? NF1.format(100 * x) : "—");
  const pp = (x) => (ok(x) ? (x > 0 ? "+" : x < 0 ? "−" : "") + NF1.format(Math.abs(x)) + " p.p." : "—");
  const inteiro = (x) => (ok(x) ? NF0.format(Math.round(x)) : "—");
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const corLado = (v) => (ok(v) ? (v > 0 ? "pt-t" : v < 0 ? "pl-t" : "") : "");
  const SVGNS = "http://www.w3.org/2000/svg";

  const REGIOES = { N: "Norte", NE: "Nordeste", CO: "Centro-Oeste", SE: "Sudeste", S: "Sul", EX: "Exterior" };
  const ORDEM_REGIOES = ["N", "NE", "CO", "SE", "S", "EX"];
  const UFS = ["ac", "al", "am", "ap", "ba", "ce", "df", "es", "go", "ma", "mg", "ms", "mt", "pa", "pb", "pe", "pi",
    "pr", "rj", "rn", "ro", "rr", "rs", "sc", "se", "sp", "to", "zz"];
  // Posições do mapa em grade (coluna, linha), aproximando a geografia do Brasil.
  const GRADE = {
    rr: [1, 0], ap: [3, 0], am: [1, 1], pa: [3, 1], ma: [4, 1], ce: [5, 1], rn: [6, 1],
    ac: [0, 2], ro: [1, 2], mt: [2, 2], to: [3, 2], pi: [4, 2], pe: [5, 2], pb: [6, 2],
    go: [2, 3], df: [3, 3], ba: [4, 3], se: [5, 3], al: [6, 3],
    ms: [1, 4], sp: [2, 4], mg: [3, 4], es: [4, 4], pr: [2, 5], rj: [3, 5], sc: [2, 6], rs: [2, 7], zz: [6, 7],
  };

  // Estado compartilhado. Filtros (reg, uf, mun, cen) vêm da URL e viajam entre as páginas.
  const st = {
    resumo: null, status: null, falhas: 0, carregado: false,
    reg: null, uf: null, mun: null, zona: null, secao: null, cen: null,
  };

  function el(tag, attrs, ...filhos) {
    const e = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") e.className = v;
        else if (k === "text") e.textContent = v;
        else e.setAttribute(k, v === true ? "" : v);
      }
    }
    for (const f of filhos) if (f !== null && f !== undefined && f !== false) e.append(f);
    return e;
  }
  function sv(tag, attrs, texto) {
    const e = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (texto !== undefined) e.textContent = texto;
    return e;
  }
  const titulo = (s) => (s || "").toLowerCase().replace(/(^|[\s-])(\p{L})/gu, (m, a, b) => a + b.toUpperCase())
    .replace(/(\s)(Da|De|Do|Das|Dos|E)(?=\s)/g, (m, a, b) => a + b.toLowerCase())
    .replace(/\b(Ii|Iii|Iv|Vi|Vii|Viii|Ix|Xi|Xii)\b/g, (m) => m.toUpperCase());
  const curto = (s) => titulo(s).split(" ")[0];
  const semAcento = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

  function nomes() {
    const c = st.resumo?.eleicao?.candidatos || {};
    return { pt: titulo(c.pt || "Lula"), pl: titulo(c.pl || "Flávio Bolsonaro") };
  }

  // Probabilidade sem arredondar para 100% ou 0% enquanto não for (quase) certo
  function probTxt(p) {
    if (!ok(p)) return "—";
    if (p >= 0.999) return ">99,9%";
    if (p <= 0.001) return "<0,1%";
    if (p >= 0.99 || p <= 0.01) return NF1.format(Math.floor(p * 1000) / 10) + "%";
    return NF0.format(Math.round(p * 100)) + "%";
  }
  // Par de chances exibidas que sempre soma 100%: o lado menos provável é o complemento do mais provável
  function probPar(pPT) {
    if (!ok(pPT)) return ["—", "—"];
    const pMax = Math.max(pPT, 1 - pPT);
    const txtMax = probTxt(pMax);
    let txtMin;
    if (txtMax === ">99,9%") txtMin = "<0,1%";
    else if (pMax >= 0.99) txtMin = NF1.format(Math.round((100 - parseFloat(txtMax.replace(",", "."))) * 10) / 10) + "%";
    else txtMin = NF0.format(100 - Math.round(pMax * 100)) + "%";
    return pPT >= 0.5 ? [txtMax, txtMin] : [txtMin, txtMax];
  }
  function milhoes(v) {
    if (!ok(v)) return "—";
    const a = Math.abs(v);
    if (a >= 1e6) return NF1.format(a / 1e6) + " mi";
    if (a >= 1e3) return NF0.format(a / 1e3) + " mil";
    return NF0.format(a);
  }
  const fatia = (a, b) => (ok(a) && ok(b) && a + b > 0 ? a / (a + b) : null);

  // ------------------------------------------------------------------ ranking da apuração
  // Estágio e ordem vêm prontos do servidor (eleicao/ranking.py). As regras abaixo são as mesmas e só
  // valem para arquivos antigos, sem esses campos.
  const ESTAGIOS = ["concluido", "andamento", "nao_iniciado", "indisponivel"];
  const ROTULO_ESTAGIO = { concluido: "Concluído", andamento: "Em andamento", nao_iniciado: "Não iniciado", indisponivel: "Sem informação" };
  function estagio(m) {
    if (ESTAGIOS.includes(m.estagio)) return m.estagio;
    if (!(m.ts > 0)) return "indisponivel";  // sem total de seções não dá para dizer que está em 0%
    return m.st >= m.ts ? "concluido" : m.st > 0 ? "andamento" : "nao_iniciado";
  }
  const fracApurada = (m) => (m.ts > 0 ? Math.min(m.st / m.ts, 1) : -1);
  const votosApurados = (m) => (m.v13 || 0) + (m.v22 || 0);  // votos válidos já totalizados (13 + adversário)
  // modo "pct": % de seções, depois votos, depois nome · modo "votos": votos, depois %, depois nome
  function ordenarApuracao(lista, modo) {
    const k = modo === "votos" ? "ordem_votos" : "ordem_pct";
    if (lista.every((m) => ok(m[k]))) return lista.sort((a, b) => a[k] - b[k]);
    const nome = (a, b) => a.nome.localeCompare(b.nome, "pt-BR", { sensitivity: "base" });
    return modo === "votos"
      ? lista.sort((a, b) => votosApurados(b) - votosApurados(a) || fracApurada(b) - fracApurada(a) || nome(a, b))
      : lista.sort((a, b) => fracApurada(b) - fracApurada(a) || votosApurados(b) - votosApurados(a) || nome(a, b));
  }

  // ------------------------------------------------------------------ filtros na URL (validados)
  function lerURL() {
    const q = new URLSearchParams(location.search);
    const reg = (q.get("reg") || "").toUpperCase();
    const uf = (q.get("uf") || "").toLowerCase();
    const mun = q.get("mun") || "";
    const zona = q.get("zona") || "";
    const secao = q.get("secao") || "";
    const cen = q.get("cen") || "";
    st.reg = REGIOES[reg] ? reg : null;
    st.uf = UFS.includes(uf) ? uf : null;
    st.mun = /^\d{1,6}$/.test(mun) && st.uf ? Number(mun) : null;
    st.zona = /^\d{1,4}$/.test(zona) && st.mun ? Number(zona) : null;
    st.secao = /^\d{1,5}$/.test(secao) && st.zona ? Number(secao) : null;
    st.cen = /^\d{2}T[12]$/.test(cen) ? cen : null;  // validado de novo contra os cenários quando o resumo chega
  }
  function parametros() {
    const q = new URLSearchParams();
    if (st.reg) q.set("reg", st.reg);
    if (st.uf) q.set("uf", st.uf);
    if (st.mun) q.set("mun", String(st.mun));
    if (st.zona) q.set("zona", String(st.zona));
    if (st.secao) q.set("secao", String(st.secao));
    if (st.cen) q.set("cen", st.cen);
    const s = q.toString();
    return s ? "?" + s : "";
  }
  function escreverURL() {
    const p = parametros();
    try { history.replaceState(null, "", location.pathname + p); } catch (e) { /* ambientes sem history */ }
    for (const a of document.querySelectorAll("a[data-pagina]")) a.setAttribute("href", a.dataset.pagina + p);
  }
  function setFiltro(mudancas) {
    Object.assign(st, mudancas);
    escreverURL();
  }

  // ------------------------------------------------------------------ dados
  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`HTTP ${r.status} em ${url}`);
    return r.json();
  }
  // Busca que descarta respostas antigas: se uma chave pedir de novo antes de a anterior voltar, vale a última.
  const ultimos = {};
  async function buscarAtual(chave, url) {
    const id = (ultimos[chave] = (ultimos[chave] || 0) + 1);
    const dado = await getJSON(url);
    if (ultimos[chave] !== id) throw new Error("resposta antiga descartada");
    return dado;
  }

  // ------------------------------------------------------------------ cabeçalho e avisos
  function renderTopo() {
    const r = st.resumo, s = st.status;
    const pil = $("estado"), aviso = $("aviso"), hora = $("hora");
    if (!pil) return;
    if (r?.atualizado_em && hora) {
      // hora da totalização no arquivo do TSE: mostra quando o próprio TSE está parado
      const tse = ((r.tse?.hora_tse || "").trim().split(" ")[1] || "").slice(0, 5);
      hora.textContent = "Atualizado às " + new Date(r.atualizado_em).toLocaleTimeString("pt-BR", { timeZone: "America/Sao_Paulo" }) +
        (tse ? ` · dados do TSE das ${tse}` : "");
    }
    if (r?.demo) {
      pil.className = "pilula";
      pil.textContent = "Demonstração";
      if (aviso) { aviso.textContent = r.demo.texto; aviso.classList.add("on", "demo"); }
      return;
    }
    if (aviso) aviso.classList.remove("demo");
    let txt = "Conectando", cls = "pilula";
    if (r) {
      const sec = r.pct_secoes || 0;
      if (sec <= 0) txt = "Aguardando apuração";
      else if (sec >= 0.9999) { txt = "Apuração concluída"; cls += " confirma"; }
      else { txt = "Apuração ao vivo"; cls += " vivo"; }
    }
    const atraso = s && ok(s.epoch) ? Date.now() / 1000 - s.epoch : 0;
    const concluida = (r?.pct_secoes || 0) >= 0.9999;  // resultado final não fica "atrasado"
    const atrasado = (!concluida && ((s && atraso > 90) || (s && s.ok === false))) || st.falhas >= 3;
    if (atrasado) {
      txt = "Dados atrasados"; cls = "pilula alerta";
      if (aviso) {
        aviso.textContent = st.falhas >= 3
          ? "Não conseguimos atualizar os dados nas últimas tentativas. Os números abaixo podem estar desatualizados; a página tenta de novo sozinha."
          : `A última leitura do TSE foi há ${Math.max(1, Math.round(atraso / 60))} min. Os números abaixo podem estar desatualizados.`;
        aviso.classList.add("on");
      }
    } else if (aviso) {
      aviso.classList.remove("on");
    }
    pil.className = cls;
    pil.textContent = txt;
  }

  // ------------------------------------------------------------------ gráfico placar × projeção (responsivo)
  function grafico(alvo, pontos, opcoes = {}) {
    if (!alvo) return;
    const W = Math.max(300, Math.round(alvo.clientWidth || 860));
    const estreito = W < 560;
    const H = estreito ? 250 : 320;
    const m = { l: 40, r: estreito ? 64 : 104, t: 12, b: 30 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const pts = (pontos || []).filter((p) => ok(p.media) && p.pct_secoes > 0).sort((a, b) => a.pct_secoes - b.pct_secoes);
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H });
    if (!pts.length) {
      svg.append(sv("text", { x: W / 2, y: H / 2, "text-anchor": "middle" }, opcoes.vazio || "O gráfico começa com as primeiras urnas."));
      alvo.replaceChildren(svg);
      return;
    }
    const kPlacar = pts[0].placar !== undefined ? "placar" : "placar_pt";
    let lo = 0.5, hi = 0.5;
    for (const p of pts) {
      lo = Math.min(lo, p.q025, p[kPlacar] ?? 1);
      hi = Math.max(hi, p.q975, p[kPlacar] ?? 0);
    }
    if (opcoes.verdade) { lo = Math.min(lo, opcoes.verdade); hi = Math.max(hi, opcoes.verdade); }
    lo = Math.max(0.35, lo - 0.005); hi = Math.min(0.65, hi + 0.005);
    const passo = hi - lo > 0.08 ? 0.02 : hi - lo > 0.04 ? 0.01 : 0.005;
    lo = Math.floor(lo / passo) * passo; hi = Math.ceil(hi / passo) * passo;
    const X = (p) => m.l + Math.sqrt(clamp(p, 0, 1)) * iw;
    const Y = (v) => m.t + (1 - (clamp(v, lo, hi) - lo) / (hi - lo)) * ih;
    svg.append(sv("rect", { class: "zona-pt", x: m.l, y: m.t, width: iw, height: Y(0.5) - m.t }));
    svg.append(sv("rect", { class: "zona-pl", x: m.l, y: Y(0.5), width: iw, height: m.t + ih - Y(0.5) }));
    for (let v = lo; v <= hi + 1e-9; v += passo) {
      if (Math.abs(v - 0.5) < 1e-9) continue;
      svg.append(sv("line", { class: "grade", x1: m.l, x2: m.l + iw, y1: Y(v), y2: Y(v) }));
      svg.append(sv("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }, (passo < 0.01 ? NF1 : NF0).format(v * 100) + "%"));
    }
    const ticks = estreito ? [0, 0.01, 0.05, 0.25, 0.5, 1] : [0, 0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 1];
    for (const t of ticks) {
      svg.append(sv("line", { class: "grade", x1: X(t), x2: X(t), y1: m.t + ih, y2: m.t + ih + 4 }));
      svg.append(sv("text", { x: X(t), y: H - 10, "text-anchor": "middle" }, NF0.format(t * 100) + "%"));
    }
    svg.append(sv("line", { class: "eixo", x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih }));
    svg.append(sv("line", { class: "meio", x1: m.l, x2: m.l + iw, y1: Y(0.5), y2: Y(0.5) }));
    svg.append(sv("text", { x: m.l - 8, y: Y(0.5) + 4, "text-anchor": "end", class: "rot-forte" }, "50%"));
    const area = (a, b) => {
      const ida = pts.map((p) => `${X(p.pct_secoes).toFixed(1)},${Y(p[a]).toFixed(1)}`);
      const volta = pts.slice().reverse().map((p) => `${X(p.pct_secoes).toFixed(1)},${Y(p[b]).toFixed(1)}`);
      return "M" + ida.join("L") + "L" + volta.join("L") + "Z";
    };
    const linha = (k) => "M" + pts.map((p) => `${X(p.pct_secoes).toFixed(1)},${Y(p[k]).toFixed(1)}`).join("L");
    svg.append(sv("path", { class: "ic95", d: area("q975", "q025") }));
    svg.append(sv("path", { class: "ic80", d: area("q90", "q10") }));
    svg.append(sv("path", { class: "placar-l", d: linha(kPlacar) }));
    svg.append(sv("path", { class: "media", d: linha("media") }));
    const n = nomes();
    svg.append(sv("text", { class: "rot-pt", x: m.l + 10, y: m.t + 18 }, `${curto(opcoes.nomePT || n.pt)} à frente`));
    svg.append(sv("text", { class: "rot-pl", x: m.l + 10, y: m.t + ih - 10 }, `${curto(opcoes.nomePL || n.pl)} à frente`));
    const u = pts[pts.length - 1];
    const xu = X(u.pct_secoes);
    if (opcoes.verdade) {
      svg.append(sv("line", { class: "verdade", x1: m.l, x2: m.l + iw, y1: Y(opcoes.verdade), y2: Y(opcoes.verdade) }));
      svg.append(sv("text", { class: "rot-verdade", x: m.l + iw + 8, y: Y(opcoes.verdade) + 4 }, `final ${pct(opcoes.verdade)}`));
    } else {
      let yp = Y(u.media), yl = Y(u[kPlacar]);
      if (Math.abs(yp - yl) < 16) { if (yp <= yl) yl = yp + 16; else yl = yp - 16; }
      svg.append(sv("circle", { class: "ponto-placar", cx: xu, cy: Y(u[kPlacar]), r: 4 }));
      svg.append(sv("circle", { class: "ponto", cx: xu, cy: Y(u.media), r: 5 }));
      svg.append(sv("text", { class: "rot-forte", x: xu + 10, y: yp + 4 }, estreito ? pct(u.media) : `${pct(u.media)} projeção`));
      svg.append(sv("text", { class: "rot-placar", x: xu + 10, y: yl + 4 }, estreito ? pct(u[kPlacar]) : `${pct(u[kPlacar])} placar`));
    }
    alvo.replaceChildren(svg);
  }

  // ------------------------------------------------------------------ ciclo único de atualização
  let pagina = null, seq = 0, timer = null;
  async function atualizar() {
    const meu = ++seq;
    try {
      const r = await getJSON("data/resumo.json");
      // O status do coletor só serve para o aviso de atraso, que não vale para o resultado final.
      const s = (r?.pct_secoes || 0) >= 0.9999 ? null : await getJSON("data/status.json").catch(() => null);
      if (meu !== seq) return;  // uma atualização mais nova já chegou
      if (!r || typeof r !== "object" || !r.projecao || !r.eleicao) throw new Error("resumo inválido");
      st.resumo = r; st.status = s; st.falhas = 0; st.carregado = true;
      const ks = Object.keys(r.eleicao.cenarios || {});
      if (!st.cen || !ks.includes(st.cen)) st.cen = ks.includes("26T1") ? "26T1" : ks[0] || null;
    } catch (e) {
      if (meu !== seq) return;
      st.falhas += 1;
    }
    renderTopo();
    if (pagina) {
      try { pagina.render(); } catch (e) { console.error(e); }  // eslint-disable-line no-console
    }
  }
  function agendar() {
    clearTimeout(timer);
    // Com 100% das seções o resultado é final: basta conferir de vez em quando.
    const final = (st.resumo?.pct_secoes || 0) >= 0.9999;
    timer = setTimeout(async () => { await atualizar(); agendar(); }, final ? 300000 : document.hidden ? 60000 : 10000);
  }
  function iniciar(p) {
    pagina = p;
    lerURL();
    escreverURL();
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { atualizar(); agendar(); } });
    let espera;
    window.addEventListener("resize", () => {
      clearTimeout(espera);
      espera = setTimeout(() => { if (pagina?.aoRedimensionar) pagina.aoRedimensionar(); }, 150);
    });
    if (pagina.aoIniciar) pagina.aoIniciar();
    atualizar().then(agendar);
  }

  return {
    $, el, sv, ok, pct, pctN, pp, inteiro, clamp, corLado, milhoes, probTxt, probPar, titulo, curto, semAcento,
    fatia, nomes, getJSON, buscarAtual, grafico, setFiltro, parametros, iniciar, atualizar, st,
    REGIOES, ORDEM_REGIOES, GRADE, UFS, NF0, NF1, NF2,
    ESTAGIOS, ROTULO_ESTAGIO, estagio, fracApurada, votosApurados, ordenarApuracao,
  };
})();
