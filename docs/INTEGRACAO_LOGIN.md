# Integração com a sua API de login

Existem **duas autenticações separadas**:

1. **Sua API de login (opcional):** confirma que quem iniciou o robô é você.
2. **Corretora:** login na IQ Option com e-mail e senha, pela biblioteca `iqoptionapi`.

## Como ligar a sua API
No `.env`:
```
AUTH_API_URL=https://sua-api.com/me
AUTH_TOKEN=seu_token
```

## Contrato esperado (arquivo `cah/auth_externa.py`)
```
GET {AUTH_API_URL}
Authorization: Bearer {AUTH_TOKEN}
```
- Resposta **2xx** → token e sessão válidos, o robô continua.
- Qualquer outra resposta, ou erro de rede → **erro de autenticação**, e o robô não inicia.

Se a sua API usa outro formato (por exemplo, `POST /validate` com JSON), altere só a função `validar()` em `cah/auth_externa.py`. Ela precisa devolver `(True|False, "mensagem")`.

## Segurança
- A senha da IQ Option é digitada a cada início (`getpass`): não aparece na tela e não é gravada em arquivo.
- O token da sua API fica no `.env`, que está no `.gitignore`. Nunca suba esse arquivo no GitHub.
- O código não contorna CAPTCHA nem 2FA.
