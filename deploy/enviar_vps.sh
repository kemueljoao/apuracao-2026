#!/usr/bin/env bash
# Roda no Mac: envia código, base processada e site para a VPS. Não envia dados brutos nem o .env.
# Uso: deploy/enviar_vps.sh apuracao@IP_DA_VPS
set -euo pipefail
DESTINO="${1:?uso: deploy/enviar_vps.sh apuracao@IP_DA_VPS}"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
rsync -az --delete \
  --exclude '.venv/' --exclude 'data/raw/' --exclude 'data/archive/' --exclude 'site/data/' \
  --exclude 'demo/' --exclude 'demo_artefato/' --exclude 'logs/' --exclude '.claude/' \
  --exclude '.env' --exclude '__pycache__/' --exclude '.DS_Store' \
  ./ "$DESTINO:/srv/apuracao/"
# só os arquivos fixos de site/data (o resto é gerado na própria VPS)
ssh "$DESTINO" 'mkdir -p /srv/apuracao/site/data'
rsync -az site/data/backtest_2022.json site/data/backtest_2018.json "$DESTINO:/srv/apuracao/site/data/"
echo "enviado. Na VPS, como root: bash /srv/apuracao/deploy/instalar_servico.sh"
