#!/usr/bin/env bash
# 1º passo na VPS nova (Ubuntu 22.04 ou 24.04), como root:  bash preparar_vps.sh
# Cria um usuário sem privilégios, fecha tudo menos o SSH e exige login por chave.
# A VPS não serve o site (quem serve é a Cloudflare, a partir do R2): nenhuma porta web fica aberta.
set -euo pipefail

apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip rsync ufw unattended-upgrades

id apuracao >/dev/null 2>&1 || adduser --disabled-password --gecos "" apuracao
mkdir -p /srv/apuracao
chown apuracao:apuracao /srv/apuracao

# a mesma chave SSH usada para entrar como root passa a valer para o usuário apuracao (envio do Mac)
install -d -m 700 -o apuracao -g apuracao /home/apuracao/.ssh
install -m 600 -o apuracao -g apuracao /root/.ssh/authorized_keys /home/apuracao/.ssh/authorized_keys

# SSH só com chave (arquivo lido antes dos padrões da imagem da nuvem)
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\n' \
  > /etc/ssh/sshd_config.d/00-apuracao.conf
systemctl reload ssh 2>/dev/null || systemctl reload sshd

ufw allow OpenSSH
ufw --force enable
timedatectl set-ntp true

echo
echo "VPS preparada. No Mac, rode: deploy/enviar_vps.sh apuracao@$(hostname -I | awk '{print $1}')"
