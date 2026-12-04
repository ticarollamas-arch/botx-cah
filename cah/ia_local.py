"""IA de linguagem LOCAL via Ollama (sem Groq, sem OpenAI, sem API de terceiros).

Papel: só INTERPRETAR e EXPLICAR em português as decisões que as regras já tomaram.
Ela nunca decide entrada, nunca muda indicador e nunca mexe nas regras de risco.
Se o Ollama estiver desligado, o robô continua normalmente sem ela.

Configuração (.env):
  IA_LOCAL=1
  OLLAMA_URL=http://127.0.0.1:11434      (Ollama no próprio celular)
                                          ou http://IP-DO-PC:11434 (Ollama no Kali)
  OLLAMA_MODELO=qwen2.5:0.5b
"""
import json
import os
import urllib.request

PROMPT = (
    "Você é a assistente do robô Convites Cah, que opera só em conta DEMO. "
    "Explique em português do Brasil, em no máximo 2 frases curtas e simples, a decisão abaixo. "
    "Não invente números, não dê porcentagem de confiança, não prometa lucro e não sugira aumentar a entrada.\n\n"
)


class IALocal:
    def __init__(self):
        self.ativa = os.environ.get("IA_LOCAL", "0").strip() in ("1", "true", "sim")
        self.url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        self.modelo = os.environ.get("OLLAMA_MODELO", "qwen2.5:0.5b").strip()
        self.timeout = float(os.environ.get("OLLAMA_TIMEOUT", "60"))
        self.status = "desligada" if not self.ativa else "verificando"

    def verificar(self):
        """Confere se o Ollama responde e se o modelo está baixado."""
        if not self.ativa:
            return False, "IA local desligada (IA_LOCAL=0)"
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=5) as r:
                modelos = [m.get("name", "") for m in json.load(r).get("models", [])]
        except Exception as e:
            self.status = "offline"
            return False, f"Ollama não respondeu em {self.url} ({e.__class__.__name__}). Rode: ollama serve"
        base = self.modelo.split(":")[0]
        if not any(m == self.modelo or m.split(":")[0] == base for m in modelos):
            self.status = "sem modelo"
            return False, f"Modelo {self.modelo} não baixado. Rode: ollama pull {self.modelo}"
        self.status = "online"
        return True, f"IA local online: {self.modelo}"

    def gerar(self, texto):
        if not self.ativa or self.status != "online":
            return None
        corpo = json.dumps({"model": self.modelo, "prompt": PROMPT + texto, "stream": False,
                            "options": {"temperature": 0.2, "num_predict": 90}}).encode()
        req = urllib.request.Request(self.url + "/api/generate", data=corpo,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return (json.load(r).get("response") or "").strip()[:300] or None
        except Exception:
            return None

    def explicar_decisao(self, dec):
        fatos = (f"Ativo: {dec.ativo}. Decisão: {dec.estado}. Motivo: {dec.justificativa}. "
                 f"A favor: {'; '.join(dec.favor[:4]) or 'nada'}. Contra: {'; '.join(dec.contra[:4]) or 'nada'}.")
        return self.gerar(fatos)

    def explicar_resultado(self, dec, lucro_dia, derrotas_seguidas):
        fatos = (f"A operação {dec.estado} em {dec.ativo} terminou como {dec.resultado} ({dec.lucro:+.2f}). "
                 f"Resultado do dia: {lucro_dia:+.2f}. Derrotas seguidas: {derrotas_seguidas}. "
                 "Comente o resultado com calma, lembrando que a entrada continua fixa.")
        return self.gerar(fatos)
