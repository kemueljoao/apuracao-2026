#!/usr/bin/env bash
# 2º passo na VPS, como root, depois do envio do Mac:  bash /srv/apuracao/deploy/instalar_servico.sh
# Cria o ambiente Python e registra o serviço (sem iniciar: ele só liga no dia da eleição).
set -euo pipefail
cd /srv/apuracao
mkdir -p data/archive site/data logs
chown -R apuracao:apuracao /srv/apuracao
sudo -u apuracao python3 -m venv .venv
sudo -u apuracao .venv/bin/pip install -q --upgrade pip
sudo -u apuracao .venv/bin/pip install -q -r requirements.txt
install -m 644 deploy/apuracao.service /etc/systemd/system/apuracao.service
systemctl daemon-reload
sudo -u apuracao .venv/bin/python -m unittest discover -s tests -t . 2>&1 | tail -3
echo
echo "Serviço instalado. Falta o .env com as credenciais do R2:"
echo "  sudo -u apuracao cp /srv/apuracao/.env.exemplo /srv/apuracao/.env"
echo "  sudo -u apuracao nano /srv/apuracao/.env && chmod 600 /srv/apuracao/.env"
echo "  cd /srv/apuracao && sudo -u apuracao .venv/bin/python -m eleicao.nuvem testar"
