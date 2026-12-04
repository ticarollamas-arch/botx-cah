"""Agente 6 — Gerenciamento de risco. Tem poder de veto sobre todos os outros agentes.
Não existe martingale, nem método para aumentar entrada: o valor é sempre Risco.entrada."""
from datetime import date

from .config import Risco


class GerenciadorRisco:
    def __init__(self, risco: Risco, dia: date | None = None):
        self.r = risco
        self.saldo_virtual = risco.banca_inicial
        self.pico = risco.banca_inicial
        self.drawdown_max = 0.0
        self.lucro_dia = 0.0
        self.derrotas_seguidas = 0
        self.vitorias = 0
        self.derrotas = 0
        self.empates = 0
        self.pendente = False              # existe operação aberta?
        self.resultado_desconhecido = False
        self.dia = dia or date.today()

    # ----- consultas -----
    def valor_entrada(self) -> float:
        return self.r.entrada

    @property
    def assertividade(self):
        n = self.vitorias + self.derrotas
        return (self.vitorias / n) if n else None

    @property
    def drawdown_atual(self):
        return self.pico - self.saldo_virtual

    def virar_dia(self, hoje: date):
        if hoje != self.dia:
            self.dia = hoje
            self.lucro_dia = 0.0
            self.derrotas_seguidas = 0

    def bloqueios(self, payout: float | None = None) -> list[str]:
        """Lista de motivos que BLOQUEIAM uma nova operação. Vazia = liberado."""
        m = []
        if self.resultado_desconhecido:
            m.append("resultado da operação anterior desconhecido")
        if self.pendente:
            m.append("já existe operação em andamento (sem operações concorrentes)")
        if self.lucro_dia <= -self.r.stop_loss:
            m.append(f"stop loss diário atingido ({self.lucro_dia:+.2f})")
        if self.lucro_dia >= self.r.stop_gain:
            m.append(f"stop gain diário atingido ({self.lucro_dia:+.2f})")
        if self.derrotas_seguidas >= self.r.max_derrotas_seguidas:
            m.append(f"{self.derrotas_seguidas} derrotas consecutivas")
        if self.saldo_virtual < self.r.entrada:
            m.append("saldo virtual insuficiente")
        if payout is None:
            m.append("payout indisponível")
        elif payout < self.r.payout_minimo:
            m.append(f"payout {payout*100:.0f}% abaixo do mínimo {self.r.payout_minimo*100:.0f}%")
        # a próxima perda não pode ultrapassar o stop loss
        if self.lucro_dia - self.r.entrada < -self.r.stop_loss - 1e-9:
            m.append("uma nova perda ultrapassaria o stop loss")
        return m

    def limite_do_dia(self) -> bool:
        return (self.lucro_dia <= -self.r.stop_loss or self.lucro_dia >= self.r.stop_gain
                or self.derrotas_seguidas >= self.r.max_derrotas_seguidas)

    # ----- registro -----
    def abrir(self):
        if self.pendente:
            raise RuntimeError("Operação concorrente bloqueada")
        self.pendente = True

    def registrar(self, lucro: float | None):
        self.pendente = False
        if lucro is None:
            self.resultado_desconhecido = True
            return
        self.saldo_virtual += lucro
        self.lucro_dia += lucro
        if lucro > 0:
            self.vitorias += 1
            self.derrotas_seguidas = 0
        elif lucro < 0:
            self.derrotas += 1
            self.derrotas_seguidas += 1
        else:
            self.empates += 1
        self.pico = max(self.pico, self.saldo_virtual)
        self.drawdown_max = max(self.drawdown_max, self.drawdown_atual)
