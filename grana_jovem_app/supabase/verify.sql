-- =====================================================================
-- Grana Jovem — Verificação do banco (rodar DEPOIS de schema.sql)
--
-- Execute no SQL Editor do Supabase. O resultado é uma tabela com cada
-- teste e OK/FALHOU.
--
-- Os testes criam 2 usuários temporários e alguns registros, e apagam
-- tudo no final (ON DELETE CASCADE). Nenhum dado real é alterado: se algo
-- der errado no meio, o PostgreSQL desfaz o bloco inteiro.
-- =====================================================================

drop table if exists pg_temp.verify_results;
create temp table verify_results (n serial, teste text, resultado text, detalhe text);

do $$
declare
  v_a     uuid := gen_random_uuid();   -- usuário de teste A
  v_b     uuid := gen_random_uuid();   -- usuário de teste B
  v_bill  uuid;
  v_tx    uuid;
  v_row   record;
  v_rep   jsonb;
  v_n     int;
  v_res   text[] := '{}';              -- resultados guardados enquanto roda como authenticated
  v_state text;
begin
  -- ---------------------------------------------------------------
  -- 1. Estrutura
  -- ---------------------------------------------------------------
  insert into verify_results (teste, resultado, detalhe)
  select 'fn_local_date() usa o horário de Rondônia',
         case when public.fn_local_date() = (now() at time zone 'America/Porto_Velho')::date then 'OK' else 'FALHOU' end,
         'local=' || public.fn_local_date() || ' / UTC=' || current_date;

  insert into verify_results (teste, resultado, detalhe)
  select 'Padrão de occurred_on e received_on = fn_local_date()',
         case when count(*) = 2 then 'OK' else 'FALHOU' end, string_agg(column_name || '=' || column_default, ', ')
  from information_schema.columns
  where table_schema = 'public'
    and (table_name, column_name) in (('transactions','occurred_on'), ('income_sources','received_on'))
    and column_default like '%fn_local_date%';

  insert into verify_results (teste, resultado, detalhe)
  select 'sp_pay_bill e sp_generate_report são PROCEDUREs',
         case when count(*) = 2 then 'OK' else 'FALHOU' end, string_agg(proname, ', ')
  from pg_proc where pronamespace = 'public'::regnamespace
    and proname in ('sp_pay_bill', 'sp_generate_report') and prokind = 'p';

  insert into verify_results (teste, resultado, detalhe)
  select 'fn_pay_bill (usada pelo Flutter) existe',
         case when count(*) = 1 then 'OK' else 'FALHOU' end, null
  from pg_proc where pronamespace = 'public'::regnamespace and proname = 'fn_pay_bill' and prokind = 'f';

  insert into verify_results (teste, resultado, detalhe)
  select 'Coluna transactions.bill_id (FK para bills)',
         case when count(*) = 1 then 'OK' else 'FALHOU' end, null
  from information_schema.columns where table_schema = 'public' and table_name = 'transactions' and column_name = 'bill_id';

  insert into verify_results (teste, resultado, detalhe)
  select 'Índice GIN em transactions.metadata',
         case when count(*) = 1 then 'OK' else 'FALHOU' end, null
  from pg_indexes where schemaname = 'public' and indexname = 'transactions_metadata_gin_idx';

  insert into verify_results (teste, resultado, detalhe)
  select 'RLS habilitado nas 5 tabelas',
         case when count(*) = 5 then 'OK' else 'FALHOU' end, string_agg(relname, ', ')
  from pg_class where relnamespace = 'public'::regnamespace and relrowsecurity
    and relname in ('transactions', 'bills', 'income_sources', 'investments', 'wishlist_goals');

  insert into verify_results (teste, resultado, detalhe)
  select 'CHECK constraints (mínimo 3)',
         case when count(*) >= 3 then 'OK' else 'FALHOU' end, count(*) || ' encontradas'
  from pg_constraint where connamespace = 'public'::regnamespace and contype = 'c';

  insert into verify_results (teste, resultado, detalhe)
  select 'View v_financial_report existe',
         case when count(*) = 1 then 'OK' else 'FALHOU' end, null
  from pg_views where schemaname = 'public' and viewname = 'v_financial_report';

  -- ---------------------------------------------------------------
  -- 2. Comportamento (como usuário logado, com RLS ativo)
  -- ---------------------------------------------------------------
  insert into auth.users (id, email) values
    (v_a, 'verify-a-' || v_a || '@example.invalid'),
    (v_b, 'verify-b-' || v_b || '@example.invalid');

  -- Entra como o usuário A
  perform set_config('request.jwt.claims', json_build_object('sub', v_a, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);

  insert into public.bills (user_id, title, amount, due_date)
  values (v_a, 'Conta teste', 50.00, public.fn_local_date() - 1)
  returning id into v_bill;

  call public.sp_pay_bill(v_bill, v_a, v_tx);
  select b.is_paid, t.bill_id, t.occurred_on, t.metadata into v_row
  from public.bills b join public.transactions t on t.id = v_tx where b.id = v_bill;
  v_res := v_res || array['sp_pay_bill paga a conta e cria a despesa',
    case when v_row.is_paid and v_row.bill_id = v_bill then 'OK' else 'FALHOU' end,
    'occurred_on=' || v_row.occurred_on || ' paid_late=' || (v_row.metadata ->> 'paid_late')];
  v_res := v_res || array['Despesa gravada com a data local',
    case when v_row.occurred_on = public.fn_local_date() then 'OK' else 'FALHOU' end, null];

  begin
    call public.sp_pay_bill(v_bill, v_a, v_tx);
    v_state := 'nenhum erro';
  exception when others then v_state := sqlstate;
  end;
  v_res := v_res || array['Pagar de novo é bloqueado (P0001)',
    case when v_state = 'P0001' then 'OK' else 'FALHOU' end, v_state];

  begin
    insert into public.transactions (user_id, title, type, amount) values (v_a, 'x', 'expense', -1);
    v_state := 'nenhum erro';
  exception when others then v_state := sqlstate;
  end;
  v_res := v_res || array['CHECK amount > 0 bloqueia valor negativo (23514)',
    case when v_state = '23514' then 'OK' else 'FALHOU' end, v_state];

  insert into public.transactions (user_id, title, type, amount, metadata)
  values (v_a, 'Mercado teste', 'expense', 30.00, '{"tags": ["mercado"]}');
  select count(*) into v_n from public.transactions where metadata @> '{"tags": ["mercado"]}';
  v_res := v_res || array['Busca JSONB com @>', case when v_n = 1 then 'OK' else 'FALHOU' end, v_n || ' linha(s)'];

  select count(*) into v_n from public.v_financial_report where is_bill_payment and bill_title = 'Conta teste';
  v_res := v_res || array['View com JOIN liga a despesa à conta', case when v_n = 1 then 'OK' else 'FALHOU' end, null];

  call public.sp_generate_report(0, v_rep);
  v_res := v_res || array['sp_generate_report soma as despesas',
    case when (v_rep -> 'totals' ->> 'total_expenses')::numeric = 80 then 'OK' else 'FALHOU' end,
    'total_expenses=' || (v_rep -> 'totals' ->> 'total_expenses') || ', grupos=' || jsonb_array_length(v_rep -> 'groups')];

  call public.sp_generate_report(40, v_rep);
  v_res := v_res || array['HAVING filtra grupos abaixo de min_total',
    case when jsonb_array_length(v_rep -> 'groups') = 1 then 'OK' else 'FALHOU' end,
    jsonb_array_length(v_rep -> 'groups') || ' grupo(s) com total >= 40'];

  -- Troca para o usuário B
  perform set_config('request.jwt.claims', json_build_object('sub', v_b, 'role', 'authenticated')::text, true);

  select count(*) into v_n from public.bills where id = v_bill;
  v_res := v_res || array['RLS: usuário B não vê a conta de A', case when v_n = 0 then 'OK' else 'FALHOU' end, null];

  begin
    call public.sp_pay_bill(v_bill, v_a, v_tx);
    v_state := 'nenhum erro';
  exception when others then v_state := sqlstate;
  end;
  v_res := v_res || array['B não paga conta em nome de A (42501)',
    case when v_state = '42501' then 'OK' else 'FALHOU' end, v_state];

  -- Volta ao usuário do SQL Editor, grava os resultados e apaga os dados de teste
  execute 'reset role';
  perform set_config('request.jwt.claims', '', true);

  for i in 1 .. array_length(v_res, 1) / 3 loop
    insert into verify_results (teste, resultado, detalhe)
    values (v_res[i * 3 - 2], v_res[i * 3 - 1], v_res[i * 3]);
  end loop;

  delete from auth.users where id in (v_a, v_b);  -- cascade apaga contas e movimentações de teste
end;
$$;

select teste, resultado, detalhe from verify_results order by n;
