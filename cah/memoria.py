"""Memória histórica em SQLite: todas as decisões, hipóteses e resultados."""
import json
import os
import sqlite3
from datetime import datetime

ESQUEMA = """
CREATE TABLE IF NOT EXISTS decisoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL, ativo TEXT, estado TEXT, direcao TEXT, expiracao INTEGER,
    justificativa TEXT, favor TEXT, contra TEXT, indicadores TEXT,
    qualidade TEXT, padrao TEXT, features TEXT,
    resultado TEXT, lucro REAL, hora INTEGER, origem TEXT DEFAULT 'live'
);
CREATE INDEX IF NOT EXISTS ix_ativo_hora ON decisoes(ativo, hora);
"""


class Memoria:
    def __init__(self, caminho):
        if caminho != ":memory:":
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
        self.db = sqlite3.connect(caminho, check_same_thread=False)
        self.db.executescript(ESQUEMA)

    def registrar(self, dec, origem="live") -> int:
        cur = self.db.execute(
            "INSERT INTO decisoes (ts, ativo, estado, direcao, expiracao, justificativa, favor, contra,"
            " indicadores, qualidade, padrao, features, resultado, lucro, hora, origem)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (dec.timestamp, dec.ativo, dec.estado, dec.direcao, dec.expiracao_min, dec.justificativa,
             json.dumps(dec.favor, ensure_ascii=False), json.dumps(dec.contra, ensure_ascii=False),
             json.dumps(dec.indicadores, ensure_ascii=False, default=str), dec.qualidade, dec.padrao,
             json.dumps(dec.features) if dec.features else None, dec.resultado, dec.lucro,
             datetime.fromtimestamp(dec.timestamp).hour, origem))
        self.db.commit()
        return cur.lastrowid

    def atualizar_resultado(self, id_, resultado, lucro):
        self.db.execute("UPDATE decisoes SET resultado=?, lucro=? WHERE id=?", (resultado, lucro, id_))
        self.db.commit()

    def amostras(self, origens=("live", "backtest")):
        q = ("SELECT features, resultado, ts FROM decisoes WHERE features IS NOT NULL"
             " AND resultado IN ('WIN','LOSS') AND origem IN (%s) ORDER BY ts" % ",".join("?" * len(origens)))
        return [(json.loads(f), 1 if r == "WIN" else 0) for f, r, _ in self.db.execute(q, origens)]

    def estatistica(self, ativo=None, hora=None, origens=("live", "backtest")):
        q = "SELECT SUM(resultado='WIN'), SUM(resultado='LOSS') FROM decisoes WHERE resultado IN ('WIN','LOSS')"
        args = []
        if ativo:
            q += " AND ativo=?"
            args.append(ativo)
        if hora is not None:
            q += " AND hora=?"
            args.append(hora)
        q += " AND origem IN (%s)" % ",".join("?" * len(origens))
        w, l = self.db.execute(q, (*args, *origens)).fetchone()
        return int(w or 0), int(l or 0)

    def ultimas(self, n=6):
        return self.db.execute(
            "SELECT ts, ativo, estado, justificativa, resultado, lucro FROM decisoes"
            " WHERE origem='live' AND direcao IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)).fetchall()

    def estado_do_dia(self, inicio_dia_ts):
        """Para o stop diário não zerar quando o robô é reiniciado."""
        lucro_total = self.db.execute(
            "SELECT COALESCE(SUM(lucro),0) FROM decisoes WHERE origem='live' AND lucro IS NOT NULL").fetchone()[0]
        linhas = self.db.execute(
            "SELECT resultado, lucro FROM decisoes WHERE origem='live' AND ts>=? AND resultado IN"
            " ('WIN','LOSS','EMPATE','DESCONHECIDO') ORDER BY id", (inicio_dia_ts,)).fetchall()
        lucro_dia = sum(l or 0 for _, l in linhas)
        seguidas = 0
        for r, _ in linhas:
            seguidas = seguidas + 1 if r == "LOSS" else 0 if r == "WIN" else seguidas
        desconhecido = any(r == "DESCONHECIDO" for r, _ in linhas[-1:])
        return float(lucro_total), float(lucro_dia), seguidas, desconhecido
