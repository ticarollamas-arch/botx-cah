"""Cérebro multiagentes + DecisionEngine.
Tudo é determinístico e explicável. Nada de "porcentagem de confiança" inventada:
cada decisão traz evidências a favor, contra e o motivo."""
import math
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime

from . import indicadores as ind_mod

CALL, PUT, AGUARDAR = "CALL_SIMULADO", "PUT_SIMULADO", "AGUARDAR"
BLOQUEADO, DADOS_INSUF, DESCONECTADO = "BLOQUEADO", "DADOS_INSUFICIENTES", "DESCONECTADO"


@dataclass
class Parecer:
    agente: str
    voto: str = "neutro"            # "call" | "put" | "neutro"
    favor: list = field(default_factory=list)
    contra: list = field(default_factory=list)
    info: dict = field(default_factory=dict)


@dataclass
class Contexto:
    ativo: str
    velas: list                     # somente velas FECHADAS
    agora: float                    # horário do servidor (s)
    vela_seg: int = 60
    latencia: float = 0.0
    conectado: bool = True
    payout: float | None = None
    janela_entrada_seg: float = 4.0
    latencia_max_seg: float = 2.0
    expiracao_min: int = 1
    ignorar_relogio: bool = False   # backtest


@dataclass
class Decisao:
    estado: str
    ativo: str
    timestamp: float
    expiracao_min: int
    justificativa: str
    favor: list = field(default_factory=list)
    contra: list = field(default_factory=list)
    indicadores: dict = field(default_factory=dict)
    qualidade: str = ""
    padrao: str = ""
    features: list | None = None
    resultado: str | None = None
    lucro: float | None = None

    @property
    def direcao(self):
        return "call" if self.estado == CALL else "put" if self.estado == PUT else None

    def resumo_ind(self):
        return asdict(self)["indicadores"]


# ---------------- Agente 1: Visão gráfica ----------------
def agente_visao(velas, ind) -> Parecer:
    p = Parecer("Visão")
    u = velas[-1]
    ult10 = velas[-10:]
    topos_sobem = sum(1 for a, b in zip(ult10, ult10[1:]) if b.h > a.h)
    fundos_sobem = sum(1 for a, b in zip(ult10, ult10[1:]) if b.l > a.l)
    if topos_sobem >= 6 and fundos_sobem >= 6:
        estrutura = "topos e fundos ascendentes"
        p.voto = "call"
    elif topos_sobem <= 3 and fundos_sobem <= 3:
        estrutura = "topos e fundos descendentes"
        p.voto = "put"
    else:
        estrutura = "estrutura mista"
    p.info["estrutura"] = estrutura
    corpo = u.corpo / u.faixa
    if corpo >= 0.6:
        p.favor.append(f"última vela de corpo forte ({'alta' if u.alta else 'baixa'})")
        if p.voto == "neutro":
            pass
        elif (p.voto == "call") != u.alta:
            p.contra.append("vela forte contra a estrutura")
    if u.pavio_sup / u.faixa > 0.5:
        p.contra.append("pavio superior longo (rejeição de alta)")
        if p.voto == "call":
            p.voto = "neutro"
    if u.pavio_inf / u.faixa > 0.5:
        p.contra.append("pavio inferior longo (rejeição de baixa)")
        if p.voto == "put":
            p.voto = "neutro"
    if corpo < 0.15:
        p.contra.append("doji: indecisão")
    p.info["corpo_ratio"] = round(corpo, 2)
    return p


# ---------------- Agente 2: Análise matemática ----------------
def agente_matematico(ind) -> Parecer:
    p = Parecer("Matemática")
    r, m, t = ind["rsi"], ind["macd"], ind["tendencia"]
    if t == "alta" and m["hist"] > 0 and 50 < r < 70:
        p.voto = "call"
        p.favor += ["EMA9 > EMA21 > EMA50 com EMA50 subindo", "MACD histograma positivo", f"RSI {r:.0f} com força, sem sobrecompra"]
        if m["hist"] < m["hist_ant"]:
            p.contra.append("MACD perdendo força")
    elif t == "baixa" and m["hist"] < 0 and 30 < r < 50:
        p.voto = "put"
        p.favor += ["EMA9 < EMA21 < EMA50 com EMA50 caindo", "MACD histograma negativo", f"RSI {r:.0f} fraco, sem sobrevenda"]
        if m["hist"] > m["hist_ant"]:
            p.contra.append("MACD perdendo força")
    else:
        p.contra.append(f"tendência {t}, RSI {r:.0f}, MACD hist {'+' if m['hist']>0 else '-'}: sem alinhamento")
    if ind["bb_pos"] > 0.95:
        p.contra.append("preço colado na banda superior de Bollinger")
    if ind["bb_pos"] < 0.05:
        p.contra.append("preço colado na banda inferior de Bollinger")
    return p


# ---------------- Agente 3: Reconhecimento de padrões ----------------
def agente_padroes(velas, ind) -> Parecer:
    p = Parecer("Padrões")
    u, a = velas[-1], velas[-2]
    atr = ind["atr"]
    padrao = "nenhum"
    if ind["bb_largura_pct"] is not None and ind["bb_largura_pct"] < 0.2:
        padrao = "lateralização"
        p.contra.append("Bollinger estreita: mercado lateral")
    elif a.h > ind["max20"] and u.c < ind["max20"] and not u.alta:
        padrao = "falso rompimento de topo"
        p.voto = "put"
        p.favor.append("rompeu a máxima de 20 velas e voltou")
    elif a.l < ind["min20"] and u.c > ind["min20"] and u.alta:
        padrao = "falso rompimento de fundo"
        p.voto = "call"
        p.favor.append("perdeu a mínima de 20 velas e voltou")
    elif u.c > ind["max20"] + 0.1 * atr and u.alta and u.corpo / u.faixa > 0.5:
        padrao = "rompimento de alta"
        p.voto = "call"
        p.favor.append("fechou acima da máxima de 20 velas com corpo forte")
    elif u.c < ind["min20"] - 0.1 * atr and not u.alta and u.corpo / u.faixa > 0.5:
        padrao = "rompimento de baixa"
        p.voto = "put"
        p.favor.append("fechou abaixo da mínima de 20 velas com corpo forte")
    elif ind["tendencia"] == "alta" and u.l <= ind["ema21"] + 0.2 * atr and u.c > ind["ema21"] and u.alta:
        padrao = "pullback na EMA21 (alta)"
        p.voto = "call"
        p.favor.append("tocou a EMA21 e fechou acima")
    elif ind["tendencia"] == "baixa" and u.h >= ind["ema21"] - 0.2 * atr and u.c < ind["ema21"] and not u.alta:
        padrao = "pullback na EMA21 (baixa)"
        p.voto = "put"
        p.favor.append("tocou a EMA21 e fechou abaixo")
    elif ind["rsi"] > 75 and a.alta and not u.alta and u.c < a.o:
        padrao = "reversão (engolfo de baixa em sobrecompra)"
        p.voto = "put"
        p.favor.append("engolfo de baixa com RSI > 75")
    elif ind["rsi"] < 25 and not a.alta and u.alta and u.c > a.o:
        padrao = "reversão (engolfo de alta em sobrevenda)"
        p.voto = "call"
        p.favor.append("engolfo de alta com RSI < 25")
    p.info["padrao"] = padrao
    return p


# ---------------- Agente 5: Cronometragem ----------------
def agente_cronometro(ctx: Contexto) -> Parecer:
    p = Parecer("Cronometragem")
    inicio_vela = ctx.agora - (ctx.agora % ctx.vela_seg)
    seg_na_vela = ctx.agora - inicio_vela
    p.info.update({"seg_na_vela": round(seg_na_vela, 2), "latencia": round(ctx.latencia, 3),
                   "fecha_em": round(ctx.vela_seg - seg_na_vela, 1)})
    if ctx.ignorar_relogio:
        p.voto = "ok"
        return p
    ultima = ctx.velas[-1].t if ctx.velas else 0
    esperado = inicio_vela - ctx.vela_seg
    if ultima < esperado:
        p.contra.append(f"dados desatualizados (última vela fechada há {int(inicio_vela-ultima)} s)")
    if ctx.latencia > ctx.latencia_max_seg:
        p.contra.append(f"latência alta ({ctx.latencia:.2f} s)")
    if seg_na_vela > ctx.janela_entrada_seg:
        p.contra.append(f"fora da janela de entrada ({seg_na_vela:.1f} s após abertura)")
    p.voto = "ok" if not p.contra else "bloqueia"
    return p


# ---------------- Agente 4: Raciocínio crítico ----------------
def agente_critico(direcao, visao, mat, pad, ind) -> Parecer:
    p = Parecer("Crítico", voto=direcao or "neutro")
    if direcao is None:
        return p
    oposto = "put" if direcao == "call" else "call"
    if oposto in (visao.voto, mat.voto, pad.voto):
        p.contra.append("há agente votando na direção oposta")
    if pad.info.get("padrao") == "lateralização":
        p.contra.append("mercado lateral: sinais de tendência pouco confiáveis")
    vp = ind["vol_pct"]
    if vp is not None and vp < 0.15:
        p.contra.append("volatilidade muito baixa: movimento insuficiente")
    if vp is not None and vp > 0.97:
        p.contra.append("volatilidade extrema: possível notícia")
    atr, preco = ind["atr"], ind["preco"]
    if direcao == "call" and ind["resistencia"] and ind["resistencia"] - preco < 0.5 * atr:
        p.contra.append("resistência muito próxima acima")
    if direcao == "put" and ind["suporte"] and preco - ind["suporte"] < 0.5 * atr:
        p.contra.append("suporte muito próximo abaixo")
    if direcao == "call" and ind["rsi"] >= 75:
        p.contra.append("RSI em sobrecompra")
    if direcao == "put" and ind["rsi"] <= 25:
        p.contra.append("RSI em sobrevenda")
    if not p.contra:
        p.favor.append("não encontrei evidência contrária relevante")
    p.voto = direcao if not p.contra else "neutro"
    return p


def features(velas, ind, direcao, hora):
    """Vetor orientado pela direção (para o aprendizado). Valores positivos = favoráveis."""
    s = 1 if direcao == "call" else -1
    u = velas[-1]
    a = ind["atr"]
    sup, inf = u.pavio_sup / u.faixa, u.pavio_inf / u.faixa
    return [
        s * (ind["rsi"] - 50) / 50,
        s * ind["macd"]["hist"] / a,
        s * (ind["ema9"] - ind["ema21"]) / a,
        s * (ind["preco"] - ind["ema50"]) / a,
        s * (ind["bb_pos"] - 0.5),
        s * (1 if u.alta else -1) * u.corpo / u.faixa,
        (inf - sup) * s,
        ind["vol_pct"] or 0.5,
        s * ind["inclinacao50"],
        math.sin(2 * math.pi * hora / 24),
        math.cos(2 * math.pi * hora / 24),
    ]


class DecisionEngine:
    def __init__(self, risco, aprendizado=None):
        self.risco = risco
        self.aprendizado = aprendizado

    def decidir(self, ctx: Contexto) -> Decisao:
        d = lambda estado, j, **kw: Decisao(estado, ctx.ativo, ctx.agora, ctx.expiracao_min, j, **kw)
        if not ctx.conectado:
            return d(DESCONECTADO, "sem conexão com a corretora")
        bloq = self.risco.bloqueios(ctx.payout)
        if bloq:
            return d(BLOQUEADO, "Gerenciamento de risco vetou: " + "; ".join(bloq), contra=bloq)
        crono = agente_cronometro(ctx)
        ind = ind_mod.calcular(ctx.velas)
        if ind is None:
            return d(DADOS_INSUF, f"apenas {len(ctx.velas)} velas válidas; preciso de 110+",
                     qualidade="insuficiente")
        resumo = {"RSI": round(ind["rsi"], 1), "MACD_hist": ind["macd"]["hist"],
                  "EMA9": ind["ema9"], "EMA21": ind["ema21"], "EMA50": ind["ema50"],
                  "ATR": ind["atr"], "BB_pos": round(ind["bb_pos"], 2),
                  "tendencia": ind["tendencia"], "suporte": ind["suporte"],
                  "resistencia": ind["resistencia"], "vol_pct": ind["vol_pct"],
                  **{k: v for k, v in crono.info.items()}}
        if crono.voto == "bloqueia":
            estado = DADOS_INSUF if any("desatualizados" in c for c in crono.contra) else AGUARDAR
            return d(estado, "Cronometragem: " + "; ".join(crono.contra), contra=crono.contra,
                     indicadores=resumo, qualidade="tempo inadequado")

        visao = agente_visao(ctx.velas, ind)
        mat = agente_matematico(ind)
        pad = agente_padroes(ctx.velas, ind)
        resumo["estrutura"] = visao.info["estrutura"]
        resumo["padrao"] = pad.info["padrao"]
        favor = [f"[{x.agente}] {f}" for x in (visao, mat, pad) for f in x.favor]
        contra = [f"[{x.agente}] {c}" for x in (visao, mat, pad) for c in x.contra]

        # Regra de consenso: Matemática e Padrões precisam concordar.
        # Reversão só vale se a Matemática estiver neutra e a Visão concordar.
        direcao = None
        if mat.voto != "neutro" and mat.voto == pad.voto:
            direcao = mat.voto
        elif mat.voto == "neutro" and pad.info["padrao"].startswith(("reversão", "falso")) and visao.voto == pad.voto:
            direcao = pad.voto
        if direcao is None:
            return d(AGUARDAR, f"sem consenso (Visão={visao.voto}, Matemática={mat.voto}, Padrões={pad.voto}: {pad.info['padrao']})",
                     favor=favor, contra=contra, indicadores=resumo, qualidade="boa", padrao=pad.info["padrao"])

        crit = agente_critico(direcao, visao, mat, pad, ind)
        contra += [f"[Crítico] {c}" for c in crit.contra]
        if crit.voto == "neutro":
            return d(AGUARDAR, "Crítico barrou: " + "; ".join(crit.contra), favor=favor, contra=contra,
                     indicadores=resumo, qualidade="boa", padrao=pad.info["padrao"])

        hora = datetime.fromtimestamp(ctx.agora).hour
        feats = features(ctx.velas, ind, direcao, hora)
        if self.aprendizado is not None:
            ok, motivo = self.aprendizado.avaliar(ctx.ativo, hora, feats)
            if not ok:
                contra.append(f"[Aprendizado] {motivo}")
                return d(AGUARDAR, "Aprendizado barrou: " + motivo, favor=favor, contra=contra,
                         indicadores=resumo, qualidade="boa", padrao=pad.info["padrao"], features=feats)
            favor.append(f"[Aprendizado] {motivo}")
        favor += [f"[Crítico] {f}" for f in crit.favor]
        estado = CALL if direcao == "call" else PUT
        just = f"{pad.info['padrao']} + tendência {ind['tendencia']} confirmada pela Matemática"
        return d(estado, just, favor=favor, contra=contra, indicadores=resumo,
                 qualidade="boa", padrao=pad.info["padrao"], features=feats)
