#!/usr/bin/env python3
"""CONVITES CAH — IA Bot autônomo (somente conta DEMONSTRAÇÃO).

  python main.py --simulador          # testa sem internet/login
  python main.py                      # IQ Option, conta PRACTICE
Teclas: p = pausar/continuar | v = voz | x = parada de emergência | q = sair
"""
import argparse
import asyncio
import getpass
import os
import sys
import time
from datetime import date, datetime

from cah import auth_externa
from cah.agentes import BLOQUEADO, DADOS_INSUF, DESCONECTADO, Contexto, DecisionEngine
from cah.aprendizado import Aprendizado
from cah.config import BASE, carregar, ler_env
from cah.ia import IA
from cah.corretora import CorretoraIQ, ErroAmbiente, ErroAutenticacao, SimuladorLocal
from cah.indicadores import normalizar
from cah.memoria import Memoria
from cah.painel import render
from cah.risco import GerenciadorRisco
from cah.voz import Voz, frase_hora


class Parada(Exception):
    """Interrupção obrigatória da máquina de estados."""


class Robo:
    def __init__(self, cfg, corretora, memoria, voz, painel=True):
        self.cfg, self.corretora, self.memoria, self.voz = cfg, corretora, memoria, voz
        self.risco = GerenciadorRisco(cfg.risco)
        inicio_dia = datetime.combine(date.today(), datetime.min.time()).timestamp()
        total, dia, seguidas, desconhecido = memoria.estado_do_dia(inicio_dia)
        self.risco.saldo_virtual = cfg.risco.banca_inicial + total
        self.risco.pico = max(self.risco.pico, self.risco.saldo_virtual)
        self.risco.lucro_dia, self.risco.derrotas_seguidas = dia, seguidas
        self.risco.resultado_desconhecido = desconhecido
        self.aprendizado = Aprendizado(memoria, cfg.risco.payout_referencia, cfg.min_amostras_ml)
        self.engine = DecisionEngine(self.risco, self.aprendizado)
        self.painel = painel
        self.vel = getattr(corretora, "vel", 1.0)
        self.lock = asyncio.Lock()
        self.estado = "INICIANDO"
        self.auth_ok = False
        self.conectado = False
        self.ativo, self.payout = None, None
        self.velas, self.ultima_decisao = [], None
        self.saldo_demo = None
        self.saldo_real = None
        self.hora = time.time()
        self.mensagem = ""
        self.ia = IA()
        self.ia_texto = ""
        self._tarefas_ia = set()
        self.pausado = False
        self.parar = False
        self._ult_troca = 0
        self._ult_hora_falada = None
        self._resultados = 0
        self._log = open(os.path.join(os.path.dirname(cfg.db), "robo.log"), "a", encoding="utf-8")

    # ---------- utilidades ----------
    async def chamar(self, fn, *a, timeout=30):
        return await asyncio.wait_for(asyncio.to_thread(fn, *a), timeout=timeout)

    def log(self, msg):
        self.mensagem = msg
        linha = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
        self._log.write(linha + "\n")
        self._log.flush()
        if not self.painel:
            print(linha, flush=True)

    async def dormir(self, seg_servidor):
        fim = time.time() + seg_servidor / self.vel
        while time.time() < fim and not self.parar:
            await asyncio.sleep(min(0.25, max(0.0, fim - time.time())))

    # ---------- etapas ----------
    async def conectar(self):
        ok, motivo = auth_externa.validar()
        self.log(motivo)
        if not ok:
            raise Parada(f"erro de autenticação: {motivo}")
        try:
            if not getattr(self.corretora, "ja_conectado", False):   # tela_login já conectou
                await self.chamar(self.corretora.conectar, timeout=60)
        except ErroAutenticacao as e:
            raise Parada(f"erro de autenticação: {e}")
        except ErroAmbiente as e:
            raise Parada(f"ambiente diferente do demonstrativo: {e}")
        self.auth_ok = True
        modo = await self.chamar(self.corretora.modo)
        if modo != "PRACTICE":
            raise Parada(f"ambiente diferente do demonstrativo ({modo})")
        self.conectado = True
        await self.atualizar_saldos()
        self.log(f"Conectado. Operando na DEMO: {self.saldo_demo} | Real (não usado): {self.saldo_real}")

    async def reconectar(self):
        for tentativa in range(1, 4):
            self.estado = "DESCONECTADO"
            self.log(f"Conexão perdida. Reconectando ({tentativa}/3)...")
            try:
                await self.chamar(self.corretora.conectar, timeout=60)
                if await self.chamar(self.corretora.modo) != "PRACTICE":
                    raise Parada("ambiente diferente do demonstrativo após reconexão")
                self.conectado = True
                return True
            except Parada:
                raise
            except Exception as e:
                self.log(f"Falha ao reconectar: {e}")
                await self.dormir(10 * tentativa)
        return False

    async def escolher_ativo(self, forcar=False):
        if not forcar and time.time() - self._ult_troca < self.cfg.reavaliar_pares_min * 60 / self.vel and self.ativo:
            return
        self._ult_troca = time.time()
        suportados = self.corretora.ativos_suportados(self.cfg.pares)
        abertos = await self.chamar(self.corretora.abertos, suportados, timeout=60)
        pays = await self.chamar(self.corretora.payouts, abertos, timeout=60)
        cand = []
        for p in abertos:
            pay = pays.get(p)
            if pay is None or pay < self.cfg.risco.payout_minimo:
                continue
            w, l = self.memoria.estatistica(ativo=p)
            cand.append((pay, (w / (w + l)) if w + l >= 20 else 0.5, p))
        cand.sort(reverse=True)
        if not cand:
            self.ativo, self.payout = None, None
            self.log("Nenhum par aberto com payout suficiente agora.")
            return
        pay, _, novo = cand[0]
        if novo != self.ativo:
            self.voz.falar(f"Trocando para {novo.replace('-OTC', ' OTC')}, payout {pay*100:.0f} por cento.")
            self.log(f"Par escolhido: {novo} (payout {pay*100:.0f}%) entre {len(cand)} disponíveis")
        self.ativo, self.payout = novo, pay

    async def atualizar_saldos(self):
        try:
            s = await self.chamar(self.corretora.saldos)
        except Exception:
            return
        if s.get("PRACTICE") is not None:
            self.saldo_demo = s["PRACTICE"]
        if s.get("REAL") is not None:
            self.saldo_real = s["REAL"]

    async def saldo_loop(self):
        """Atualiza os saldos da corretora a cada 15 s (só quando não há operação aberta)."""
        while not self.parar:
            for _ in range(15):
                if self.parar:
                    return
                await asyncio.sleep(1)
            if self.conectado and not self.risco.pendente:
                await self.atualizar_saldos()

    def ia_em_segundo_plano(self, fn, *a, falar=False):
        """Chama a Groq sem travar o robô. A IA só explica; nunca decide."""
        if self.ia.status != "online":
            return
        async def tarefa():
            try:
                txt = await asyncio.wait_for(asyncio.to_thread(fn, *a), timeout=self.ia.timeout + 5)
            except Exception:
                txt = None
            if txt:
                self.ia_texto = txt
                self.log(f"IA: {txt}")
                if falar:
                    self.voz.falar(txt)
        t = asyncio.create_task(tarefa())
        self._tarefas_ia.add(t)
        t.add_done_callback(self._tarefas_ia.discard)

    def falar_hora(self):
        agora = datetime.fromtimestamp(self.hora)
        slot = (agora.hour * 60 + agora.minute) // self.cfg.falar_hora_min
        if slot != self._ult_hora_falada:
            self._ult_hora_falada = slot
            self.voz.falar(frase_hora(agora, self.ativo))

    async def esperar_vela(self):
        self.hora = await self.chamar(self.corretora.hora_servidor)
        falta = self.cfg.vela_seg - (self.hora % self.cfg.vela_seg)
        await self.dormir(falta + 0.3)

    async def operar(self, dec, id_dec):
        async with self.lock:                  # nunca duas operações ao mesmo tempo
            self.risco.abrir()
            self.estado = "AGUARDANDO_RESULTADO"
            valor = self.risco.valor_entrada()  # sempre fixo
            nome = dec.ativo.replace("-OTC", " OTC")
            self.voz.falar(f"Nova hipótese registrada. {dec.direcao.upper()} em {nome}.")
            self.log(f"ENTRADA {dec.estado} {dec.ativo} R$ {valor:.2f} exp {dec.expiracao_min}min — {dec.justificativa}")
            try:
                ok, oid = await self.chamar(self.corretora.comprar, valor, dec.ativo, dec.direcao, dec.expiracao_min)
            except ErroAmbiente as e:
                self.risco.pendente = False
                raise Parada(str(e))
            except Exception as e:
                ok, oid = False, str(e)
            if not ok:
                self.risco.pendente = False
                self.memoria.atualizar_resultado(id_dec, "RECUSADA", None)
                self.log(f"Corretora recusou a ordem: {oid}")
                return
            espera = dec.expiracao_min * 60 + 240
            try:
                lucro = await self.chamar(self.corretora.resultado, oid, timeout=espera / self.vel + 30)
            except Exception:
                lucro = None
            self.risco.registrar(lucro)
            res = "DESCONHECIDO" if lucro is None else "WIN" if lucro > 0 else "LOSS" if lucro < 0 else "EMPATE"
            dec.resultado, dec.lucro = res, lucro
            self.memoria.atualizar_resultado(id_dec, res, lucro)
            antes = self.saldo_demo
            await self.atualizar_saldos()
            if lucro and antes is not None and self.saldo_demo is not None:
                if abs(self.saldo_demo - antes) < 0.001:
                    await asyncio.sleep(3)          # a corretora às vezes demora para refletir
                    await self.atualizar_saldos()
                if abs(self.saldo_demo - antes) < 0.001:
                    self.log("Atenção: o saldo demo da corretora não mudou. No app, abra a 'Conta de prática' para conferir.")
                else:
                    self.log(f"Saldo demo: {antes:.2f} → {self.saldo_demo:.2f}")
            txt = {"WIN": "Vitória", "LOSS": "Derrota", "EMPATE": "Empate"}.get(res, "Resultado desconhecido")
            self.voz.falar(f"Operação demonstrativa encerrada. {txt}.")
            self.log(f"RESULTADO {res} {lucro if lucro is not None else ''} | hoje {self.risco.lucro_dia:+.2f} | saldo virtual {self.risco.saldo_virtual:.2f}")
            if lucro is not None:
                self.ia_em_segundo_plano(self.ia.explicar_resultado, dec, self.risco.lucro_dia,
                                         self.risco.derrotas_seguidas, falar=True)
            if lucro is None:
                raise Parada("resultado da operação anterior desconhecido")
            self._resultados += 1
            if self._resultados % 20 == 0:
                self.log(self.aprendizado.reavaliar())

    # ---------- loop autônomo ----------
    async def ciclo(self):
        try:
            await self.conectar()                                      # 1-3
            self.log(f"Banca virtual R$ {self.risco.saldo_virtual:.2f}, entrada fixa R$ {self.risco.r.entrada:.2f}")  # 4
            self.log(self.aprendizado.reavaliar())
            ok_ia, msg_ia = await self.chamar(self.ia.verificar)
            self.log(msg_ia)
            await self.escolher_ativo(forcar=True)
            self.hora = await self.chamar(self.corretora.hora_servidor)
            self.voz.falar("Convites Cah iniciado na conta demonstração. " + frase_hora(datetime.fromtimestamp(self.hora), self.ativo))
            falhas_dados = 0
            n_ciclos = 0
            while not self.parar:
                if self.pausado:
                    self.estado = "PAUSADO"
                    await asyncio.sleep(0.5)
                    continue
                self.risco.virar_dia(date.today())
                if self.risco.limite_do_dia():
                    self.voz.falar("Limite atingido. Robô interrompido.")
                    raise Parada("limite financeiro diário atingido: " + "; ".join(self.risco.bloqueios(self.payout)))
                if not await self.chamar(self.corretora.conectado):
                    self.conectado = False
                    if not await self.reconectar():
                        raise Parada("perda de conexão (3 tentativas falharam)")
                await self.escolher_ativo()
                if not self.ativo:
                    self.estado = "BLOQUEADO"
                    await self.dormir(60)
                    await self.escolher_ativo(forcar=True)
                    continue
                self.estado = "ANALISANDO"
                await self.esperar_vela()                              # sincroniza na abertura da vela
                if self.parar or self.pausado:
                    continue
                n_ciclos += 1
                if n_ciclos % 5 == 0:
                    pays = await self.chamar(self.corretora.payouts, [self.ativo], timeout=60)
                    self.payout = pays.get(self.ativo)
                t0 = time.time()
                bruto = await self.chamar(self.corretora.velas, self.ativo, self.cfg.vela_seg, self.cfg.qtd_velas)  # 5
                latencia = time.time() - t0
                self.hora = await self.chamar(self.corretora.hora_servidor)
                velas = normalizar(bruto)
                self.velas = [v for v in velas if v.t + self.cfg.vela_seg <= self.hora + 0.5]
                ctx = Contexto(self.ativo, self.velas, self.hora, self.cfg.vela_seg, latencia, True, self.payout,
                               self.cfg.janela_entrada_seg, self.cfg.latencia_max_seg, self.cfg.expiracao_min)
                dec = self.engine.decidir(ctx)                         # 6-9
                self.ultima_decisao = dec
                if dec.direcao:
                    self.ia_em_segundo_plano(self.ia.explicar_decisao, dec)
                id_dec = self.memoria.registrar(dec)                   # 10
                self.log(f"{dec.estado} {dec.ativo}: {dec.justificativa}")
                self.falar_hora()
                if dec.estado == DADOS_INSUF:
                    falhas_dados += 1
                    if falhas_dados == 1:
                        self.voz.falar("Aguardando informações suficientes.")
                    if falhas_dados >= 5:
                        raise Parada("dados desatualizados ou insuficientes em 5 ciclos seguidos")
                    continue
                falhas_dados = 0
                if dec.estado == DESCONECTADO:
                    continue
                if dec.estado == BLOQUEADO:
                    if self.risco.resultado_desconhecido:
                        raise Parada("resultado da operação anterior desconhecido")
                    if self.payout is None or self.payout < self.cfg.risco.payout_minimo:
                        self.log("Payout indisponível/baixo: procurando outro par")
                        await self.escolher_ativo(forcar=True)
                    continue
                if dec.direcao:
                    await self.operar(dec, id_dec)                     # 11-15
            self.estado = "PARADO"
        except Parada as e:
            self.estado = "PARADO" if not self.risco.limite_do_dia() else "BLOQUEADO"
            self.log(f"ROBÔ INTERROMPIDO: {e}")
            self.voz.falar("Robô interrompido.")
        except asyncio.CancelledError:
            self.estado = "PARADO"
        finally:
            self.parar = True

    async def painel_loop(self):
        sys.stdout.write("\033[H\033[J")
        while not self.parar:
            try:
                self.hora = self.corretora.hora_servidor()
            except Exception:
                self.hora = time.time()
            sys.stdout.write(render(self))
            sys.stdout.flush()
            await asyncio.sleep(1)
        sys.stdout.write(render(self) + "\n")

    def tecla(self, ch):
        ch = ch.lower()
        if ch == "p":
            self.pausado = not self.pausado
            self.log("Pausado" if self.pausado else "Retomado")
            if not self.pausado:
                self.estado = "ANALISANDO"
        elif ch == "v":
            self.log(f"Voz {'ligada' if self.voz.alternar() else 'desligada'}")
        elif ch in ("x", "q"):
            self.parar = True
            if ch == "x":
                self.voz.falar("Parada de emergência.")
            msg = "PARADA DE EMERGÊNCIA" if ch == "x" else "Saindo"
            if self.risco.pendente:
                msg += " — a operação já aberta termina sozinha (não dá para cancelar binária)"
            self.log(msg)


async def rodar(robo):
    loop = asyncio.get_running_loop()
    antigo = None
    if sys.stdin.isatty():
        import termios
        import tty
        fd = sys.stdin.fileno()
        antigo = termios.tcgetattr(fd)
        tty.setcbreak(fd)
        loop.add_reader(fd, lambda: robo.tecla(sys.stdin.read(1)))
    tarefas = [asyncio.create_task(robo.ciclo()), asyncio.create_task(robo.saldo_loop())]
    if robo.painel:
        tarefas.append(asyncio.create_task(robo.painel_loop()))
    try:
        await tarefas[0]
        robo.parar = True
        await asyncio.gather(*tarefas[1:], return_exceptions=True)
    finally:
        if antigo is not None:
            import termios
            loop.remove_reader(sys.stdin.fileno())
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, antigo)


def tela_login(tentativas=3):
    """Login na IQ Option ANTES do painel abrir: pede e-mail e senha, mostra o erro e deixa tentar de novo."""
    from cah.painel import ROXO, ROXO_F, VERDE, VERM, CINZA, R
    sys.stdout.write("\033[H\033[J")
    print(f"{ROXO_F}  CONVITES CAH · IA BOT{R}")
    print(f"{ROXO}  Login na IQ Option (conta DEMO){R}\n")
    salvo = os.environ.get("IQ_EMAIL", "").strip()
    if "exemplo" in salvo or "@" not in salvo:
        salvo = ""
    for n in range(1, tentativas + 1):
        dica = f" [{salvo}]" if salvo else ""
        email = input(f"  E-mail{dica}: ").strip() or salvo
        if "@" not in email:
            print(f"  {VERM}E-mail inválido.{R}\n")
            continue
        senha = getpass.getpass("  Senha (não aparece enquanto digita): ")
        if not senha:
            print(f"  {VERM}Senha vazia.{R}\n")
            continue
        print(f"\n  {CINZA}Conectando...{R}", flush=True)
        c = CorretoraIQ(email, senha, pedir_2fa=lambda: input("  Código 2FA (SMS/app): ").strip())
        del senha
        try:
            c.conectar()
        except ErroAutenticacao as e:
            print(f"  {VERM}Login recusado: {e}{R}  (tentativa {n}/{tentativas})\n")
            continue
        except ErroAmbiente as e:
            print(f"  {VERM}Não foi possível travar na conta DEMO: {e}{R}")
            return None
        except Exception as e:
            print(f"  {VERM}Erro de conexão: {e}{R}  (tentativa {n}/{tentativas})\n")
            continue
        try:
            saldo = c.saldo()
        except Exception:
            saldo = "?"
        print(f"  {VERDE}Conectado! Conta DEMO · saldo {saldo}{R}")
        print(f"  {CINZA}Abrindo o painel...{R}")
        time.sleep(2)
        return c
    print(f"  {VERM}Não foi possível entrar. Confira e-mail e senha no app da IQ Option.{R}")
    return None


def main():
    ap = argparse.ArgumentParser(description="Convites Cah — IA Bot (somente DEMO)")
    ap.add_argument("--simulador", action="store_true", help="usa preços simulados (sem login)")
    ap.add_argument("--rapido", type=float, default=1.0, help="acelera o tempo no simulador (ex.: 30)")
    ap.add_argument("--sem-painel", action="store_true", help="só log em texto")
    ap.add_argument("--sem-voz", action="store_true")
    ap.add_argument("--minutos", type=float, default=0, help="encerra após N minutos (0 = sem limite)")
    ap.add_argument("--diagnostico", action="store_true", help="faz login, mostra conta ativa e saldos, e sai")
    ap.add_argument("--liberar", action="store_true",
                    help="depois de conferir no app uma operação com resultado desconhecido, libera o robô")
    a = ap.parse_args()

    ler_env()
    cfg = carregar()
    os.makedirs(os.path.dirname(cfg.db), exist_ok=True)
    if a.liberar:
        m = Memoria(cfg.db)
        n = m.db.execute("UPDATE decisoes SET resultado='VERIFICADO_MANUAL' WHERE resultado='DESCONHECIDO'").rowcount
        m.db.commit()
        print(f"{n} operação(ões) marcada(s) como verificada(s). Pode iniciar o robô.")
        return
    if a.simulador:
        corretora = SimuladorLocal(velocidade=a.rapido)
    else:
        corretora = tela_login()
        if corretora is None:
            return
        if a.diagnostico:
            s = corretora.saldos()
            print(f"\n  Conta ativa: {corretora.modo()}")
            print(f"  Saldo DEMO (prática): {s.get('PRACTICE')}")
            print(f"  Saldo REAL: {s.get('REAL')}  (o robô nunca usa)")
            return
    robo = Robo(cfg, corretora, Memoria(cfg.db), Voz(cfg.voz and not a.sem_voz), painel=not a.sem_painel)

    async def com_limite():
        if a.minutos > 0:
            async def timer():
                await asyncio.sleep(a.minutos * 60)
                robo.tecla("q")
            asyncio.create_task(timer())
        await rodar(robo)

    try:
        asyncio.run(com_limite())
    except KeyboardInterrupt:
        pass
    r = robo.risco
    print(f"\nFim. W/L/E {r.vitorias}/{r.derrotas}/{r.empates} | hoje {r.lucro_dia:+.2f} | saldo virtual R$ {r.saldo_virtual:.2f}")
    print(f"Log: {os.path.join(BASE, 'dados', 'robo.log')}")


if __name__ == "__main__":
    main()
