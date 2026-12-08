-- SQUAD1-112: atividade de uma ocorrência para o gestor do condomínio.
create function public.consultar_atividade_ocorrencia(p_ocorrencia_id uuid)
returns table (
  evento_id uuid,
  tipo text,
  ocorrido_em timestamptz,
  autor_id uuid,
  autor_nome text,
  autor_funcionario_id uuid,
  dados jsonb
)
language sql
stable
security definer
set search_path = ''
as $$
  with ocorrencia as (
    select o.id, o.condominio_id, o.registrado_por, o.created_at, o.origem
    from public.ocorrencias o
    where o.id = p_ocorrencia_id
      and public.eh_gestor_aprovado(o.condominio_id)
  ),
  eventos (id, tipo, horario, autor_id, funcionario_id, dados, ordem) as (
    select o.id, 'registro', o.created_at, o.registrado_por, null::uuid,
           jsonb_build_object('origem', o.origem), 1
    from ocorrencia o

    union all

    select d.id, 'prioridade', d.created_at, d.autor_id, null,
           jsonb_build_object('urgencia_definida', d.urgencia_definida, 'justificativa', d.justificativa), 2
    from ocorrencia o
    join public.decisoes d on d.ocorrencia_id = o.id
    where d.acao = 'definir_prioridade'

    union all

    select h.id,
           case when h.status_novo = 'concluido' then 'conclusao' else 'status' end,
           h.created_at, h.autor_id, tarefa.funcionario_id,
           jsonb_build_object('status_anterior', h.status_anterior, 'status_novo', h.status_novo),
           case when h.status_novo = 'concluido' then 5 else 3 end
    from ocorrencia o
    join public.historico_status h on h.ocorrencia_id = o.id
    -- O link grava a conclusão da delegação e o histórico com o mesmo horário.
    left join lateral (
      select d.funcionario_id
      from public.delegacoes d
      where h.autor_id is null
        and h.status_anterior = 'delegado'
        and h.status_novo = 'concluido'
        and d.ocorrencia_id = o.id
        and d.concluida_em = h.created_at
      order by d.created_at desc, d.id
      limit 1
    ) tarefa on true

    union all

    select d.id, 'delegacao', d.created_at, d.criado_por, null,
           jsonb_build_object('funcionario_id', f.id, 'funcionario_nome', f.nome), 4
    from ocorrencia o
    join public.delegacoes d on d.ocorrencia_id = o.id
    join public.funcionarios f on f.id = d.funcionario_id and f.condominio_id = o.condominio_id

    union all

    select c.id, 'comentario', c.created_at, c.autor_id, null,
           jsonb_build_object('texto', c.texto), 6
    from ocorrencia o
    join public.comentarios_ocorrencia c on c.ocorrencia_id = o.id

    -- S3.3: acrescentar aqui os alertas enviados, a partir da mesma ocorrência autorizada.
  )
  select e.id, e.tipo, e.horario, e.autor_id, coalesce(p.nome, f.nome), e.funcionario_id, e.dados
  from eventos e
  left join public.profiles p on p.id = e.autor_id
  left join public.funcionarios f on f.id = e.funcionario_id
  order by e.horario, e.ordem, e.id;
$$;

comment on function public.consultar_atividade_ocorrencia(uuid) is
  'Atividade em ordem cronológica, disponível só ao gestor ativo e vigente do condomínio.';

revoke execute on function public.consultar_atividade_ocorrencia(uuid)
  from public, anon, authenticated, service_role;
grant execute on function public.consultar_atividade_ocorrencia(uuid) to authenticated;
