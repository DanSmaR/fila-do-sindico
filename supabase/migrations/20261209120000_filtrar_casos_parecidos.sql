-- Calibra a similaridade com os embeddings reais do reteste (SQUAD1-158).

create or replace function private.casos_parecidos(
  p_ocorrencia_id uuid,
  p_gestor_id uuid
)
returns table (
  ocorrencia_id uuid,
  semelhanca double precision
)
language sql
stable
security definer
set search_path = ''
as $$
  with carteira as (
    select v.condominio_id
    from public.vinculos v
    where p_gestor_id is not null
      and v.usuario_id = p_gestor_id
      and v.tipo = 'gestor'
      and v.status = 'ativo'
      and v.inicio_vigencia <= current_date
      and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
  ),
  alvo as (
    select ea.ocorrencia_id, ea.embedding
    from public.embeddings_ocorrencia ea
    join public.ocorrencias oa on oa.id = ea.ocorrencia_id
    where ea.ocorrencia_id = p_ocorrencia_id
      and oa.condominio_id in (select condominio_id from carteira)
  )
  select
    o.id as ocorrencia_id,
    (1.0 - (e.embedding operator(extensions.<=>) a.embedding))::double precision as semelhanca
  from alvo a
  cross join public.embeddings_ocorrencia e
  join public.ocorrencias o on o.id = e.ocorrencia_id
  where e.ocorrencia_id <> a.ocorrencia_id
    and o.status = 'concluido'
    and o.condominio_id in (select condominio_id from carteira)
    and (1.0 - (e.embedding operator(extensions.<=>) a.embedding)) >= 0.885
  order by e.embedding operator(extensions.<=>) a.embedding asc, o.concluido_em desc nulls last
  limit 3;
$$;

comment on function private.casos_parecidos(uuid, uuid) is
  'Uso interno: até 3 ocorrências concluídas acima da semelhança mínima (>= 0.885) dentro da carteira de condomínios em que p_gestor_id é gestor ativo (SQUAD1-158).';
