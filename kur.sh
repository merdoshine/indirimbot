#!/usr/bin/env bash
# Sunucuda BIR KEZ calistirilir (SSH terminalinde): bash kur.sh
# - deploy kullanicisi ve /opt/indirimbot klasoru olusturur
# - .env dosyasini senden sorarak yazar
# - GitHub'a yapistirman icin deploy SSH anahtarini ekrana basar
set -euo pipefail

APP_DIR=/opt/indirimbot
DEPLOY_USER=deploy

if [ "$(id -u)" -ne 0 ]; then
  echo "Bu scripti 'sudo bash kur.sh' diye calistir."
  exit 1
fi

echo "==> Docker kontrol ediliyor"
if ! command -v docker >/dev/null 2>&1; then
  apt-get update
  apt-get install -y docker.io
fi
if ! docker compose version >/dev/null 2>&1; then
  apt-get update
  apt-get install -y docker-compose-v2
fi
systemctl enable --now docker

echo "==> '$DEPLOY_USER' kullanicisi hazirlaniyor"
if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "$DEPLOY_USER"
fi
usermod -aG docker "$DEPLOY_USER"

mkdir -p "$APP_DIR/data"
chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"
# konteyner icindeki 'bot' kullanicisi (uid 1000) data klasorune yazabilsin
chown 1000:1000 "$APP_DIR/data"

echo "==> Bot ayarlari (.env)"
if [ ! -f "$APP_DIR/.env" ]; then
  read -r -p "Telegram BOT_TOKEN: " BOT_TOKEN
  read -r -p "Senin chat ID'n (bos birakirsan herkes kullanabilir): " CHAT_ID
  {
    echo "BOT_TOKEN=$BOT_TOKEN"
    [ -n "$CHAT_ID" ] && echo "ALLOWED_CHAT_ID=$CHAT_ID"
    echo "CACHE_SECONDS=900"
  } > "$APP_DIR/.env"
  chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"
  chmod 600 "$APP_DIR/.env"
else
  echo ".env zaten var, dokunmadim."
fi

echo "==> Deploy SSH anahtari uretiliyor"
SSH_DIR="/home/$DEPLOY_USER/.ssh"
mkdir -p "$SSH_DIR"
KEY_TMP=$(mktemp -d)
ssh-keygen -t ed25519 -N "" -C "github-actions-deploy" -f "$KEY_TMP/key" >/dev/null
cat "$KEY_TMP/key.pub" >> "$SSH_DIR/authorized_keys"
chown -R "$DEPLOY_USER:$DEPLOY_USER" "$SSH_DIR"
chmod 700 "$SSH_DIR"
chmod 600 "$SSH_DIR/authorized_keys"

echo
echo "=============================================================="
echo " GitHub'da Secrets'a SSH_KEY olarak YAPISTIRACAGIN ozel anahtar"
echo " (-----BEGIN satirindan -----END satirina kadar hepsini kopyala):"
echo "=============================================================="
cat "$KEY_TMP/key"
echo "=============================================================="
echo
shred -u "$KEY_TMP/key" "$KEY_TMP/key.pub" 2>/dev/null || rm -f "$KEY_TMP/key" "$KEY_TMP/key.pub"
rmdir "$KEY_TMP" 2>/dev/null || true

echo "Sunucu IP'si (SSH_HOST icin):"
curl -s -4 https://ifconfig.me || echo "(IP'yi Google Cloud Console'dan bak)"
echo
echo "Kullanici (SSH_USER icin): $DEPLOY_USER"
echo
echo "Hazir. Simdi GitHub'a Secrets'i gir ve repo'ya push et."
