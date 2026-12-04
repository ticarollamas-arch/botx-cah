import asyncio
import math
import os
import sys
import tempfile
from dataclasses import FrozenInstanceError

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cah import indicadores as I
from cah.agentes import (BLOQUEADO, CALL, DADOS_INSUF, DESCONECTADO, PUT, AGUARDAR, Contexto,
                         DecisionEngine, agente_cronometro)
from cah.aprendizado import Aprendizado, Logistica, ponto_equilibrio, walk_forward
from cah.config import Config, Risco
from cah.corretora import SimuladorLocal
from cah.memoria import Memoria
from cah.risco import GerenciadorRisco
from backtest import rodar, sim_velas


def velas_tendencia(n=160, passo=0.0004, ruido=0.0):
    out, p = [], 1.0
    for i in range(n):
        o = p
        c = o * (1 + passo + (ruido if i % 2 else -ruido))
        out.append(I.Vela(i * 60, o, max(o, c) * 1.00005, min(o, c) * 0.99995, c))
        p = c
    return out


# ---------- indicadores ----------
def test_ema_constante():
    assert I.ema([2.0] * 30, 9)[-1] == pytest.approx(2.0)


def test_rsi_extremos():
    assert I.rsi(list(range(1, 40))) == 100.0
    assert I.rsi(list(range(40, 1, -1))) == pytest.approx(0.0)


def test_macd_e_atr():
    v = velas_tendencia()
    m = I.macd([x.c for x in v])
    assert m["linha"] > 0
    assert I.atr(v) > 0


def test_calcular_insuficiente():
    assert I.calcular(velas_tendencia(50)) is None


def test_calcular_tendencia_alta():
    ind = I.calcular(velas_tendencia(160, ruido=0.0003))
    assert ind["tendencia"] == "alta"
    assert ind["ema9"] > ind["ema21"] > ind["ema50"]


def test_normalizar_formato_iqoption():
    v = I.normalizar([{"from": 60, "open": 1, "max": 2, "min": 0.5, "close": 1.5},
                      {"from": 0, "open": 1, "max": 1, "min": 1, "close": 1}, {"lixo": 1}])
    assert [x.t for x in v] == [0, 60]


# ---------- risco ----------
def test_risco_imutavel():
    r = Risco()
    with pytest.raises(FrozenInstanceError):
        r.entrada = 2.0


def test_sem_martingale_entrada_fixa():
    g = GerenciadorRisco(Risco())
    for _ in range(2):
        g.abrir()
        g.registrar(-1.0)
        assert g.valor_entrada() == 1.0


def test_stop_loss_e_derrotas():
    g = GerenciadorRisco(Risco())
    for _ in range(3):
        g.abrir()
        g.registrar(-1.0)
    assert any("stop loss" in m for m in g.bloqueios(0.85))
    assert any("derrotas" in m for m in g.bloqueios(0.85))
    assert g.limite_do_dia()


def test_stop_gain():
    g = GerenciadorRisco(Risco())
    for _ in range(6):
        g.abrir()
        g.registrar(0.85)
    assert any("stop gain" in m for m in g.bloqueios(0.85))


def test_sem_operacao_concorrente():
    g = GerenciadorRisco(Risco())
    g.abrir()
    with pytest.raises(RuntimeError):
        g.abrir()
    assert any("andamento" in m for m in g.bloqueios(0.85))


def test_payout_e_resultado_desconhecido():
    g = GerenciadorRisco(Risco())
    assert any("payout indisponível" in m for m in g.bloqueios(None))
    assert any("abaixo do mínimo" in m for m in g.bloqueios(0.5))
    g.abrir()
    g.registrar(None)
    assert any("desconhecido" in m for m in g.bloqueios(0.85))


# ---------- motor de decisão ----------
def ctx(velas, **kw):
    base = dict(ativo="X", velas=velas, agora=velas[-1].t + 60 + 1, payout=0.85)
    base.update(kw)
    return Contexto(**base)


def test_desconectado():
    e = DecisionEngine(GerenciadorRisco(Risco()))
    assert e.decidir(ctx(velas_tendencia(), conectado=False)).estado == DESCONECTADO


def test_bloqueado_por_risco():
    g = GerenciadorRisco(Risco())
    g.resultado_desconhecido = True
    assert DecisionEngine(g).decidir(ctx(velas_tendencia())).estado == BLOQUEADO


def test_dados_insuficientes():
    e = DecisionEngine(GerenciadorRisco(Risco()))
    assert e.decidir(ctx(velas_tendencia(60))).estado == DADOS_INSUF


def test_dados_desatualizados():
    v = velas_tendencia()
    d = DecisionEngine(GerenciadorRisco(Risco())).decidir(ctx(v, agora=v[-1].t + 600 + 1))
    assert d.estado == DADOS_INSUF


def test_fora_da_janela():
    v = velas_tendencia()
    d = DecisionEngine(GerenciadorRisco(Risco())).decidir(ctx(v, agora=v[-1].t + 60 + 30))
    assert d.estado == AGUARDAR


def test_decisao_tem_campos_obrigatorios():
    v = velas_tendencia(160, ruido=0.0003)
    d = DecisionEngine(GerenciadorRisco(Risco())).decidir(ctx(v))
    assert d.estado in (CALL, PUT, AGUARDAR)
    assert d.justificativa and d.ativo == "X" and d.timestamp and d.expiracao_min == 1
    assert "RSI" in d.indicadores
    assert not any("%" in f and "confian" in f.lower() for f in d.favor)


def test_cronometro_latencia():
    v = velas_tendencia()
    p = agente_cronometro(ctx(v, latencia=5.0))
    assert p.voto == "bloqueia"


# ---------- aprendizado ----------
def test_ponto_equilibrio():
    assert ponto_equilibrio(0.85) == pytest.approx(0.5405, abs=1e-3)


def test_logistica_aprende_padrao_simples():
    X = [[i / 100] for i in range(-100, 100)]
    y = [1 if x[0] > 0 else 0 for x in X]
    m = Logistica().treinar(X, y)
    assert m.acuracia(X, y) > 0.9


def test_walk_forward_e_aleatorio_desligado():
    import random
    rnd = random.Random(0)
    mem = Memoria(":memory:")
    ap = Aprendizado(mem, min_amostras=50)
    X = [[rnd.random() for _ in range(3)] for _ in range(300)]
    y = [rnd.randint(0, 1) for _ in X]
    tr, te = walk_forward(X, y)
    assert te is not None and 0.3 < te < 0.7
    assert "desligado" in ap.reavaliar()  # sem amostras na memória


def test_aprendizado_veta_ativo_ruim():
    mem = Memoria(":memory:")
    from cah.agentes import Decisao
    for i in range(25):
        d = Decisao(CALL, "RUIM", 1_700_000_000 + i * 60, 1, "t", features=[0.1])
        d.resultado = "WIN" if i < 5 else "LOSS"
        mem.registrar(d)
    ok, motivo = Aprendizado(mem).avaliar("RUIM", 12, [0.1])
    assert not ok and "abaixo do equilíbrio" in motivo


# ---------- simulador / backtest ----------
def test_simulador_velas_e_operacao():
    s = SimuladorLocal(semente=1, velocidade=600)
    v = I.normalizar(s.velas("EURUSD", 60, 160))
    assert len(v) >= 150
    ok, oid = s.comprar(1.0, "EURUSD", "call", 1)
    assert ok
    assert s.resultado(oid) in (0.0, 0.85, -1.0)


def test_backtest_respeita_stop_diario():
    cfg = Config()
    velas = sim_velas(1500, semente=3)
    ops, _ = rodar(velas, cfg)
    from collections import defaultdict
    from datetime import datetime
    por_dia = defaultdict(float)
    for i, _, lucro, _ in ops:
        por_dia[datetime.fromtimestamp(velas[i].t).date()] += lucro
    for v in por_dia.values():
        assert v >= -cfg.risco.stop_loss - 1e-9


def test_memoria_estado_do_dia():
    mem = Memoria(":memory:")
    from cah.agentes import Decisao
    import time
    for lucro in (-1.0, -1.0):
        d = Decisao(PUT, "A", time.time(), 1, "t")
        d.resultado, d.lucro = "LOSS", lucro
        mem.registrar(d)
    total, dia, seguidas, desc = mem.estado_do_dia(time.time() - 3600)
    assert dia == -2.0 and seguidas == 2 and not desc


def test_robo_ciclo_completo_no_simulador():
    """Integração: o robô roda alguns ciclos no simulador e para sozinho."""
    import main as M
    from dataclasses import replace
    with tempfile.TemporaryDirectory() as d:
        cfg = replace(Config(), db=os.path.join(d, "t.db"), voz=False)
        robo = M.Robo(cfg, SimuladorLocal(semente=2, velocidade=120), Memoria(cfg.db), M.Voz(False), painel=False)

        async def run():
            t = asyncio.create_task(robo.ciclo())
            await asyncio.sleep(4)
            robo.tecla("q")
            await asyncio.wait_for(t, 20)
        asyncio.run(run())
        assert robo.auth_ok and robo.ativo
        n = robo.memoria.db.execute("SELECT COUNT(*) FROM decisoes").fetchone()[0]
        assert n >= 3
        assert robo.estado in ("PARADO", "BLOQUEADO")


def test_painel_cabe_na_tela_do_celular(monkeypatch):
    import main as M
    from dataclasses import replace
    from cah.painel import render, visivel
    monkeypatch.setenv("COLUMNS", "40")
    with tempfile.TemporaryDirectory() as d:
        cfg = replace(Config(), db=os.path.join(d, "t.db"), voz=False)
        robo = M.Robo(cfg, SimuladorLocal(semente=1), Memoria(cfg.db), M.Voz(False), painel=True)
        robo.velas = velas_tendencia()
        robo.mensagem = "uma mensagem bem comprida " * 10
        robo.ultima_decisao = DecisionEngine(robo.risco).decidir(ctx(velas_tendencia(160, ruido=0.0003)))
        quadro = render(robo)
        for linha in quadro.split("\n"):
            assert visivel(linha) <= 40


def test_login_pede_email_e_senha(monkeypatch, capsys):
    """Simula a biblioteca da IQ Option para conferir que e-mail E senha são pedidos."""
    import types
    import main as M
    recebido = {}

    class FakeIQ:
        def __init__(self, email, senha):
            recebido["email"], recebido["senha"] = email, senha
        def connect(self): return True, None
        def change_balance(self, m): recebido["conta"] = m
        def get_balance_mode(self): return "PRACTICE"
        def get_balance(self): return 10000.0

    mod = types.ModuleType("iqoptionapi.stable_api")
    mod.IQ_Option = FakeIQ
    monkeypatch.setitem(sys.modules, "iqoptionapi", types.ModuleType("iqoptionapi"))
    monkeypatch.setitem(sys.modules, "iqoptionapi.stable_api", mod)
    monkeypatch.setenv("IQ_EMAIL", "seu_email@exemplo.com")   # placeholder antigo deve ser ignorado
    entradas = iter(["carol@teste.com"])
    perguntas = []
    monkeypatch.setattr("builtins.input", lambda p="": perguntas.append(p) or next(entradas))
    monkeypatch.setattr(M.getpass, "getpass", lambda p="": perguntas.append(p) or "minhasenha")
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    c = M.tela_login()
    assert c is not None and c.ja_conectado
    assert recebido == {"email": "carol@teste.com", "senha": "minhasenha", "conta": "PRACTICE"}
    assert any("E-mail" in p for p in perguntas) and any("Senha" in p for p in perguntas)
    assert "exemplo" not in " ".join(perguntas)



def _groq_falso(modelos=("openai/gpt-oss-20b",), chave="gsk_teste"):
    import json, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        ultimo = None
        def log_message(self, *a): pass
        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def _auth(self):
            if self.headers.get("Authorization") != f"Bearer {chave}":
                self._json({"error": "invalid key"}, 401); return False
            return True
        def do_GET(self):
            if self._auth():
                self._json({"data": [{"id": m} for m in modelos]})
        def do_POST(self):
            if not self._auth():
                return
            H.ultimo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self._json({"choices": [{"message": {"role": "assistant",
                        "content": "Entrada de venda: tendência de baixa confirmada."}}]})
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, H


def _env_groq(monkeypatch, srv, chave="gsk_teste"):
    monkeypatch.setenv("GROQ_API_KEY", chave)
    monkeypatch.setenv("IA_ATIVA", "1")
    monkeypatch.setenv("GROQ_URL", f"http://127.0.0.1:{srv.server_port}/openai/v1")
    monkeypatch.delenv("GROQ_MODELO", raising=False)


def test_groq_explica_sem_decidir(monkeypatch):
    from cah.ia import IA
    from cah.agentes import Decisao
    srv, H = _groq_falso()
    _env_groq(monkeypatch, srv)
    ia = IA()
    ok, msg = ia.verificar()
    assert ok and ia.status == "online"
    d = Decisao(PUT, "EURUSD", 1.7e9, 1, "rompimento de baixa", favor=["MACD negativo"])
    assert "baixa" in ia.explicar_decisao(d)
    assert H.ultimo["model"] == "openai/gpt-oss-20b"
    assert H.ultimo["messages"][0]["role"] == "system"
    assert d.estado == PUT          # a IA não altera a decisão
    srv.shutdown()


def test_groq_chave_errada_modelo_ausente_offline(monkeypatch):
    from cah.ia import IA
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert IA().verificar()[0] is False                     # sem chave → desligada
    srv, _ = _groq_falso()
    _env_groq(monkeypatch, srv, chave="gsk_errada")
    ia = IA()
    ok, msg = ia.verificar()
    assert not ok and ia.status == "chave inválida" and ia.gerar("x") is None
    srv.shutdown()
    srv, _ = _groq_falso(modelos=("openai/gpt-oss-120b", "openai/gpt-oss-20b-v2"))
    _env_groq(monkeypatch, srv)
    ok, msg = IA().verificar()
    assert not ok and "GROQ_MODELO" in msg
    srv.shutdown()
    monkeypatch.setenv("GROQ_URL", "http://127.0.0.1:9/openai/v1")
    assert IA().verificar()[0] is False                     # offline → robô segue sem IA


def test_saldos_demo_e_real_separados():
    from cah.corretora import CorretoraIQ

    class FakeAPI:
        def get_balances(self):
            return {"msg": [{"type": 1, "amount": 0}, {"type": 4, "amount": 9876.5}, {"type": 2, "amount": 5}]}
        def get_balance_mode(self): return "PRACTICE"
    c = CorretoraIQ.__new__(CorretoraIQ)
    c.api = FakeAPI()
    assert c.saldos() == {"REAL": 0.0, "PRACTICE": 9876.5}
    assert c.saldo() == 9876.5            # o robô usa SEMPRE o saldo de prática


def test_saldo_demo_atualiza_depois_da_operacao():
    import main as M
    from dataclasses import replace
    from cah.agentes import Decisao
    with tempfile.TemporaryDirectory() as d:
        cfg = replace(Config(), db=os.path.join(d, "t.db"), voz=False)
        sim = SimuladorLocal(semente=5, velocidade=600)
        robo = M.Robo(cfg, sim, Memoria(cfg.db), M.Voz(False), painel=False)

        async def run():
            await robo.conectar()
            antes = robo.saldo_demo
            dec = Decisao(CALL, "EURUSD", sim.hora_servidor(), 1, "teste")
            await robo.operar(dec, robo.memoria.registrar(dec))
            return antes
        antes = asyncio.run(run())
        assert robo.saldo_real == 0.0
        assert robo.saldo_demo == antes + robo.risco.lucro_dia
