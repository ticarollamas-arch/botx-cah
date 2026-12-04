"""Integração OPCIONAL com a sua API de login própria.
Fica desligada até você preencher AUTH_API_URL no .env. Contrato esperado (ajuste se a sua API for diferente):
  GET {AUTH_API_URL}   com header  Authorization: Bearer {AUTH_TOKEN}
  → HTTP 2xx = token/sessão válidos; qualquer outra resposta = bloqueia o robô.
Veja docs/INTEGRACAO_LOGIN.md."""
import os
import urllib.error
import urllib.request


def validar():
    url = os.environ.get("AUTH_API_URL", "").strip()
    if not url:
        return True, "API de login própria não configurada (opcional)"
    token = os.environ.get("AUTH_TOKEN", "").strip()
    if not token:
        return False, "AUTH_API_URL definida mas AUTH_TOKEN vazio"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            ok = 200 <= r.status < 300
            return ok, f"API de login respondeu {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"API de login recusou ({e.code})"
    except Exception as e:  # rede, DNS, SSL
        return False, f"API de login inacessível: {e}"
