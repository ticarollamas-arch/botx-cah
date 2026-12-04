"""Painel no terminal (fundo escuro, detalhes roxos), atualizado a cada segundo.
Feito para caber na tela do celular em pé: nenhuma linha passa da largura do terminal."""
import re
import shutil
from datetime import datetime

R = "\033[0m"
ROXO = "\033[38;5;141m"
ROXO_F = "\033[1;38;5;135m"
VERDE = "\033[38;5;82m"
VERM = "\033[38;5;203m"
CINZA = "\033[38;5;245m"
AMAR = "\033[38;5;221m"
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def visivel(s):
    return len(_ANSI.sub("", s))


def cortar(s, larg):
    """Corta pela largura VISÍVEL, preservando as cores."""
    out, vis, i = [], 0, 0
    while i < len(s):
        m = _ANSI.match(s, i)
        if m:
            out.append(m.group())
            i = m.end()
            continue
        if vis < larg:
            out.append(s[i])
            vis += 1
        i += 1
    return "".join(out) + R


def quebrar(texto, larg, recuo="  "):
    """Quebra texto puro em linhas que cabem na tela (máx. 2 linhas)."""
    palavras, linhas, atual = texto.split(), [], recuo
    for p in palavras:
        if len(atual) + len(p) + 1 > larg and atual.strip():
            linhas.append(atual)
            atual = recuo
        atual += ("" if atual == recuo else " ") + p
    if atual.strip():
        linhas.append(atual)
    return linhas[:2]


def cor_estado(e):
    return {"ANALISANDO": VERDE, "AGUARDANDO_RESULTADO": AMAR, "PAUSADO": AMAR,
            "BLOQUEADO": VERM, "DESCONECTADO": VERM, "PARADO": VERM}.get(e, ROXO)


def grafico(velas, largura=30, altura=8):
    vs = velas[-largura:]
    if len(vs) < 2:
        return ["  (aguardando velas)"]
    hi, lo = max(v.h for v in vs), min(v.l for v in vs)
    rng = (hi - lo) or 1e-9
    lin = lambda p: int(round((hi - p) / rng * (altura - 1)))
    grade = [[" "] * len(vs) for _ in range(altura)]
    for x, v in enumerate(vs):
        top, bot = lin(v.h), lin(v.l)
        co, cc = lin(max(v.o, v.c)), lin(min(v.o, v.c))
        cor = VERDE if v.c >= v.o else VERM
        for y in range(top, bot + 1):
            grade[y][x] = cor + ("█" if co <= y <= cc else "│") + R
    linhas = [" " + "".join(l) for l in grade]
    linhas[0] += f" {CINZA}{hi:.5f}{R}"
    linhas[-1] += f" {CINZA}{lo:.5f}{R}"
    return linhas


def render(s) -> str:
    """s = objeto Robo (main.py). Retorna o quadro inteiro, sem piscar a tela."""
    larg = max(30, min(shutil.get_terminal_size((44, 30)).columns, 70))
    r = s.risco
    agora = datetime.fromtimestamp(s.hora)
    fecha = s.cfg.vela_seg - (s.hora % s.cfg.vela_seg)
    sep = ROXO + "─" * larg + R
    L = [ROXO_F + " CONVITES CAH · IA BOT" + R, f" {AMAR}CONTA DEMO{R}  {CINZA}{s.corretora.nome}{R}", sep]
    L.append(f" Robô: {cor_estado(s.estado)}{s.estado}{R}")
    L.append(f" Login {VERDE+'OK' if s.auth_ok else VERM+'NÃO'}{R}  Corretora {VERDE+'online' if s.conectado else VERM+'offline'}{R}")
    L.append(f" {ROXO}⏱ {agora:%H:%M:%S}{R}  vela fecha em {AMAR}{fecha:2.0f}s{R}")
    pay = f"{s.payout*100:.0f}%" if s.payout else "-"
    L.append(f" Par {ROXO_F}{s.ativo or '-'}{R}  payout {pay}  voz {'on' if s.voz.ativa else 'off'}")
    L.append(sep)
    L += grafico(s.velas, largura=max(15, larg - 10))
    L.append(sep)
    acc = f"{r.assertividade:.0%}" if r.assertividade is not None else "-"
    pl = r.lucro_dia
    L.append(f" Saldo virtual {ROXO_F}R$ {r.saldo_virtual:.2f}{R}")
    demo = f"{s.saldo_demo:.2f}" if s.saldo_demo is not None else "-"
    real = f"{s.saldo_real:.2f}" if getattr(s, "saldo_real", None) is not None else "-"
    L.append(f" {VERDE}DEMO {demo}{R}  {CINZA}real {real} (não usado){R}")
    L.append(f" Hoje {VERDE if pl >= 0 else VERM}{pl:+.2f}{R}  W/L/E {r.vitorias}/{r.derrotas}/{r.empates}  acerto {acc}")
    L.append(f" Drawdown máx {r.drawdown_max:.2f}  derrotas seguidas {r.derrotas_seguidas}/{r.r.max_derrotas_seguidas}")
    L.append(f" {CINZA}Entrada {r.r.entrada:.2f} · stop +{r.r.stop_gain:.0f}/-{r.r.stop_loss:.0f} · sem gale{R}")
    L.append(sep)
    d = s.ultima_decisao
    if d:
        cor = VERDE if d.direcao else AMAR if d.estado == "AGUARDAR" else VERM
        L.append(f" {cor}{d.estado}{R} {CINZA}{datetime.fromtimestamp(d.timestamp):%H:%M:%S}{R}")
        L += quebrar(d.justificativa, larg)
        for f in d.favor[:2]:
            L.append(f" {VERDE}+{R} {f}")
        for c in d.contra[:2]:
            L.append(f" {VERM}-{R} {c}")
        L.append(sep)
    ia = getattr(s, "ia", None)
    if ia is not None and ia.ativa:
        cor = VERDE if ia.status == "online" else VERM
        L.append(f" {ROXO}IA {ia.nome}{R} {cor}{ia.status}{R} {CINZA}{ia.modelo}{R}")
        if s.ia_texto:
            L += quebrar(s.ia_texto, larg)
        L.append(sep)
    ops = [x for x in s.memoria.ultimas(4)]
    if ops:
        L.append(f" {ROXO}Últimas entradas{R}")
        for ts, ativo, estado, _, res, lucro in ops:
            cor = VERDE if res == "WIN" else VERM if res == "LOSS" else AMAR
            L.append(f"  {datetime.fromtimestamp(ts):%H:%M} {ativo} {estado[:4]} {cor}{res or '...'}{R} {'' if lucro is None else f'{lucro:+.2f}'}")
        L.append(sep)
    L.append(f" {ROXO}p{R} pausar  {ROXO}v{R} voz  {VERM}x{R} emergência  {ROXO}q{R} sair")
    if s.mensagem:
        L += [AMAR + l + R for l in quebrar(s.mensagem, larg, " ")]
    # \033[H volta ao topo; \033[K limpa o resto de cada linha; \033[J limpa abaixo → sem bagunça
    return "\033[H" + "\n".join(cortar(l, larg) + "\033[K" for l in L) + "\n\033[J"
