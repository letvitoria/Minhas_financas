# Grana Jovem — Web API (Flask + PostgreSQL/Supabase)

API REST da Atividade 2 (Desenvolvimento Web III + Banco de Dados II). Ela usa o mesmo banco
Supabase do app Flutter (`grana_jovem_app`) e respeita as mesmas regras de segurança (RLS).

## Arquitetura

```
 App Flutter / Postman
        │  HTTP + JSON  (Authorization: Bearer <token do Supabase Auth>)
        ▼
 ┌──────────────────────── Flask (grana_jovem_api) ────────────────────────┐
 │ routes/ ─► validators.py (regras em dicionários) ─► database.py          │
 │ auth.py valida o JWT          errors.py converte erros em status HTTP    │
 └──────────────────────────────────┬──────────────────────────────────────┘
                                    │ psycopg (role authenticated + claims do JWT)
                                    ▼
 ┌──────────────────────── PostgreSQL (Supabase) ──────────────────────────┐
 │ tabelas + CHECK + RLS │ sp_pay_bill │ v_financial_report ─► sp_generate_report │
 └─────────────────────────────────────────────────────────────────────────┘
```

Em cada requisição, a API abre uma transação com o papel `authenticated` e as claims do token
do usuário. Assim o PostgreSQL aplica as políticas RLS e `auth.uid()` funciona nas procedures:
um usuário nunca enxerga dados de outro, mesmo que a API tenha um bug.

## Estrutura de pastas

```
grana_jovem_api/
├── config.py              # arquivo de configurações (lê o .env)
├── .env.example           # modelo das variáveis de ambiente
├── requirements.txt
├── run.py                 # ponto de entrada
├── postman_collection.json
└── app/
    ├── __init__.py        # cria o Flask, registra rotas, JSON e CORS
    ├── auth.py            # valida o token JWT do Supabase
    ├── database.py        # pool de conexões + funções genéricas de CRUD
    ├── errors.py          # erros → JSON com status 400/401/403/404/409/500
    ├── validators.py      # validação do back-end (schemas em dicionários)
    └── routes/
        ├── auth_routes.py # POST /api/auth/login (token para o Postman)
        ├── transactions.py
        ├── bills.py       # CRUD + POST /api/bills/<id>/pay (stored procedure)
        └── reports.py     # relatório (stored procedure) e extrato (VIEW com JOIN)
```

O script do banco fica em [`grana_jovem_app/supabase/schema.sql`](../grana_jovem_app/supabase/schema.sql)
e os dados de exemplo ficam em [`seed.sql`](../grana_jovem_app/supabase/seed.sql).

## Como rodar

1. **Banco:** no SQL Editor do Supabase, execute `schema.sql`. Cadastre um usuário pelo app ou em
   *Authentication → Users*. Depois, se quiser dados de exemplo, execute `seed.sql`.
2. **Ambiente Python** (dentro de `grana_jovem_api/`):

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   cp .env.example .env             # Windows: copy .env.example .env
   ```

3. **Preencha o `.env`:**
   - `DATABASE_URL`: Supabase → botão **Connect** → *Connection string* → **Transaction pooler**.
     Troque `[YOUR-PASSWORD]` pela senha do banco.
   - `SUPABASE_URL` e `SUPABASE_PUBLISHABLE_KEY`: *Project Settings → API Keys*. São os mesmos
     valores do `.env` do app Flutter.
   - `SUPABASE_JWT_SECRET`: preencha só se o projeto ainda usa o *Legacy JWT secret*
     (*Project Settings → JWT Keys*). Em projetos com *JWT Signing Keys*, deixe vazio.
4. **Suba a API:**

   ```bash
   python run.py
   ```

   Abra `http://127.0.0.1:5000/` para ver a lista de rotas.

## Endpoints

Todas as rotas `/api/*`, exceto `health` e `auth/login`, exigem o cabeçalho
`Authorization: Bearer <access_token>`.

| Método | Rota | Descrição | Sucesso |
|---|---|---|---|
| GET | `/api/health` | API e banco no ar | 200 |
| POST | `/api/auth/login` | `{email, password}` → `access_token` | 200 |
| GET | `/api/transactions` | Lista (`?type`, `?category`, `?tag`, `?from`, `?to`, `?limit`, `?offset`) | 200 |
| GET | `/api/transactions/<id>` | Busca uma movimentação | 200 |
| POST | `/api/transactions` | Cria movimentação | 201 |
| PUT | `/api/transactions/<id>` | Atualiza os campos enviados | 200 |
| DELETE | `/api/transactions/<id>` | Exclui | 200 |
| GET | `/api/bills` | Lista contas (`?status=pending\|paid`, `?due_until`) | 200 |
| GET | `/api/bills/<id>` | Busca uma conta | 200 |
| POST | `/api/bills` | Cria conta | 201 |
| PUT | `/api/bills/<id>` | Atualiza os campos enviados | 200 |
| DELETE | `/api/bills/<id>` | Exclui | 200 |
| POST | `/api/bills/<id>/pay` | **Paga a conta com a stored procedure `sp_pay_bill`** | 200 |
| GET | `/api/reports/financial` | **Relatório da procedure `sp_generate_report`** (`?min_total`) | 200 |
| GET | `/api/reports/statement` | Extrato da **VIEW com JOIN** `v_financial_report` (`?month`, `?only_bills`) | 200 |

### Códigos de erro

| Status | Quando |
|---|---|
| 400 | JSON inválido, campo obrigatório faltando, valor fora das regras ou CHECK constraint violada |
| 401 | Sem token, token inválido ou expirado |
| 403 | Usuário tentou agir em nome de outro (`sp_pay_bill`) |
| 404 | Registro não existe ou pertence a outro usuário |
| 405 | Método HTTP não suportado na rota |
| 409 | Conta já paga |
| 500 / 503 | Erro interno ou banco indisponível |

Todo erro tem o formato `{"error": "mensagem", "status": 400, "details": {...}}`.

### Exemplos de corpo JSON

```json
POST /api/transactions
{
  "title": "Mercado",
  "type": "expense",
  "category": "Alimentação",
  "amount": 152.30,
  "occurred_on": "2026-11-28",
  "metadata": { "tags": ["mercado", "mensal"], "payment_method": "pix" }
}
```

```json
POST /api/bills
{ "title": "Internet", "amount": 99.90, "due_date": "2026-12-05", "recurrence": "monthly" }
```

Campos `id`, `user_id`, `created_at`, `bill_id` e `is_paid` não podem ser enviados: o banco, o
token ou a stored procedure preenchem esses valores.

## Testando no Postman

1. Importe `postman_collection.json` (*File → Import*).
2. Na aba **Variables** da coleção, preencha `email` e `password` de um usuário do Supabase.
3. Rode **Auth → Login**. O token é salvo automaticamente na variável `token`.
4. Rode **Bills → Criar conta**. O `billId` é salvo e pode ser usado em **Pagar conta**.

## Onde cada requisito da Atividade 2 está

| Requisito | Onde |
|---|---|
| Normalização, PK e FK | `schema.sql`, seção 1 |
| CHECK constraints (mais de 3) | `schema.sql`, seção 1: `amount > 0`, `type in (...)`, `saved_amount <= target_amount`, tamanho do `title`... |
| Comentário em cada coluna | `schema.sql`, ao lado de cada coluna |
| JSONB + índice GIN | `transactions.metadata` e `transactions_metadata_gin_idx`; filtro `?tag=` na API |
| Stored procedure usada pela API | `sp_pay_bill` → `POST /api/bills/<id>/pay` |
| VIEW com JOIN + procedure de relatório | `v_financial_report` + `sp_generate_report` (GROUP BY / HAVING) |
| RLS e GRANT | `schema.sql`, seções 4 e 7 |
| Arquivo de configurações | `config.py` + `.env` |
| JSON + CRUD + verbos HTTP | `app/routes/transactions.py`, `app/routes/bills.py` |
| Estruturas de dados (dicionário/lista) | `validators.py` (schemas em dicionários), `errors.py` (mapas de erro), filtros em listas de tuplas |
| Validação no back-end | `validators.py` + CHECK constraints do banco |
