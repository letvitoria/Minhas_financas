-- =====================================================================
-- Grana Jovem — Script completo do Banco de Dados (PostgreSQL / Supabase)
-- Atividade 2 — Banco de Dados II + Desenvolvimento Web III
--
-- Como executar: Supabase Dashboard → SQL Editor → cole e rode este arquivo
-- inteiro. O script é idempotente (pode ser executado mais de uma vez).
--
-- Conteúdo:
--   1. Tabelas (DDL) com PK, FK, CHECK constraints e coluna JSONB
--   2. Ajustes para bancos já criados com a versão anterior do script
--   3. Índices (B-tree e GIN para JSONB)
--   4. Segurança: GRANT + Row Level Security (RLS)
--   5. Stored Procedure usada pela Web API: sp_pay_bill
--   6. VIEW com JOIN + Stored Procedure de relatório: sp_generate_report
--   7. Funções auxiliares (JSONB e chamadas via Supabase RPC)
--   8. Exemplos de uso (DML / CALL)
--
-- Normalização (1FN, 2FN, 3FN):
--   * Todos os atributos são atômicos (o único campo flexível é `metadata`,
--     JSONB usado apenas para dados opcionais e semiestruturados).
--   * Cada tabela tem PK simples (UUID), então não há dependência parcial.
--   * Nenhum atributo não-chave depende de outro atributo não-chave: dados do
--     usuário ficam em auth.users (Supabase Auth) e são referenciados por FK;
--     o vínculo despesa → conta é feito por FK (transactions.bill_id), sem
--     repetir os dados da conta.
-- =====================================================================


-- =====================================================================
-- 1. TABELAS (DDL)
-- =====================================================================

-- Data de "hoje" no fuso de Rondônia (UTC-4). O Supabase roda em UTC, então
-- current_date viraria o dia seguinte depois das 20h no horário local.
create or replace function public.fn_local_date()
returns date
language sql
stable
set search_path = public
as $$
  select (now() at time zone 'America/Porto_Velho')::date;
$$;

-- Contas a pagar (água, luz, internet, assinaturas...).
create table if not exists public.bills (
  id          uuid primary key default gen_random_uuid(),                          -- PK: identificador único da conta
  user_id     uuid not null references auth.users(id) on delete cascade,           -- FK: dono da conta (usuário do Supabase Auth)
  title       text not null check (char_length(title) between 1 and 120),          -- Nome da conta, de 1 a 120 caracteres (CHECK)
  amount      numeric(12,2) not null check (amount > 0),                           -- Valor da conta em R$, sempre positivo (CHECK)
  due_date    date not null,                                                       -- Data de vencimento
  recurrence  text not null default 'monthly'
              check (recurrence in ('none', 'monthly', 'yearly')),                 -- Recorrência: única, mensal ou anual (CHECK)
  is_paid     boolean not null default false,                                      -- Indica se a conta já foi paga
  created_at  timestamptz not null default now()                                   -- Data/hora de criação do registro
);

-- Movimentações financeiras (receitas, despesas e aportes em investimentos).
create table if not exists public.transactions (
  id           uuid primary key default gen_random_uuid(),                         -- PK: identificador único da movimentação
  user_id      uuid not null references auth.users(id) on delete cascade,          -- FK: dono da movimentação
  bill_id      uuid references public.bills(id) on delete set null,                -- FK opcional: conta que originou a despesa (preenchida por sp_pay_bill)
  title        text not null check (char_length(title) between 1 and 120),         -- Descrição da movimentação, de 1 a 120 caracteres (CHECK)
  type         text not null check (type in ('income', 'expense', 'investment')),  -- Tipo: receita, despesa ou investimento (CHECK)
  category     text not null default 'Geral',                                      -- Categoria livre (ex.: Alimentação, Contas, Lazer)
  amount       numeric(12,2) not null check (amount > 0),                          -- Valor em R$, sempre positivo (CHECK)
  occurred_on  date not null default public.fn_local_date(),                       -- Data em que a movimentação ocorreu (padrão: hoje no horário local)
  metadata     jsonb not null default '{}'::jsonb,                                 -- Dados semiestruturados: tags, comprovante, quitação de conta...
  created_at   timestamptz not null default now(),                                 -- Data/hora de criação do registro
  constraint transactions_metadata_object check (jsonb_typeof(metadata) = 'object') -- O JSONB precisa ser um objeto { } (CHECK)
);

-- Fontes de renda (salário, bolsa, freelas).
create table if not exists public.income_sources (
  id           uuid primary key default gen_random_uuid(),                         -- PK: identificador único da renda
  user_id      uuid not null references auth.users(id) on delete cascade,          -- FK: dono da renda
  title        text not null check (char_length(title) between 1 and 120),         -- Nome da renda, de 1 a 120 caracteres (CHECK)
  amount       numeric(12,2) not null check (amount > 0),                          -- Valor recebido em R$, sempre positivo (CHECK)
  frequency    text not null default 'monthly'
               check (frequency in ('monthly', 'extra')),                          -- Frequência: mensal ou extra (CHECK)
  received_on  date not null default public.fn_local_date(),                       -- Data de recebimento (padrão: hoje no horário local)
  created_at   timestamptz not null default now()                                  -- Data/hora de criação do registro
);

-- Posições de investimento.
create table if not exists public.investments (
  id          uuid primary key default gen_random_uuid(),                          -- PK: identificador único do investimento
  user_id     uuid not null references auth.users(id) on delete cascade,           -- FK: dono do investimento
  title       text not null check (char_length(title) between 1 and 120),          -- Nome do ativo, de 1 a 120 caracteres (CHECK)
  category    text not null check (category in
              ('Renda Fixa', 'Global', 'Fundos', 'Ações', 'Cripto', 'Outros')),    -- Classe do ativo (CHECK)
  amount      numeric(12,2) not null check (amount > 0),                           -- Valor aplicado em R$, sempre positivo (CHECK)
  created_at  timestamptz not null default now()                                   -- Data/hora de criação do registro
);

-- Metas da lista de desejos.
create table if not exists public.wishlist_goals (
  id             uuid primary key default gen_random_uuid(),                       -- PK: identificador único da meta
  user_id        uuid not null references auth.users(id) on delete cascade,        -- FK: dono da meta
  title          text not null check (char_length(title) between 1 and 120),       -- Nome do desejo, de 1 a 120 caracteres (CHECK)
  target_amount  numeric(12,2) not null check (target_amount > 0),                 -- Valor total da meta em R$, positivo (CHECK)
  saved_amount   numeric(12,2) not null default 0 check (saved_amount >= 0),       -- Valor já guardado em R$, nunca negativo (CHECK)
  target_date    date,                                                             -- Data desejada para atingir a meta (opcional)
  created_at     timestamptz not null default now(),                               -- Data/hora de criação do registro
  constraint saved_not_over_target check (saved_amount <= target_amount)           -- O valor guardado não pode passar da meta (CHECK)
);

comment on table public.bills          is 'Contas a pagar do usuário.';
comment on table public.transactions   is 'Movimentações financeiras: receitas, despesas e investimentos.';
comment on table public.income_sources is 'Fontes de renda do usuário.';
comment on table public.investments    is 'Posições de investimento do usuário.';
comment on table public.wishlist_goals is 'Metas de economia (lista de desejos).';
comment on column public.transactions.metadata is 'JSONB com dados flexíveis: tags, comprovante, categoria extra, dados de quitação de conta.';


-- =====================================================================
-- 2. AJUSTES PARA BANCOS JÁ CRIADOS COM A VERSÃO ANTERIOR DO SCRIPT
--    (create table if not exists não altera tabelas existentes)
-- =====================================================================

alter table public.transactions
  add column if not exists bill_id uuid references public.bills(id) on delete set null;

-- Datas padrão no horário local (a versão anterior usava current_date, em UTC).
alter table public.transactions   alter column occurred_on set default public.fn_local_date();
alter table public.income_sources alter column received_on set default public.fn_local_date();

-- Versão anterior criava sp_pay_bill como FUNCTION; agora é PROCEDURE.
-- Remove só a FUNCTION antiga (prokind = 'f'), se ela ainda existir.
do $$
begin
  if exists (
    select 1 from pg_proc
    where oid = to_regprocedure('public.sp_pay_bill(uuid, uuid)')
      and prokind = 'f'
  ) then
    drop function public.sp_pay_bill(uuid, uuid);
  end if;
end;
$$;


-- =====================================================================
-- 3. ÍNDICES
-- =====================================================================

create index if not exists transactions_user_date_idx    on public.transactions(user_id, occurred_on desc);
create index if not exists transactions_category_idx     on public.transactions(category);
create index if not exists transactions_bill_idx         on public.transactions(bill_id);
-- Índice GIN: acelera buscas no JSONB com os operadores @>, ?, ?| e ?&
create index if not exists transactions_metadata_gin_idx on public.transactions using gin(metadata);
create index if not exists bills_user_due_idx            on public.bills(user_id, due_date);
create index if not exists income_user_date_idx          on public.income_sources(user_id, received_on desc);
create index if not exists investments_user_category_idx on public.investments(user_id, category);
create index if not exists wishlist_user_idx             on public.wishlist_goals(user_id);


-- =====================================================================
-- 4. SEGURANÇA: GRANT + ROW LEVEL SECURITY
--    O papel `authenticated` é o usuário logado no Supabase Auth.
--    RLS garante que cada usuário só veja e altere as próprias linhas.
-- =====================================================================

grant select, insert, update, delete on public.transactions   to authenticated;
grant select, insert, update, delete on public.bills          to authenticated;
grant select, insert, update, delete on public.income_sources to authenticated;
grant select, insert, update, delete on public.investments    to authenticated;
grant select, insert, update, delete on public.wishlist_goals to authenticated;

alter table public.transactions   enable row level security;
alter table public.bills          enable row level security;
alter table public.income_sources enable row level security;
alter table public.investments    enable row level security;
alter table public.wishlist_goals enable row level security;

drop policy if exists "Users manage own transactions" on public.transactions;
create policy "Users manage own transactions" on public.transactions
for all to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

drop policy if exists "Users manage own bills" on public.bills;
create policy "Users manage own bills" on public.bills
for all to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

drop policy if exists "Users manage own income sources" on public.income_sources;
create policy "Users manage own income sources" on public.income_sources
for all to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

drop policy if exists "Users manage own investments" on public.investments;
create policy "Users manage own investments" on public.investments
for all to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

drop policy if exists "Users manage own wishlist goals" on public.wishlist_goals;
create policy "Users manage own wishlist goals" on public.wishlist_goals
for all to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);


-- =====================================================================
-- 5. STORED PROCEDURE USADA PELA WEB API: sp_pay_bill
--    Endpoint: POST /api/bills/<id>/pay
--
--    Em um único bloco transacional:
--      a) verifica se a conta existe, pertence ao usuário e não está paga;
--      b) marca a conta como paga;
--      c) cria a despesa correspondente em transactions, com metadados JSONB.
--    Qualquer RAISE EXCEPTION desfaz tudo (rollback automático).
--
--    Códigos de erro (SQLSTATE) usados pela API para escolher o status HTTP:
--      42501 → 403 (usuário diferente do logado)
--      P0002 → 404 (conta não encontrada)
--      P0001 → 409 (conta já paga)
-- =====================================================================

create or replace procedure public.sp_pay_bill(
  p_bill_id uuid,                  -- conta a ser paga
  p_user_id uuid,                  -- usuário dono da conta
  out p_transaction_id uuid        -- retorno: id da despesa criada
)
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_bill public.bills%rowtype;
begin
  -- Se houver um usuário logado (JWT), ele precisa ser o mesmo do parâmetro.
  if (select auth.uid()) is not null and p_user_id is distinct from (select auth.uid()) then
    raise exception 'Usuário não autorizado a pagar esta conta'
      using errcode = '42501';
  end if;

  -- a) Busca a conta e trava a linha (FOR UPDATE) para evitar pagamento duplo
  --    em requisições simultâneas.
  select * into v_bill
  from public.bills
  where id = p_bill_id and user_id = p_user_id
  for update;

  if not found then
    raise exception 'Conta não encontrada ou não pertence ao usuário'
      using errcode = 'P0002';
  end if;

  if v_bill.is_paid then
    raise exception 'Conta "%" já está paga', v_bill.title
      using errcode = 'P0001';
  end if;

  -- b) Marca a conta como paga.
  update public.bills
     set is_paid = true
   where id = v_bill.id;

  -- c) Registra a despesa com metadados JSONB sobre a quitação.
  insert into public.transactions (
    user_id, bill_id, title, type, category, amount, occurred_on, metadata
  ) values (
    p_user_id,
    v_bill.id,
    'Pagamento: ' || v_bill.title,
    'expense',
    'Contas',
    v_bill.amount,
    public.fn_local_date(),
    jsonb_build_object(
      'bill_paid', true,
      'bill_id', v_bill.id,
      'due_date', v_bill.due_date,
      'paid_at', now(),
      'paid_late', public.fn_local_date() > v_bill.due_date,
      'tags', jsonb_build_array('conta', v_bill.recurrence)
    )
  )
  returning id into p_transaction_id;

  raise notice 'Conta "%" paga. Despesa % registrada.', v_bill.title, p_transaction_id;
end;
$$;


-- =====================================================================
-- 6. VIEW COM JOIN + STORED PROCEDURE DE RELATÓRIO
-- =====================================================================

-- VIEW: cada movimentação, unida (LEFT JOIN) à conta que a originou, quando
-- houver. security_invoker = true faz a view respeitar o RLS de quem consulta.
create or replace view public.v_financial_report
with (security_invoker = true) as
select
  t.id                                   as transaction_id,
  t.user_id,
  t.title                                as transaction_title,
  t.type,
  t.category,
  t.amount,
  t.occurred_on,
  to_char(t.occurred_on, 'YYYY-MM')      as month,
  t.metadata,
  b.id                                   as bill_id,
  b.title                                as bill_title,
  b.due_date                             as bill_due_date,
  b.recurrence                           as bill_recurrence,
  (b.id is not null)                     as is_bill_payment,
  (b.id is not null and t.occurred_on > b.due_date) as paid_late
from public.transactions t
left join public.bills b
  on b.id = t.bill_id
 and b.user_id = t.user_id;

-- STORED PROCEDURE de relatório gerencial.
-- Consulta a VIEW com JOIN e agrega (GROUP BY / HAVING) por mês, tipo e
-- categoria. Só entram grupos cujo total seja >= p_min_total (HAVING).
-- O resultado volta no parâmetro OUT p_report, em JSONB.
--
-- Uso no SQL Editor:  call public.sp_generate_report(0, null);
-- Uso na API:         GET /api/reports/financial?min_total=0
create or replace procedure public.sp_generate_report(
  p_min_total numeric,             -- valor mínimo do grupo para aparecer no relatório (0 = todos)
  out p_report jsonb               -- retorno: relatório em JSON
)
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_groups  jsonb;
  v_totals  jsonb;
begin
  if p_min_total is null or p_min_total < 0 then
    raise exception 'O valor mínimo do relatório deve ser maior ou igual a zero'
      using errcode = '22023';
  end if;

  -- Agrupamento por mês / tipo / categoria, filtrado com HAVING.
  select coalesce(jsonb_agg(to_jsonb(g) order by g.month desc, g.type, g.total desc), '[]'::jsonb)
    into v_groups
  from (
    select
      r.month,
      r.type,
      r.category,
      count(*)                                     as quantity,
      sum(r.amount)                                as total,
      round(avg(r.amount), 2)                      as average,
      count(*) filter (where r.is_bill_payment)    as bill_payments,
      count(*) filter (where r.paid_late)          as late_payments
    from public.v_financial_report r
    group by r.month, r.type, r.category
    having sum(r.amount) >= p_min_total
  ) g;

  -- Totais gerais do usuário.
  select jsonb_build_object(
           'total_income',      coalesce(sum(amount) filter (where type = 'income'), 0),
           'total_expenses',    coalesce(sum(amount) filter (where type = 'expense'), 0),
           'total_investments', coalesce(sum(amount) filter (where type = 'investment'), 0),
           'balance',           coalesce(sum(amount) filter (where type = 'income'), 0)
                              - coalesce(sum(amount) filter (where type = 'expense'), 0)
                              - coalesce(sum(amount) filter (where type = 'investment'), 0),
           'bills_paid',        count(*) filter (where is_bill_payment),
           'bills_paid_late',   count(*) filter (where paid_late)
         )
    into v_totals
  from public.v_financial_report;

  p_report := jsonb_build_object(
    'generated_at', now(),
    'min_total',    p_min_total,
    'totals',       v_totals,
    'groups',       v_groups
  );
end;
$$;


-- =====================================================================
-- 7. FUNÇÕES AUXILIARES
-- =====================================================================

-- Resumo simples por usuário (usado pelo app Flutter).
create or replace view public.v_user_financial_summary
with (security_invoker = true) as
select
  user_id,
  coalesce(sum(amount) filter (where type = 'income'), 0::numeric) as total_income,
  coalesce(sum(amount) filter (where type = 'expense'), 0::numeric) as total_expenses,
  coalesce(sum(amount) filter (where type = 'income'), 0::numeric)
    - coalesce(sum(amount) filter (where type = 'expense'), 0::numeric) as balance
from public.transactions
group by user_id;

-- Filtra movimentações por um campo texto do JSONB: metadata ->> chave = valor.
create or replace function public.fn_filter_transactions_by_metadata_text(p_key text, p_value text)
returns setof public.transactions
language sql
stable
security invoker
set search_path = public
as $$
  select t.* from public.transactions t
  where t.user_id = (select auth.uid())
    and t.metadata ->> p_key = p_value;
$$;

-- Filtra movimentações cujo array JSONB contém o valor (usa o índice GIN).
create or replace function public.fn_filter_transactions_by_metadata_array(p_key text, p_value text)
returns setof public.transactions
language sql
stable
security invoker
set search_path = public
as $$
  select t.* from public.transactions t
  where t.user_id = (select auth.uid())
    and (t.metadata -> p_key) @> jsonb_build_array(p_value);
$$;

-- O app Flutter usa supabase.rpc(), que só chama FUNCTIONs (não PROCEDUREs).
-- Esta função apenas encaminha a chamada para a procedure sp_pay_bill.
create or replace function public.fn_pay_bill(p_bill_id uuid, p_user_id uuid)
returns uuid
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_transaction_id uuid;
begin
  call public.sp_pay_bill(p_bill_id, p_user_id, v_transaction_id);
  return v_transaction_id;
end;
$$;

-- Privilégios das views, procedures e funções.
grant select on public.v_financial_report       to authenticated;
grant select on public.v_user_financial_summary to authenticated;

revoke execute on procedure public.sp_pay_bill(uuid, uuid)            from public;
revoke execute on procedure public.sp_generate_report(numeric)        from public;
revoke execute on function  public.fn_pay_bill(uuid, uuid)            from public;
grant  execute on procedure public.sp_pay_bill(uuid, uuid)            to authenticated;
grant  execute on procedure public.sp_generate_report(numeric)        to authenticated;
grant  execute on function  public.fn_pay_bill(uuid, uuid)            to authenticated;
grant  execute on function  public.fn_filter_transactions_by_metadata_text(text, text)  to authenticated;
grant  execute on function  public.fn_filter_transactions_by_metadata_array(text, text) to authenticated;


-- =====================================================================
-- 8. EXEMPLOS DE USO (DML / CALL) — descomente para testar no SQL Editor.
--    Substitua <USER_ID> pelo id de um usuário em Authentication → Users.
--    Dados de exemplo completos: supabase/seed.sql
-- =====================================================================

-- insert into public.bills (user_id, title, amount, due_date)
-- values ('<USER_ID>', 'Internet', 99.90, public.fn_local_date() + 5);
--
-- insert into public.transactions (user_id, title, type, category, amount, metadata)
-- values ('<USER_ID>', 'Mercado', 'expense', 'Alimentação', 152.30,
--         '{"tags": ["mercado", "mensal"], "payment_method": "pix"}');
--
-- -- Paga uma conta (o terceiro argumento é o OUT e recebe o id da despesa):
-- call public.sp_pay_bill('<BILL_ID>', '<USER_ID>', null);
--
-- -- Relatório gerencial (grupos com total >= 50):
-- call public.sp_generate_report(50, null);
--
-- -- Consulta JSONB usando o índice GIN:
-- select * from public.transactions where metadata @> '{"tags": ["mercado"]}';
--
-- -- Testes das CHECK constraints (devem falhar):
-- insert into public.transactions (user_id, title, type, amount)
-- values ('<USER_ID>', 'Valor inválido', 'expense', -10);          -- amount > 0
-- insert into public.transactions (user_id, title, type, amount)
-- values ('<USER_ID>', 'Tipo inválido', 'gift', 10);               -- type in (...)
-- insert into public.wishlist_goals (user_id, title, target_amount, saved_amount)
-- values ('<USER_ID>', 'Fone', 100, 150);                          -- saved <= target
