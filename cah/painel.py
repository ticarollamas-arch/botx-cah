"""Painel no terminal (fundo escuro, detalhes roxos), atualizado a cada segundo."""
import shutil
from datetime import datetime

R = "\033[0m"
ROXO = "\033[38;5;141m"
ROXO_F = "\033[1;38;5;135m"
VERDE = "\033[38;5;82m"
VERM = "\033[38;5;203m"
CINZA = "\033[38;5;245m"
AMAR = "\033[38;5;221m"
LIMPA = "\033[H\033[J"


def cor_estado(e):
    return {"OPERANDO": VERDE, "ANALISANDO": VERDE, "AGUARDANDO_RESULTADO": AMAR,
            "PAUSADO": AMAR, "BLOQUEADO": VERM, "DESCONECTADO": VERM, "PARADO": VERM}.get(e, ROXO)


def grafico(velas, largura=40, altura=9):
    vs = velas[-largura:]
    if len(vs) < 2:
        return ["(sem velas)"]
    hi, lo = max(v.h for v in vs), min(v.l for v in vs)
    rng = (hi - lo) or 1e-9
    lin = lambda p: int(round((hi - p) / rng * (altura - 1)))
    grade = [[" "] * len(vs) for _ in range(altura)]
    for x, v in enumerate(vs):
        top, bot = lin(v.h), lin(v.l)
        co, cc = lin(max(v.o, v.c)), lin(min(v.o, v.c))
        cor = VERDE if v.c >= v.o else VERM
        for y in range(top, bot + 1):
            ch = "█" if co <= y <= cc else "│"
            grade[y][x] = cor + ch + R
    linhas = ["".join(l) for l in grade]
    linhas[0] += f" {CINZA}{hi:.5f}{R}"
    linhas[-1] += f" {CINZA}{lo:.5f}{R}"
    return linhas


def render(s) -> str:
    """s = objeto Robo (main.py)."""
    larg = min(shutil.get_terminal_size((60, 30)).columns, 80)
    r = s.risco
    agora = datetime.fromtimestamp(s.hora)
    fecha = s.cfg.vela_seg - (s.hora % s.cfg.vela_seg)
    linha = ROXO + "─" * larg + R
    out = [LIMPA, ROXO_F + " CONVITES CAH  ·  IA BOT  ·  CONTA DEMO".ljust(larg) + R, linha]
    out.append(f" Robô: {cor_estado(s.estado)}{s.estado}{R}   Login: {VERDE if s.auth_ok else VERM}{'OK' if s.auth_ok else 'NÃO'}{R}"
               f"   Corretora: {VERDE if s.conectado else VERM}{'conectada' if s.conectado else 'offline'}{R} {CINZA}({s.corretora.nome}){R}")
    out.append(f" {ROXO}⏱ {agora:%H:%M:%S}{R}  vela fecha em {AMAR}{fecha:4.1f}s{R}   Ativo: {ROXO_F}{s.ativo or '-'}{R}"
               f"  payout: {(f'{s.payout*100:.0f}%') if s.payout else '-'}   voz: {'on' if s.voz.ativa else 'off'}")
    out.append(linha)
    for l in grafico(s.velas, largura=max(20, larg - 14)):
        out.append(" " + l)
    out.append(linha)
    acc = r.assertividade
    pl = r.lucro_dia
    out.append(f" Saldo virtual: {ROXO_F}R$ {r.saldo_virtual:.2f}{R}   Saldo demo corretora: {s.saldo_demo if s.saldo_demo is not None else '-'}")
    out.append(f" Hoje: {(VERDE if pl >= 0 else VERM)}{pl:+.2f}{R}   W/L/E: {r.vitorias}/{r.derrotas}/{r.empates}"
               f"   Assertividade: {f'{acc:.0%}' if acc is not None else '-'}   Drawdown máx: {r.drawdown_max:.2f}")
    out.append(f" {CINZA}Limites → entrada fixa {r.r.entrada:.2f} | stop gain +{r.r.stop_gain:.2f} | stop loss -{r.r.stop_loss:.2f}"
               f" | máx {r.r.max_derrotas_seguidas} derrotas seguidas (agora {r.derrotas_seguidas}) | sem martingale{R}")
    out.append(linha)
    d = s.ultima_decisao
    if d:
        cor = VERDE if d.estado.startswith(("CALL", "PUT")) else AMAR if d.estado == "AGUARDAR" else VERM
        out.append(f" Decisão: {cor}{d.estado}{R} {CINZA}{datetime.fromtimestamp(d.timestamp):%H:%M:%S}{R}")
        out.append(f"  {d.justificativa[:larg*2]}")
        for f in d.favor[:3]:
            out.append(f"  {VERDE}+{R} {f[:larg-4]}")
        for c in d.contra[:3]:
            out.append(f"  {VERM}-{R} {c[:larg-4]}")
    out.append(linha)
    out.append(f" {ROXO}Histórico{R}")
    for ts, ativo, estado, just, res, lucro in s.memoria.ultimas(5):
        if not estado.startswith(("CALL", "PUT")):
            continue
        cor = VERDE if res == "WIN" else VERM if res == "LOSS" else AMAR
        out.append(f"  {datetime.fromtimestamp(ts):%H:%M} {ativo:<11} {estado[:4]} {cor}{res or '...':<6}{R} {lucro if lucro is not None else ''}")
    out.append(f" {CINZA}Aprendizado: {s.aprendizado.relatorio[:larg*2]}{R}")
    out.append(linha)
    out.append(f" {ROXO}[p]{R} pausar/continuar  {ROXO}[v]{R} voz  {VERM}[x]{R} PARADA DE EMERGÊNCIA  {ROXO}[q]{R} sair")
    if s.mensagem:
        out.append(f" {AMAR}{s.mensagem[:larg*2]}{R}")
    return "\n".join(out)
