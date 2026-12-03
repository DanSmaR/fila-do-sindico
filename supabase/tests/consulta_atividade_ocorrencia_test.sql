begin;

create extension if not exists pgtap with schema extensions;
select plan(9);

-- Caso de gás do seed: registro por morador e conclusão pelo funcionário.
insert into public.classificacoes_ia (ocorrencia_id, prioridade_sugerida, status_processamento, created_at)
select id, 'urgente', 'sucesso', created_at + interval '1 minute'
from public.ocorrencias where id = '00000000-0000-0000-0000-00000000e101';

insert into public.decisoes (ocorrencia_id, autor_id, acao, urgencia_definida, created_at)
select id, '00000000-0000-0000-0000-00000000a101', 'definir_prioridade', 'urgente',
       created_at + interval '2 minutes'
from public.ocorrencias where id = '00000000-0000-0000-0000-00000000e101';

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';

-- Reabre a ocorrência e conclui novamente, dessa vez como gestora.
do $$
begin
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-00000000e101', 'em_andamento');
  perform public.alterar_status_ocorrencia('00000000-0000-0000-0000-00000000e101', 'concluido');
  perform public.adicionar_comentario_ocorrencia('00000000-0000-0000-0000-00000000e101', 'Vistoria registrada.');
end;
$$;

select is(
  array(select tipo from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')),
  array['registro', 'prioridade', 'status', 'delegacao', 'conclusao', 'status', 'conclusao', 'comentario'],
  'Ordem cronológica, com desempate de tipos e sem classificação da IA'
);

select is(
  array(select autor_id from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')),
  array[
    '00000000-0000-0000-0000-00000000a114'::uuid,
    auth.uid(), auth.uid(), auth.uid(), null, auth.uid(), auth.uid(), auth.uid()
  ],
  'Autoria do registro e das ações da gestora'
);

select results_eq(
  $$select autor_funcionario_id, autor_nome
    from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')
    where tipo = 'conclusao' and autor_id is null$$,
  $$select f.id, f.nome from public.delegacoes d join public.funcionarios f on f.id = d.funcionario_id
    where d.ocorrencia_id = '00000000-0000-0000-0000-00000000e101'$$,
  'A conclusão pelo link identifica o funcionário da delegação'
);

select is(
  (select dados ->> 'texto' from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')
   where tipo = 'comentario'),
  'Vistoria registrada.',
  'A gestora lê o comentário interno'
);

select is_empty(
  $$select * from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-000000000000')$$,
  'Ocorrência inexistente retorna lista vazia'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003"}';
select is_empty(
  $$select * from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')$$,
  'Gestor de outro condomínio recebe lista vazia'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a114"}';
select is_empty(
  $$select * from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')$$,
  'Morador recebe lista vazia mesmo na ocorrência que registrou'
);

reset role;
update public.vinculos set inicio_vigencia = current_date + 1
where usuario_id = '00000000-0000-0000-0000-00000000a101'
  and condominio_id = '00000000-0000-0000-0000-00000000c102' and tipo = 'gestor';

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select is_empty(
  $$select * from public.consultar_atividade_ocorrencia('00000000-0000-0000-0000-00000000e101')$$,
  'Gestora com vínculo ainda fora da vigência recebe lista vazia'
);

reset role;
select ok(
  not has_function_privilege('anon', 'public.consultar_atividade_ocorrencia(uuid)', 'execute'),
  'Visitante não tem permissão para executar a consulta'
);

select * from finish();
rollback;
