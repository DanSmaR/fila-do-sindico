begin;

create extension if not exists pgtap with schema extensions;
select plan(26);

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

-- Ocorrências de teste no Edifício Jacarandá (c101) e no Residencial Bosque (c002):
-- 1301: formulário (aplicativo), Carlos (a111), para delegar -> re-delegar -> concluir pelo link
-- 1302: WhatsApp com relatado_por, Fernanda (a112), para "Eu cuido" -> concluir pelo síndico
-- 1303: WhatsApp sem relatado_por -> não gera aviso
-- 1304: telefone com relatado_por -> não gera aviso
-- 1305: formulário, Carlos (a111), para Em andamento manual (sem aviso) e agrupamento
-- 1306: formulário, Fernanda (a112), urgente, para agrupar com 1305 e concluir em grupo
-- 1307: formulário no Bosque (c002), para validar isolamento RLS
insert into public.ocorrencias (
  id, condominio_id, registrado_por, relatado_por, descricao, origem
)
values
  ('00000000-0000-0000-0000-000000001301', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', null, 'Vazamento na garagem do subsolo.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001302', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a112', '00000000-0000-0000-0000-00000000a112', 'Portão da garagem travando.', 'whatsapp'),
  ('00000000-0000-0000-0000-000000001303', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a101', null, 'Mensagem avulsa pelo WhatsApp.', 'whatsapp'),
  ('00000000-0000-0000-0000-000000001304', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a111', 'Relato privado por telefone.', 'telefone'),
  ('00000000-0000-0000-0000-000000001305', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', null, 'Interfone mudo no bloco A.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001306', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a112', null, 'Cheiro forte de gás no bloco A.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001307', '00000000-0000-0000-0000-00000000c002',
   '00000000-0000-0000-0000-00000000a003', null, 'Portão do Bosque com defeito.', 'aplicativo');

set local role service_role;
do $$
begin
  perform public.gravar_classificacao(
    '00000000-0000-0000-0000-000000001301', 'normal', 'hidraulica', 'Cano.', 'ia',
    p_titulo_curto => 'Vazamento na garagem'
  );
  perform public.gravar_classificacao(
    '00000000-0000-0000-0000-000000001302', 'alta', 'estrutura', 'Portão.', 'ia',
    p_titulo_curto => 'Portão travando'
  );
  perform public.gravar_classificacao(
    '00000000-0000-0000-0000-000000001306', 'urgente', 'seguranca', 'Trava de gás.', 'ia+trava',
    p_titulo_curto => 'Gás no bloco A'
  );
end;
$$;

-- Ações da gestora Helena (a101).
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';

do $$
declare
  v_sebastiao uuid;
  v_josue uuid;
begin
  select id into v_sebastiao from public.funcionarios
  where condominio_id = '00000000-0000-0000-0000-00000000c101' and nome = 'Sebastião Ramos' and ativo;
  select id into v_josue from public.funcionarios
  where condominio_id = '00000000-0000-0000-0000-00000000c101' and nome = 'Josué Almeida' and ativo;

  perform set_config('teste.sebastiao', v_sebastiao::text, true);
  perform set_config('teste.josue', v_josue::text, true);

  -- Delega 1301 (aplicativo), 1303 (whatsapp sem relatado_por) e 1304 (telefone).
  perform public.delegar_ocorrencia('00000000-0000-0000-0000-000000001301', v_sebastiao);
  perform public.delegar_ocorrencia('00000000-0000-0000-0000-000000001303', v_sebastiao);
  perform public.delegar_ocorrencia('00000000-0000-0000-0000-000000001304', v_sebastiao);

  -- Troca prioridade de 1301 e muda status manual de 1305 para em_andamento: nenhum gera aviso.
  perform public.definir_prioridade_ocorrencia('00000000-0000-0000-0000-000000001301', 'urgente');
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-000000001305', 'em_andamento');

  -- Síndico clica em "Eu cuido" em 1302 (whatsapp com relatado_por).
  perform public.assumir_ocorrencia('00000000-0000-0000-0000-000000001302');
end;
$$;

select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'),
  1, 'Delegar ocorrência do aplicativo cria 1 aviso de encaminhada'
);
select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'encaminhada'),
  1, 'Eu cuido em ocorrência do WhatsApp cria 1 aviso de encaminhada'
);
select is_empty(
  $$select id from public.avisos_morador where ocorrencia_id = '00000000-0000-0000-0000-000000001303'$$,
  'WhatsApp sem relatado_por não cria aviso'
);
select is_empty(
  $$select id from public.avisos_morador where ocorrencia_id = '00000000-0000-0000-0000-000000001304'$$,
  'Telefone não cria aviso'
);
select is_empty(
  $$select id from public.avisos_morador where ocorrencia_id = '00000000-0000-0000-0000-000000001305'$$,
  'Mudança manual para Em andamento não cria aviso'
);

-- Guarda o ID do aviso encaminhada de 1301 para garantir que trocar responsável não duplica nem recria.
create temp table aviso_ids as
select id, ocorrencia_id, tipo
from public.avisos_morador
where ocorrencia_id in ('00000000-0000-0000-0000-000000001301', '00000000-0000-0000-0000-000000001302');
grant select on aviso_ids to service_role;

do $$
begin
  -- Troca de responsável em 1301 (delegar para Josué, depois assumir, depois delegar de novo).
  perform set_config(
    'teste.token_1301',
    public.delegar_ocorrencia(
      '00000000-0000-0000-0000-000000001301',
      current_setting('teste.josue')::uuid
    ),
    true
  );
  perform public.assumir_ocorrencia('00000000-0000-0000-0000-000000001301');
  perform set_config(
    'teste.token_1301',
    public.delegar_ocorrencia(
      '00000000-0000-0000-0000-000000001301',
      current_setting('teste.josue')::uuid
    ),
    true
  );

  -- Síndico conclui 1302.
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-000000001302', 'concluido');

  -- Agrupa 1305 (Carlos) e 1306 (Fernanda, urgente) e depois conclui a principal.
  perform set_config(
    'teste.principal_grupo',
    public.juntar_ocorrencias(array[
      '00000000-0000-0000-0000-000000001305'::uuid,
      '00000000-0000-0000-0000-000000001306'::uuid
    ])::text,
    true
  );
  perform public.delegar_ocorrencia(
    current_setting('teste.principal_grupo')::uuid,
    current_setting('teste.sebastiao')::uuid
  );
  perform public.alterar_status_ocorrencia(current_setting('teste.principal_grupo')::uuid, 'concluido');
end;
$$;

-- Funcionário conclui 1301 pelo link com comentário contendo nome próprio.
set local role anon;
select lives_ok(
  $$select public.concluir_tarefa(current_setting('teste.token_1301'), 'Josué trocou o registro.')$$,
  'Conclusão pelo link dispara o aviso sem erro'
);

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';

select results_eq(
  $$select id from public.avisos_morador
    where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'$$,
  $$select id from aviso_ids
    where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'$$,
  'Trocar de responsável preserva o mesmo aviso de encaminhada sem repetir'
);

select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'concluida'),
  1, 'Conclusão pelo funcionário gera aviso de concluída'
);
select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'concluida'),
  1, 'Conclusão pelo síndico gera aviso de concluída'
);

-- Mesmo com voltar e concluir de novo, não cria segundo aviso de concluída.
do $$
begin
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-000000001302', 'em_andamento');
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-000000001302', 'concluido');
end;
$$;

select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'concluida'),
  1, 'Voltar status e concluir novamente mantém no máximo 1 aviso de concluída'
);

-- Grupo (1305 + 1306): cada ocorrência recebe encaminhada e concluida próprias.
select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id in ('00000000-0000-0000-0000-000000001305', '00000000-0000-0000-0000-000000001306')
     and tipo = 'encaminhada'),
  2, 'Delegar grupo cria aviso encaminhada para cada ocorrência do grupo'
);
select is(
  (select count(*)::integer from public.avisos_morador
   where ocorrencia_id in ('00000000-0000-0000-0000-000000001305', '00000000-0000-0000-0000-000000001306')
     and tipo = 'concluida'),
  2, 'Concluir grupo cria aviso concluída para cada ocorrência do grupo'
);

-- Isolamento RLS e permissões das funções internas.
select throws_ok(
  $$update public.avisos_morador set situacao = 'enviado'$$, '42501', null,
  'Gestora não pode gravar avisos diretamente'
);
select throws_ok(
  $$select public.dados_do_aviso_morador(null)$$, '42501', null,
  'Gestora não pode executar RPC que expõe celular do morador'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003"}';
select is_empty(
  $$select id from public.avisos_morador where condominio_id = '00000000-0000-0000-0000-00000000c101'$$,
  'Gestor do Bosque não vê avisos do Jacarandá'
);

-- Fila do pg_net contém apenas {"id": ...} para /aviso-morador.
reset role;
delete from aviso_ids;
insert into aviso_ids
select id, ocorrencia_id, tipo
from public.avisos_morador
where ocorrencia_id in (
  '00000000-0000-0000-0000-000000001301',
  '00000000-0000-0000-0000-000000001302',
  '00000000-0000-0000-0000-000000001305',
  '00000000-0000-0000-0000-000000001306'
);

select results_eq(
  $$select convert_from(body, 'UTF8')::jsonb
    from net.http_request_queue where url = 'http://127.0.0.1:1/aviso-morador'
    and headers ->> 'X-Webhook-Secret' = 'valor-ficticio-do-teste'
    order by convert_from(body, 'UTF8')::jsonb$$,
  $$select jsonb_build_object('id', id) from aviso_ids order by jsonb_build_object('id', id)$$,
  'Cada aviso enfileira chamada única ao ai-service com somente o ID'
);

-- RPCs da service_role: conteúdo seguro, reserva, cota compartilhada e recuperação.
set local role service_role;
select is(
  public.dados_do_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada')
  )->>'celular',
  '5511900000303', 'RPC devolve celular do morador do aplicativo'
);
select is(
  public.dados_do_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'encaminhada')
  )->>'celular',
  '5511900000304', 'RPC devolve celular do morador relatado pelo WhatsApp'
);
select ok(
  not (public.dados_do_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'concluida')
  )::text ~* 'urgente|Josué|trocou o registro|subsolo'),
  'RPC nunca expõe prioridade, nome do funcionário, comentário nem relato livre'
);

-- Simula cota compartilhada com alertas_urgentes (49 mensagens já enviadas em alertas).
reset role;
insert into public.alertas_urgentes (
  ocorrencia_id, condominio_id, situacao, mensagens, dia_reserva, reservado_em, finalizado_em
)
values (
  '00000000-0000-0000-0000-000000001307',
  '00000000-0000-0000-0000-00000000c002',
  'enviado',
  49,
  (clock_timestamp() at time zone 'America/Sao_Paulo')::date,
  clock_timestamp(),
  clock_timestamp()
);

set local role service_role;
select is(
  public.reservar_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'),
    1, 50
  ),
  'ok', 'Usa a 50ª mensagem da cota global compartilhada'
);
select is(
  public.reservar_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'),
    1, 50
  ),
  'ocupado', 'Reserva repetida do mesmo aviso retorna ocupado'
);
select is(
  public.reservar_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'concluida'),
    1, 50
  ),
  'limite', 'Cota diária compartilhada barra o 51º envio no dia'
);
select is(
  public.dados_do_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'concluida')
  )->>'situacao',
  'falha', 'Exceder o limite grava falha atomicamente'
);

do $$
begin
  perform public.registrar_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001301' and tipo = 'encaminhada'),
    'enviado', 'Enviado.', 1
  );
  perform public.registrar_aviso_morador(
    (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'encaminhada'),
    'simulado', 'Simulado fora da prod.', 0
  );
end;
$$;

reset role;
update public.avisos_morador
set created_at = now() - interval '6 minutes'
where id = (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'concluida');

set local role service_role;
select is(
  (select situacao from public.listar_avisos_morador_parados()
   where id = (select id from aviso_ids where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'concluida')),
  'pendente', 'Recuperação lista avisos pendentes antigos'
);

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select is(
  (select array_agg(situacao order by tipo) from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001301'),
  array['falha', 'enviado'], 'Envio e falha ficam registrados em avisos_morador'
);
select is(
  (select situacao from public.avisos_morador
   where ocorrencia_id = '00000000-0000-0000-0000-000000001302' and tipo = 'encaminhada'),
  'simulado', 'Simulação fica registrada em avisos_morador'
);

select * from finish();
rollback;
