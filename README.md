# Apuração 2026 · 2º turno presidencial ao vivo

Site independente que acompanhou ao vivo a apuração do 2º turno presidencial de 2026 (Lula × Flávio
Bolsonaro) a partir da API pública do TSE. Ele mostrava o placar oficial, comparava cada município com as
**mesmas urnas** em quatro eleições (1º turno 2026, 2º turno 2022, 1º turno 2022 e 2º turno 2018) e
projetava o resultado final com um modelo estatístico atualizado a cada leva de urnas.

**Site com o resultado final:** https://kemueljoao.github.io/apuracao-2026/ · **Relatório da virada:** https://kemueljoao.github.io/apuracao-2026/relatorios/virada-lula-2026.html

![Página inicial com o resultado final](docs/img/apuracao.png)

## O resultado da noite (25/10/2026)

| Momento | Seções apuradas | Placar oficial (Lula) | Projeção (Lula) e faixa de 95% |
|---|---|---|---|
| 19h05 | 1,1% | 50,4% | **51,8%** (49,6%–54,0%) |
| 19h42 | 10,9% | 50,4% | 51,8% (51,1%–52,4%) |
| 20h07 | 25,8% | 49,6% (Flávio à frente) | 51,7% (51,3%–52,2%) |
| 20h30 | 51,3% | 50,2% | 51,9% (51,6%–52,2%) |
| Final | 100% | **51,79%** | — |

- Com 1,1% das seções, a projeção marcou 51,76% para Lula. O resultado final foi 51,79%.
- A chance de vitória de Lula passou de 95% com 1,5% das seções (19h06).
- O placar oficial chegou a mostrar Flávio na frente e só deixou Lula na frente de vez com 49% apurado
  (20h28), quase uma hora e meia depois.
- A faixa de 95% da projeção conteve o resultado final em todos os momentos da tabela.

Depois da apuração, o [relatório da virada](https://kemueljoao.github.io/apuracao-2026/relatorios/virada-lula-2026.html) ([código-fonte](relatorios/virada-lula-2026.html)) explica a
virada com os dados finais: dos 14,1 milhões de votos válidos que entraram no 2º turno (eleitores de outros
candidatos, menos brancos e nulos e mais comparecimento), 73,6% foram para o candidato que terminou o 1º
turno atrás. As contas estão em `relatorios/analise/`.

| Projeções e Análises | Mapa Eleitoral |
|---|---|
| ![Projeção ao longo da noite](docs/img/projecoes.png) | ![Mapa dos municípios de São Paulo](docs/img/mapa-sp.png) |

## Ver o site com o resultado final

O site está publicado em https://kemueljoao.github.io/apuracao-2026/. O GitHub Pages o atualiza sozinho
(`.github/workflows/pages.yml`) sempre que algo em `site/` muda na `main`.

Para rodar no seu computador: o repositório já traz os arquivos do resultado final em `site/data/`. Basta
servir a pasta:

```bash
python3 -m http.server 8000 --directory site
```

e abrir http://localhost:8000. O mapa traz os contornos de todos os 5.570 municípios (`site/geo/`).

## O que o TSE permite, e como o sistema usa cada coisa

| Dado | Quando sai | Granularidade | Uso aqui |
|---|---|---|---|
| Arquivos de resultado (`…-ab.json`, `…-u.json`) | ao vivo, a cada poucos segundos | **município** (seções totalizadas, eleitorado apurado, votos) | projeção e comparação ao vivo |
| Boletins de urna (`arquivo-urna`) | em lote por UF, horas depois (1º turno 2026: AC 21h, SP 23h, BA 0h50, MG/RJ meio-dia seguinte) | seção | — |
| BWEB (Dados Abertos, CSV por UF) | ~1 dia depois | **seção (urna)** | comparação urna a urna exata |

**Limitação importante:** durante a apuração, o TSE informa "37% das seções de Campinas", mas não
**quais** seções. Por isso a comparação ao vivo é:

- **exata** para municípios 100% apurados: compara o total do município inteiro nas duas eleições (não é
  uma correspondência seção a seção, que pode mudar de uma eleição para outra);
- **estimada** nos parciais, com a incerteza calculada de forma correta (veja o modelo);
- **urna a urna, exata**, assim que os boletins por seção são publicados (`python -m eleicao.secoes`).

## Arquitetura

```mermaid
flowchart LR
  TSE[(API pública do TSE)] -->|28 arquivos de UF a cada 10 s + só os municípios que mudaram| C[Coletor assíncrono]
  C -->|validação + arquivo bruto gz| M[Modelo hierárquico + Monte Carlo ~0,7 s]
  H[(Base histórica por seção<br/>2018 · 2022 · 2026)] --> M
  M --> P[Publicador: JSON estáticos, escrita atômica]
  P --> O[Origem: Caddy]
  O --> CDN[CDN Cloudflare<br/>cache 5 s]
  CDN --> U((Leitores))
```

- **Leve para o TSE:** ~30 requisições condicionais (ETag) por ciclo + um arquivo por município que mudou.
  Nunca usa "cache busting" contra a CDN do TSE.
- **Aguenta o pico:** o site é 100% estático (HTML, JS, JSON). Ninguém acessa servidor com lógica; a CDN
  serve tudo. 1 milhão de leitores = 1 requisição à origem a cada 5 s por POP.
- **Seguro:** sem formulários, sem banco exposto, sem cookies; o coletor só faz conexões de saída.
  CSP restritiva, HSTS, `nosniff`, somente GET/HEAD (`deploy/Caddyfile`). Todo texto entra na página por
  `textContent` (sem `innerHTML`). Cada resposta do TSE é validada (votos > comparecimento, apurado >
  total, contagem que diminui) e arquivada para auditoria. A soma dos municípios é conferida com o total
  nacional do TSE a cada ciclo.
- **Não para:** o laço principal nunca morre por erro; novas tentativas com backoff; o site mostra
  "Dados atrasados" se a última leitura passar de 90 s.

## O modelo estatístico

Para cada município, resultado final = votos já apurados + votos que faltam. O que falta é previsto por
dois componentes, ambos como **desvio em relação ao 1º turno de 2026 nas mesmas urnas**:

1. **Fatia** (logit de Lula entre Lula e Flávio) e **comparecimento** (log de votos válidos por eleitor).
2. **Hierarquia geográfica bayesiana** município → UF → região → país, estimada ao vivo com os municípios
   já apurados. Covariáveis: fatia de cada candidato de 3ª via no 1º turno (Cury, Renan Santos, Caiado,
   outros), interação com a força do PT, desvio do 2º turno de 2022 e tamanho da cidade. O exterior tem
   efeito próprio e não contamina a estimativa nacional.
3. **Municípios parciais:** não sabemos quais seções chegaram. A ordem de chegada das mesmas seções no
   **1º turno de 2026** prevê quais são (e qual o perfil delas), e a incerteza restante segue um modelo de
   amostragem por conglomerados (zonas eleitorais chegam em blocos), calibrado na apuração real de 2022.
   O condicionamento gaussiano entre "parte apurada" e "parte que falta" é exato.
4. **Monte Carlo** (4 mil simulações, t multivariada) com erros sistemáticos nacional e por UF, maiores
   no começo da noite. A chance de vitória é a fração das simulações em que cada um termina na frente.

### Validação (backtest)

A apuração real do 2º turno de 2022 foi reproduzida urna a urna, na ordem em que cada boletim chegou ao
TSE (`DT_BU_RECEBIDO`; o replay bate com o histórico oficial de totalização em ~0,2 p.p.). O modelo só
vê o que estava publicado em cada instante. 2018 é um teste de robustez (outra eleição, com a ordem de 2022).

| | 2022 (ordem real) | 2018 (robustez) |
|---|---|---|
| Erro médio da projeção de Lula/Haddad | **0,18 p.p.** | **0,21 p.p.** |
| Erro médio com 5–20% das urnas | 0,07 p.p. | 0,11 p.p. |
| Intervalo de 95% nacional cobriu o resultado | 100% dos instantes | 100% |
| Intervalo de 80% por UF cobriu o resultado | 94% | 82% |
| Vencedor com ≥95% de chance a partir de | **8% das urnas** | 0,2% |
| Placar oficial mostrou o vencedor na frente de vez com | ~67% das urnas | — |

Em 2022, com 8% das urnas (17h30), o placar mostrava Bolsonaro com 52,4% e o modelo dava Lula com
50,7% (o resultado foi 50,9%). Os intervalos são levemente conservadores, por escolha.

Abaixo de 1% das seções (exterior e poucas cidades pequenas), o site não exibe projeção.

## Como rodar do zero

Requisitos: Python 3.9+, ~10 GB livres (dados brutos do TSE). Os dados processados
(`data/proc/`, 62 MB) não vão para o repositório: os comandos abaixo baixam e recriam tudo.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m eleicao.prep.download --ordem-2026 --backtest   # ~11 GB, lista lida do Portal de Dados Abertos
.venv/bin/python -m eleicao.prep.build             # base por seção e município (~1,5 min)
.venv/bin/python -m eleicao.prep.ordem_1t 2026     # ordem de chegada das seções no 1º turno de 2026 (~1 min)
.venv/bin/python -m eleicao.prep.ordem_1t 2022     # idem 2022 (para calibrar e validar)
.venv/bin/python -m eleicao.prep.calibra_ordem     # calibração do viés de ordem de chegada (2022)
.venv/bin/python -m unittest discover -s tests -t .
.venv/bin/python -m eleicao.backtest 2022 --json site
```

### Ensaio completo (antes do dia)

```bash
.venv/bin/python -m eleicao.replay.mock_tse --velocidade 20
```

Em outro terminal:

```bash
.venv/bin/python -m eleicao.run --eleicao backtest2022 --tse-base http://127.0.0.1:8765/oficial --intervalo 5
```

E para ver o site:

```bash
.venv/bin/python -m http.server 8000 --directory site
```

O servidor simulado imita a API do TSE e reproduz a noite de 2022 em velocidade acelerada; o coletor,
o modelo e o site são exatamente os do dia. `python -m eleicao.demo --minuto 40` gera uma cópia
estática do site em um instante fixo da noite de 2022.

## Como foi operado no dia 25/10

| Quando | O quê |
|---|---|
| 24/10 | testes e ensaio geral publicando no domínio real (veja [PUBLICACAO.md](PUBLICACAO.md)) |
| 25/10, 16h | VPS: `systemctl enable --now apuracao`; Mac: `caffeinate -i .venv/bin/python -m eleicao.run --modo reserva` |
| 17h–21h | acompanhar o log e `site/data/status.json`; o site mostra "Dados atrasados" sozinho se algo travar |
| madrugada | o modelo continua até 100% das seções |
| 26/10 em diante | `python -m eleicao.secoes --ano 2026` até o TSE publicar o BWEB do 2º turno: a seção "Urna por urna" se preenche |

Variáveis (arquivo `.env`, modelo em `.env.exemplo`): credenciais do R2, `TSE_USER_AGENT` (identifique-se
com um contato), `POLL_AB_SECONDS` (padrão 10), `MODEL_DRAWS` (padrão 4000).

### Publicação

VPS em São Paulo (coletor + modelo, modo principal) enviando os JSON para o **Cloudflare R2**; a
Cloudflare serve o site com cache de 5 s; o Mac roda o mesmo código em **modo reserva** e assume
sozinho se a VPS ficar 60 s sem publicar. Passo a passo completo, com o ensaio geral e o plano do
dia: **[PUBLICACAO.md](PUBLICACAO.md)**.

## O site: três páginas

| | Apuração e Comparações (`index.html`) | Projeções e Análises (`analise.html`) |
|---|---|---|
| Foco | resultado oficial do TSE e comparação histórica | o que os votos apurados indicam para o final |
| Topo | placar oficial: votos, %, diferença em votos e p.p., seções, comparecimento, brancos, nulos | projeção final com faixas de 80% e 95%, votos finais, chance, vantagem projetada, votos que faltam |
| Destaque | comparação nas mesmas urnas com 1º turno 2026, 2º turno 2022, 1º turno 2022 e 2º turno 2018 (exata, estimada ou indisponível; no 1º turno, também % de todos os válidos) | evolução placar × projeção, com a explicação de por que os líderes podem diferir |
| Território | Brasil → região → estado → município → zona → seção; mapa colorido pela variação histórica | projeções por Brasil, região, estado e município (mesmas simulações) |
| Outros | municípios (busca, ordem por votos apurados, percentual apurado, variação ou nome; filtro 100%, parcial, 0% ou sem informação), urna por urna | votos restantes (condição aritmética × estimativa), destaques com tipo, padrões estimados de transferência, metodologia e backtest |

**Mapa Eleitoral (`mapa.html`)**: estados e municípios desenhados com as malhas do IBGE e coloridos só com
dados oficiais já totalizados (placar parcial, variação sobre o cenário ou progresso da apuração). Ao lado,
o **ranking da apuração** do Brasil, de uma região ou de um estado, em dois modos: *percentual apurado*
(maior % de seções, depois mais votos, depois nome) e *votos apurados* (mais votos, depois maior %, depois
nome), com filtros por estágio (concluídos, em andamento, não iniciados e sem informação, que não é 0%).
Clicar num município do ranking abre a malha do estado, aproxima o mapa, destaca o contorno e mostra o
resultado, sem trocar o filtro do ranking nem o modo do mapa. No celular, o painel vira uma gaveta inferior.
As ordens são calculadas no servidor a cada ciclo (`eleicao/ranking.py`, testado em `tests/test_ranking.py`)
e publicadas em `data/ranking_municipios.json` e nos arquivos por estado; o navegador só filtra.

As três páginas leem os mesmos arquivos de `data/` e se atualizam a cada 10 s. Os filtros (região,
estado, município, zona, seção e cenário) ficam na URL (`?reg=NE&uf=pe&mun=25313&cen=26T1`) e viajam
entre as páginas.

## Estrutura

```
eleicao/
  config.py            endpoints, códigos de eleição (2026: 6258/pleito 3221), cenários
  prep/                download, base por seção, ordem de chegada, calibração, malhas do mapa (malhas.py)
  live/coletor.py      coletor assíncrono da API do TSE
  model/base.py        base municipal alinhada + ordem de chegada do 1º turno
  model/projecao.py    modelo hierárquico + Monte Carlo
  model/comparacao.py  "mesmas urnas", destaques, transferências de voto
  publicar.py          JSON do site (escrita atômica)
  ranking.py           estágio da apuração e ordens do ranking (só votos oficiais)
  nuvem.py             envio ao Cloudflare R2 e failover principal/reserva
  run.py               orquestrador do dia
  secoes.py            análise urna a urna (BWEB)
  replay/              replay da apuração real e TSE simulado
  backtest.py          validação
site/                  o site estático, em três páginas que compartilham dados, estilo e atualização
  index.html           Apuração e Comparações: placar oficial, comparação histórica, Brasil → seção
  analise.html         Projeções e Análises: projeção, votos restantes, territórios, destaques, método
  mapa.html            Mapa Eleitoral: mapa por estado e município e ranking da apuração
  js/comum.js          dados, estado, filtros na URL, formatação, cabeçalho, ciclo de 10 s
  js/apuracao.js       página inicial
  js/analise.js        página de análises
  js/mapa.js           página do mapa (SVG, zoom, ranking)
  geo/                 contornos dos estados e municípios (IBGE, gerados por eleicao/prep/malhas.py)
  style.css            estilos compartilhados (claro e escuro)
  data/                JSON gerados pelo backend (resumo, status, histórico, municípios, ranking, urnas)
deploy/                scripts da VPS, serviço systemd (e um Caddyfile, se preferir servir sem R2)
tests/                 testes
```

## Limites conhecidos

- Ao vivo, municípios parciais têm comparação estimada (o TSE não publica quais seções chegaram).
- A calibração usa duas eleições (2018 e 2022). Uma noite com padrão de chegada muito diferente aumenta
  o erro; os intervalos foram deixados levemente conservadores por isso.
- A estimativa de "para onde foram os votos do 1º turno" é ecológica (agregada), não uma pesquisa.
- Projeção não é resultado: o resultado oficial é o do TSE.

## Fontes, licença e créditos

- Resultados: arquivos públicos de resultado do TSE (resultados.tse.jus.br) e Portal de Dados Abertos do
  TSE. Malhas municipais: API de malhas do IBGE. Os dados seguem as condições das fontes.
- Projeto independente, sem vínculo com o TSE ou com partidos e candidatos. Projeção não é resultado
  oficial.
- O código está sob a licença MIT (veja [LICENSE](LICENSE)).
- Desenvolvido com o apoio do Claude Code (Anthropic) na programação; os critérios, a validação e a
  análise foram meus.
