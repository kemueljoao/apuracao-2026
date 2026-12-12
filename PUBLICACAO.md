# Publicação: VPS em São Paulo + Cloudflare R2 + Mac de reserva

```mermaid
flowchart LR
  TSE[(API do TSE)] --> VPS[VPS São Paulo<br/>coletor + modelo<br/>modo principal]
  TSE --> MAC[Mac<br/>mesmo código<br/>modo reserva]
  VPS -->|envia JSON a cada ciclo| R2[(Cloudflare R2<br/>bucket do site)]
  MAC -.->|só se a VPS ficar 60 s calada| R2
  R2 --> CF[Cloudflare<br/>cache 5 s + HTTPS + cabeçalhos]
  CF --> P((Público))
```

- O público só fala com a Cloudflare. A VPS e o Mac **não recebem conexões**: só enviam arquivos.
- Se a VPS cair, o site continua no ar com os últimos números e o aviso "Dados atrasados". O Mac
  assume sozinho em ~60 s e devolve a publicação quando a VPS voltar (testado de ponta a ponta).
- Custo esperado: plano gratuito da Cloudflare e do R2 + algumas horas de VPS.

Ordem sugerida: **1. Cloudflare** e **2. VPS** até o dia 23; **3. ensaio geral** no dia 24.

---

## 1. Cloudflare (painel web)

### 1.1 Domínio

O R2 só publica em um domínio que esteja **na sua conta Cloudflare**. Escolha um:

- **Domínio novo dedicado** (mais simples e sem risco para o resto da empresa): `.com` pela própria
  Cloudflare (Domain Registration, ativo na hora) ou `.com.br` pelo registro.br, apontando os servidores
  DNS para os que a Cloudflare indicar ao adicionar o domínio.
- **Subdomínio de um domínio que já está na Cloudflare**: por exemplo, `apuracao.suaempresa.com.br`.

> Evite mover o DNS do domínio da empresa só para isso: e-mail e outros serviços dependem dele.

### 1.2 Bucket

1. **R2 Object Storage** → ativar o R2 (o plano gratuito pede um cartão, mas não cobra nesse volume).
2. **Create bucket** → nome `apuracao2026`, localização automática.
3. No bucket: **Settings → Custom Domains → Add** → `apuracao.seudominio.com.br`. Espere o status
   ficar *Active*.
4. Deixe o **Public Development URL (r2.dev)** desligado.

### 1.3 Chave de acesso (só para escrever neste bucket)

**R2 → Manage API tokens → Create API token**:

- Permissão: **Object Read & Write**
- Buckets: **apenas** `apuracao2026`
- Validade (TTL): até 30/11/2026

Guarde o **Access Key ID**, o **Secret Access Key** e o **Account ID** (aparece na página do R2 e no
endpoint `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`). O segredo aparece uma única vez. Não cole
esses valores em chats ou e-mails: eles vão só nos arquivos `.env` (passo 2.4 e 3.1).

### 1.4 Regras do domínio

Em **Rules** (ou nos menus Caching / SSL dentro do domínio):

| Onde | Nome | Quando (expressão) | O quê |
|---|---|---|---|
| Rules → URL Rewrite Rules | Página inicial | `http.request.uri.path eq "/"` | Rewrite path, estático: `/index.html` |
| Caching → Cache Rules | Dados ao vivo | `starts_with(http.request.uri.path, "/data/")` | Eligible for cache · Edge TTL: *use cache-control header if present* · Browser TTL: *respect origin* |
| Caching → Cache Rules | Páginas | `http.request.uri.path in {"/" "/index.html" "/analise.html" "/mapa.html"}` | Eligible for cache · Edge TTL: *use cache-control header if present* |
| Rules → Response Header Transform Rules | Segurança | todas as requisições | *Set static*, os cinco cabeçalhos abaixo |

Cabeçalhos da regra **Segurança**:

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; object-src 'none'; frame-ancestors 'none'
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=()
Cross-Origin-Opener-Policy: same-origin
```

Também no domínio:

- **SSL/TLS → Edge Certificates**: *Always Use HTTPS* ligado; *Minimum TLS* 1.2.
- **Caching → Tiered Cache**: *Smart Tiered Caching* ligado (menos leituras no bucket).

O código já grava em cada arquivo o tipo e o tempo de cache certos: 5 s para os dados, 60 s para as
páginas e scripts (`index.html`, `analise.html`, `mapa.html`, `style.css`, `js/*.js`), 1 dia para as malhas
do mapa (`geo/`, que não mudam) e 5 min para os arquivos urna a urna. As malhas já estão em `site/geo/`;
para refazê-las a partir da API do IBGE, baixe os arquivos listados em `eleicao/prep/malhas.py` para
`data/raw/ibge/` e rode `python -I eleicao/prep/malhas.py data/raw/ibge site/geo`. Todos os arquivos de `site/` são enviados automaticamente: não há lista para manter.

---

## 2. VPS em São Paulo

### 2.1 Criar a máquina

- Região **São Paulo** (Vultr, Linode/Akamai ou Google Cloud `southamerica-east1`), **Ubuntu 24.04**,
  **2 vCPU e 4 GB** (o modelo usa ~0,8 GB), cobrança por hora.
- Adicione a chave SSH do Mac. Se não tiver uma:

```bash
ssh-keygen -t ed25519
```

  A chave pública fica em `~/.ssh/id_ed25519.pub`; cole o conteúdo dela no painel do provedor.

### 2.2 Preparar (usuário sem privilégios, firewall só com SSH, SSH só com chave)

Do Mac, na pasta do projeto, troque `IP` pelo endereço da VPS:

```bash
scp deploy/preparar_vps.sh root@IP:
```

```bash
ssh root@IP bash preparar_vps.sh
```

### 2.3 Enviar o projeto e instalar o serviço

```bash
deploy/enviar_vps.sh apuracao@IP
```

```bash
ssh root@IP bash /srv/apuracao/deploy/instalar_servico.sh
```

O segundo comando cria o ambiente Python, roda os testes e registra o serviço **sem ligá-lo**.

### 2.4 Credenciais na VPS

```bash
ssh root@IP
```

Dentro da VPS:

```bash
sudo -u apuracao cp /srv/apuracao/.env.exemplo /srv/apuracao/.env
sudo -u apuracao nano /srv/apuracao/.env
chmod 600 /srv/apuracao/.env
```

Preencha as 4 variáveis do R2 e o `TSE_USER_AGENT` com um e-mail de contato. Depois teste:

```bash
cd /srv/apuracao && sudo -u apuracao .venv/bin/python -m eleicao.nuvem testar
```

E publique o estado "aguardando a apuração":

```bash
cd /srv/apuracao && sudo -u apuracao .venv/bin/python -m eleicao.run --zerar-historico --uma-vez
```

Abra `https://apuracao.seudominio.com.br`: o site deve aparecer com "Aguardando apuração".

---

## 3. Mac de reserva

### 3.1 Credenciais no Mac

Na pasta do projeto:

```bash
cp .env.exemplo .env && chmod 600 .env && open -e .env
```

Use as mesmas 4 variáveis do R2. Depois:

```bash
.venv/bin/python -m eleicao.nuvem testar
```

### 3.2 No dia, deixe rodando (na tomada, sem fechar a tampa)

```bash
caffeinate -i .venv/bin/python -m eleicao.run --modo reserva
```

O log mostra `RESERVA em espera` enquanto a VPS publica e `RESERVA ASSUMIU` se ela parar.

---

## 4. Ensaio geral (dia 24)

Na VPS, como `apuracao`, reproduza a noite de 2022 em velocidade 30× publicando no domínio real (o
site mostra a faixa "Ensaio técnico"):

```bash
ssh apuracao@IP
cd /srv/apuracao
.venv/bin/python -m eleicao.replay.mock_tse --velocidade 30 &
.venv/bin/python -m eleicao.run --eleicao backtest2022 --tse-base http://127.0.0.1:8765/oficial --ensaio --zerar-historico --intervalo 5
```

Ao mesmo tempo, no Mac, ligue a reserva com o próprio simulador:

```bash
.venv/bin/python -m eleicao.replay.mock_tse --velocidade 30 &
```

```bash
.venv/bin/python -m eleicao.run --eleicao backtest2022 --tse-base http://127.0.0.1:8765/oficial --ensaio --modo reserva --intervalo 5
```

O que conferir:

1. O site atualiza sozinho pelo domínio, no celular e no computador.
2. Pare o processo da VPS (Ctrl+C): em ~60 s o log do Mac mostra `RESERVA ASSUMIU` e o site continua
   atualizando. Ligue a VPS de novo: o Mac volta para `em espera`.
3. `python -m eleicao.nuvem status` mostra quem está publicando.

Ao terminar, pare tudo (Ctrl+C e `pkill -f mock_tse`) e devolva o site ao estado de 2026:

```bash
.venv/bin/python -m eleicao.run --zerar-historico --uma-vez
```

---

## 5. Dia 25/10

| Hora | Onde | O quê |
|---|---|---|
| 15h30 | Mac | `.venv/bin/python -m eleicao.nuvem status` e abrir o site |
| 16h00 | VPS | `ssh root@IP systemctl enable --now apuracao` (liga e religa sozinho se a VPS reiniciar) |
| 16h00 | Mac | `ssh root@IP journalctl -u apuracao -f` para acompanhar o log |
| 16h05 | Mac | `caffeinate -i .venv/bin/python -m eleicao.run --modo reserva` |
| 17h00 → fim | — | acompanhar o site e o log; nada a fazer se tudo estiver verde |

Depois:

- **26/10 em diante**, no Mac: `.venv/bin/python -m eleicao.secoes --ano 2026` até o TSE publicar os
  boletins do 2º turno; em seguida `.venv/bin/python -m eleicao.nuvem enviar` para subir a seção
  "Urna por urna".
- Desligar: `ssh root@IP systemctl disable --now apuracao` e apagar a VPS. O bucket pode ficar como
  arquivo do site.

## Se algo der errado

| Sintoma | O que fazer |
|---|---|
| Site com "Dados atrasados" e o Mac não assumiu | No Mac, pare a reserva e rode `--modo principal` |
| VPS fora do ar de vez | Mac em `--modo principal` até o fim da noite |
| `nuvem testar` falha | Confira as 4 variáveis do `.env` e se o token é *Object Read & Write* no bucket certo |
| Site sem cache ou lento | Confira a regra *Dados ao vivo* e o *Smart Tiered Caching* |
