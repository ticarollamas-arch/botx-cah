"""Adaptadores de corretora.
- CorretoraIQ: usa a biblioteca comunitária iqoptionapi (stable_api.IQ_Option).
  Só usa métodos que existem nessa biblioteca. TRAVADA na conta PRACTICE.
- SimuladorLocal: preços sintéticos para testar sem internet e sem login.
Todos os métodos são síncronos; o loop chama via asyncio.to_thread."""
import math
import random
import threading
import time


class ErroAmbiente(RuntimeError):
    """Conta diferente da demonstração. Interrupção obrigatória."""


class ErroAutenticacao(RuntimeError):
    pass


class CorretoraIQ:
    nome = "IQ Option (DEMO)"

    def __init__(self, email, senha, pedir_2fa=None):
        from iqoptionapi.stable_api import IQ_Option  # import tardio: testes não precisam
        self._cls = IQ_Option
        self._email, self._senha = email, senha
        self._pedir_2fa = pedir_2fa
        self.api = None
        self._lock = threading.Lock()

    # ---------- conexão ----------
    def conectar(self):
        self.api = self._cls(self._email, self._senha)
        ok, motivo = self.api.connect()
        if not ok and motivo and "2FA" in str(motivo).upper():
            # Não contornamos 2FA: a própria usuária digita o código.
            if not (self._pedir_2fa and hasattr(self.api, "connect_2fa")):
                raise ErroAutenticacao("Conta com 2FA e esta versão da biblioteca não suporta 2FA.")
            ok, motivo = self.api.connect_2fa(self._pedir_2fa())
        if not ok:
            raise ErroAutenticacao(f"login recusado: {motivo}")
        self.travar_demo()
        try:
            self.api.update_ACTIVES_OPCODE()
        except Exception:
            pass
        self.ja_conectado = True
        return True

    def travar_demo(self):
        self.api.change_balance("PRACTICE")
        modo = None
        try:
            modo = self.api.get_balance_mode()
        except Exception:
            pass
        if modo is not None and str(modo).upper() != "PRACTICE":
            raise ErroAmbiente(f"conta ativa é {modo}, não PRACTICE")
        return "PRACTICE"

    def modo(self):
        try:
            return str(self.api.get_balance_mode()).upper()
        except Exception:
            return "PRACTICE"  # change_balance foi chamado em travar_demo

    def conectado(self):
        try:
            return bool(self.api and self.api.check_connect())
        except Exception:
            return False

    # ---------- dados ----------
    TIPOS = {1: "REAL", 4: "PRACTICE"}

    def saldos(self):
        """Saldo de cada conta direto da corretora: {'PRACTICE': demo, 'REAL': real}."""
        out = {}
        try:
            for b in (self.api.get_balances() or {}).get("msg", []):
                t = self.TIPOS.get(b.get("type"))
                if t:
                    out[t] = float(b.get("amount", 0))
        except Exception:
            pass
        if "PRACTICE" not in out and self.modo() == "PRACTICE":
            try:
                out["PRACTICE"] = float(self.api.get_balance())
            except Exception:
                pass
        return out

    def saldo(self):
        return self.saldos().get("PRACTICE")

    def hora_servidor(self):
        try:
            t = float(self.api.get_server_timestamp())
            if t > 1e11:
                t /= 1000
            return t if t > 1e9 else time.time()
        except Exception:
            return time.time()

    def ativos_suportados(self, pares):
        try:
            from iqoptionapi import constants
            return [p for p in pares if p in constants.ACTIVES]
        except Exception:
            return list(pares)

    def abertos(self, pares):
        try:
            tudo = self.api.get_all_open_time()
            turbo = tudo.get("turbo", {})
            return [p for p in pares if turbo.get(p, {}).get("open")]
        except Exception:
            return list(pares)

    def payouts(self, pares):
        out = {}
        try:
            prof = self.api.get_all_profit()
        except Exception:
            return out
        for p in pares:
            try:
                v = prof[p]["turbo"]
                v = float(v)
                out[p] = v / 100 if v > 1.5 else v
            except Exception:
                continue
        return out

    def velas(self, ativo, vela_seg, n):
        return self.api.get_candles(ativo, vela_seg, n, time.time())

    def preco_atual(self, ativo, vela_seg=60):
        v = self.api.get_candles(ativo, vela_seg, 1, time.time())
        return float(v[-1]["close"]) if v else None

    # ---------- operações ----------
    def comprar(self, valor, ativo, direcao, expiracao_min):
        if self.modo() != "PRACTICE":
            raise ErroAmbiente("tentativa de operar fora da conta demonstração bloqueada")
        with self._lock:
            ok, id_ = self.api.buy(valor, ativo, direcao, expiracao_min)
        return bool(ok), id_

    def resultado(self, id_, timeout=400):
        """Lucro líquido da operação (negativo = perda) ou None se desconhecido."""
        # Conforme a versão da biblioteca, check_win_v3/v4 devolvem lucro (float)
        # ou a tupla (status, lucro). Normalizamos as duas formas.
        for nome in ("check_win_v4", "check_win_v3"):
            fn = getattr(self.api, nome, None)
            if fn is None:
                continue
            try:
                r = fn(id_)
                if isinstance(r, (tuple, list)):
                    r = r[-1]
                if r is not None:
                    return float(r)
            except Exception:
                continue
        return None


class SimuladorLocal:
    """Corretora falsa: random walk com regimes de tendência. Útil para testar o robô."""
    nome = "Simulador local"

    def __init__(self, semente=None, payout=0.85, velocidade=1.0, inicio=None):
        self.rnd = random.Random(semente)
        self.payout = payout
        self.vel = velocidade
        self._t0_real = time.time()
        self._t0 = inicio if inicio is not None else time.time()
        self.saldo_demo = 10000.0
        self._ops = {}
        self._id = 0
        self._precos = {}
        self._con = True

    def conectar(self):
        self._con = True
        return True

    def travar_demo(self):
        return "PRACTICE"

    def modo(self):
        return "PRACTICE"

    def conectado(self):
        return self._con

    def saldo(self):
        return self.saldo_demo

    def saldos(self):
        return {"PRACTICE": self.saldo_demo, "REAL": 0.0}

    def hora_servidor(self):
        return self._t0 + (time.time() - self._t0_real) * self.vel

    def ativos_suportados(self, pares):
        return list(pares)

    def abertos(self, pares):
        return list(pares)

    def payouts(self, pares):
        return {p: self.payout for p in pares}

    def _serie(self, ativo, ate_t, vela_seg):
        """Gera série determinística por ativo até o timestamp ate_t."""
        s = self._precos.setdefault(ativo, {"t": None, "velas": []})
        rnd = random.Random(hash(ativo) & 0xFFFF)
        if s["t"] is None:
            base_t = int(self._t0 - 400 * vela_seg) // vela_seg * vela_seg
            s["t"], s["preco"], s["tend"], s["rnd"] = base_t, 1.0 + rnd.random(), 0.0, rnd
        while s["t"] + vela_seg <= ate_t:
            r = s["rnd"]
            if r.random() < 0.05:
                s["tend"] = r.choice([-1, 0, 1]) * 0.00008
            o = s["preco"]
            c = o * math.exp(s["tend"] + r.gauss(0, 0.0004))
            h = max(o, c) * (1 + abs(r.gauss(0, 0.00015)))
            l = min(o, c) * (1 - abs(r.gauss(0, 0.00015)))
            s["velas"].append({"from": s["t"], "to": s["t"] + vela_seg, "open": o, "max": h, "min": l, "close": c})
            s["preco"] = c
            s["t"] += vela_seg
        s["velas"] = s["velas"][-1000:]
        return s

    def velas(self, ativo, vela_seg, n):
        agora = self.hora_servidor()
        s = self._serie(ativo, agora, vela_seg)
        fechadas = s["velas"][-(n - 1):]
        atual_ini = int(agora) // vela_seg * vela_seg
        p = s["preco"]
        forming = {"from": atual_ini, "to": atual_ini + vela_seg, "open": p, "max": p, "min": p, "close": p}
        return fechadas + [forming]

    def preco_atual(self, ativo, vela_seg=60):
        return self._serie(ativo, self.hora_servidor(), vela_seg)["preco"]

    def comprar(self, valor, ativo, direcao, expiracao_min):
        self._id += 1
        agora = self.hora_servidor()
        fim = (int(agora) // 60 + expiracao_min) * 60
        if fim - agora < 30:
            fim += 60
        self._ops[self._id] = (valor, ativo, direcao, self.preco_atual(ativo), fim)
        return True, self._id

    def resultado(self, id_, timeout=400):
        valor, ativo, direcao, entrada, fim = self._ops[id_]
        while self.hora_servidor() < fim + 1:
            time.sleep(0.2)
        saida = self._serie(ativo, fim + 1, 60)["velas"][-1]["close"]
        if saida == entrada:
            lucro = 0.0
        elif (saida > entrada) == (direcao == "call"):
            lucro = round(valor * self.payout, 2)
        else:
            lucro = -valor
        self.saldo_demo += lucro
        return lucro
