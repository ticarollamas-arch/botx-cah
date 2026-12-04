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
# .env antigo sem as linhas da Groq? acrescenta sem apagar nada
grep -q "GROQ_API_KEY" .env || { echo "" >> .env; sed -n '/IA Groq/,$p' .env.example >> .env; }
mkdir -p dados
# chave da Groq: pede só se ainda estiver vazia (não aparece na tela)
if ! grep -q "^GROQ_API_KEY=gsk_" .env; then
  read -r -s -p "Cole sua chave da Groq (gsk_...) ou Enter para pular: " K; echo
  if [ -n "$K" ]; then
    GROQ_K="$K" python - <<'PY'
import os, re
p = ".env"; s = open(p, encoding="utf-8").read()
s = re.sub(r"(?m)^GROQ_API_KEY=.*$", "GROQ_API_KEY=" + os.environ["GROQ_K"].strip(), s)
open(p, "w", encoding="utf-8").write(s)
PY
    echo "Chave salva no .env"
  fi
fi
echo ""
echo "Instalado! Para a VOZ funcionar, instale também o app 'Termux:API' (F-Droid)."
echo ""
echo "Para iniciar:  python main.py"
echo "(ele vai pedir o e-mail e a senha da IQ Option)"
