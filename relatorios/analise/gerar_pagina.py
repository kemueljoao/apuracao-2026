"""Gera relatorios/virada-lula-2026.html a partir de res.json e transf.json (saídas de analise.py e transf.py)."""
import json, sys
from html import escape
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eleicao.publicar import nome_municipio, NOMES_UF, NOMES_REGIAO

aqui = Path(__file__).parent
R = json.loads((aqui / "res.json").read_text()); T = json.loads((aqui / "transf.json").read_text())
n = R["nacional"]

def mi(x, d=2): return f"{x/1e6:.{d}f}".replace(".", ",") + " mi"
def mil(x): return f"{x/1e3:,.0f}".replace(",", ".") + " mil"
def num(x): return f"{x:,.0f}".replace(",", ".")
def pc(x, d=1): return f"{100*x:.{d}f}".replace(".", ",") + "%"
def pp(x, d=1): return ("+" if x >= 0 else "−") + f"{abs(100*x):.{d}f}".replace(".", ",") + " p.p."
def sg(x): return ("+" if x >= 0 else "−") + mil(abs(x))

l1, f1, l2, f2 = n["l1"], n["f1"], n["l2"], n["f2"]
dl, df = l2 - l1, f2 - f1
terc, dbn, dcomp = n["terc1"], n["bn1"] - n["bn2"], n["c2"] - n["c1"]
pool = terc + dbn + dcomp
precisa = ((f1 - l1) + pool) / 2 / pool
abs1, abs2 = n["abs1"] / n["apt1"], n["abs2"] / n["te2"]

# blocos
def barra_pool():
    a, b = dl / pool, df / pool
    return f'''<div class="pilha" role="img" aria-label="Lula ficou com {pc(a)} e Flávio com {pc(b)} dos votos válidos novos">
<span class="pt" style="width:{100*a:.2f}%">Lula {mi(dl)} · {pc(a, 0)}</span><span class="pl" style="width:{100*b:.2f}%">Flávio {mi(df)}</span>
<i class="limiar" style="left:{100*precisa:.2f}%"></i></div>
<p class="legenda-pilha"><span>Linha: {pc(precisa)} dos votos novos era o mínimo de que Lula precisava para passar à frente.</span></p>'''

def linhas_transf():
    out = []
    for k, rot in (("Renan", "Renan Santos"), ("Caiado", "Ronaldo Caiado"), ("Zema e outros", "Romeu Zema e demais"), ("Branco/nulo", "Branco ou nulo no 1º turno"), ("Cury", "Augusto Cury")):
        t = T[k]; vl, vf, vb, va = (t["para"][y][0] for y in ("l2", "f2", "bn2", "abs2"))
        il, ifv = t["para"]["l2"], t["para"]["f2"]
        incerto = k == "Cury"
        out.append(f'''<tr{' class="incerto"' if incerto else ''}><th scope="row">{rot}<small>{mi(t["vol"])} no 1º turno</small></th>
<td><div class="pilha fina"><span class="pt" style="width:{100*vl:.1f}%"></span><span class="pl" style="width:{100*vf:.1f}%"></span><span class="ou" style="width:{100*(vb+va):.1f}%"></span></div></td>
<td class="num pt-t">{pc(vl, 0)}<small>{pc(il[1], 0)}–{pc(il[2], 0)}</small></td><td class="num pl-t">{pc(vf, 0)}<small>{pc(ifv[1], 0)}–{pc(ifv[2], 0)}</small></td><td class="num">{pc(vb + va, 0)}</td></tr>''')
    return "\n".join(out)

def regioes():
    regs = [r for r in R["regioes"] if r["regiao"] != "EX"]
    m = max(max(r["dl"], r["df"]) for r in regs)
    out = []
    for r in sorted(regs, key=lambda r: -r["dmargem"]):
        out.append(f'''<div class="par"><div class="par-nome"><b>{NOMES_REGIAO[r["regiao"]]}</b><small>{pc(r["fatia1"])} → {pc(r["fatia2"])} para Lula</small></div>
<div class="par-barras"><div class="b pt" style="width:{100*r["dl"]/m:.1f}%"><span>{sg(r["dl"])}</span></div><div class="b pl" style="width:{max(100*r["df"]/m, .4):.1f}%"><span>{sg(r["df"])}</span></div></div>
<div class="par-saldo num">{sg(r["dmargem"])}</div></div>''')
    return "\n".join(out)

def estados():
    out = []
    for r in sorted([r for r in R["estados"] if r["uf"] != "zz"], key=lambda r: -r["dmargem"]):
        dab = r["abs2"] - r["abs1"]
        out.append(f'''<tr><th scope="row">{NOMES_UF[r["uf"]]}</th><td class="num">{pc(r["fatia1"])}</td><td class="num">{pc(r["fatia2"])}</td><td class="num pt-t">{pp(r["fatia2"]-r["fatia1"])}</td>
<td class="num">{sg(r["dl"])}</td><td class="num">{sg(r["df"])}</td><td class="num forte">{sg(r["dmargem"])}</td><td class="num">{pc(r["abs1"])}</td><td class="num">{pc(r["abs2"])}</td><td class="num {'alta' if dab > 0.003 else ''}">{pp(dab)}</td></tr>''')
    return "\n".join(out)

def porte():
    out = []
    for r in R["por_porte"]:
        d = r["fatia2"] - r["fatia1"]
        out.append(f'''<div class="porte"><span class="porte-nome">{r["porte"]}<small>{mi(r["eleitores"], 1)} eleitores</small></span><span class="porte-barra"><i style="width:{d/0.04*100:.1f}%"></i></span><span class="num pt-t">{pp(d)}</span></div>''')
    return "\n".join(out)

def cidades(lista):
    def dab(x): return ("+" if x >= 0 else "−") + f"{abs(x):.1f}".replace(".", ",") + " p.p."
    out = []
    for r in lista:
        out.append(f'<tr><th scope="row">{escape(nome_municipio(r["nome"]))} <small>{r["uf"].upper()}</small></th>'
                   f'<td class="num">{pc(r["fat1"])}</td><td class="num">{pc(r["fat2"])}</td>'
                   f'<td class="num forte">{sg(r["dmargem"])}</td><td class="num">{dab(r["dabs_pp"])}</td></tr>')
    return "\n".join(out)

lado = {r["lado1"]: r for r in R["por_lado"]}
lv, fv = lado["Lula venceu no 1º"], lado["Flávio venceu no 1º"]
norte = {r["uf"]: r for r in R["estados"]}
quedas = [u for u in ("ac", "ap", "rr", "ma", "am", "to") if norte[u]["df"] < 0]
reg = {r["regiao"]: r for r in R["regioes"]}
total_margem = sum(r["dmargem"] for r in R["regioes"])
se_ne = (reg["SE"]["dmargem"] + reg["NE"]["dmargem"]) / total_margem
v = R["viradas"]; c = R["corr"]

html = (aqui / "modelo.html").read_text()
for k, val in {
    "{{L1}}": mi(l1), "{{F1}}": mi(f1), "{{L2}}": mi(l2), "{{F2}}": mi(f2), "{{DEF1}}": mi(f1 - l1), "{{VANT2}}": mi(l2 - f2),
    "{{PCT2}}": pc(l2 / (l2 + f2), 2), "{{PCT1}}": pc(l1 / (l1 + f1), 2), "{{SWING}}": mi((l2 - f2) - (l1 - f1)),
    "{{DL}}": mi(dl), "{{DF}}": mi(df), "{{TERC}}": mi(terc), "{{DBN}}": mi(dbn), "{{DCOMP}}": mi(dcomp), "{{POOL}}": mi(pool),
    "{{PARTE_L}}": pc(dl / pool), "{{PRECISA}}": pc(precisa), "{{BARRA_POOL}}": barra_pool(),
    "{{ABS1}}": pc(abs1, 2), "{{ABS2}}": pc(abs2, 2), "{{BN1}}": mi(n["bn1"]), "{{BN2}}": mi(n["bn2"]),
    "{{TRANSF}}": linhas_transf(), "{{REGIOES}}": regioes(), "{{ESTADOS}}": estados(), "{{PORTE}}": porte(),
    "{{LV_DABS}}": pp(lv["abs2"] - lv["abs1"]), "{{FV_DABS}}": pp(fv["abs2"] - fv["abs1"]),
    "{{FV_DL}}": mi(fv["dl"]), "{{FV_DF}}": mi(fv["df"]), "{{LV_DL}}": mi(lv["dl"]), "{{LV_DF}}": mi(lv["df"]),
    "{{QUEDAS}}": ", ".join(NOMES_UF[u] for u in quedas), "{{SE_NE}}": pc(se_ne, 0), "{{SP_M}}": mi(norte["sp"]["dmargem"]),
    "{{VIR_L}}": num(v["para_lula"]), "{{VIR_LE}}": mi(v["eleitores_para_lula"], 1), "{{VIR_F}}": num(v["para_flavio"]),
    "{{CID_GANHO}}": cidades(R["top_margem_lula"][:10]), "{{CID_VIRADAS}}": cidades(R["top_viradas_lula"][:10]),
    "{{R_RENAN}}": f'{c["dfat_vs_renan"]:.2f}'.replace(".", ","), "{{R_TERC}}": f'{c["dfat_vs_terc"]:.2f}'.replace(".", ","),
    "{{R_ABS}}": f'{c["dfat_vs_dabs"]:.2f}'.replace(".", ","),
}.items():
    html = html.replace(k, val)
assert "{{" not in html, html[html.index("{{"):html.index("{{") + 40]
(aqui.parent / "virada-lula-2026.html").write_text(html)
print("ok", len(html))
