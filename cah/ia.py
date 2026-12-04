"""IA de linguagem via Groq (API compatível com OpenAI).

Papel: só INTERPRETAR e EXPLICAR em português as decisões que as regras já tomaram.
Ela nunca decide entrada, nunca muda indicador e nunca mexe nas regras de risco.
Se a Groq falhar (sem internet, chave errada, limite), o robô continua normalmente.

Configuração (.env):
  IA_ATIVA=1
  GROQ_API_KEY=gsk_...            (crie em https://console.groq.com/keys)
  GROQ_MODELO=openai/gpt-oss-20b
"""
import json
import os
import urllib.error
import urllib.request

SISTEMA = (
    "Você é a assistente do robô Convites Cah, que opera só em conta DEMO. "
    "Responda em português do Brasil, em no máximo 2 frases curtas e simples. "
    "Não invente números, não dê porcentagem de confiança, não prometa lucro e "
    "nunca sugira aumentar a entrada ou recuperar perdas."
)


class IA:
    nome = "Groq"

    def __init__(self):
        self.chave = os.environ.get("GROQ_API_KEY", "").strip()
        self.ativa = os.environ.get("IA_ATIVA", "1").strip() in ("1", "true", "sim") and bool(self.chave)
        self.url = os.environ.get("GROQ_URL", "https://api.groq.com/openai/v1").rstrip("/")
        self.modelo = os.environ.get("GROQ_MODELO", "openai/gpt-oss-20b").strip()
        self.timeout = float(os.environ.get("GROQ_TIMEOUT", "20"))
        self.status = "desligada" if not self.ativa else "verificando"
        self._extras = {"reasoning_effort": "low"} if "gpt-oss" in self.modelo else {}

    def _req(self, caminho, corpo=None):
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.url + caminho, data=dados, headers={
            "Authorization": f"Bearer {self.chave}", "Content-Type": "application/json",
            "User-Agent": "convites-cah"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def verificar(self):
        """Confere a chave e se o modelo existe na conta."""
        if not self.chave:
            return False, "IA desligada: coloque GROQ_API_KEY no .env"
        if not self.ativa:
            return False, "IA desligada (IA_ATIVA=0)"
        try:
            modelos = [m.get("id") for m in self._req("/models").get("data", [])]
        except urllib.error.HTTPError as e:
            self.status = "chave inválida" if e.code in (401, 403) else f"erro {e.code}"
            return False, f"Groq recusou ({e.code}): confira a GROQ_API_KEY"
        except Exception as e:
            self.status = "offline"
            return False, f"Groq inacessível ({e.__class__.__name__}): sem internet?"
        if self.modelo not in modelos:
            self.status = "modelo indisponível"
            sugestao = next((m for m in modelos if "gpt-oss-20b" in m), modelos[0] if modelos else "?")
            return False, f"Modelo {self.modelo} não existe mais na Groq. Troque GROQ_MODELO para {sugestao}"
        self.status = "online"
        return True, f"IA Groq online: {self.modelo}"

    def gerar(self, texto):
        if not self.ativa or self.status != "online":
            return None
        corpo = {"model": self.modelo, "temperature": 0.3, "max_tokens": 400,
                 "messages": [{"role": "system", "content": SISTEMA}, {"role": "user", "content": texto}],
                 **self._extras}
        try:
            r = self._req("/chat/completions", corpo)
        except urllib.error.HTTPError as e:
            if e.code == 400 and self._extras:      # parâmetro extra não aceito: tenta sem ele
                self._extras = {}
                return self.gerar(texto)
            if e.code == 429:
                self.ultimo_erro = "limite da Groq atingido; tento de novo depois"
            return None
        except Exception:
            return None
        try:
            txt = (r["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError):
            return None
        return txt[:300] or None

    def explicar_decisao(self, dec):
        fatos = (f"Explique esta decisão. Ativo: {dec.ativo}. Decisão: {dec.estado}. Motivo: {dec.justificativa}. "
                 f"A favor: {'; '.join(dec.favor[:4]) or 'nada'}. Contra: {'; '.join(dec.contra[:4]) or 'nada'}.")
        return self.gerar(fatos)

    def explicar_resultado(self, dec, lucro_dia, derrotas_seguidas):
        fatos = (f"A operação {dec.estado} em {dec.ativo} terminou como {dec.resultado} ({dec.lucro:+.2f}). "
                 f"Resultado do dia: {lucro_dia:+.2f}. Derrotas seguidas: {derrotas_seguidas}. "
                 "Comente com calma, lembrando que a entrada continua fixa.")
        return self.gerar(fatos)
