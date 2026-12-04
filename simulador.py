#!/usr/bin/env python3
"""Simulador de evolução da banca (Monte Carlo). Cenários de R$ 100 a R$ 10.000.
São só cenários: o robô NÃO persegue metas e as regras de risco continuam iguais.

  python simulador.py --acerto 0.55 --ops-dia 10
"""
import argparse
import random

from cah.aprendizado import ponto_equilibrio
from cah.config import carregar


def simular_caminho(rnd, banca, alvo, acerto, payout, entrada, ops_dia, sg, sl, max_seg, dias):
    for dia in range(1, dias + 1):
        lucro_dia, seguidas = 0.0, 0
        for _ in range(ops_dia):
            if lucro_dia >= sg or lucro_dia - entrada < -sl or seguidas >= max_seg or banca < entrada:
                break
            if rnd.random() < acerto:
                banca += entrada * payout
                lucro_dia += entrada * payout
                seguidas = 0
            else:
                banca -= entrada
                lucro_dia -= entrada
                seguidas += 1
        if banca >= alvo:
            return dia, False
        if banca < entrada:
            return dia, True
    return None, False


def main():
    cfg = carregar()
    r = cfg.risco
    ap = argparse.ArgumentParser()
    ap.add_argument("--acerto", type=float, default=0.55, help="assertividade suposta (use a do backtest/demo)")
    ap.add_argument("--ops-dia", type=int, default=10)
    ap.add_argument("--dias", type=int, default=365)
    ap.add_argument("--rodadas", type=int, default=2000)
    a = ap.parse_args()
    pe = ponto_equilibrio(r.payout_referencia)
    print(f"Banca R$ {r.banca_inicial:.2f} | entrada fixa R$ {r.entrada:.2f} | payout {r.payout_referencia:.0%} | "
          f"acerto suposto {a.acerto:.0%} (equilíbrio {pe:.1%}) | stop +{r.stop_gain}/-{r.stop_loss} por dia")
    print(f"Ganho máximo possível por dia: R$ {r.stop_gain:.2f} (stop gain)\n")
    rnd = random.Random(1)
    for alvo in (100, 500, 1000, 5000, 10000):
        chegou, quebrou, dias_ok = 0, 0, []
        for _ in range(a.rodadas):
            d, q = simular_caminho(rnd, r.banca_inicial, alvo, a.acerto, r.payout_referencia, r.entrada,
                                   a.ops_dia, r.stop_gain, r.stop_loss, r.max_derrotas_seguidas, a.dias)
            if d and not q:
                chegou += 1
                dias_ok.append(d)
            elif q:
                quebrou += 1
        dias_ok.sort()
        med = f"{dias_ok[len(dias_ok)//2]} dias (mediana)" if dias_ok else "-"
        minimo = (alvo - r.banca_inicial) / r.stop_gain
        print(f"R$ {alvo:>6}: chega em {a.dias} dias em {chegou/a.rodadas:6.1%} | zera a banca {quebrou/a.rodadas:6.1%} | "
              f"tempo {med} | mínimo teórico {minimo:.0f} dias")
    if a.acerto <= pe:
        print("\nCom esse acerto não há vantagem: no longo prazo a banca tende a cair.")


if __name__ == "__main__":
    main()
