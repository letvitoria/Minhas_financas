-- =====================================================================
-- Grana Jovem — Dados de exemplo (DML)
-- Execute DEPOIS de schema.sql, no SQL Editor do Supabase.
--
-- Usa o usuário cadastrado mais antigo em Authentication → Users.
-- Só insere se esse usuário ainda não tiver contas, então pode ser
-- executado mais de uma vez sem duplicar dados.
-- =====================================================================

do $$
declare
  v_user uuid;
  v_bill uuid;
  v_tx   uuid;
begin
  select id into v_user from auth.users order by created_at limit 1;

  if v_user is null then
    raise notice 'Nenhum usuário em auth.users. Cadastre-se pelo app e rode de novo.';
    return;
  end if;

  if exists (select 1 from public.bills where user_id = v_user) then
    raise notice 'O usuário % já tem dados. Nada foi inserido.', v_user;
    return;
  end if;

  insert into public.bills (user_id, title, amount, due_date, recurrence) values
    (v_user, 'Internet',          99.90, current_date + 5,  'monthly'),
    (v_user, 'Conta de luz',     134.75, current_date - 2,  'monthly'),
    (v_user, 'Streaming',         39.90, current_date + 12, 'monthly'),
    (v_user, 'Anuidade cartão',  240.00, current_date + 60, 'yearly');

  insert into public.transactions (user_id, title, type, category, amount, occurred_on, metadata) values
    (v_user, 'Salário estágio', 'income',     'Trabalho',    1500.00, current_date - 10, '{"tags": ["mensal"], "source": "estágio"}'),
    (v_user, 'Freela design',   'income',     'Extra',        350.00, current_date - 4,  '{"tags": ["freela"], "client": "Loja X"}'),
    (v_user, 'Mercado',         'expense',    'Alimentação',  152.30, current_date - 3,  '{"tags": ["mercado", "mensal"], "payment_method": "pix"}'),
    (v_user, 'Lanche',          'expense',    'Alimentação',   28.50, current_date - 1,  '{"tags": ["lazer"], "payment_method": "debito"}'),
    (v_user, 'Tesouro Selic',   'investment', 'Renda Fixa',   200.00, current_date - 2,  '{"tags": ["reserva"]}');

  insert into public.income_sources (user_id, title, amount, frequency) values
    (v_user, 'Estágio', 1500.00, 'monthly'),
    (v_user, 'Freelas',  350.00, 'extra');

  insert into public.investments (user_id, title, category, amount) values
    (v_user, 'Tesouro Selic 2029', 'Renda Fixa', 200.00);

  insert into public.wishlist_goals (user_id, title, target_amount, saved_amount, target_date) values
    (v_user, 'Notebook', 4000.00, 650.00, current_date + 180);

  -- Paga a conta de luz usando a stored procedure (gera a despesa automaticamente).
  select id into v_bill from public.bills where user_id = v_user and title = 'Conta de luz';
  call public.sp_pay_bill(v_bill, v_user, v_tx);

  raise notice 'Dados de exemplo inseridos para o usuário %.', v_user;
end;
$$;
