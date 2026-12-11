begin;

create extension if not exists pgtap with schema extensions;
select plan(35);

-- As requisições do pg_net só saem no commit, e o teste termina com rollback.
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

insert into public.ocorrencias (id, condominio_id, registrado_por, descricao, origem)
values
  ('00000000-0000-0000-0000-000000001061', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Relato privado da primeira ocorrência.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001062', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Cheiro de gás perto da minha unidade.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001063', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a101', 'Relato privado por telefone.', 'telefone'),
  ('00000000-0000-0000-0000-000000001064', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Barulho de obra.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001065', '00000000-0000-0000-0000-00000000c002',
   '00000000-0000-0000-0000-00000000a003', 'Portão travado.', 'telefone'),
  ('00000000-0000-0000-0000-000000001066', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Vazamento de gás.', 'aplicativo');
update public.ocorrencias set local = 'Bloco A, 3º andar'
where id = '00000000-0000-0000-0000-000000001062';

set local role service_role;
do $$
begin
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001061', 'urgente', 'seguranca', 'Risco imediato.', 'ia',
    p_titulo_curto => 'Risco no condomínio');
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001062', 'urgente', 'seguranca', 'Trava de gás.', 'ia+trava');
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001063', 'alta', 'seguranca', 'Precisa de atenção.', 'ia');
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001064', 'baixa', 'outros', 'Sem risco.', 'ia');
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001065', 'urgente', 'seguranca', 'Acesso travado.', 'ia');
  perform public.gravar_classificacao('00000000-0000-0000-0000-000000001066', 'urgente', 'seguranca', 'Trava de gás.', 'regra+trava');
end;
$$;

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';

select is((select situacao from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001061'),
  'pendente', 'Urgente pela IA cria o pedido');
select is((select situacao from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001062'),
  'pendente', 'Urgente pela trava cria o pedido');
select is_empty($$select id from public.alertas_urgentes
  where ocorrencia_id in ('00000000-0000-0000-0000-000000001063', '00000000-0000-0000-0000-000000001064')$$, 'Alta e Baixa não criam pedido');

do $$
begin
  perform public.definir_prioridade_ocorrencia('00000000-0000-0000-0000-000000001063', 'urgente');
end;
$$;

select is((select situacao from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001063'),
  'pendente', 'Urgente pelo síndico cria o pedido');

create temp table alerta_ids as
select id, ocorrencia_id from public.alertas_urgentes
where ocorrencia_id in ('00000000-0000-0000-0000-000000001061', '00000000-0000-0000-0000-000000001062',
                        '00000000-0000-0000-0000-000000001063', '00000000-0000-0000-0000-000000001066');
grant select on alerta_ids to service_role;

do $$
begin
  perform public.definir_prioridade_ocorrencia('00000000-0000-0000-0000-000000001063', 'alta');
  perform public.definir_prioridade_ocorrencia('00000000-0000-0000-0000-000000001063', 'urgente');
end;
$$;

select results_eq(
  $$select id from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001063'$$,
  $$select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001063'$$,
  'Sair de Urgente e voltar preserva o mesmo alerta');
select is_empty($$select id from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001065'$$,
  'A primeira gestora não vê o alerta do outro condomínio');
select throws_ok(
  $$update public.alertas_urgentes set situacao = 'enviado'$$, '42501', null,
  'Gestora não pode gravar alertas diretamente');
select throws_ok(
  $$select public.dados_do_alerta(null)$$, '42501', null,
  'Gestora não pode executar RPC que expõe celulares');

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003"}';
select is((select situacao from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001065'),
  'pendente', 'O segundo gestor vê o próprio alerta');
select is_empty($$select id from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001061'$$,
  'O segundo gestor não vê o alerta da primeira gestora');
insert into alerta_ids
select id, ocorrencia_id from public.alertas_urgentes where ocorrencia_id = '00000000-0000-0000-0000-000000001065';

reset role;
select results_eq(
  $$select convert_from(body, 'UTF8')::jsonb
    from net.http_request_queue where url = 'http://127.0.0.1:1/alerta'
    and headers ->> 'X-Webhook-Secret' = 'valor-ficticio-do-teste'
    order by convert_from(body, 'UTF8')::jsonb$$,
  $$select jsonb_build_object('id', id) from alerta_ids order by jsonb_build_object('id', id)$$,
  'Cada ocorrência urgente enfileira um único aviso com somente o ID do alerta');

set local role service_role;
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'))->>'titulo',
  'Risco no condomínio', 'A RPC usa o título curto');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'))->'titulo',
  'null'::jsonb, 'Sem título curto, retorna nulo');
-- SQUAD1-174: a descrição vai só para o ai-service detectar o tipo de emergência; o alerta não a usa.
select ok(not has_function_privilege('anon', 'public.dados_do_alerta(uuid)', 'execute'),
  'anon não executa dados_do_alerta');
select ok(not has_function_privilege('authenticated', 'public.dados_do_alerta(uuid)', 'execute'),
  'authenticated não executa dados_do_alerta');
select ok(not has_function_privilege('public', 'public.dados_do_alerta(uuid)', 'execute'),
  'public não executa dados_do_alerta');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'))->>'descricao',
  'Cheiro de gás perto da minha unidade.', 'A RPC entrega a descrição para detectar a emergência');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'))->>'categoria',
  'seguranca', 'A RPC entrega a categoria');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'))->>'local',
  'Bloco A, 3º andar', 'A RPC entrega o local');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'))->'local',
  'null'::jsonb, 'Sem local, retorna nulo');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001063'))->'relatado_por',
  'null'::jsonb, 'Registro manual sem relator não usa o nome do gestor');

select is(public.reservar_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'), 50, 50),
  'ok', 'Reserva exatamente a cota do dia');
select is((public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'))
    ->> 'mensagens_hoje')::integer, 50, 'JSON informa o consumo exigido pelo cliente da PR #65');
reset role;
select is((select dia_reserva from public.alertas_urgentes
    where ocorrencia_id = '00000000-0000-0000-0000-000000001061'),
  (clock_timestamp() at time zone 'America/Sao_Paulo')::date, 'Dia da reserva usa o calendário de São Paulo');
update public.alertas_urgentes
set reservado_em = now() - interval '6 minutes'
where ocorrencia_id = '00000000-0000-0000-0000-000000001061';
update public.alertas_urgentes
set created_at = now() - interval '6 minutes'
where ocorrencia_id = '00000000-0000-0000-0000-000000001062';
set local role service_role;
select is((select situacao from public.listar_alertas_parados()
    where id = (select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062')),
  'pendente', 'Recuperação lista pedidos pendentes antigos');
select is((select situacao from public.listar_alertas_parados('enviando')
    where id = (select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061')),
  'enviando', 'Reserva parada é listada para conferência');
select is_empty(
  $$select p.id from public.listar_alertas_parados() p
    join alerta_ids a on a.id = p.id where a.ocorrencia_id = '00000000-0000-0000-0000-000000001063'$$,
  'Alerta recente ainda não entra na recuperação');
select is(public.reservar_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'), 1, 50),
  'ocupado', 'A mesma reserva não é concedida duas vezes');
select is(public.reservar_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001065'), 1, 50),
  'limite', 'A reserva em enviando consome a cota');
select is(public.dados_do_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001065'))->>'situacao',
  'falha', 'A falha por limite é registrada na mesma operação');
do $$
begin
  perform public.registrar_alerta(
    (select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001061'), 'enviado', 'Aceito.', 50);
  perform public.registrar_alerta(
    (select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001063'), 'simulado', 'Simulação.', 0);
end;
$$;
select is(public.reservar_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001066'), 1, 50),
  'limite', 'O envio continua consumindo a cota');
reset role;
update public.alertas_urgentes
set dia_reserva = (clock_timestamp() at time zone 'America/Sao_Paulo')::date - 1
where ocorrencia_id = '00000000-0000-0000-0000-000000001061';
set local role service_role;
select is(public.reservar_alerta((select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'), 1, 50),
  'ok', 'O envio de ontem em São Paulo não consome a cota de hoje');
do $$
begin
  perform public.registrar_alerta(
    (select id from alerta_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001062'), 'falha', 'Envio falhou.', 0);
end;
$$;

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select is((select array_agg(situacao order by ocorrencia_id) from public.alertas_urgentes
    where ocorrencia_id in ('00000000-0000-0000-0000-000000001061', '00000000-0000-0000-0000-000000001062', '00000000-0000-0000-0000-000000001063')),
  array['enviado', 'falha', 'simulado'], 'Envio, falha e simulação ficam registrados');
select is((select status from public.listar_ocorrencias_gestor() where id = '00000000-0000-0000-0000-000000001062'),
  'novo', 'A falha preserva a ocorrência na fila');
select is((select dados from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-000000001061')
    where tipo = 'alerta_enviado'), '{"mensagens":50}'::jsonb, 'Envio aparece no histórico');

select * from finish();
rollback;
