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
# IA local (Ollama) — opcional, roda no próprio celular
if command -v pkg >/dev/null 2>&1; then
  read -r -p "Instalar a IA local Ollama no celular? (s/n) " R
  if [ "$R" = "s" ]; then
    pkg install -y ollama
    (ollama serve >/dev/null 2>&1 &) ; sleep 3
    ollama pull qwen2.5:0.5b
  fi
fi
[ -f .env ] || cp .env.example .env
# .env antigo sem as linhas da IA local? acrescenta sem apagar nada
grep -q "IA_LOCAL" .env || { echo "" >> .env; sed -n '/IA local (Ollama)/,$p' .env.example >> .env; }
[ -f config.json ] || cp config.exemplo.json config.json
mkdir -p dados
echo ""
echo "Instalado! Para a VOZ funcionar, instale também o app 'Termux:API' (F-Droid)."
echo ""
echo "IA local: deixe 'ollama serve &' rodando antes de iniciar o robô."
echo "Para iniciar:  python main.py"
echo "(ele vai pedir o e-mail e a senha da IQ Option)"
