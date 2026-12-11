begin;

create extension if not exists pgtap with schema extensions;
select plan(23);

-- Segredos do pg_net no cofre (a requisição só sairia no commit; o teste termina em rollback).
do $$
declare
  v_segredo record;
  v_id uuid;
begin
  for v_segredo in select * from (values
    ('ai_service_url', 'http://127.0.0.1:1'),
    ('ai_webhook_secret', 'valor-ficticio-do-teste')
  ) as segredos(nome, valor)
  loop
    select id into v_id from vault.secrets where name = v_segredo.nome;
    if found then
      perform vault.update_secret(v_id, v_segredo.valor);
    else
      perform vault.create_secret(v_segredo.valor, v_segredo.nome);
    end if;
  end loop;
end;
$$;

create function pg_temp.avisos_de_resumo() returns bigint language sql as $$
  select count(*) from net.http_request_queue where url like '%/resumo';
$$;

-- 1401 e 1402: Jacarandá (c101, gestora Helena a101), moradores Carlos (a111) e Fernanda (a112).
-- 1403: Bosque (c002, gestor a003), para o isolamento.
insert into public.ocorrencias (id, condominio_id, registrado_por, descricao, local, origem)
values
  ('00000000-0000-0000-0000-000000001401', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Cheiro de gás no corredor.', '3º andar', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001402', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a112', 'Cheiro forte de gás perto do elevador.', '3º andar', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001403', '00000000-0000-0000-0000-00000000c002',
   '00000000-0000-0000-0000-00000000a003', 'Portão do Bosque com defeito.', 'Portão', 'aplicativo');

-- Conversa do WhatsApp ligada à 1402.
insert into public.conversas_whatsapp (id, celular, condominio_id, ocorrencia_id)
values ('00000000-0000-0000-0000-000000001410', '5531999990001',
        '00000000-0000-0000-0000-00000000c101', '00000000-0000-0000-0000-000000001402');
insert into public.mensagens_whatsapp (conversa_id, direcao, conteudo, created_at)
values
  ('00000000-0000-0000-0000-000000001410', 'entrada', 'tá com cheiro de gás aqui', now() - interval '2 minutes'),
  ('00000000-0000-0000-0000-000000001410', 'saida', 'Onde exatamente?', now() - interval '1 minute');

-- ---------------------------------------------------------------------------
-- Estrutura e permissões
-- ---------------------------------------------------------------------------
select ok(
  (select relrowsecurity from pg_class where oid = 'public.resumos_ocorrencia'::regclass),
  'resumos_ocorrencia tem RLS ligado'
);
select ok(
  not has_function_privilege('authenticated', 'public.dados_do_resumo(uuid)', 'execute'),
  'usuário logado não chama dados_do_resumo'
);
select ok(
  not has_function_privilege('anon', 'public.dados_do_resumo(uuid)', 'execute'),
  'anônimo não chama dados_do_resumo'
);
select ok(
  has_function_privilege('service_role', 'public.dados_do_resumo(uuid)', 'execute'),
  'o ai-service chama dados_do_resumo'
);
select ok(
  not has_table_privilege('authenticated', 'public.resumos_ocorrencia', 'insert')
  and not has_table_privilege('authenticated', 'public.resumos_ocorrencia', 'update')
  and not has_table_privilege('authenticated', 'public.resumos_ocorrencia', 'delete'),
  'usuário logado não escreve resumo'
);
select ok(
  not has_table_privilege('anon', 'public.resumos_ocorrencia', 'select'),
  'anônimo não lê resumo'
);

-- ---------------------------------------------------------------------------
-- O ai-service grava o resumo
-- ---------------------------------------------------------------------------
set local role service_role;
insert into public.resumos_ocorrencia (ocorrencia_id, condominio_id, texto, modelo_versao)
values
  ('00000000-0000-0000-0000-000000001401', '00000000-0000-0000-0000-00000000c101',
   'Cheiro de gás no corredor do 3º andar.', 'teste'),
  ('00000000-0000-0000-0000-000000001403', '00000000-0000-0000-0000-00000000c002',
   'Portão do Bosque com defeito.', 'teste');

select throws_ok(
  $$insert into public.resumos_ocorrencia (ocorrencia_id, condominio_id, texto, modelo_versao)
    values ('00000000-0000-0000-0000-000000001402', '00000000-0000-0000-0000-00000000c002',
            'Outro condomínio', 'teste')$$,
  '23503', null,
  'o resumo não aponta para outro condomínio'
);
select throws_ok(
  $$insert into public.resumos_ocorrencia (ocorrencia_id, condominio_id, texto, modelo_versao)
    values ('00000000-0000-0000-0000-000000001402', '00000000-0000-0000-0000-00000000c101',
            repeat('a', 501), 'teste')$$,
  '23514', null,
  'resumo tem no máximo 500 caracteres'
);

select is(
  public.dados_do_resumo('00000000-0000-0000-0000-000000001402') -> 'relatos' -> 0 -> 'conversa',
  '[{"direcao": "entrada", "conteudo": "tá com cheiro de gás aqui"}, {"direcao": "saida", "conteudo": "Onde exatamente?"}]'::jsonb,
  'dados_do_resumo traz a conversa do WhatsApp na ordem'
);
select ok(
  not (public.dados_do_resumo('00000000-0000-0000-0000-000000001402')::text ~ '5531999990001|registrado_por|origem|urgencia'),
  'dados_do_resumo não traz celular, quem registrou, origem nem prioridade'
);
select is(
  public.dados_do_resumo('00000000-0000-0000-0000-000000009999'),
  null,
  'dados_do_resumo de ocorrência que não existe é nulo'
);

-- ---------------------------------------------------------------------------
-- Quem lê
-- ---------------------------------------------------------------------------
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select is(
  (select count(*) from public.resumos_ocorrencia)::int, 1,
  'a gestora do Jacarandá lê só o resumo do condomínio dela'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003"}';
select is(
  (select texto from public.resumos_ocorrencia),
  'Portão do Bosque com defeito.',
  'o gestor do Bosque lê só o resumo do Bosque'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a111"}';
select is(
  (select count(*) from public.resumos_ocorrencia)::int, 0,
  'o morador não lê o resumo, nem da própria ocorrência'
);
select throws_ok(
  $$update public.resumos_ocorrencia set texto = 'mudei'$$,
  '42501', null,
  'o morador não muda o resumo'
);

-- ---------------------------------------------------------------------------
-- Avisos para refazer
-- ---------------------------------------------------------------------------
set local role postgres;
select set_config('teste.avisos', pg_temp.avisos_de_resumo()::text, true);

-- Regra 4: o bot complementa a descrição.
update public.ocorrencias set descricao = descricao || ' Tá no corredor todo.'
where id = '00000000-0000-0000-0000-000000001401';
select is(
  pg_temp.avisos_de_resumo(), current_setting('teste.avisos')::bigint + 1,
  'mudar a descrição avisa o ai-service'
);

update public.ocorrencias set status = 'em_andamento'
where id = '00000000-0000-0000-0000-000000001401';
select is(
  pg_temp.avisos_de_resumo(), current_setting('teste.avisos')::bigint + 1,
  'mudar só o status não avisa'
);

update public.ocorrencias set local = '3º andar, perto do elevador'
where id = '00000000-0000-0000-0000-000000001401';
select is(
  pg_temp.avisos_de_resumo(), current_setting('teste.avisos')::bigint + 1,
  'no mesmo minuto, a mesma ocorrência não avisa de novo'
);

-- O minuto passou.
update private.avisos_resumo set ultimo_aviso = now() - interval '2 minutes';

-- Regra 5: a gestora junta e tira.
select set_config('teste.avisos', pg_temp.avisos_de_resumo()::text, true);
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select lives_ok(
  $$select public.juntar_ocorrencias(array[
      '00000000-0000-0000-0000-000000001401', '00000000-0000-0000-0000-000000001402'
    ]::uuid[])$$,
  'a gestora junta os dois relatos de gás'
);
set local role postgres;
select is(
  pg_temp.avisos_de_resumo(), current_setting('teste.avisos')::bigint + 1,
  'juntar avisa uma vez, pela principal'
);
select is(
  (select count(*)::int from public.resumos_ocorrencia r
   join public.ocorrencias_agrupadas g on g.ocorrencia_id = r.ocorrencia_id),
  0,
  'quem virou relato perde o resumo próprio'
);
select ok(
  not has_table_privilege('authenticated', 'private.avisos_resumo', 'select'),
  'usuário logado não vê o controle de avisos'
);

select set_config('teste.relato', (
  select g.ocorrencia_id::text from public.ocorrencias_agrupadas g
  where g.principal_id in ('00000000-0000-0000-0000-000000001401',
                           '00000000-0000-0000-0000-000000001402')
), true);
set local role service_role;
select is(
  pg_catalog.jsonb_array_length(
    public.dados_do_resumo(current_setting('teste.relato')::uuid) -> 'relatos'
  ),
  2,
  'pedido pelo relato, dados_do_resumo traz o grupo inteiro'
);

select * from finish();
rollback;
