-- Desfaz o que a demo final cria (SQUAD1-150), para rodar depois de cada ensaio.
-- Nunca use `supabase db reset` na stage ou na produção: ele apaga a base inteira.
--
-- Rode no SQL Editor do ambiente (ou com psql no banco local). Tudo passa pelas funções de
-- verdade, em nome da Helena, então o histórico só cresce: o histórico de status, a
-- classificação da IA e as decisões não aceitam DELETE (SQUAD1-91).
--
-- O que ele faz:
--   1. desfaz os grupos do Edifício Jacarandá (tirar_do_grupo);
--   2. volta os dois relatos de gás do Jacarandá para Novo, sem delegação nem conclusão
--      (alterar_status_ocorrencia revoga o link ativo);
--   3. conclui as ocorrências abertas pelo bot do WhatsApp nos condomínios da Helena, que saem
--      da fila e vão para Concluído (não dá para apagar sem desligar as travas do histórico).
--
-- Fica como está: a prioridade confirmada pela Helena, os comentários internos e o histórico.

do $reset$
declare
  v_gestora constant uuid := '00000000-0000-0000-0000-00000000a101';
  v_jacaranda constant uuid := '00000000-0000-0000-0000-00000000c101';
  v_claims_antes text := current_setting('request.jwt.claims', true);
  v_id uuid;
  v_grupos integer := 0;
  v_gas integer := 0;
  v_bot integer := 0;
begin
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', v_gestora, 'role', 'authenticated')::text, true);

  -- 1. Grupo concluído não deixa tirar ninguém: a principal volta para Novo antes.
  for v_id in
    select distinct g.principal_id
    from public.ocorrencias_agrupadas g
    join public.ocorrencias oc on oc.id = g.principal_id
    where g.condominio_id = v_jacaranda and oc.status = 'concluido'
  loop
    perform public.alterar_status_ocorrencia(v_id, 'novo');
  end loop;

  for v_id in
    select g.ocorrencia_id
    from public.ocorrencias_agrupadas g
    where g.condominio_id = v_jacaranda
  loop
    perform public.tirar_do_grupo(v_id);
    v_grupos := v_grupos + 1;
  end loop;

  -- 2. Os dois relatos de gás da demo.
  for v_id in
    select oc.id
    from public.ocorrencias oc
    where oc.condominio_id = v_jacaranda
      and oc.status <> 'novo'
      and oc.descricao in (
        'cheiro de gas no corredor do 3 andar, bem forte, acho q vem do 302',
        'Boa noite. Estou sentindo cheiro de gás no andar desde cedo, já bati no 302 e ninguém atende.'
      )
  loop
    perform public.alterar_status_ocorrencia(v_id, 'novo');
    v_gas := v_gas + 1;
  end loop;

  -- 3. O que o bot abriu e ainda está aberto.
  for v_id in
    select oc.id
    from public.ocorrencias oc
    -- Só os cinco condomínios da demo, nunca outro em que a Helena venha a ter vínculo.
    where oc.condominio_id in (
        '00000000-0000-0000-0000-00000000c101', '00000000-0000-0000-0000-00000000c102',
        '00000000-0000-0000-0000-00000000c103', '00000000-0000-0000-0000-00000000c104',
        '00000000-0000-0000-0000-00000000c105'
      )
      and oc.origem = 'whatsapp'
      and oc.status <> 'concluido'
      and not exists (select 1 from public.ocorrencias_agrupadas g where g.ocorrencia_id = oc.id)
  loop
    perform public.alterar_status_ocorrencia(v_id, 'concluido');
    v_bot := v_bot + 1;
  end loop;

  perform set_config('request.jwt.claims', coalesce(v_claims_antes, ''), true);

  raise notice 'Reset da demo: % tirada(s) de grupo, % gás de volta para Novo, % do bot concluída(s).',
    v_grupos, v_gas, v_bot;
end
$reset$;
