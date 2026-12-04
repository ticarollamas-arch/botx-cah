"""Agente 7 — Aprendizado.
- Estatística por ativo e horário (evita ativos/horários que historicamente perdem).
- Regressão logística em Python puro, validada com walk-forward (dados de teste
  SEMPRE posteriores e separados dos de treino).
- Comparação com rótulos embaralhados (estratégia aleatória) e detecção de overfitting.
O aprendizado só pode deixar o robô MAIS restritivo. Ele não altera regras de risco."""
import math
import random


def ponto_equilibrio(payout):
    """Taxa de acerto mínima para não perder dinheiro: 1/(1+payout)."""
    return 1 / (1 + payout)


class Logistica:
    def __init__(self, l2=0.01, epocas=150, taxa=0.05, semente=7):
        self.l2, self.epocas, self.taxa, self.semente = l2, epocas, taxa, semente
        self.w, self.b, self.media, self.desvio = [], 0.0, [], []

    def _pad(self, X):
        return [[(x - m) / d for x, m, d in zip(lin, self.media, self.desvio)] for lin in X]

    def treinar(self, X, y):
        n, k = len(X), len(X[0])
        self.media = [sum(l[j] for l in X) / n for j in range(k)]
        self.desvio = [max(math.sqrt(sum((l[j] - self.media[j]) ** 2 for l in X) / n), 1e-9) for j in range(k)]
        Xp = self._pad(X)
        self.w, self.b = [0.0] * k, 0.0
        rnd = random.Random(self.semente)
        idx = list(range(n))
        for _ in range(self.epocas):
            rnd.shuffle(idx)
            for i in idx:
                p = self._sig(sum(a * b for a, b in zip(self.w, Xp[i])) + self.b)
                e = p - y[i]
                self.w = [w - self.taxa * (e * x + self.l2 * w) for w, x in zip(self.w, Xp[i])]
                self.b -= self.taxa * e
        return self

    @staticmethod
    def _sig(z):
        z = max(-30, min(30, z))
        return 1 / (1 + math.exp(-z))

    def prob(self, x):
        xp = self._pad([x])[0]
        return self._sig(sum(a * b for a, b in zip(self.w, xp)) + self.b)

    def acuracia(self, X, y, limiar=0.5):
        if not X:
            return None
        return sum(1 for x, t in zip(X, y) if (self.prob(x) >= limiar) == bool(t)) / len(X)


def walk_forward(X, y, blocos=5):
    """Treina no passado, testa no futuro, avançando no tempo. Retorna (acc_treino, acc_teste)."""
    n = len(X)
    tam = n // (blocos + 1)
    tr_acc, te_acc = [], []
    for b in range(1, blocos + 1):
        fim_tr, fim_te = tam * b, min(tam * (b + 1), n)
        if fim_te - fim_tr < 5:
            break
        m = Logistica().treinar(X[:fim_tr], y[:fim_tr])
        tr_acc.append(m.acuracia(X[:fim_tr], y[:fim_tr]))
        te_acc.append(m.acuracia(X[fim_tr:fim_te], y[fim_tr:fim_te]))
    if not te_acc:
        return None, None
    return sum(tr_acc) / len(tr_acc), sum(te_acc) / len(te_acc)


class Aprendizado:
    def __init__(self, memoria, payout_ref=0.85, min_amostras=200, min_por_ativo=20):
        self.mem = memoria
        self.payout_ref = payout_ref
        self.min_amostras = min_amostras
        self.min_por_ativo = min_por_ativo
        self.modelo = None
        self.relatorio = "modelo ainda sem dados suficientes"
        self.habilitado = False

    def reavaliar(self):
        dados = self.mem.amostras()
        n = len(dados)
        self.habilitado, self.modelo = False, None
        if n < self.min_amostras:
            self.relatorio = f"{n}/{self.min_amostras} amostras: modelo desligado (só regras)"
            return self.relatorio
        X, y = [d[0] for d in dados], [d[1] for d in dados]
        tr, te = walk_forward(X, y)
        # estratégia aleatória: mesmos dados com rótulos embaralhados
        aleat = []
        for s in range(5):
            yy = y[:]
            random.Random(100 + s).shuffle(yy)
            aleat.append(walk_forward(X, yy)[1] or 0.5)
        base = sum(aleat) / len(aleat)
        pe = ponto_equilibrio(self.payout_ref)
        overfit = tr is not None and te is not None and tr - te > 0.10
        self.relatorio = (f"walk-forward: treino {tr:.1%} | teste {te:.1%} | aleatório {base:.1%} | "
                          f"equilíbrio {pe:.1%}" + (" | OVERFITTING detectado" if overfit else ""))
        if te is not None and te > pe + 0.02 and te > base + 0.03 and not overfit:
            self.modelo = Logistica().treinar(X, y)
            self.habilitado = True
            self.relatorio += " → modelo LIGADO como filtro"
        else:
            self.relatorio += " → modelo desligado (não superou o acaso com margem)"
        return self.relatorio

    def avaliar(self, ativo, hora, feats):
        pe = ponto_equilibrio(self.payout_ref)
        w, l = self.mem.estatistica(ativo=ativo)
        if w + l >= self.min_por_ativo and w / (w + l) < pe:
            return False, f"{ativo} acertou {w}/{w+l} no histórico, abaixo do equilíbrio"
        w, l = self.mem.estatistica(ativo=ativo, hora=hora)
        if w + l >= self.min_por_ativo and w / (w + l) < pe:
            return False, f"{ativo} às {hora}h acertou {w}/{w+l}, abaixo do equilíbrio"
        if self.habilitado and self.modelo is not None:
            if self.modelo.prob(feats) < pe:
                return False, "modelo validado em walk-forward reprovou este cenário"
            return True, "modelo validado em walk-forward aprovou"
        return True, "histórico sem objeção"
