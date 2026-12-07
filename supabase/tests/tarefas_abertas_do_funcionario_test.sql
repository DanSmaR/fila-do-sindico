begin;

create extension if not exists pgtap with schema extensions;
select plan(25);

-- Cenário (SQUAD1-131): a Helena delega três ocorrências do Edifício Jacarandá ao Josué e uma do
-- Residencial Ipê Amarelo ao Josué de lá (o mesmo zelador cadastrado nos dois condomínios).
-- Os tokens ficam em configurações da transação, que qualquer papel lê.
-- As ocorrências nascem aqui, para o teste não depender de quantas o seed deixa em "novo".
insert into public.ocorrencias (id, condominio_id, registrado_por, descricao, origem)
values
  ('00000000-0000-0000-0000-000000001311', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Lâmpada queimada no hall do bloco A.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001312', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Tomada solta na garagem.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001313', '00000000-0000-0000-0000-00000000c101',
   '00000000-0000-0000-0000-00000000a111', 'Interfone do bloco B sem som.', 'aplicativo'),
  ('00000000-0000-0000-0000-000000001314', '00000000-0000-0000-0000-00000000c102',
   '00000000-0000-0000-0000-00000000a114', 'Luz do jardim apagada.', 'aplicativo');

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';

do $$
declare
  v_josue uuid;
  v_josue_ipe uuid;
  v_ocorrencias uuid[];
  v_ipe uuid;
begin
  select id into v_josue from public.funcionarios
  where condominio_id = '00000000-0000-0000-0000-00000000c101' and nome = 'Josué Almeida' and ativo;
  select id into v_josue_ipe from public.funcionarios
  where condominio_id = '00000000-0000-0000-0000-00000000c102' and nome = 'Josué Almeida' and ativo;

  v_ocorrencias := array[
    '00000000-0000-0000-0000-000000001311'::uuid,
    '00000000-0000-0000-0000-000000001312'::uuid,
    '00000000-0000-0000-0000-000000001313'::uuid
  ];
  v_ipe := '00000000-0000-0000-0000-000000001314';

  perform set_config('teste.josue', v_josue::text, true);
  perform set_config('teste.oco1', v_ocorrencias[1]::text, true);
  perform set_config('teste.oco2', v_ocorrencias[2]::text, true);
  perform set_config('teste.oco3', v_ocorrencias[3]::text, true);
  perform set_config('teste.token1', public.delegar_ocorrencia(v_ocorrencias[1], v_josue), true);
  perform set_config('teste.token2', public.delegar_ocorrencia(v_ocorrencias[2], v_josue), true);
  perform set_config('teste.token3', public.delegar_ocorrencia(v_ocorrencias[3], v_josue), true);
  perform set_config('teste.token_ipe', public.delegar_ocorrencia(v_ipe, v_josue_ipe), true);
end;
$$;

-- Prioridades e datas fixas, para conferir a ordem: oco1 Alta há 1 hora, oco2 Urgente há 5 horas,
-- oco3 Alta há 2 dias.
update public.ocorrencias set urgencia_atual = 'alta' where id = current_setting('teste.oco1')::uuid;
update public.ocorrencias set urgencia_atual = 'urgente' where id = current_setting('teste.oco2')::uuid;
update public.ocorrencias set urgencia_atual = 'alta' where id = current_setting('teste.oco3')::uuid;
update public.delegacoes set created_at = now() - interval '1 hour'
where ocorrencia_id = current_setting('teste.oco1')::uuid and situacao = 'ativa';
update public.delegacoes set created_at = now() - interval '5 hours'
where ocorrencia_id = current_setting('teste.oco2')::uuid and situacao = 'ativa';
update public.delegacoes set created_at = now() - interval '2 days'
where ocorrencia_id = current_setting('teste.oco3')::uuid and situacao = 'ativa';

do $$
begin
  perform set_config('teste.d1', (select id from public.delegacoes
    where ocorrencia_id = current_setting('teste.oco1')::uuid and situacao = 'ativa')::text, true);
  perform set_config('teste.d2', (select id from public.delegacoes
    where ocorrencia_id = current_setting('teste.oco2')::uuid and situacao = 'ativa')::text, true);
  perform set_config('teste.d3', (select id from public.delegacoes
    where ocorrencia_id = current_setting('teste.oco3')::uuid and situacao = 'ativa')::text, true);
  -- Uma delegação de outro funcionário (os casos concluídos do seed).
  perform set_config('teste.d_outro', (select id from public.delegacoes
    where funcionario_id <> current_setting('teste.josue')::uuid limit 1)::text, true);
end;
$$;

-- O funcionário abre o link sem conta.
set local role anon;

select is(
  array(select delegacao_id from public.tarefas_abertas_do_link(current_setting('teste.token1'))),
  array[current_setting('teste.d2')::uuid, current_setting('teste.d3')::uuid, current_setting('teste.d1')::uuid],
  'Lista por prioridade e, na mesma prioridade, a mais antiga primeiro'
);

select is(
  array(select eh_esta from public.tarefas_abertas_do_link(current_setting('teste.token1'))),
  array[false, false, true],
  'Marca a tarefa do próprio link'
);

select is(
  array(select eh_esta from public.tarefas_abertas_do_link(
    current_setting('teste.token1'), current_setting('teste.d3')::uuid)),
  array[false, true, false],
  'Marca a tarefa escolhida na lista'
);

select is(
  (select count(*)::int from public.tarefas_abertas_do_link(current_setting('teste.token_ipe'))),
  1,
  'No outro condomínio, só a tarefa de lá'
);

select is_empty(
  $$select * from public.tarefas_abertas_do_link('AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA')$$,
  'Token inexistente: nenhuma linha'
);

select is_empty(
  $$select * from public.tarefas_abertas_do_link('curto')$$,
  'Token com formato errado: nenhuma linha'
);

select is(
  (select urgencia || ' · ' || situacao from public.ver_tarefa_do_link(
    current_setting('teste.token1'), current_setting('teste.d2')::uuid)),
  'urgente · ativa',
  'Abre pela lista outra tarefa do mesmo funcionário, com a prioridade'
);

select is(
  (select urgencia from public.ver_tarefa_do_link(current_setting('teste.token1'))),
  'alta',
  'A página da própria tarefa mostra a prioridade'
);

select is_empty(
  format($$select * from public.ver_tarefa_do_link(%L, %L::uuid)$$,
    current_setting('teste.token1'), current_setting('teste.d_outro')),
  'Não abre delegação de outro funcionário'
);

select is_empty(
  format($$select * from public.ver_tarefa_do_link(%L, %L::uuid)$$,
    current_setting('teste.token_ipe'), current_setting('teste.d2')),
  'Não abre tarefa de outro condomínio, mesmo sendo a mesma pessoa'
);

select is_empty(
  format($$select * from public.casos_parecidos_da_tarefa_da_lista(%L, %L::uuid)$$,
    current_setting('teste.token1'), current_setting('teste.d_outro')),
  'Casos parecidos de delegação de outro funcionário: nada'
);

-- Conclui pela lista a tarefa oco2, a partir do link da oco1.
select lives_ok(
  format($$select public.concluir_tarefa_da_lista(%L, %L::uuid, '  troquei o registro  ', true)$$,
    current_setting('teste.token1'), current_setting('teste.d2')),
  'Conclui pela lista'
);

reset role;
select is(
  (select o.status || ' · ' || d.situacao || ' · ' || d.comentario || ' · ' || d.comentario_compartilhavel
   from public.delegacoes d join public.ocorrencias o on o.id = d.ocorrencia_id
   where d.id = current_setting('teste.d2')::uuid),
  'concluido · concluida · troquei o registro · true',
  'A conclusão pela lista grava status, comentário e a marcação de compartilhável'
);
select is(
  (select count(*)::int from public.historico_status
   where ocorrencia_id = current_setting('teste.oco2')::uuid
     and status_novo = 'concluido' and autor_id is null),
  1,
  'Histórico sem autor, como na conclusão pelo próprio link'
);
set local role anon;

select is(
  (select count(*)::int from public.tarefas_abertas_do_link(current_setting('teste.token2'))),
  2,
  'O link da tarefa concluída ainda mostra as outras tarefas abertas'
);

-- Link encerrado há mais de 30 dias não dá mais acesso.
reset role;
update public.delegacoes set concluida_em = now() - interval '31 days'
where id = current_setting('teste.d2')::uuid;
set local role anon;
select is_empty(
  format($$select * from public.tarefas_abertas_do_link(%L)$$, current_setting('teste.token2')),
  'Link de tarefa concluída há mais de 30 dias não mostra a lista'
);
reset role;
update public.delegacoes set concluida_em = now()
where id = current_setting('teste.d2')::uuid;
set local role anon;

select throws_ok(
  format($$select public.concluir_tarefa_da_lista(%L, %L::uuid, null, false)$$,
    current_setting('teste.token1'), current_setting('teste.d2')),
  '22023', 'Esta tarefa já foi encerrada.',
  'Tarefa já concluída não conclui de novo'
);

-- A Helena tira a oco3 do Josué (muda o status): o link dela não dá mais acesso à lista.
reset role;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select public.alterar_status_ocorrencia(current_setting('teste.oco3')::uuid, 'em_andamento');
set local role anon;

select is_empty(
  format($$select * from public.tarefas_abertas_do_link(%L)$$, current_setting('teste.token3')),
  'Link revogado não mostra a lista'
);

select is(
  array(select delegacao_id from public.tarefas_abertas_do_link(current_setting('teste.token1'))),
  array[current_setting('teste.d1')::uuid],
  'A tarefa tirada do funcionário some da lista'
);

-- A oco3, revogada, é concluída depois: o link revogado continua sem acesso (revisor-rls).
reset role;
-- O teste roda numa transação só, com um now() só: a revogação vai para uma hora antes, como
-- seria na vida real.
update public.delegacoes set revogada_em = now() - interval '1 hour'
where id = current_setting('teste.d3')::uuid;
select public.alterar_status_ocorrencia(current_setting('teste.oco3')::uuid, 'concluido');
set local role anon;

select is_empty(
  format($$select * from public.tarefas_abertas_do_link(%L)$$, current_setting('teste.token3')),
  'Link revogado continua sem acesso depois que a ocorrência é concluída'
);

-- A Helena desativa o Josué.
reset role;
select public.desativar_funcionario(current_setting('teste.josue')::uuid);
set local role anon;

select throws_ok(
  format($$select * from public.tarefas_abertas_do_link(%L)$$, current_setting('teste.token1')),
  '42501', 'Seu acesso às tarefas deste condomínio foi encerrado. Se tiver dúvida, fale com o síndico.',
  'Funcionário desativado: aviso de acesso encerrado no lugar da lista'
);

select is(
  (select situacao from public.ver_tarefa_do_link(current_setting('teste.token1'))),
  'ativa',
  'Funcionário desativado: a página da própria tarefa continua (decisão da US 3)'
);

select is_empty(
  format($$select * from public.ver_tarefa_do_link(%L, %L::uuid)$$,
    current_setting('teste.token2'), current_setting('teste.d1')),
  'Funcionário desativado: não abre outra tarefa pela lista'
);

-- A Helena conclui a oco1 direto no quadro, com a tarefa ainda com o Josué: esse link encerrado
-- continua dando acesso (a lista em si depende de o funcionário estar ativo).
reset role;
select public.alterar_status_ocorrencia(current_setting('teste.oco1')::uuid, 'concluido');
select is(
  (select count(*)::int from private.acesso_pela_tarefa(current_setting('teste.token1'))),
  1,
  'Tarefa concluída pelo gestor enquanto estava com o funcionário: o link ainda dá acesso'
);

select ok(
  not has_function_privilege('anon', 'private.delegacao_pela_lista(text, uuid)', 'execute')
  and not has_function_privilege('authenticated', 'private.acesso_pela_tarefa(text)', 'execute'),
  'As funções auxiliares não são chamadas de fora'
);

select * from finish();
rollback;
