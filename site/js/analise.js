"use strict";
/* Página secundária — Projeções e Análises: resultado final projetado, evolução, votos restantes,
   projeções territoriais, destaques, padrões de transferência e metodologia. Usa só o que o backend
   calcula (mesmas simulações de Monte Carlo); nada é reestimado aqui. */
(() => {
  const A = Apuracao;
  const { $, el, ok, pct, pctN, pp, inteiro, clamp, corLado, milhoes, curto, fatia, st } = A;
  const loc = { nivel: "estados", mun: {}, munCarregadoEm: {}, backtest: null };
  const STATUS = {
    aguardando: "Aguardando: a projeção aparece a partir de 1% das seções",
    preliminar: "Preliminar: poucas seções apuradas, incerteza alta",
    em_andamento: "Em andamento",
    definido: "Consolidada: chance de 99,5% ou mais",
  };
  const ufInfo = (uf) => (st.resumo?.uf || []).find((u) => u.uf === uf);

  function etiqueta(tipo, texto) {
    const cls = { exato: "etiqueta exato", estimado: "etiqueta", proj: "etiqueta proj" }[tipo] || "etiqueta";
    return el("span", { class: cls, text: texto });
  }

  // faixa com os intervalos de 95% (claro) e 80% (escuro) numa escala fixa
  function faixaDupla(q, lado, escala = [0.4, 0.6]) {
    const pos = (v) => `${(100 * clamp((v - escala[0]) / (escala[1] - escala[0]), 0, 1)).toFixed(2)}%`;
    const f = el("div", { class: `faixa-proj ${lado}`, "aria-hidden": "true" }, el("span", { class: "trilho" }),
      el("span", { class: "cinquenta" }), el("span", { class: "ic ic95" }), el("span", { class: "ic ic80" }), el("span", { class: "ponto" }));
    if (q && ok(q.media)) {
      const set = (sel, a, b) => { const e = f.querySelector(sel); e.style.left = pos(a); e.style.width = `calc(${pos(b)} - ${pos(a)})`; };
      set(".ic95", q.q025, q.q975);
      set(".ic80", q.q10, q.q90);
      f.querySelector(".ponto").style.left = pos(q.media);
    } else {
      f.querySelector(".ponto").style.display = "none";
    }
    return f;
  }
  const inverte = (q) => (q && ok(q.media) ? { media: 1 - q.media, q025: 1 - q.q975, q10: 1 - q.q90, q90: 1 - q.q10, q975: 1 - q.q025 } : null);

  // ------------------------------------------------------------------ 1. projeção nacional
  function linhaProj(lado, nome, numero, sigla, q, votos, chanceTxt, lider, venceu) {
    return el("div", { class: `cand ${lado}${lider ? " lider" : ""}`, role: "row" },
      el("div", { class: "cand-id", role: "cell" }, el("span", { class: "avatar", "aria-hidden": "true", text: nome.charAt(0) }),
        el("div", { class: "cand-nome" }, el("b", { text: nome }), el("span", { text: `${sigla} · ${numero}` }),
          venceu ? el("span", { class: "selo-vitoria", text: "Vitória projetada" }) : null)),
      el("div", { class: "proj-cel", role: "cell" }, el("span", { class: "rotulo-mobile", text: "Resultado final projetado" }),
        el("div", { class: "proj" },
          el("span", { class: "proj-num", text: pct(q?.media) },
            el("small", { text: q ? `80%: ${pctN(q.q10)}–${pctN(q.q90)}` : "aguardando" }),
            el("small", { text: q ? `95%: ${pctN(q.q025)}–${pctN(q.q975)}` : "" })),
          el("div", null, faixaDupla(q, lado),
            el("div", { class: "faixa-escala", "aria-hidden": "true" }, el("span", { text: "40%" }), el("span", { text: "50%" }), el("span", { text: "60%" }))))),
      el("div", { class: "cel-num col-votos", role: "cell" }, el("span", { class: "rotulo-mobile", text: "Votos finais estimados" }),
        el("span", { class: "grande", text: ok(votos) ? inteiro(votos) : "—" })),
      el("div", { class: "cel-num chance", role: "cell" }, el("span", { class: "rotulo-mobile", text: "Chance de vitória" }),
        el("span", { class: "grande", text: chanceTxt })));
  }

  function renderProjecao() {
    const r = st.resumo, n = A.nomes(), pj = r.projecao, f = pj.fatia_pt;
    const aguardando = pj.status === "aguardando";
    const placar = r.placar_pt;
    const man = $("manchete"), lede = $("lede");
    const [chPT, chPL] = aguardando ? ["—", "—"] : A.probPar(pj.p_pt);
    if (aguardando) {
      man.textContent = "A projeção aparece com as primeiras urnas";
      lede.textContent = "Ela só é exibida a partir de 1% das seções apuradas: antes disso chegam quase só o exterior e cidades pequenas, que não representam o país.";
    } else {
      const lider = pj.p_pt >= 0.5 ? "pt" : "pl";
      const nomeL = lider === "pt" ? curto(n.pt) : curto(n.pl);
      const txtL = lider === "pt" ? chPT : chPL;
      if (pj.status === "definido") man.replaceChildren("Projeção: ", el("span", { class: lider, text: nomeL }), " vence a eleição");
      else if (pj.status === "preliminar") man.replaceChildren("Projeção preliminar: ", el("span", { class: lider, text: nomeL }), ` tem ${txtL} de chance`);
      else man.replaceChildren(el("span", { class: lider, text: nomeL }), ` tem ${txtL} de chance de vencer, segundo a projeção`);
      const partes = [el("span", null, `Com ${pct(r.pct_secoes, 2)} das seções apuradas, o modelo projeta `,
        el("strong", { text: `${pct(f.media)} dos votos válidos para ${curto(n.pt)}` }),
        ` (80%: ${pct(f.q10)} a ${pct(f.q90)}; 95%: ${pct(f.q025)} a ${pct(f.q975)}).`)];
      if (ok(placar) && (placar >= 0.5) !== (f.media >= 0.5)) {
        partes.push(` O placar oficial ainda mostra ${placar >= 0.5 ? curto(n.pt) : curto(n.pl)} à frente, com ${pct(Math.max(placar, 1 - placar))}.`);
      }
      lede.replaceChildren(...partes);
    }
    const venceu = pj.status === "definido";
    const liderPT = !aguardando && pj.p_pt >= 0.5;
    $("linhas-proj").replaceChildren(
      linhaProj("pt", curto(n.pt), 13, "PT", aguardando ? null : f, aguardando ? null : pj.votos_pt, chPT, liderPT, venceu && liderPT),
      linhaProj("pl", n.pl, r.eleicao.num_direita || 22, r.eleicao.num_direita === 17 ? "PSL" : "PL",
        aguardando ? null : inverte(f), aguardando ? null : pj.votos_pl, chPL, !aguardando && !liderPT, venceu && !liderPT),
    );
    const mg = pj.margem_votos;
    if (!aguardando && mg) {
      const quem = mg.media >= 0 ? curto(n.pt) : curto(n.pl);
      $("p-margem").textContent = `${quem} +${milhoes(mg.media)} votos`;
      $("p-margem").className = mg.media >= 0 ? "pt-t" : "pl-t";
      const fmt = (v) => `${v >= 0 ? curto(n.pt) : curto(n.pl)} +${milhoes(v)}`;
      $("p-margem-ic").textContent = `80%: de ${fmt(mg.q10)} a ${fmt(mg.q90)}`;
    } else {
      $("p-margem").textContent = "—"; $("p-margem").className = ""; $("p-margem-ic").textContent = "";
    }
    $("p-secoes").textContent = pct(r.pct_secoes || 0, 2);
    const fa = pj.falta || {};
    if (!aguardando && ok(fa.votos)) {
      const total = (fa.apurados_pt || 0) + (fa.apurados_pl || 0) + fa.votos;
      $("p-falta").textContent = `${milhoes(fa.votos)} (${pct(total ? fa.votos / total : null, 0)} do total)`;
      $("p-falta-ic").textContent = fa.votos_q ? `80%: ${milhoes(fa.votos_q.q10)} a ${milhoes(fa.votos_q.q90)}` : "";
    } else {
      $("p-falta").textContent = "—"; $("p-falta-ic").textContent = "";
    }
    $("p-status").textContent = STATUS[pj.status] || pj.status;
  }

  // ------------------------------------------------------------------ 2. evolução
  // mesma regra do status "aguardando" (publicar.status_projecao): antes de 1% das seções não há projeção
  const historicoVisivel = () => (st.resumo?.historico || []).filter((p) => p.pct_secoes >= 0.01);
  const desenharNoite = () => A.grafico($("grafico-noite"), historicoVisivel(), { vazio: "O gráfico começa quando 1% das seções estiver apurado." });
  function renderEvolucao() {
    const r = st.resumo, n = A.nomes();
    desenharNoite();
    for (const e of document.querySelectorAll(".nome-pt")) e.textContent = curto(n.pt);
    for (const e of document.querySelectorAll(".nome-pl")) e.textContent = curto(n.pl);
    const pj = r.projecao, placar = r.placar_pt, agora = $("explica-agora");
    if (pj.status === "aguardando" || !ok(placar)) { agora.textContent = ""; return; }
    const fa = pj.falta || {};
    const liderP = placar >= 0.5 ? curto(n.pt) : curto(n.pl), liderJ = pj.fatia_pt.media >= 0.5 ? curto(n.pt) : curto(n.pl);
    let txt = `Agora: o placar dá ${pct(placar)} a ${curto(n.pt)} e a projeção, ${pct(pj.fatia_pt.media)}.`;
    if (ok(fa.fatia_pt)) txt += ` Nos votos que faltam, o modelo espera ${pct(fa.fatia_pt)} para ${curto(n.pt)}.`;
    if (liderP !== liderJ) txt += ` Por isso o líder do placar (${liderP}) não é o favorito da projeção (${liderJ}).`;
    agora.textContent = txt;
  }

  // ------------------------------------------------------------------ 3. votos restantes
  function renderRestantes() {
    const r = st.resumo, n = A.nomes(), pj = r.projecao, fa = pj.falta || {}, tb = $("tabela-restantes").tBodies[0];
    const O13 = fa.apurados_pt ?? r.tse?.votos_pt ?? 0, O22 = fa.apurados_pl ?? r.tse?.votos_pl ?? 0;
    const R = fa.votos, Rq = fa.votos_q;
    if (pj.status === "aguardando" || !ok(R)) {
      $("falta-resumo").textContent = "Disponível depois das primeiras seções totalizadas (a partir de 1% das seções).";
      tb.replaceChildren(el("tr", null, el("td", { colspan: "5", class: "vazio", text: "Aguardando votos apurados." })));
      return;
    }
    if (R < 1) {
      $("falta-resumo").textContent = "Não há votos válidos restantes estimados: o resultado está todo apurado.";
    } else {
      $("falta-resumo").textContent = `Já foram apurados ${inteiro(O13 + O22)} votos válidos. O modelo estima que ainda faltam cerca de ${inteiro(R)}` +
        (Rq ? ` (80%: ${milhoes(Rq.q10)} a ${milhoes(Rq.q90)})` : "") + ", contando o comparecimento esperado nas seções que faltam.";
    }
    // fração dos votos restantes que cada um precisa para terminar à frente, dado R votos restantes
    const precisa = (Ra, eu, outro) => (Ra >= 1 ? 0.5 + (outro - eu) / (2 * Ra) : null);
    const leitura = (nec, esp) => {
      if (!ok(nec)) return "Sem votos restantes.";
      if (nec > 1) return "Não alcança só com os votos restantes estimados.";
      if (nec <= 0) return "Termina à frente mesmo sem nenhum voto restante.";
      if (!ok(esp)) return "";
      return esp >= nec ? "A estimativa supera o necessário." : "A estimativa fica abaixo do necessário.";
    };
    const linha = (lado, nome, eu, outro, esp, espQ) => {
      const nec = precisa(R, eu, outro);
      const necBaixo = Rq ? precisa(Rq.q90, eu, outro) : null, necAlto = Rq ? precisa(Rq.q10, eu, outro) : null;
      const fmtNec = (v) => (!ok(v) ? "—" : v > 1 ? ">100%" : v < 0 ? "0%" : pct(v));
      return el("tr", null,
        el("th", { scope: "row", class: `forte ${lado}-t`, text: nome }),
        el("td", { class: "num", text: inteiro(eu) }),
        el("td", { class: "num" }, el("span", { class: "forte", text: fmtNec(nec) }),
          ok(necBaixo) && ok(necAlto) && fmtNec(necBaixo) !== fmtNec(necAlto)
            ? el("small", { class: "sub-celula", text: `${fmtNec(necBaixo)} a ${fmtNec(necAlto)} conforme o total restante` }) : null),
        el("td", { class: "num" }, el("span", { class: "forte", text: pct(esp) }),
          espQ ? el("small", { class: "sub-celula", text: `${pct(espQ.q10)} a ${pct(espQ.q90)}` }) : null),
        el("td", { class: "leitura", text: leitura(nec, esp) }));
    };
    const esp = fa.fatia_pt, q = fa.fatia_pt_q;
    tb.replaceChildren(
      linha("pt", curto(n.pt), O13, O22, esp, q),
      linha("pl", curto(n.pl), O22, O13, ok(esp) ? 1 - esp : null, q ? { q10: 1 - q.q90, q90: 1 - q.q10 } : null),
    );
  }

  // ------------------------------------------------------------------ 4. projeções territoriais
  function preencherSelect(sel, opcoes, valor, vazio) {
    const atual = String(valor ?? "");
    sel.replaceChildren(el("option", { value: "", text: vazio }), ...opcoes.map(([v, t]) => el("option", { value: String(v), text: t })));
    sel.value = opcoes.some(([v]) => String(v) === atual) ? atual : "";
  }

  function progresso(v) {
    const t = el("span", { class: "trilho" }, el("i"));
    t.firstChild.style.width = `${(100 * clamp(v || 0, 0, 1)).toFixed(1)}%`;
    return el("span", { class: "prog" }, t, el("span", { text: pct(v || 0, 0) }));
  }

  function faixaSimples(q) {
    const lado = ok(q?.media) ? (q.media >= 0.5 ? "pt" : "pl") : "";
    const f = el("span", { class: `faixa ${lado}` }, el("span", { class: "trilho" }), el("span", { class: "c" }), el("span", { class: "ic" }), el("span", { class: "m" }));
    if (q && ok(q.q10)) {
      const esc = (v) => `${(100 * clamp(v, 0, 1)).toFixed(2)}%`;
      f.querySelector(".ic").style.left = esc(q.q10);
      f.querySelector(".ic").style.width = `${(100 * (q.q90 - q.q10)).toFixed(2)}%`;
      f.querySelector(".m").style.left = esc(q.media);
    }
    return el("span", null, f, el("span", { class: "faixa-txt", text: pct(q?.media) }));
  }

  function linhaTerr(nome, apurado, agora, q, pPT, clique, sel) {
    const n = A.nomes();
    const [a, b] = A.probPar(pPT);
    const tr = el("tr", { class: `${clique ? "clicavel" : ""}${sel ? " sel" : ""}`, tabindex: clique ? "0" : null },
      el("td", { class: "forte", text: nome }),
      el("td", null, progresso(apurado)),
      el("td", { class: "num", text: pct(agora) }),
      el("td", null, faixaSimples(q)),
      el("td", { class: "num", text: q && ok(q.q025) ? `${pctN(q.q025)}–${pctN(q.q975)}` : "—" }),
      el("td", { class: `num ${ok(pPT) ? (pPT >= 0.5 ? "pt-t" : "pl-t") : ""}`, text: ok(pPT) ? `${pPT >= 0.5 ? curto(n.pt) : curto(n.pl)} ${pPT >= 0.5 ? a : b}` : "—" }));
    if (clique) {
      tr.addEventListener("click", clique);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") clique(); });
    }
    return tr;
  }

  function renderTerritorial() {
    const r = st.resumo, pj = r.projecao, tb = $("tabela-proj-terr").tBodies[0];
    for (const b of $("nivel-terr").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.nivel === loc.nivel));
    preencherSelect($("sel-reg"), A.ORDEM_REGIOES.map((x) => [x, A.REGIOES[x]]), st.reg, "Brasil");
    const ufs = (r.uf || []).filter((u) => !st.reg || u.regiao === st.reg).sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
    preencherSelect($("sel-uf"), ufs.map((u) => [u.uf, u.nome]), st.uf, st.reg ? `Todos de ${A.REGIOES[st.reg]}` : "Todos");
    const aguardando = pj.status === "aguardando";
    const nota = $("nota-terr");
    nota.textContent = "Regiões, estados e Brasil vêm das mesmas simulações, então são coerentes entre si.";
    if (aguardando) {
      tb.replaceChildren(el("tr", null, el("td", { colspan: "6", class: "vazio", text: "As projeções aparecem a partir de 1% das seções apuradas." })));
      return;
    }
    if (loc.nivel === "brasil") {
      tb.replaceChildren(linhaTerr("Brasil", r.pct_secoes, r.placar_pt, pj.fatia_pt, pj.p_pt, null, false));
    } else if (loc.nivel === "regioes") {
      const regs = (pj.regioes || []).slice().sort((a, b) => A.ORDEM_REGIOES.indexOf(a.regiao) - A.ORDEM_REGIOES.indexOf(b.regiao));
      if (!regs.length) { tb.replaceChildren(el("tr", null, el("td", { colspan: "6", class: "vazio", text: "Projeção por região indisponível nesta versão dos dados." }))); return; }
      tb.replaceChildren(...regs.map((g) => {
        const ufsG = (r.uf || []).filter((u) => u.regiao === g.regiao);
        const agora = fatia(ufsG.reduce((s, u) => s + (u.votos_pt || 0), 0), ufsG.reduce((s, u) => s + (u.votos_pl || 0), 0));
        return linhaTerr(g.nome || A.REGIOES[g.regiao], g.pct_secoes, agora, g.fatia_pt, g.p_vitoria_pt,
          () => { A.setFiltro({ reg: g.regiao, uf: null, mun: null, zona: null, secao: null }); loc.nivel = "estados"; renderTerritorial(); }, st.reg === g.regiao);
      }));
    } else if (loc.nivel === "estados") {
      const lista = (r.uf || []).filter((u) => !st.reg || u.regiao === st.reg).sort((a, b) => (b.eleitorado || 0) - (a.eleitorado || 0));
      tb.replaceChildren(...lista.map((u) => linhaTerr(u.nome, u.pct_secoes, u.fatia_pt, u.proj, u.p_pt,
        () => { A.setFiltro({ reg: u.regiao, uf: u.uf, mun: null, zona: null, secao: null }); loc.nivel = "municipios"; carregarMunicipios(true); renderTerritorial(); },
        st.uf === u.uf)));
    } else {
      if (!st.uf) { tb.replaceChildren(el("tr", null, el("td", { colspan: "6", class: "vazio", text: "Escolha um estado para ver os municípios." }))); return; }
      const d = loc.mun[st.uf];
      if (!d) { tb.replaceChildren(el("tr", null, el("td", { colspan: "6", class: "vazio", text: "Carregando municípios…" }))); carregarMunicipios(); return; }
      nota.textContent = "Municípios: média e desvio-padrão das simulações (não é intervalo de confiança). Municípios 100% apurados mostram o resultado oficial.";
      const n = A.nomes();
      const lista = d.municipios.slice().sort((a, b) => (b.v13 + b.v22) - (a.v13 + a.v22)).slice(0, 300);
      tb.replaceChildren(...lista.map((m) => {
        const v2 = m.v13 + m.v22;
        const projTxt = !ok(m.proj) ? "—" : m.completo ? `${pct(m.proj)} (oficial)` : `${pct(m.proj)} ± ${A.NF1.format(100 * (m.proj_dp || 0))} dp`;
        return el("tr", { class: st.mun === m.cd ? "sel" : null },
          el("td", { class: "forte", text: m.nome }),
          el("td", null, progresso(m.ts ? m.st / m.ts : 0)),
          el("td", { class: "num", text: v2 ? pct(m.v13 / v2) : "—" }),
          el("td", { class: `num ${ok(m.proj) ? (m.proj >= 0.5 ? "pt-t" : "pl-t") : ""}`, text: projTxt }),
          el("td", { class: "num", text: "—" }),
          el("td", { class: "num", text: ok(m.proj) ? (m.proj >= 0.5 ? curto(n.pt) : curto(n.pl)) : "—" }));
      }));
    }
  }

  async function carregarMunicipios(forcar = false) {
    const uf = st.uf;
    if (!uf) return;
    if (!forcar && Date.now() - (loc.munCarregadoEm[uf] || 0) < 25000) return;
    try {
      const d = await A.buscarAtual("municipios", `data/municipios/${uf}.json`);
      if (!d || !Array.isArray(d.municipios)) throw new Error("arquivo inválido");
      loc.mun[uf] = d;
      loc.munCarregadoEm[uf] = Date.now();
    } catch (e) { /* mantém o último dado */ }
    if (st.uf === uf && loc.nivel === "municipios" && st.resumo) renderTerritorial();
  }

  // ------------------------------------------------------------------ 5. destaques e análises
  function insights() {
    const r = st.resumo, n = A.nomes(), pj = r.projecao, comp = r.comparacoes || {}, saida = [];
    const sec = r.pct_secoes || 0;
    const add = (tipo, rot, texto, lado) => saida.push({ tipo, rot, texto, lado });
    // projeção x placar
    if (pj.status !== "aguardando" && ok(r.placar_pt)) {
      const d = 100 * (pj.fatia_pt.media - r.placar_pt);
      add("proj", "projeção", `O placar dá ${pct(r.placar_pt)} a ${curto(n.pt)}; a projeção final é ${pct(pj.fatia_pt.media)} (${pp(d)} em relação ao placar).`, d >= 0 ? "pt" : "pl");
      const h = (r.historico || []).filter((p) => ok(p.media));
      if (h.length >= 6) {
        const ult = h[h.length - 1], ant = h[Math.max(0, h.length - 7)];
        const dv = 100 * (ult.media - ant.media);
        add("proj", "projeção", `Nas últimas ${h.length - 1 - Math.max(0, h.length - 7)} atualizações (de ${pct(ant.pct_secoes)} a ${pct(ult.pct_secoes)} das seções), a projeção de ${curto(n.pt)} variou ${pp(dv)}`, Math.abs(dv) < 0.05 ? null : dv > 0 ? "pt" : "pl");
      }
    }
    // destaques do backend (municípios 100% apurados, comparação exata)
    const cenRef = r.eleicao.cenarios?.["26T1"] ? "26T1" : st.cen;
    for (const d of r.destaques || []) {
      if (d.tipo === "municipio") add("exato", "descritivo · exato", d.texto, d.lado);
      else if (d.tipo === "nacional" && d.cenario === cenRef) add("exato", "descritivo · exato", d.texto, d.lado);
      else if (d.tipo === "comparecimento") add("exato", "descritivo · exato", d.texto, null);
    }
    if (sec < 0.05) {
      add("estimado", "aviso", "Estados e regiões entram nos destaques a partir de 5% das seções apuradas, para evitar conclusões com poucos municípios.", null);
      return saida;
    }
    // estados com maior avanço de cada lado em relação ao 1º turno de 2026
    const cen = comp.cenarios?.["26T1"] ? "26T1" : st.cen;
    const ufsC = (comp.cenarios?.[cen]?.uf || []).map((c) => ({ ...c, info: (r.uf || []).find((u) => u.uf === c.uf) }))
      .filter((c) => ok(c.delta_pp) && c.info && c.info.pct_secoes >= 0.2 && (c.votos_pt + c.votos_pl) >= 50000);
    if (ufsC.length >= 3) {
      const ord = ufsC.slice().sort((a, b) => b.delta_pp - a.delta_pp);
      const top = ord[0], fim = ord[ord.length - 1];
      const tipoDe = (c) => (c.exato ? "exato" : "estimado");
      const rotC = A.st.resumo.eleicao.cenarios[cen];
      if (top.delta_pp > 0) add(tipoDe(top), `descritivo · ${tipoDe(top)}`, `Estado onde ${curto(n.pt)} mais avançou em relação ao PT no ${rotC}: ${top.info.nome}, ${pp(top.delta_pp)} nas mesmas urnas (${pct(top.info.pct_secoes, 0)} apurado).`, "pt");
      if (fim.delta_pp < 0) add(tipoDe(fim), `descritivo · ${tipoDe(fim)}`, `Estado onde ${curto(n.pl)} mais avançou em relação ao ${cen.startsWith("18") ? "PSL" : "PL"} no ${rotC}: ${fim.info.nome}, ${pp(-fim.delta_pp)} nas mesmas urnas (${pct(fim.info.pct_secoes, 0)} apurado).`, "pl");
      // regiões que destoam da tendência nacional
      const nac = comp.cenarios?.[cen]?.total?.delta_pp;
      if (ok(nac)) {
        for (const reg of A.ORDEM_REGIOES) {
          const us = ufsC.filter((c) => c.info.regiao === reg);
          if (!us.length || reg === "EX") continue;
          const sh = fatia(us.reduce((s, c) => s + c.votos_pt, 0), us.reduce((s, c) => s + c.votos_pl, 0));
          const csh = fatia(us.reduce((s, c) => s + c.cen_votos_pt, 0), us.reduce((s, c) => s + c.cen_votos_pl, 0));
          if (!ok(sh) || !ok(csh)) continue;
          const dReg = 100 * (sh - csh);
          if (Math.abs(dReg - nac) >= 2) {
            add("estimado", "descritivo · estimado", `${A.REGIOES[reg]}: variação de ${pp(dReg)} sobre o ${A.st.resumo.eleicao.cenarios[cen]}, contra ${pp(nac)} no país (estados com 20%+ apurado).`, dReg - nac > 0 ? "pt" : "pl");
          }
        }
      }
      // comparecimento por estado
      const comps = ufsC.filter((c) => ok(c.delta_comparecimento_pp)).sort((a, b) => Math.abs(b.delta_comparecimento_pp) - Math.abs(a.delta_comparecimento_pp));
      if (comps.length && Math.abs(comps[0].delta_comparecimento_pp) >= 2) {
        const c = comps[0];
        add("estimado", "descritivo · estimado", `Maior mudança de comparecimento: ${c.info.nome}, ${pct(c.comparecimento)} (${pp(c.delta_comparecimento_pp)} sobre o ${A.st.resumo.eleicao.cenarios[cen]}).`, null);
      }
    }
    return saida;
  }

  function renderInsights() {
    const ul = $("insights"), lista = insights();
    if (!lista.length) {
      ul.replaceChildren(el("li", { class: "vazio", text: "Os destaques aparecem quando houver municípios apurados suficientes." }));
      return;
    }
    ul.replaceChildren(...lista.map((d) => el("li", { class: d.lado === "pt" || d.lado === "pl" ? d.lado : null },
      el("div", null, el("span", { class: "tag" }, etiqueta(d.tipo, d.rot)), el("span", { text: d.texto })))));
  }

  // ------------------------------------------------------------------ 6. transferências
  const ROTULO_GRUPO = { PT: "Votou no PT no 1º turno", PL: "Votou no PL no 1º turno", outros: "Demais candidatos", "abst/branco/nulo": "Abstenção, branco ou nulo" };
  function renderTransf() {
    const t = st.resumo.transferencias, cont = $("transf");
    if (!t) { cont.replaceChildren(el("p", { class: "vazio", text: "Disponível depois de 300 municípios 100% apurados." })); return; }
    const n = A.nomes(), nomesT = st.resumo.eleicao.terceiros || {};
    cont.replaceChildren(...t.grupos.map((g) => {
      const barra = el("div", { class: "empilhada", role: "img", "aria-label": `${pct(g.para_pt, 0)} ${curto(n.pt)}, ${pct(g.para_pl, 0)} ${curto(n.pl)}` },
        el("i", { class: "pt" }), el("i", { class: "pl" }), el("i", { class: "ou" }));
      const [a, b, c] = barra.children;
      a.style.width = `${(100 * g.para_pt).toFixed(1)}%`;
      b.style.width = `${(100 * g.para_pl).toFixed(1)}%`;
      c.style.width = `${(100 * g.outros).toFixed(1)}%`;
      const nome = nomesT[g.grupo] || ROTULO_GRUPO[g.grupo] || g.grupo;
      return el("div", { class: "linha-t" },
        el("div", null, el("b", { text: nome }), el("small", { text: `${pct(g.para_pt, 0)} ${curto(n.pt)} · ${pct(g.para_pl, 0)} ${curto(n.pl)}` })),
        barra);
    }), el("p", { class: "nota-lateral", text: `Base: ${inteiro(t.n_municipios)} municípios 100% apurados. Estimativa agregada: não descreve eleitores individuais.` }));
  }

  // ------------------------------------------------------------------ 7. metodologia (backtest)
  async function carregarBacktest() {
    try {
      loc.backtest = await A.getJSON("data/backtest_2022.json");
    } catch (e) {
      $("grafico-backtest").replaceChildren(el("p", { class: "vazio", text: "Resultado do teste indisponível." }));
      return;
    }
    renderBacktest();
  }
  function renderBacktest() {
    const b = loc.backtest;
    if (!b || !Array.isArray(b.linhas)) return;
    A.grafico($("grafico-backtest"), b.linhas, { verdade: b.verdade_pt, nomePT: "Lula", nomePL: "Bolsonaro" });
    const desde = (cond) => {
      let i = b.linhas.length;
      while (i > 0 && cond(b.linhas[i - 1])) i -= 1;
      return i < b.linhas.length ? b.linhas[i] : null;
    };
    const ganhou = b.verdade_pt >= 0.5;
    const virou = desde((l) => (l.placar >= 0.5) === ganhou);
    const conf = desde((l) => (ganhou ? l.p_pt : 1 - l.p_pt) >= 0.95);
    const kpi = (rot, val) => el("div", null, el("dt", { text: rot }), el("dd", { text: val }));
    $("kpis-backtest").replaceChildren(
      kpi("Erro médio da projeção", A.NF2.format(b.erro_medio_abs_pp) + " p.p."),
      kpi("Intervalo de 95% cobriu as UFs", pct(b.cobertura95_uf, 0)),
      conf ? kpi("Vencedor com 95%+ de chance desde", pct(conf.pct_secoes) + " das urnas") : null,
      virou ? kpi("Placar mostrou o vencedor de vez com", pct(virou.pct_secoes) + " das urnas") : null,
    );
  }

  // ------------------------------------------------------------------ ciclo da página
  function render() {
    if (!st.resumo) {
      if (st.falhas >= 3) $("manchete").textContent = "Não foi possível carregar a projeção";
      return;
    }
    renderProjecao();
    renderEvolucao();
    renderRestantes();
    renderTerritorial();
    renderInsights();
    renderTransf();
    if (loc.nivel === "municipios") carregarMunicipios();
  }

  function aoIniciar() {
    if (st.uf) loc.nivel = "municipios";
    else if (st.reg) loc.nivel = "estados";
    for (const b of $("nivel-terr").querySelectorAll("button")) {
      b.addEventListener("click", () => {
        loc.nivel = b.dataset.nivel;
        if (loc.nivel === "municipios") carregarMunicipios(true);
        if (st.resumo) renderTerritorial();
      });
    }
    $("sel-reg").addEventListener("change", (e) => {
      A.setFiltro({ reg: e.target.value || null, uf: null, mun: null, zona: null, secao: null });
      if (loc.nivel === "municipios" || loc.nivel === "brasil") loc.nivel = e.target.value ? "estados" : loc.nivel;
      if (st.resumo) renderTerritorial();
    });
    $("sel-uf").addEventListener("change", (e) => {
      const uf = e.target.value || null;
      A.setFiltro({ uf, reg: uf ? ufInfo(uf)?.regiao || st.reg : st.reg, mun: null, zona: null, secao: null });
      loc.nivel = uf ? "municipios" : "estados";
      if (uf) carregarMunicipios(true);
      if (st.resumo) renderTerritorial();
    });
    if (st.uf) carregarMunicipios(true);
    carregarBacktest();
  }

  A.iniciar({
    render, aoIniciar,
    aoRedimensionar: () => { if (st.resumo) desenharNoite(); renderBacktest(); },
  });
})();
