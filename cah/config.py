"""Configurações. As regras de RISCO são imutáveis em tempo de execução (frozen):
nenhum agente, nem o aprendizado, consegue alterá-las."""
import json
import os
from dataclasses import dataclass, field, fields, replace

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass(frozen=True)
class Risco:
    banca_inicial: float = 50.0
    entrada: float = 1.0              # FIXA. Não existe função que aumente a entrada.
    payout_referencia: float = 0.85
    payout_minimo: float = 0.75       # abaixo disso não opera
    stop_gain: float = 5.0            # diário
    stop_loss: float = 3.0            # diário
    max_derrotas_seguidas: int = 3


@dataclass(frozen=True)
class Config:
    vela_seg: int = 60
    expiracao_min: int = 1
    qtd_velas: int = 160
    janela_entrada_seg: float = 4.0   # só entra até X s depois da abertura da vela
    latencia_max_seg: float = 2.0
    reavaliar_pares_min: int = 15
    pares: tuple = (
        "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "EURGBP", "USDCAD",
        "EURUSD-OTC", "GBPUSD-OTC", "USDJPY-OTC", "AUDCAD-OTC", "EURJPY-OTC",
        "GBPJPY-OTC", "NZDUSD-OTC", "USDCHF-OTC", "EURGBP-OTC",
    )
    voz: bool = True
    falar_hora_min: int = 30
    min_amostras_ml: int = 200
    db: str = os.path.join(BASE, "dados", "cah.db")
    risco: Risco = field(default_factory=Risco)


def carregar(caminho=os.path.join(BASE, "config.json")) -> Config:
    """Lê config.json (opcional). Só é lido na inicialização."""
    cfg = Config()
    if not os.path.exists(caminho):
        return cfg
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    r = dados.pop("risco", {}) or {}
    nomes_r = {x.name for x in fields(Risco)}
    risco = replace(cfg.risco, **{k: v for k, v in r.items() if k in nomes_r})
    if risco.entrada > risco.stop_loss:
        raise ValueError("A entrada não pode ser maior que o stop loss diário.")
    nomes = {x.name for x in fields(Config)} - {"risco"}
    extra = {k: (tuple(v) if k == "pares" else v) for k, v in dados.items() if k in nomes}
    return replace(cfg, risco=risco, **extra)


def ler_env(caminho=os.path.join(BASE, ".env")):
    """Leitor simples de .env (sem dependência externa). Não sobrescreve variáveis já definidas."""
    if not os.path.exists(caminho):
        return
    with open(caminho, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
