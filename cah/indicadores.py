"""Indicadores em Python puro (sem numpy/pandas) para rodar leve no Termux."""
import math
import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class Vela:
    t: int      # timestamp de abertura (s)
    o: float
    h: float
    l: float
    c: float

    @property
    def corpo(self):
        return abs(self.c - self.o)

    @property
    def faixa(self):
        return max(self.h - self.l, 1e-12)

    @property
    def alta(self):
        return self.c > self.o

    @property
    def pavio_sup(self):
        return self.h - max(self.o, self.c)

    @property
    def pavio_inf(self):
        return min(self.o, self.c) - self.l


def normalizar(velas_api):
    """Converte o formato da iqoptionapi ({from, open, max, min, close}) em Vela."""
    out = []
    for v in velas_api or []:
        try:
            out.append(Vela(int(v["from"]), float(v["open"]), float(v["max"]),
                            float(v["min"]), float(v["close"])))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort(key=lambda x: x.t)
    return out


def ema(vals, n):
    if len(vals) < n:
        return []
    k = 2 / (n + 1)
    e = sum(vals[:n]) / n
    out = [e]
    for v in vals[n:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(vals, n=14):
    if len(vals) < n + 1:
        return None
    g, p = [], []
    for a, b in zip(vals, vals[1:]):
        d = b - a
        g.append(max(d, 0.0))
        p.append(max(-d, 0.0))
    mg, mp = sum(g[:n]) / n, sum(p[:n]) / n
    for i in range(n, len(g)):
        mg = (mg * (n - 1) + g[i]) / n
        mp = (mp * (n - 1) + p[i]) / n
    if mp == 0:
        return 100.0 if mg > 0 else 50.0
    return 100 - 100 / (1 + mg / mp)


def macd(vals, r=12, l=26, s=9):
    if len(vals) < l + s + 1:
        return None
    er, el = ema(vals, r), ema(vals, l)
    er = er[len(er) - len(el):]
    linha = [a - b for a, b in zip(er, el)]
    sinal = ema(linha, s)
    linha = linha[len(linha) - len(sinal):]
    hist = [a - b for a, b in zip(linha, sinal)]
    return {"linha": linha[-1], "sinal": sinal[-1], "hist": hist[-1], "hist_ant": hist[-2]}


def atr(velas, n=14):
    if len(velas) < n + 1:
        return None
    trs = [max(v.h - v.l, abs(v.h - p.c), abs(v.l - p.c)) for p, v in zip(velas, velas[1:])]
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


def bollinger(vals, n=20, k=2.0):
    if len(vals) < n:
        return None
    w = vals[-n:]
    m = sum(w) / n
    d = statistics.pstdev(w)
    return {"inf": m - k * d, "meio": m, "sup": m + k * d, "largura": (2 * k * d) / m if m else 0}


def larguras_bb(vals, n=20, k=2.0, ultimas=100):
    out = []
    ini = max(n, len(vals) - ultimas)
    for i in range(ini, len(vals) + 1):
        b = bollinger(vals[:i], n, k)
        if b:
            out.append(b["largura"])
    return out


def volatilidade(vals, n=30):
    if len(vals) < n + 1:
        return None
    rets = [math.log(b / a) for a, b in zip(vals[-n - 1:], vals[-n:]) if a > 0 and b > 0]
    return statistics.pstdev(rets) if len(rets) > 2 else None


def pivos(velas, janela=2):
    """Topos e fundos (fractais). Retorna (resistencias, suportes) do mais recente ao mais antigo."""
    res, sup = [], []
    for i in range(janela, len(velas) - janela):
        v = velas[i]
        viz = velas[i - janela:i] + velas[i + 1:i + 1 + janela]
        if all(v.h > x.h for x in viz):
            res.append(v.h)
        if all(v.l < x.l for x in viz):
            sup.append(v.l)
    return res[::-1], sup[::-1]


def percentil(lista, x):
    if not lista:
        return None
    return sum(1 for v in lista if v <= x) / len(lista)


def calcular(velas):
    """Calcula tudo de uma vez. Retorna dict ou None se dados insuficientes."""
    if len(velas) < 110:
        return None
    c = [v.c for v in velas]
    e9, e21, e50 = ema(c, 9), ema(c, 21), ema(c, 50)
    m = macd(c)
    a = atr(velas)
    bb = bollinger(c)
    r = rsi(c)
    vol = volatilidade(c)
    if None in (m, a, bb, r, vol) or not e50 or a <= 0:
        return None
    larg = larguras_bb(c)
    vols = [volatilidade(c[:i]) for i in range(len(c) - 60, len(c) + 1)]
    vols = [v for v in vols if v]
    res, sup = pivos(velas[-60:])
    preco = c[-1]
    res_acima = [x for x in res if x > preco]
    sup_abaixo = [x for x in sup if x < preco]
    inclinacao50 = (e50[-1] - e50[-10]) / a if len(e50) >= 10 else 0.0
    if e9[-1] > e21[-1] > e50[-1] and preco > e50[-1] and inclinacao50 > 0:
        tendencia = "alta"
    elif e9[-1] < e21[-1] < e50[-1] and preco < e50[-1] and inclinacao50 < 0:
        tendencia = "baixa"
    else:
        tendencia = "lateral"
    return {
        "preco": preco,
        "ema9": e9[-1], "ema21": e21[-1], "ema50": e50[-1], "ema21_ant": e21[-2],
        "rsi": r, "macd": m, "atr": a, "bb": bb,
        "bb_pos": (preco - bb["inf"]) / (bb["sup"] - bb["inf"]) if bb["sup"] > bb["inf"] else 0.5,
        "bb_largura_pct": percentil(larg, bb["largura"]),
        "volatilidade": vol, "vol_pct": percentil(vols, vol),
        "resistencia": min(res_acima) if res_acima else None,
        "suporte": max(sup_abaixo) if sup_abaixo else None,
        "max20": max(v.h for v in velas[-21:-1]), "min20": min(v.l for v in velas[-21:-1]),
        "inclinacao50": inclinacao50, "tendencia": tendencia,
    }
