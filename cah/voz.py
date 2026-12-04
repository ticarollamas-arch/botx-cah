"""Assistente de voz em português do Brasil, 100% local.
Termux: usa termux-tts-speak (app Termux:API). PC Linux: espeak-ng/espeak. Sem nenhum: só texto."""
import shutil
import subprocess
from datetime import datetime


class Voz:
    def __init__(self, ativa=True):
        self.ativa = ativa
        if shutil.which("termux-tts-speak"):
            self.cmd = ["termux-tts-speak", "-l", "pt", "-n", "BR", "-r", "1.05"]
        elif shutil.which("espeak-ng"):
            self.cmd = ["espeak-ng", "-v", "pt-br"]
        elif shutil.which("espeak"):
            self.cmd = ["espeak", "-v", "pt-br"]
        else:
            self.cmd = None
        self._proc = None
        self.ultima = ""

    @property
    def disponivel(self):
        return self.cmd is not None

    def alternar(self):
        self.ativa = not self.ativa
        return self.ativa

    def falar(self, texto):
        self.ultima = texto
        if not (self.ativa and self.cmd):
            return
        if self._proc and self._proc.poll() is None:
            return  # não atropela a fala anterior
        try:
            self._proc = subprocess.Popen(self.cmd + [texto], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.cmd = None


def periodo(hora):
    if hora < 6:
        return "madrugada"
    if hora < 12:
        return "manhã"
    if hora < 18:
        return "tarde"
    return "noite"


def frase_hora(dt: datetime, ativo=None):
    h, m = dt.hour, dt.minute
    txt = f"São {h} horas" + (f" e {m} minutos" if m else "") + f", {periodo(h)}."
    if ativo:
        nome = ativo.replace("-OTC", " OTC")
        txt += f" Operando em {nome}."
    return txt
