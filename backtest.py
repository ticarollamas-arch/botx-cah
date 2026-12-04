#!/usr/bin/env python3
"""Backtest da estratégia multiagentes em velas históricas.
Inclui: walk-forward por blocos, comparação com estratégia aleatória,
Monte Carlo (drawdown e resultado), detecção de mudança de regime e
análise por horário. Opcional: --salvar grava as amostras para o Agente de Aprendizado.

  python backtest.py --simulador --velas 3000
  python backtest.py --ativo EURUSD-OTC --velas 3000     (faz login na DEMO só para baixar velas)
"""
import argparse
import getpass
import os
import random
import statistics
import time
from collections import defaultdict
from datetime import datetime

from cah.agentes import Contexto, DecisionEngine
from cah.aprendizado import ponto_equilibrio
from cah.config import carregar, ler_env
from cah.indicadores import normalizar
from cah.risco import GerenciadorRisco


def baixar(corretora, ativo, vela_seg, total):
    velas, fim = [], time.time()
    while len(velas) < total:
        n = min(1000, total - len(velas))
        lote = corretora.api.get_candles(ativo, vela_seg, n, fim) if hasattr(corretora, "api") and corretora.api else None
        if not lote:
            break
        velas = lote + velas
        fim = lote[0]["from"] - 1
        time.sleep(0.3)
    return normalizar(velas)


def sim_velas(total, semente=1):
    """Mesmo modelo de preço do SimuladorLocal, sem o limite de 1000 velas."""
    import math
    rnd = random.Random(semente)
    p, tend, t, out = 1.1, 0.0, int(time.time()) // 60 * 60 - total * 60, []
    for _ in range(total):
        if rnd.random() < 0.05:
            tend = rnd.choice([-1, 0, 1]) * 0.00008
        o = p
        c = o * math.exp(tend + rnd.gauss(0, 0.0004))
        h = max(o, c) * (1 + abs(rnd.gauss(0, 0.00015)))
        l = min(o, c) * (1 - abs(rnd.gauss(0, 0.00015)))
        out.append({"from": t, "open": o, "max": h, "min": l, "close": c})
        p, t = c, t + 60
    return normalizar(out)


def rodar(velas, cfg, ativo="SIM", memoria=None):
    exp = cfg.expiracao_min
    payout = cfg.risco.payout_referencia
    ops = []                      # (idx, direcao, lucro, hora)
    riscos = {}
    validos = []
    for i in range(160, len(velas) - exp):
        validos.append(i)
        dia = datetime.fromtimestamp(velas[i].t).date()
        risco = riscos.setdefault(dia, GerenciadorRisco(cfg.risco, dia))
        eng = DecisionEngine(risco)
        ctx = Contexto(ativo, velas[i - 160:i], velas[i].t + 0.5, cfg.vela_seg, payout=payout,
                       expiracao_min=exp, ignorar_relogio=True)
        dec = eng.decidir(ctx)
        if not dec.direcao:
            continue
        entrada, saida = velas[i].o, velas[i + exp - 1].c
        if saida == entrada:
            lucro, res = 0.0, "EMPATE"
        elif (saida > entrada) == (dec.direcao == "call"):
            lucro, res = cfg.risco.entrada * payout, "WIN"
        else:
            lucro, res = -cfg.risco.entrada, "LOSS"
        risco.registrar(lucro)
        ops.append((i, dec.direcao, lucro, datetime.fromtimestamp(velas[i].t).hour))
        if memoria is not None:
            dec.resultado, dec.lucro = res, lucro
            memoria.registrar(dec, origem="backtest")
    return ops, validos


def resultado_dir(velas, i, d, exp):
    e, s = velas[i].o, velas[i + exp - 1].c
    return 0 if s == e else (1 if (s > e) == (d == "call") else -1)


def relatorio(velas, ops, validos, cfg):
    payout = cfg.risco.payout_referencia
    pe = ponto_equilibrio(payout)
    n = len(ops)
    print(f"\n=== BACKTEST: {len(velas)} velas | {n} operações ===")
    if n == 0:
        print("Nenhuma operação: a estratégia ficou de fora o tempo todo (conservadora).")
        return
    w = sum(1 for o in ops if o[2] > 0)
    l = sum(1 for o in ops if o[2] < 0)
    acc = w / max(w + l, 1)
    print(f"Acertos {w} | Erros {l} | Assertividade {acc:.1%} | Ponto de equilíbrio {pe:.1%}")
    print(f"Resultado: {sum(o[2] for o in ops):+.2f} com entrada fixa {cfg.risco.entrada:.2f}")

    # walk-forward por blocos cronológicos
    print("\nWalk-forward (blocos no tempo — estabilidade):")
    k = 4
    for b in range(k):
        bl = ops[b * n // k:(b + 1) * n // k]
        ww = sum(1 for o in bl if o[2] > 0)
        ll = sum(1 for o in bl if o[2] < 0)
        print(f"  bloco {b+1}: {len(bl)} ops, assertividade {ww/max(ww+ll,1):.1%}, resultado {sum(o[2] for o in bl):+.2f}")

    # estratégia aleatória
    rnd = random.Random(42)
    exp = cfg.expiracao_min
    accs = []
    for _ in range(300):
        rs = [resultado_dir(velas, rnd.choice(validos), rnd.choice(["call", "put"]), exp) for _ in range(n)]
        ww, ll = rs.count(1), rs.count(-1)
        accs.append(ww / max(ww + ll, 1))
    pct = sum(1 for a in accs if a < acc) / len(accs)
    print(f"\nEstratégia aleatória ({n} entradas, 300 rodadas): média {statistics.mean(accs):.1%}")
    print(f"  A estratégia foi melhor que {pct:.0%} das rodadas aleatórias"
          + ("  → NÃO dá para distinguir do acaso" if pct < 0.95 else "  → diferença relevante (confirme em outros dados)"))

    # Monte Carlo
    lucros = [o[2] for o in ops]
    dds, finais = [], []
    for _ in range(2000):
        amostra = [rnd.choice(lucros) for _ in lucros]
        s = pico = dd = 0.0
        for x in amostra:
            s += x
            pico = max(pico, s)
            dd = max(dd, pico - s)
        dds.append(dd)
        finais.append(s)
    dds.sort(); finais.sort()
    print(f"\nMonte Carlo (2000 reamostragens): resultado mediano {finais[1000]:+.2f}, "
          f"pior 5% {finais[100]:+.2f}, chance de terminar negativo {sum(1 for f in finais if f < 0)/2000:.0%}")
    print(f"  drawdown mediano {dds[1000]:.2f}, drawdown 95% {dds[1900]:.2f}")

    # regime
    c = [v.c for v in velas]
    meio = len(c) // 2
    r1 = statistics.pstdev([b / a - 1 for a, b in zip(c[:meio], c[1:meio])])
    r2 = statistics.pstdev([b / a - 1 for a, b in zip(c[meio:], c[meio + 1:])])
    if max(r1, r2) / max(min(r1, r2), 1e-12) > 1.5:
        print(f"\n⚠ Mudança de regime: volatilidade mudou {r2/r1:.1f}x entre a 1ª e a 2ª metade.")

    # por horário
    por_h = defaultdict(lambda: [0, 0])
    for _, _, lu, h in ops:
        if lu > 0:
            por_h[h][0] += 1
        elif lu < 0:
            por_h[h][1] += 1
    print("\nPor horário (h: acertos/erros):", "  ".join(f"{h}h:{a}/{b}" for h, (a, b) in sorted(por_h.items())))
    if acc - pe < 0.02 or pct < 0.95:
        print("\nConclusão honesta: sem vantagem comprovada. Continue SÓ na demo.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--simulador", action="store_true")
    ap.add_argument("--ativo", default="EURUSD-OTC")
    ap.add_argument("--velas", type=int, default=3000)
    ap.add_argument("--salvar", action="store_true", help="grava amostras para o Agente de Aprendizado")
    a = ap.parse_args()
    ler_env()
    cfg = carregar()
    if a.simulador:
        velas, ativo = sim_velas(a.velas), "SIM"
    else:
        from cah.corretora import CorretoraIQ
        email = os.environ.get("IQ_EMAIL") or input("E-mail: ").strip()
        c = CorretoraIQ(email, getpass.getpass("Senha: "), pedir_2fa=lambda: input("Código 2FA: ").strip())
        c.conectar()
        velas, ativo = baixar(c, a.ativo, cfg.vela_seg, a.velas), a.ativo
    print(f"Rodando em {len(velas)} velas de {ativo}...")
    mem = None
    if a.salvar:
        from cah.memoria import Memoria
        mem = Memoria(cfg.db)
    ops, validos = rodar(velas, cfg, ativo, mem)
    relatorio(velas, ops, validos, cfg)


if __name__ == "__main__":
    main()
