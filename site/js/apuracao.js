"use strict";
/* Página inicial — Apuração e Comparações: placar oficial do TSE (sem projeção), comparação histórica nas
   mesmas urnas e navegação Brasil → Região → Estado → Município → Zona → Seção. */
(() => {
  const A = Apuracao;
  const { $, el, ok, pct, pp, inteiro, clamp, corLado, milhoes, titulo, curto, semAcento, fatia, st } = A;
  const loc = {
    mun: {}, munCarregadoEm: {}, urnasResumo: null, urnasMun: null, urnasMunChave: null,
    busca: "", ordem: "votos", estagio: "todos",
  };
  const ROTULO_COB = { exata: "exata", estimada: "estimada", indisponivel: "indisponível" };

  function etiqueta(tipo, texto) {
    const cls = tipo === "exata" ? "etiqueta exato" : tipo === "indisponivel" ? "etiqueta indisp" : "etiqueta";
    return el("span", { class: cls, text: texto || ROTULO_COB[tipo] });
  }
  function rotuloCenario(k) { return st.resumo?.eleicao?.cenarios?.[k] || k || ""; }
  function partidoDireita(k) { return k && k.startsWith("18") ? "PSL" : "PL"; }
  function antesDas17() {
    return Number(new Date().toLocaleString("en-US", { timeZone: "America/Sao_Paulo", hour: "numeric", hour12: false })) < 17;
  }

  // ------------------------------------------------------------------ 1. placar oficial
  function linhaOficial(lado, nome, numero, sigla, votos, fatiaV, lider) {
    return el("div", { class: `cand ${lado}${lider ? " lider" : ""}`, role: "row" },
      el("div", { class: "cand-id", role: "cell" }, el("span", { class: "avatar", "aria-hidden": "true", text: nome.charAt(0) }),
        el("div", { class: "cand-nome" }, el("b", { text: nome }), el("span", { text: `${sigla} · ${numero}` }))),
      el("div", { class: "cel-num", role: "cell" }, el("span", { class: "rotulo-mobile", text: "Votos" }),
        el("span", { class: "grande", text: inteiro(votos ?? 0) })),
      el("div", { class: "cel-num", role: "cell" }, el("span", { class: "rotulo-mobile", text: "% dos válidos" }),
        el("span", { class: "grande cor-lado", text: pct(fatiaV) })));
  }

  function renderPlacar() {
    const r = st.resumo, n = A.nomes(), t = r.tse || {};
    const v13 = t.votos_pt || 0, v22 = t.votos_pl || 0, v2 = v13 + v22;
    const s13 = v2 ? v13 / v2 : null;
    const numDir = r.eleicao.num_direita || 22;
    const man = $("manchete"), lede = $("lede");
    if (!v2) {
      man.textContent = antesDas17() ? "A apuração começa às 17h" : "Aguardando os primeiros votos";
      lede.textContent = "Os números do TSE aparecem aqui assim que as primeiras seções forem totalizadas. Esta página mostra só resultados oficiais e comparações; a projeção fica em Projeções e Análises.";
    } else {
      const lider = v13 >= v22 ? "pt" : "pl";
      const nomeL = lider === "pt" ? curto(n.pt) : curto(n.pl);
      const final = (t.pct_secoes || 0) >= 0.9999;
      man.replaceChildren(el("span", { class: lider, text: nomeL }),
        ` ${final ? "vence a eleição" : "lidera a apuração"} com ${pct(Math.max(s13, 1 - s13))} dos votos válidos`);
      lede.textContent = final
        ? `Com 100% das seções totalizadas pelo TSE, a diferença final é de ${inteiro(Math.abs(v13 - v22))} votos (${A.NF1.format(Math.abs(200 * s13 - 100))} p.p.). Resultado oficial da apuração.`
        : `Com ${pct(t.pct_secoes || 0, 2)} das seções totalizadas pelo TSE, a diferença é de ${inteiro(Math.abs(v13 - v22))} votos (${A.NF1.format(Math.abs(200 * s13 - 100))} p.p.). É o placar parcial: as seções que faltam podem mudar a ordem.`;
    }
    $("linhas-placar").replaceChildren(
      linhaOficial("pt", curto(n.pt), 13, "PT", v13, s13, v2 && v13 >= v22),
      linhaOficial("pl", n.pl, numDir, numDir === 17 ? "PSL" : "PL", v22, ok(s13) ? 1 - s13 : null, v2 && v22 > v13),
    );
    const dif = $("placar-dif");
    if (v2) {
      const lider = v13 >= v22 ? curto(n.pt) : curto(n.pl);
      dif.replaceChildren("Diferença: ", el("strong", { class: v13 >= v22 ? "pt-t" : "pl-t", text: `${lider} +${inteiro(Math.abs(v13 - v22))} votos` }),
        ` (${A.NF1.format(Math.abs(200 * s13 - 100))} p.p.)`);
    } else {
      dif.textContent = "Aguardando votos apurados.";
    }
    $("barra-pt").style.width = ok(s13) ? `${(100 * s13).toFixed(2)}%` : "0%";
    $("barra-pl").style.width = ok(s13) ? `${(100 * (1 - s13)).toFixed(2)}%` : "0%";
    $("barra-votos").setAttribute("aria-label", ok(s13) ? `Votos apurados: ${curto(n.pt)} ${pct(s13)}, ${curto(n.pl)} ${pct(1 - s13)}` : "Sem votos apurados");
    $("legenda-apuradas").textContent = `${pct(t.pct_secoes || 0, 2)} das seções totalizadas`;
    const hora = t.hora_tse && t.hora_tse.trim() ? `TSE às ${t.hora_tse.trim().split(" ").pop()}` : "";
    $("legenda-secoes").textContent = hora;
    $("r-secoes").textContent = `${inteiro(t.secoes_totalizadas || 0)} de ${inteiro(t.secoes_total || 0)}`;
    $("r-comp").textContent = t.eleitorado_apurado ? pct(t.comparecimento / t.eleitorado_apurado) : "—";
    $("r-brancos").textContent = inteiro(t.brancos ?? 0);
    $("r-nulos").textContent = inteiro(t.nulos ?? 0);
    const ig = r.integridade || {};
    if (ok(ig.diferenca_pt) && v2) {
      const d = Math.abs(ig.diferenca_pt) + Math.abs(ig.diferenca_pl);
      $("r-conf").textContent = d === 0 ? "Conferido: soma dos municípios = total do TSE" : `Soma dos municípios difere em ${inteiro(d)} votos (TSE atualizando)`;
    } else {
      $("r-conf").textContent = "";
    }
  }

  // ------------------------------------------------------------------ 2. comparação histórica
  function renderSeletor() {
    const cont = $("seletor-cenario");
    const ks = Object.keys(st.resumo.eleicao.cenarios || {});
    cont.replaceChildren(...ks.map((k) => {
      const b = el("button", { type: "button", "aria-pressed": String(k === st.cen), text: rotuloCenario(k) });
      b.addEventListener("click", () => { A.setFiltro({ cen: k }); renderComparacoes(); renderTerritorio(); renderMunicipios(); renderUrnas(); });
      return b;
    }));
  }

  function cartaoComparacao(c, bloco, tipo, nMun, k) {
    const n = A.nomes();
    if (!bloco || !ok(bloco.fatia_pt) || !ok(bloco.cen_fatia_pt)) {
      return el("div", { class: "cartao comp-cartao" }, el("div", { class: "comp-topo" }, etiqueta(tipo === "exata" ? "indisponivel" : "indisponivel",
        tipo === "exata" ? "exata: ainda indisponível" : "estimada: indisponível")),
      el("p", { class: "vazio", text: tipo === "exata" ? "Ainda não há municípios 100% apurados para a comparação exata." : "Sem municípios apurados." }));
    }
    const dPT = bloco.delta_pp;
    const margemHoje = 100 * (2 * bloco.fatia_pt - 1), margemEntao = 100 * (2 * bloco.cen_fatia_pt - 1);
    const linhas = [
      ["", "Hoje", `${rotuloCenario(k)}`, "Variação"],
      [curto(n.pt) + " / PT", pct(bloco.fatia_pt), pct(bloco.cen_fatia_pt), pp(dPT)],
      [`${curto(n.pl)} / ${partidoDireita(k)}`, pct(1 - bloco.fatia_pt), pct(1 - bloco.cen_fatia_pt), pp(-dPT)],
      ["Vantagem do PT", pp(margemHoje), pp(margemEntao), pp(margemHoje - margemEntao)],
    ];
    const tab = el("table", { class: "tabela compacta" },
      el("thead", null, el("tr", null, ...linhas[0].map((h, i) => el("th", { scope: "col", class: i ? "num" : null, text: h })))),
      el("tbody", null, ...linhas.slice(1).map((l, j) => el("tr", null,
        el("th", { scope: "row", text: l[0] }), el("td", { class: "num", text: l[1] }), el("td", { class: "num", text: l[2] }),
        // a cor indica quem avançou: vermelho = PT, azul = PL (inclusive na linha do PL)
        el("td", { class: `num ${j === 2 ? corLado(margemHoje - margemEntao) : corLado(dPT)}`, text: l[3] })))));
    const extra = [];
    if (ok(bloco.cen_pt_validos) && k.endsWith("T1")) {
      const outros = 1 - bloco.cen_pt_validos - bloco.cen_pl_validos;
      extra.push(el("p", { class: "det", text: `No ${rotuloCenario(k)}, entre todos os votos válidos (com os demais candidatos): PT ${pct(bloco.cen_pt_validos)}, ${partidoDireita(k)} ${pct(bloco.cen_pl_validos)}, outros ${pct(outros)}. Acima, as fatias são só entre os dois.` }));
    }
    extra.push(el("p", { class: "det", text: `Saldo de votos nas mesmas urnas: ${bloco.delta_margem >= 0 ? curto(n.pt) : curto(n.pl)} +${milhoes(bloco.delta_margem)}.` }));
    if (ok(bloco.delta_comparecimento_pp)) extra.push(el("p", { class: "det", text: `Comparecimento: ${pct(bloco.comparecimento)} hoje (${pp(bloco.delta_comparecimento_pp)}).` }));
    return el("div", { class: `cartao comp-cartao ${tipo}` },
      el("div", { class: "comp-topo" }, etiqueta(tipo, tipo === "exata" ? `exata · ${inteiro(nMun)} municípios 100% apurados` : `inclui estimativa · ${inteiro(nMun)} municípios`),
        el("span", { class: `comp-delta ${corLado(dPT)}`, text: pp(dPT) })),
      el("p", { class: "comp-frase", text: `${curto(n.pt)} tem ${pct(bloco.fatia_pt)} nessas urnas; o PT teve ${pct(bloco.cen_fatia_pt)} nelas no ${rotuloCenario(k)}.` }),
      tab, ...extra);
  }

  function renderComparacoes() {
    renderSeletor();
    const r = st.resumo, comp = r.comparacoes || {}, k = st.cen, cont = $("comp-resumo");
    const c = comp.cenarios?.[k];
    if (!c || !(comp.n_completos + comp.n_parciais)) {
      cont.replaceChildren(el("p", { class: "vazio", text: "Sem municípios apurados ainda. A comparação aparece com as primeiras urnas." }));
    } else {
      const cob = c.cobertura || {};
      const cards = [
        cartaoComparacao(c, comp.n_completos > 0 ? c.exato : null, "exata", cob.municipios_exatos ?? comp.n_completos, k),
        cartaoComparacao(c, c.total, "estimada", (cob.municipios_exatos ?? 0) + (cob.municipios_estimados ?? 0), k),
      ];
      const notas = [];
      if (cob.municipios_indisponiveis) notas.push(el("p", { class: "nota-lateral", text: `Comparação indisponível em ${inteiro(cob.municipios_indisponiveis)} municípios já apurados (${inteiro(cob.votos_indisponiveis)} votos), sem urnas correspondentes nesse cenário.` }));
      cont.replaceChildren(...cards, ...notas);
    }
    renderTabelaCenarios();
  }

  function halter(antes, hoje, escala) {
    const pos = (v) => `${(100 * clamp((v - escala[0]) / (escala[1] - escala[0]), 0, 1)).toFixed(2)}%`;
    const lado = hoje >= antes ? "pt" : "pl";
    const h = el("div", { class: "halter", "aria-hidden": "true" }, el("span", { class: "trilho" }),
      el("span", { class: "cinquenta" }), el("span", { class: `liga ${lado}` }), el("span", { class: "antes" }), el("span", { class: `hoje ${lado}` }));
    h.querySelector(".cinquenta").style.left = pos(0.5);
    const a = Math.min(antes, hoje), b = Math.max(antes, hoje);
    h.querySelector(".liga").style.left = pos(a);
    h.querySelector(".liga").style.width = `calc(${pos(b)} - ${pos(a)})`;
    h.querySelector(".antes").style.left = pos(antes);
    h.querySelector(".hoje").style.left = pos(hoje);
    return h;
  }

  function renderTabelaCenarios() {
    const r = st.resumo, n = A.nomes(), tb = $("tabela-cenarios").tBodies[0];
    const comp = r.comparacoes || {};
    if (!(comp.n_completos + comp.n_parciais)) {
      tb.replaceChildren(el("tr", null, el("td", { colspan: "7", class: "vazio", text: "Sem municípios apurados ainda." })));
      return;
    }
    const blocos = Object.keys(comp.cenarios || {}).map((k) => {
      const c = comp.cenarios[k];
      const exato = comp.n_completos > 0 && ok(c.exato.delta_pp);
      return { k, c, exato, b: exato ? c.exato : c.total };
    }).filter((x) => ok(x.b.fatia_pt) && ok(x.b.cen_fatia_pt));
    let lo = 0.5, hi = 0.5;
    for (const x of blocos) { lo = Math.min(lo, x.b.fatia_pt, x.b.cen_fatia_pt); hi = Math.max(hi, x.b.fatia_pt, x.b.cen_fatia_pt); }
    const escala = [Math.floor((lo - 0.02) * 50) / 50, Math.ceil((hi + 0.02) * 50) / 50];
    tb.replaceChildren(...blocos.map(({ k, c, exato, b }) => {
      const saldo = b.delta_margem;
      const tr = el("tr", { class: k === st.cen ? "sel clicavel" : "clicavel", tabindex: "0", "aria-label": `Selecionar ${rotuloCenario(k)}` },
        el("td", null, el("span", { class: "forte", text: rotuloCenario(k) }), el("span", { class: "dica", text: `PT × ${partidoDireita(k)}` })),
        el("td", { class: "num", text: pct(b.cen_fatia_pt) }),
        el("td", { class: "num forte", text: pct(b.fatia_pt) }),
        el("td", null, halter(b.cen_fatia_pt, b.fatia_pt, escala)),
        el("td", { class: `num ${corLado(b.delta_pp)}`, text: pp(b.delta_pp) }),
        el("td", { class: `num col-saldo ${corLado(saldo)}`, text: `${saldo >= 0 ? curto(n.pt) : curto(n.pl)} +${milhoes(saldo)} votos` }),
        el("td", null, exato ? etiqueta("exata", `exata · ${inteiro(comp.n_completos)} mun.`) : etiqueta("estimada")),
      );
      const escolher = () => { A.setFiltro({ cen: k }); renderComparacoes(); renderTerritorio(); renderMunicipios(); renderUrnas(); };
      tr.addEventListener("click", escolher);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); escolher(); } });
      return tr;
    }));
  }

  // ------------------------------------------------------------------ 3. território
  const ufsOrdenadas = () => (st.resumo?.uf || []).slice().sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
  const ufInfo = (uf) => (st.resumo?.uf || []).find((u) => u.uf === uf);
  const compUF = (uf) => (st.resumo?.comparacoes?.cenarios?.[st.cen]?.uf || []).find((x) => x.uf === uf);
  const munLinha = () => (st.uf && st.mun ? (loc.mun[st.uf]?.municipios || []).find((m) => m.cd === st.mun) : null);

  function agregado(ufs) {
    let v13 = 0, v22 = 0, s = 0, ts = 0, c13 = 0, c22 = 0, exato = true, temComp = false;
    for (const u of ufs) {
      v13 += u.votos_pt || 0; v22 += u.votos_pl || 0; s += u.st || 0; ts += u.ts || 0;
      const cu = compUF(u.uf);
      if (cu) { c13 += cu.cen_votos_pt || 0; c22 += cu.cen_votos_pl || 0; exato = exato && cu.exato; temComp = true; } else if ((u.st || 0) > 0) exato = false;
    }
    const sh = fatia(v13, v22), csh = temComp ? fatia(c13, c22) : null;
    return { v13, v22, st: s, ts, sh, csh, delta: ok(sh) && ok(csh) ? 100 * (sh - csh) : null, cob: !temComp ? "indisponivel" : exato ? "exata" : "estimada" };
  }

  function nivelAtual() {
    const r = st.resumo, k = st.cen;
    if (st.mun && st.zona && loc.urnasMun && loc.urnasMunChave === `${st.uf}/${st.mun}`) {
      const zs = loc.urnasMun.zonas || [];
      if (st.secao) {
        const s = (loc.urnasMun.secoes || []).find((x) => x.zona === st.zona && x.secao === st.secao);
        if (s) {
          const sh = fatia(s.pt, s.pl), d = s[`d_${k}`];
          return { nivel: "Seção", nome: `Seção ${s.secao} · zona ${s.zona}`, v13: s.pt, v22: s.pl, pctApur: 1, sh,
            csh: ok(sh) && ok(d) ? sh - d / 100 : null, delta: d, cob: ok(d) ? "exata" : "indisponivel",
            extra: `Boletim de urna publicado pelo TSE (dado consolidado, não ao vivo). Comparecimento ${pct(s.comp / Math.max(s.aptos, 1))}.` };
        }
      }
      const z = zs.find((x) => x.zona === st.zona);
      if (z) {
        const sh = fatia(z.pt, z.pl), d = z[`d_${k}`];
        return { nivel: "Zona", nome: `Zona ${z.zona}`, v13: z.pt, v22: z.pl, pctApur: 1, sh, csh: ok(sh) && ok(d) ? sh - d / 100 : null,
          delta: d, cob: ok(d) ? "exata" : "indisponivel", extra: `Boletins de urna de ${inteiro(z.secoes)} seções publicados pelo TSE (dado consolidado, não ao vivo).` };
      }
    }
    const m = munLinha();
    if (m) {
      const sh = fatia(m.v13, m.v22), csh = m.base?.[k], d = m.delta?.[k];
      const cob = m.st === 0 || !ok(csh) ? "indisponivel" : m.completo ? "exata" : "estimada";
      return { nivel: "Município", nome: `${m.nome} (${st.uf.toUpperCase()})`, v13: m.v13, v22: m.v22, pctApur: m.ts ? m.st / m.ts : 0,
        secoes: `${inteiro(m.st)} de ${inteiro(m.ts)}`, sh, csh, delta: ok(d) ? d : null, cob,
        extra: cob === "estimada" ? "Município parcial: o histórico é o do município inteiro, porque o TSE ainda não diz quais seções chegaram." : null };
    }
    if (st.uf) {
      const u = ufInfo(st.uf);
      if (u) {
        const a = agregado([u]);
        return { nivel: "Estado", nome: u.nome, ...a, pctApur: u.pct_secoes, secoes: `${inteiro(u.st)} de ${inteiro(u.ts)}`,
          extra: a.cob === "estimada" ? "Inclui municípios parciais, com histórico proporcional ao eleitorado apurado." : null };
      }
    }
    if (st.reg) {
      const ufs = (r.uf || []).filter((u) => u.regiao === st.reg);
      const a = agregado(ufs);
      return { nivel: "Região", nome: A.REGIOES[st.reg], ...a, pctApur: a.ts ? a.st / a.ts : 0, secoes: `${inteiro(a.st)} de ${inteiro(a.ts)}`,
        extra: a.cob === "estimada" ? "Soma dos estados; inclui municípios parciais com histórico estimado." : null };
    }
    const t = r.tse || {}, c = r.comparacoes?.cenarios?.[k];
    const b = c && r.comparacoes.n_completos > 0 ? c.exato : c?.total;
    const sh = fatia(t.votos_pt, t.votos_pl);
    return { nivel: "Brasil", nome: "Brasil", v13: t.votos_pt, v22: t.votos_pl, pctApur: t.pct_secoes || 0,
      secoes: `${inteiro(t.secoes_totalizadas || 0)} de ${inteiro(t.secoes_total || 0)}`, sh, csh: b?.cen_fatia_pt, delta: b?.delta_pp,
      cob: !b || !ok(b.delta_pp) ? "indisponivel" : r.comparacoes.n_completos > 0 ? "exata" : "estimada",
      extra: b && r.comparacoes.n_completos > 0 ? `Variação exata nos ${inteiro(r.comparacoes.n_completos)} municípios 100% apurados. Incluindo os parciais (estimado): ${pp(c.total.delta_pp)}.` : null };
  }

  function renderTrilha() {
    const itens = [["Brasil", { reg: null, uf: null, mun: null, zona: null, secao: null }]];
    if (st.reg) itens.push([A.REGIOES[st.reg], { uf: null, mun: null, zona: null, secao: null }]);
    if (st.uf) itens.push([ufInfo(st.uf)?.nome || st.uf.toUpperCase(), { mun: null, zona: null, secao: null }]);
    const m = munLinha();
    if (st.mun) itens.push([m ? m.nome : `Município ${st.mun}`, { zona: null, secao: null }]);
    if (st.zona) itens.push([`Zona ${st.zona}`, { secao: null }]);
    if (st.secao) itens.push([`Seção ${st.secao}`, {}]);
    const nav = $("trilha");
    nav.replaceChildren(...itens.map(([nome, reset], i) => {
      const ultimo = i === itens.length - 1;
      const b = el("button", { type: "button", class: "trilha-item", "aria-current": ultimo ? "location" : null, text: nome });
      if (!ultimo) b.addEventListener("click", () => mudarTerritorio(reset));
      return i ? [el("span", { class: "trilha-sep", "aria-hidden": "true", text: "›" }), b] : [b];
    }).flat());
  }

  function preencherSelect(sel, opcoes, valor, vazio) {
    const atual = String(valor ?? "");
    sel.replaceChildren(el("option", { value: "", text: vazio }), ...opcoes.map(([v, t]) => el("option", { value: String(v), text: t })));
    sel.value = opcoes.some(([v]) => String(v) === atual) ? atual : "";
  }

  function renderFiltrosTerr() {
    preencherSelect($("sel-reg"), A.ORDEM_REGIOES.map((r) => [r, A.REGIOES[r]]), st.reg, "Brasil");
    const ufs = ufsOrdenadas().filter((u) => !st.reg || u.regiao === st.reg);
    preencherSelect($("sel-uf"), ufs.map((u) => [u.uf, u.nome]), st.uf, st.reg ? `Todos de ${A.REGIOES[st.reg]}` : "Todos");
    const selMun = $("sel-mun"), dados = loc.mun[st.uf];
    if (st.uf && dados) {
      selMun.disabled = false;
      preencherSelect(selMun, dados.municipios.slice().sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR")).map((m) => [m.cd, m.nome]), st.mun, "Todos");
    } else {
      selMun.disabled = true;
      preencherSelect(selMun, [], null, st.uf ? "Carregando…" : "Escolha um estado");
    }
    const selZ = $("sel-zona"), selS = $("sel-secao");
    const um = loc.urnasMun && loc.urnasMunChave === `${st.uf}/${st.mun}` ? loc.urnasMun : null;
    if (st.mun && um) {
      selZ.disabled = false;
      preencherSelect(selZ, um.zonas.slice().sort((a, b) => a.zona - b.zona).map((z) => [z.zona, `Zona ${z.zona}`]), st.zona, "Todas");
      const secs = st.zona ? um.secoes.filter((s) => s.zona === st.zona).sort((a, b) => a.secao - b.secao) : [];
      selS.disabled = !st.zona;
      preencherSelect(selS, secs.map((s) => [s.secao, `Seção ${s.secao}`]), st.secao, st.zona ? "Todas" : "Escolha uma zona");
    } else {
      selZ.disabled = true; selS.disabled = true;
      preencherSelect(selZ, [], null, st.mun ? "Boletins ainda não publicados" : "—");
      preencherSelect(selS, [], null, "—");
    }
  }

  function renderDetalhe() {
    const d = nivelAtual(), cont = $("detalhe-terr"), n = A.nomes();
    $("terr-cenario").textContent = `Comparação com o ${rotuloCenario(st.cen)}`;
    const metrica = (rot, valor, sub, cls) => el("div", { class: "metrica" }, el("dt", { text: rot }),
      el("dd", { class: cls || null, text: valor }), sub ? el("dd", { class: "metrica-sub", text: sub }) : null);
    const v2 = (d.v13 || 0) + (d.v22 || 0);
    cont.replaceChildren(
      el("div", { class: "det-cab" }, el("div", null, el("p", { class: "sobretitulo", text: d.nivel }), el("h3", { text: d.nome })),
        etiqueta(d.cob, `comparação ${ROTULO_COB[d.cob]}`)),
      el("dl", { class: "metricas" },
        metrica("Resultado oficial", v2 ? `${curto(n.pt)} ${pct(d.sh)} · ${curto(n.pl)} ${pct(1 - d.sh)}` : "Sem votos apurados"),
        metrica("Apurado", pct(d.pctApur || 0, 1), d.secoes ? `${d.secoes} seções` : null),
        metrica(`PT no ${rotuloCenario(st.cen)}`, pct(d.csh), "mesmas urnas, só PT × " + partidoDireita(st.cen)),
        metrica("Variação de Lula", pp(d.delta), null, corLado(d.delta)),
        metrica("Votos", inteiro(v2), v2 ? `${curto(n.pt)} ${inteiro(d.v13)} · ${curto(n.pl)} ${inteiro(d.v22)}` : null),
      ),
      d.extra ? el("p", { class: "nota-lateral", text: d.extra }) : null,
    );
  }

  function corVariacao(d) {
    if (!ok(d)) return "var(--tecla-branco)";
    const p = Math.round(clamp(Math.abs(d) / 8, 0, 1) * 100);
    return `color-mix(in srgb, ${d >= 0 ? "var(--pt)" : "var(--pl)"} ${p}%, var(--tecla-branco))`;
  }

  function renderMapa() {
    const mapa = $("mapa"), k = st.cen;
    mapa.replaceChildren(...(st.resumo.uf || []).map((u) => {
      const pos = A.GRADE[u.uf], d = u.delta?.[k];
      const fora = st.reg && u.regiao !== st.reg;
      const b = el("button", {
        type: "button", class: `tile${fora ? " fora" : ""}`, "aria-pressed": String(st.uf === u.uf),
        "aria-label": `${u.nome}: variação ${pp(d)} sobre o ${rotuloCenario(k)}; ${pct(u.pct_secoes, 0)} apurado`,
        title: `${u.nome}: ${pp(d)} vs ${rotuloCenario(k)} · ${pct(u.pct_secoes, 0)} apurado`,
      }, el("b", { text: u.uf === "zz" ? "EXT" : u.uf.toUpperCase() }),
      el("small", { text: ok(d) ? (d > 0 ? "+" : d < 0 ? "−" : "") + A.NF1.format(Math.abs(d)) : "—" }), el("span", { class: "ap" }));
      if (pos) { b.style.gridColumn = String(pos[0] + 1); b.style.gridRow = String(pos[1] + 1); }
      b.style.background = corVariacao(d);
      b.style.color = ok(d) && Math.abs(d) > 4 ? "#fff" : "var(--tinta)";
      b.querySelector(".ap").style.width = `${(100 * (u.pct_secoes || 0)).toFixed(1)}%`;
      b.addEventListener("click", () => mudarTerritorio({ reg: u.regiao, uf: u.uf, mun: null, zona: null, secao: null }));
      return b;
    }));
  }

  function progresso(v) {
    const t = el("span", { class: "trilho" }, el("i"));
    t.firstChild.style.width = `${(100 * clamp(v || 0, 0, 1)).toFixed(1)}%`;
    return el("span", { class: `prog${v >= 1 ? " cheio" : ""}` }, t, el("span", { text: pct(v || 0, 0) }));
  }

  function renderTabelaUF() {
    const tb = $("tabela-uf").tBodies[0];
    const ufs = (st.resumo.uf || []).filter((u) => !st.reg || u.regiao === st.reg).sort((a, b) => (b.eleitorado || 0) - (a.eleitorado || 0));
    tb.replaceChildren(...ufs.map((u) => {
      const cu = compUF(u.uf), d = u.delta?.[st.cen];
      const cob = !cu ? ((u.st || 0) > 0 ? "indisponivel" : null) : cu.exato ? "exata" : "estimada";
      const tr = el("tr", { class: `clicavel${st.uf === u.uf ? " sel" : ""}`, tabindex: "0" },
        el("td", { class: "forte", text: u.nome }),
        el("td", null, progresso(u.pct_secoes)),
        el("td", { class: "num", text: pct(u.fatia_pt) }),
        el("td", { class: "num", text: pct(cu?.cen_fatia_pt) }),
        el("td", { class: `num ${corLado(d)}`, text: pp(d) }),
        el("td", null, cob ? etiqueta(cob) : el("span", { class: "nota-lateral", text: "sem votos" })),
      );
      const ir = () => mudarTerritorio({ reg: u.regiao, uf: u.uf, mun: null, zona: null, secao: null });
      tr.addEventListener("click", ir);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") ir(); });
      return tr;
    }));
  }

  function renderTerritorio() {
    renderTrilha();
    renderFiltrosTerr();
    renderDetalhe();
    renderMapa();
    renderTabelaUF();
  }

  function mudarTerritorio(mud) {
    const ufMudou = "uf" in mud && mud.uf !== st.uf;
    const munMudou = "mun" in mud && mud.mun !== st.mun;
    A.setFiltro(mud);
    if (ufMudou) { loc.busca = ""; const b = $("busca-mun"); if (b) b.value = ""; }
    if (munMudou) { loc.urnasMun = null; loc.urnasMunChave = null; }
    renderTerritorio();
    renderMunicipios();
    if (ufMudou && st.uf) carregarMunicipios(true);
    if (munMudou) carregarUrnasMun();
    renderDetalheUrnas();
  }

  // ------------------------------------------------------------------ 4. municípios
  async function carregarMunicipios(forcar = false) {
    const uf = st.uf;
    if (!uf) return;
    const idade = Date.now() - (loc.munCarregadoEm[uf] || 0);
    if (!forcar && idade < 25000) return;
    try {
      const d = await A.buscarAtual("municipios", `data/municipios/${uf}.json`);
      if (!d || !Array.isArray(d.municipios)) throw new Error("arquivo de municípios inválido");
      loc.mun[uf] = d;
      loc.munCarregadoEm[uf] = Date.now();
    } catch (e) {
      if (!loc.mun[uf]) loc.munErro = uf;
    }
    if (st.uf === uf && st.resumo) { renderMunicipios(); renderFiltrosTerr(); renderTrilha(); renderDetalhe(); }
  }

  function renderMunicipios() {
    const tb = $("tabela-mun").tBodies[0], k = st.cen;
    $("mun-sobretitulo").textContent = st.uf ? `Municípios de ${ufInfo(st.uf)?.nome || st.uf.toUpperCase()}` : "Por município";
    if (!st.uf) {
      tb.replaceChildren(el("tr", null, el("td", { colspan: "8", class: "vazio", text: "Escolha um estado acima ou no mapa." })));
      $("mun-atualizado").textContent = "";
      return;
    }
    const d = loc.mun[st.uf];
    if (!d) {
      tb.replaceChildren(el("tr", null, el("td", { colspan: "8", class: "vazio",
        text: loc.munErro === st.uf ? "Não foi possível carregar os municípios. A página tenta de novo sozinha." : "Carregando municípios…" })));
      return;
    }
    $("mun-atualizado").textContent = d.atualizado_em ? "Atualizado às " + new Date(d.atualizado_em).toLocaleTimeString("pt-BR", { timeZone: "America/Sao_Paulo" }) : "";
    const q = semAcento(loc.busca);
    const cont = { todos: d.municipios.length };
    for (const e of A.ESTAGIOS) cont[e] = 0;
    for (const m of d.municipios) cont[A.estagio(m)] += 1;
    for (const o of $("estagio-mun").options) {
      o.textContent = `${o.dataset.rotulo} (${inteiro(cont[o.value] ?? 0)})`;
      if (o.value === "indisponivel") o.hidden = !cont.indisponivel && loc.estagio !== "indisponivel";
    }
    let lista = d.municipios.filter((m) => (!q || semAcento(m.nome).includes(q)) && (loc.estagio === "todos" || A.estagio(m) === loc.estagio));
    const cmpNome = (a, b) => a.nome.localeCompare(b.nome, "pt-BR");
    if (loc.ordem === "votos") A.ordenarApuracao(lista, "votos");
    else if (loc.ordem === "progresso") A.ordenarApuracao(lista, "pct");
    else if (loc.ordem === "delta") lista.sort((a, b) => Math.abs(b.delta?.[k] ?? -1) - Math.abs(a.delta?.[k] ?? -1));
    else lista.sort(cmpNome);
    const total = lista.length;
    lista = lista.slice(0, 250);
    const linhas = lista.map((m) => {
      const v2 = m.v13 + m.v22, dd = m.delta?.[k], hist = m.base?.[k];
      const cob = m.st === 0 ? null : !ok(hist) ? "indisponivel" : m.completo ? "exata" : "estimada";
      const tr = el("tr", { class: `clicavel${st.mun === m.cd ? " sel" : ""}`, tabindex: "0" },
        el("td", { class: "forte", text: m.nome }),
        el("td", null, A.estagio(m) === "indisponivel" ? el("span", { class: "nota-lateral", text: "sem informação" }) : progresso(m.st / m.ts)),
        el("td", { class: "num", text: inteiro(m.v13) }),
        el("td", { class: "num", text: inteiro(m.v22) }),
        el("td", { class: "num", text: v2 ? pct(m.v13 / v2) : "—" }),
        el("td", { class: "num", text: pct(hist) }),
        el("td", { class: `num ${corLado(dd)}`, text: pp(dd) }),
        el("td", null, cob ? etiqueta(cob) : el("span", { class: "nota-lateral", text: "sem urnas" })),
      );
      const abrir = () => { mudarTerritorio({ mun: m.cd, zona: null, secao: null }); $("detalhe-terr").scrollIntoView({ behavior: "smooth", block: "start" }); };
      tr.addEventListener("click", abrir);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") abrir(); });
      return tr;
    });
    if (total > lista.length) linhas.push(el("tr", null, el("td", { colspan: "8", class: "vazio", text: `Mostrando ${lista.length} de ${inteiro(total)} municípios. Use a busca para encontrar os demais.` })));
    if (!linhas.length) linhas.push(el("tr", null, el("td", { colspan: "8", class: "vazio",
      text: loc.estagio !== "todos" && !q ? "Nenhum município neste estágio da apuração." : "Nenhum município encontrado." })));
    tb.replaceChildren(...linhas);
  }

  // ------------------------------------------------------------------ 5. urna por urna
  const urnasDisponiveis = () => !!(loc.urnasResumo && loc.urnasResumo.cenarios);
  async function carregarUrnasResumo() {
    const antes = urnasDisponiveis();
    try { loc.urnasResumo = await A.getJSON("data/urnas/resumo.json"); } catch (e) { loc.urnasResumo = null; }
    renderUrnas();
    if (!antes && urnasDisponiveis() && st.mun) carregarUrnasMun();  // boletins acabaram de sair
  }

  function itemUrna(x) {
    const onde = [`${x.municipio} (${x.uf.toUpperCase()})`, `zona ${x.zona}`];
    if (x.secao) onde.push(`seção ${x.secao}`);
    if (x.local) onde.push(titulo(x.local));
    const de = ok(x.fatia_cen) ? `de ${pct(x.fatia_cen)} para ${pct(x.fatia)}` : `Lula ${pct(x.fatia)}`;
    return el("li", null, onde.join(" · "), el("small", { text: `${pp(x.delta)} · ${de} · ${inteiro(x.votos)} votos` }));
  }

  function renderUrnas() {
    const u = loc.urnasResumo, cont = $("urnas-resumo");
    if (!u || !u.cenarios) { cont.replaceChildren(); return; }
    const n = A.nomes();
    const k = u.cenarios[st.cen] ? st.cen : Object.keys(u.cenarios)[0];
    const c = u.cenarios[k];
    if (!c) return;
    $("urnas-rotulo").textContent = `Mesmas seções · vs ${c.rotulo}`;
    $("urnas-nota").textContent = `Boletins de ${inteiro(u.secoes)} seções publicados pelo TSE (dados consolidados, não ao vivo). Cada urna é comparada consigo mesma: só entram seções no mesmo local de votação e com eleitorado parecido (${inteiro(c.secoes_comparadas)} comparáveis). Escolha um município acima para ver zonas, locais e seções.`;
    const lista = (t, itens) => el("div", { class: "cartao" }, el("h3", { text: t }),
      itens && itens.length ? el("ol", null, ...itens.slice(0, 5).map(itemUrna)) : el("p", { class: "vazio", text: "Sem dados." }));
    cont.replaceChildren(
      el("div", { class: "cartao" }, el("p", { class: "sobretitulo", text: `vs ${c.rotulo}` }),
        el("div", { class: "grande-num " + (c.pct_secoes_pt_melhorou >= 0.5 ? "pt-t" : "pl-t"), text: pct(c.pct_secoes_pt_melhorou, 0) }),
        el("p", { class: "det", text: `das urnas comparáveis deram a ${curto(n.pt)} mais do que o PT teve nelas. Variação mediana por urna: ${pp(c.mediana_delta)}` })),
      lista(`Urnas onde ${curto(n.pt)} mais avançou`, c.urnas_pt),
      lista(`Urnas onde ${curto(n.pl)} mais avançou`, c.urnas_pl),
      lista(`Locais de votação: avanço de ${curto(n.pt)}`, c.locais_pt),
      lista(`Locais de votação: avanço de ${curto(n.pl)}`, c.locais_pl),
      lista("Zonas eleitorais com maior variação", [...(c.zonas_pt || []).slice(0, 3), ...(c.zonas_pl || []).slice(0, 2)]),
    );
  }

  async function carregarUrnasMun() {
    if (!st.uf || !st.mun) { renderDetalheUrnas(); return; }
    const chave = `${st.uf}/${st.mun}`;
    if (!urnasDisponiveis()) {  // sem boletins publicados: nem busca (evita 404 à toa)
      loc.urnasMun = null; loc.urnasMunChave = chave;
      if (st.resumo) { renderDetalheUrnas(); renderFiltrosTerr(); renderDetalhe(); }
      return;
    }
    try {
      const d = await A.buscarAtual("urnas-mun", `data/urnas/${chave}.json`);
      if (`${st.uf}/${st.mun}` !== chave) return;
      loc.urnasMun = d && Array.isArray(d.zonas) ? d : null;
    } catch (e) {
      if (String(e.message).includes("descartada")) return;
      loc.urnasMun = null;
    }
    loc.urnasMunChave = chave;
    if (!st.resumo) return;
    renderDetalheUrnas();
    renderFiltrosTerr();
    renderDetalhe();
  }

  function renderDetalheUrnas() {
    const painel = $("urnas-detalhe");
    if (!st.mun) { painel.classList.add("oculto"); return; }
    painel.classList.remove("oculto");
    const n = A.nomes(), m = munLinha();
    $("urnas-det-titulo").textContent = m ? `${m.nome} (${st.uf.toUpperCase()})` : "Município";
    const tz = $("tabela-zonas").tBodies[0], tl = $("tabela-locais").tBodies[0], ts = $("tabela-secoes").tBodies[0];
    $("tabela-zonas").tHead.rows[0].cells[2].textContent = curto(n.pt);
    $("tabela-zonas").tHead.rows[0].cells[3].textContent = curto(n.pl);
    $("tabela-locais").tHead.rows[0].cells[3].textContent = `${curto(n.pt)} %`;
    $("tabela-secoes").tHead.rows[0].cells[2].textContent = curto(n.pt);
    $("tabela-secoes").tHead.rows[0].cells[3].textContent = curto(n.pl);
    const d = loc.urnasMun && loc.urnasMunChave === `${st.uf}/${st.mun}` ? loc.urnasMun : null;
    if (!d) {
      const txt = loc.urnasMunChave === `${st.uf}/${st.mun}` ? "Os boletins deste município ainda não foram publicados pelo TSE. Zonas e seções não têm resultado ao vivo." : "Carregando…";
      for (const [tb, col] of [[tz, 5], [tl, 5], [ts, 6]]) tb.replaceChildren(el("tr", null, el("td", { colspan: String(col), class: "vazio", text: txt })));
      return;
    }
    const k = d.cenarios.includes(st.cen) ? st.cen : d.cenarios[0];
    tz.replaceChildren(...d.zonas.slice().sort((a, b) => a.zona - b.zona).map((z) => {
      const tr = el("tr", { class: `clicavel${st.zona === z.zona ? " sel" : ""}`, tabindex: "0" },
        el("td", { class: "forte", text: `Zona ${z.zona}` }), el("td", { class: "num", text: inteiro(z.secoes) }),
        el("td", { class: "num", text: inteiro(z.pt) }), el("td", { class: "num", text: inteiro(z.pl) }),
        el("td", { class: `num ${corLado(z[`d_${k}`])}`, text: pp(z[`d_${k}`]) }));
      tr.addEventListener("click", () => mudarTerritorio({ zona: z.zona, secao: null }));
      return tr;
    }));
    const locs = d.locais.filter((l) => !st.zona || l.zona === st.zona)
      .sort((a, b) => Math.abs(b[`d_${k}`] ?? 0) - Math.abs(a[`d_${k}`] ?? 0));
    tl.replaceChildren(...locs.map((l) => el("tr", null,
      el("td", { text: titulo(l.nome) || `Local ${l.local}` }), el("td", { class: "num", text: String(l.zona) }),
      el("td", { class: "num", text: inteiro(l.secoes) }), el("td", { class: "num", text: pct(l.pt / Math.max(l.pt + l.pl, 1)) }),
      el("td", { class: `num ${corLado(l[`d_${k}`])}`, text: pp(l[`d_${k}`]) }))));
    const secs = d.secoes.filter((s) => !st.zona || s.zona === st.zona).sort((a, b) => a.zona - b.zona || a.secao - b.secao).slice(0, 400);
    ts.replaceChildren(...secs.map((s) => {
      const dv = s[`d_${k}`];
      const tr = el("tr", { class: `clicavel${st.secao === s.secao && st.zona === s.zona ? " sel" : ""}`, tabindex: "0" },
        el("td", { class: "forte", text: `Seção ${s.secao}` }), el("td", { class: "num", text: String(s.zona) }),
        el("td", { class: "num", text: inteiro(s.pt) }), el("td", { class: "num", text: inteiro(s.pl) }),
        el("td", { class: "num", text: pct(s.comp / Math.max(s.aptos, 1)) }),
        el("td", { class: `num ${corLado(dv)}`, text: ok(dv) ? pp(dv) : "indisponível" }));
      tr.addEventListener("click", () => mudarTerritorio({ zona: s.zona, secao: s.secao }));
      return tr;
    }));
  }

  // ------------------------------------------------------------------ ciclo da página
  function render() {
    if (!st.resumo) {
      if (st.falhas >= 3) $("manchete").textContent = "Não foi possível carregar a apuração";
      return;
    }
    renderPlacar();
    renderComparacoes();
    renderTerritorio();
    renderMunicipios();
    renderUrnas();
    renderDetalheUrnas();
    carregarMunicipios();
  }

  function aoIniciar() {
    $("sel-reg").addEventListener("change", (e) => mudarTerritorio({ reg: e.target.value || null, uf: null, mun: null, zona: null, secao: null }));
    $("sel-uf").addEventListener("change", (e) => {
      const uf = e.target.value || null;
      mudarTerritorio({ uf, reg: uf ? ufInfo(uf)?.regiao || st.reg : st.reg, mun: null, zona: null, secao: null });
    });
    $("sel-mun").addEventListener("change", (e) => mudarTerritorio({ mun: e.target.value ? Number(e.target.value) : null, zona: null, secao: null }));
    $("sel-zona").addEventListener("change", (e) => mudarTerritorio({ zona: e.target.value ? Number(e.target.value) : null, secao: null }));
    $("sel-secao").addEventListener("change", (e) => mudarTerritorio({ secao: e.target.value ? Number(e.target.value) : null }));
    $("busca-mun").addEventListener("input", (e) => { loc.busca = e.target.value; renderMunicipios(); });
    $("ordem-mun").addEventListener("change", (e) => { loc.ordem = e.target.value; renderMunicipios(); });
    $("estagio-mun").addEventListener("change", (e) => { loc.estagio = e.target.value; renderMunicipios(); });
    carregarUrnasResumo().then(() => { if (st.mun) carregarUrnasMun(); });
    setInterval(carregarUrnasResumo, 120000);
    if (st.uf) carregarMunicipios(true);
  }

  A.iniciar({ render, aoIniciar, aoRedimensionar: () => {} });
})();
