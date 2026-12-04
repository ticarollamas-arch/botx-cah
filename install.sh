#!/data/data/com.termux/files/usr/bin/bash
# Instalação no Termux (também funciona em Linux comum, pulando a parte do pkg)
set -e
echo "== Convites Cah — instalação =="
if command -v pkg >/dev/null 2>&1; then
  pkg update -y
  pkg install -y python git termux-api
fi
pip install --upgrade pip
pip install requests "websocket-client==0.56.0"
pip install "git+https://github.com/lukefeix/iqoptionapi.git"
pip install pytest || echo "(pytest opcional não instalado)"
[ -f .env ] || cp .env.example .env
[ -f config.json ] || cp config.exemplo.json config.json
mkdir -p dados
echo ""
echo "Instalado! Para a VOZ funcionar, instale também o app 'Termux:API' (F-Droid)."
echo ""
echo "Para iniciar:  python main.py"
echo "(ele vai pedir o e-mail e a senha da IQ Option)"
