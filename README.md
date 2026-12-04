# 💜 CONVITES CAH — IA Bot (Termux)

Robô autônomo que roda **inteiro no terminal do Termux**: entra sozinho na conta **DEMONSTRAÇÃO** da IQ Option, lê as velas, troca de par sozinho (pares normais de dia, OTC à noite e no fim de semana), fala a hora e explica cada decisão por voz e na tela.

> 🔒 **Só conta demo.** O código não tem opção de conta real: se a conta ativa não for `PRACTICE`, o robô para.

---

## 📲 Instalar (Termux)

```bash
termux-setup-storage
cd ~/storage/downloads && unzip convites-cah.zip && cd convites-cah
bash install.sh
```
Para a **voz**, instale também o app **Termux:API** (F-Droid).

## ▶️ Usar

```bash
python main.py
```
1. Aparece a tela de login: digite o **e-mail** e a **senha** da IQ Option. A senha não aparece enquanto você digita e não fica salva.
2. Ele conecta, trava na **conta demo** e mostra o saldo.
3. O painel abre e o robô começa a operar sozinho.

Se errar a senha, ele mostra o motivo e deixa tentar de novo (3 vezes).

**Conferir a conta:** `python main.py --diagnostico` faz login, mostra qual conta está ativa e os saldos DEMO e REAL, e sai.
No painel aparece `DEMO 10000.00  real 0.00 (não usado)`, atualizado a cada 15 s.
**No app da IQ Option, as operações do robô aparecem na "Conta de prática"**, não na conta real.

| Outros comandos | O que faz |
|---|---|
| `python backtest.py --ativo EURUSD-OTC --velas 3000` | Testa a estratégia no histórico real |
| `python simulador.py --acerto 0.55` | Cenários da banca: R$ 100 até R$ 10.000 |
| `python main.py --simulador` | Modo teste sem login (opcional) |
| `python -m pytest -q` | Roda os testes |

**Teclas durante a execução:** `p` pausar/continuar · `v` liga/desliga voz · `x` parada de emergência · `q` sair

Opções: `--sem-painel` (só log), `--sem-voz`, `--minutos 60` (para sozinho depois de 60 min).

---

## 🧠 Como a IA decide (7 agentes)

```
 velas ─┬─► 1 Visão ............ topos/fundos, pavios, corpo, doji
        ├─► 2 Matemática ....... RSI, MACD, EMA 9/21/50, ATR, Bollinger, S/R, volatilidade
        ├─► 3 Padrões .......... rompimento, falso rompimento, pullback, reversão, lateral
        ├─► 5 Cronometragem .... relógio do servidor, abertura/fechamento da vela, latência
        │
        ▼
   4 Crítico ── procura motivos para NÃO entrar
        ▼
   7 Aprendizado ── veta ativo/horário com histórico ruim; modelo só liga se vencer o acaso
        ▼
   6 Risco ─── VETO ABSOLUTO (stop, payout, operação aberta, resultado desconhecido)
        ▼
   DecisionEngine → CALL_SIMULADO | PUT_SIMULADO | AGUARDAR | BLOQUEADO | DADOS_INSUFICIENTES | DESCONECTADO
```

**Regra de entrada:** a Matemática e os Padrões precisam concordar na mesma direção, nenhum agente pode votar contra e o Crítico não pode achar objeção. Uma reversão só vale se a Matemática estiver neutra e a Visão concordar. O robô entra nos primeiros 4 segundos da vela de 1 minuto, com expiração de 1 minuto.

Cada decisão fica salva em `dados/cah.db` com ativo, horário, indicadores, justificativa, evidências a favor e contra, qualidade dos dados, expiração e resultado. **Nenhuma "porcentagem de confiança" é inventada.**

## 💰 Banca (edite em `config.json`)

| Regra | Valor |
|---|---|
| Banca virtual | R$ 50,00 |
| Entrada fixa | R$ 1,00 |
| Stop gain diário | R$ 5,00 |
| Stop loss diário | R$ 3,00 |
| Derrotas seguidas | máx. 3 |
| Martingale / dobrar / depósito | **proibido** (não existe no código) |

O resultado do dia fica salvo: **reiniciar o robô não zera o stop**.

## 🛑 Paradas obrigatórias
Perda de conexão (após 3 tentativas) · dados desatualizados em 5 ciclos seguidos · erro de login · payout indisponível (ele troca de par antes) · limite do dia · **resultado de operação desconhecido** · conta diferente da demo.

Se uma operação ficar com resultado desconhecido, confira no app e rode `python main.py --liberar`.

## 🔌 Integrações e limitações
- **IQ Option:** usa a biblioteca **comunitária e não oficial** `iqoptionapi` (lukefeix). A IQ Option não tem API pública autorizada. A biblioteca pode quebrar quando o site muda, e automatizar a conta pode violar os termos de uso. Métodos usados: `connect`, `change_balance`, `get_balance_mode`, `get_balance`, `get_candles`, `get_all_open_time`, `get_all_profit`, `get_server_timestamp`, `buy`, `check_win_v3/v4`, `check_connect`.
- **2FA:** o robô não contorna. Se a conta pedir, ele pergunta o código (quando a versão da biblioteca suporta).
- **Sua API de login:** opcional, veja `docs/INTEGRACAO_LOGIN.md`.
- **Voz:** local (`termux-tts-speak`), sem serviço externo.
- **IA de linguagem: Groq** (`openai/gpt-oss-20b`). Veja a seção abaixo.
- **Leveza:** Python puro, sem pandas, numpy, scikit-learn ou OpenCV, porque esses pesam muito no Termux. Os indicadores e a regressão logística foram escritos à mão.

## 🤖 IA Groq

A IA explica em português cada entrada e cada resultado, aparece no painel e fala pela voz. **Ela não decide nada:** quem decide são os agentes e as regras de risco. Nada é instalado no celular: ela roda na nuvem da Groq.

1. Crie uma chave grátis em **console.groq.com/keys**.
2. Rode `bash install.sh` e cole a chave quando ele pedir (ela não aparece na tela). Ou coloque direto no `.env`: `GROQ_API_KEY=gsk_...`

| `.env` | Para que serve |
|---|---|
| `IA_ATIVA=1` | liga (0 desliga) |
| `GROQ_API_KEY` | sua chave (nunca suba o `.env` no GitHub) |
| `GROQ_MODELO` | padrão `openai/gpt-oss-20b` |

Se a chave estiver errada, o modelo não existir mais, ou faltar internet, o painel mostra o motivo e o robô continua operando, só sem as explicações.

## ⚠️ Aviso honesto
Nenhuma estratégia de opções binárias tem lucro garantido. O backtest compara o robô com entradas aleatórias: se não superar o acaso, **fique na demo**. A CVM emitiu stop order contra a oferta da IQ Option no Brasil.
