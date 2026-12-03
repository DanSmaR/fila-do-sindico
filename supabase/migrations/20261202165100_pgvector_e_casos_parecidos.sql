-- pgvector e busca de casos parecidos (SQUAD1-108, história SQUAD1-98).
--
-- Regras aplicadas:
--   - Ativa pgvector no schema extensions (fora da API).
--   - Cria public.embeddings_ocorrencia (768 dimensões, gemini-embedding-001) com RLS ligado
--     e sem acesso direto para anon, authenticated nem service_role.
--   - Escrita e pendências para o ai-service via gravar_embedding_ocorrencia e
--     ocorrencias_sem_embedding (somente service_role), alinhado à SQUAD1-116.
--   - Busca interna private.casos_parecidos(p_ocorrencia_id, p_gestor_id) alinhada às
--     SQUAD1-116 e SQUAD1-118: até 3 ocorrências concluídas com semelhança cosseno >= 0.72,
--     restrita à carteira ativa de p_gestor_id (evita vazamento quando dois gestores
--     compartilham um condomínio).
--   - Busca do gestor public.buscar_casos_parecidos(p_ocorrencia_id) para a janela (SQUAD1-117),
--     incluindo título curto (quando existir), condomínio e comentário de conclusão.

-- ---------------------------------------------------------------------------
-- 1. Extensão pgvector
-- ---------------------------------------------------------------------------

create extension if not exists vector with schema extensions;

-- ---------------------------------------------------------------------------
-- 2. Tabela de embeddings por ocorrência (sem acesso direto pela API)
-- ---------------------------------------------------------------------------

create table public.embeddings_ocorrencia (
  ocorrencia_id uuid primary key,
  condominio_id uuid not null,
  embedding extensions.vector(768) not null,
  modelo text not null
    constraint embeddings_ocorrencia_modelo_valido
    check (
      pg_catalog.btrim(modelo) <> ''
      and pg_catalog.char_length(modelo) <= 120
    ),
  com_conclusao boolean not null default false,
  updated_at timestamptz not null default now(),
  foreign key (ocorrencia_id, condominio_id)
    references public.ocorrencias (id, condominio_id)
    on delete cascade
);

alter table public.embeddings_ocorrencia enable row level security;

create index embeddings_ocorrencia_condominio_id_idx
  on public.embeddings_ocorrencia (condominio_id);

create index embeddings_ocorrencia_embedding_hnsw_idx
  on public.embeddings_ocorrencia
  using hnsw (embedding extensions.vector_cosine_ops);

comment on table public.embeddings_ocorrencia is
  'Embedding vetorial (768 dimensões) de cada ocorrência para busca de casos parecidos (SQUAD1-108). Sem acesso direto pela API; leitura e escrita apenas por funções.';

revoke all on public.embeddings_ocorrencia from public, anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 3. Gravação e listagem de embeddings pendentes (somente service_role)
-- ---------------------------------------------------------------------------

create function public.gravar_embedding_ocorrencia(
  p_ocorrencia_id uuid,
  p_embedding real[],
  p_modelo text,
  p_com_conclusao boolean default false
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_modelo text;
  v_condominio_id uuid;
  v_val real;
  v_norma_quadrada double precision := 0;
begin
  if p_ocorrencia_id is null then
    raise exception using errcode = '22023', message = 'Informe a ocorrência.';
  end if;

  v_modelo := nullif(pg_catalog.btrim(coalesce(p_modelo, '')), '');
  if v_modelo is null or pg_catalog.char_length(v_modelo) > 120 then
    raise exception using errcode = '22023', message = 'Informe um modelo de embedding válido.';
  end if;

  if p_com_conclusao is null then
    raise exception using errcode = '22023', message = 'Informe se o embedding inclui a conclusão.';
  end if;

  if p_embedding is null
     or pg_catalog.array_ndims(p_embedding) <> 1
     or pg_catalog.array_length(p_embedding, 1) <> 768 then
    raise exception using errcode = '22023', message = 'O embedding deve ter exatamente 768 dimensões.';
  end if;

  foreach v_val in array p_embedding loop
    if v_val is null
       or v_val = 'NaN'::real
       or v_val = 'Infinity'::real
       or v_val = '-Infinity'::real then
      raise exception using errcode = '22023', message = 'O embedding contém valores inválidos.';
    end if;
    v_norma_quadrada := v_norma_quadrada + (v_val::double precision * v_val::double precision);
  end loop;

  if v_norma_quadrada <= 0 then
    raise exception using errcode = '22023', message = 'O embedding não pode ser um vetor nulo.';
  end if;

  select o.condominio_id into v_condominio_id
  from public.ocorrencias o
  where o.id = p_ocorrencia_id;

  if v_condominio_id is null then
    raise exception using errcode = 'P0002', message = 'Ocorrência não encontrada.';
  end if;

  insert into public.embeddings_ocorrencia (
    ocorrencia_id, condominio_id, embedding, modelo, com_conclusao, updated_at
  )
  values (
    p_ocorrencia_id, v_condominio_id, p_embedding::extensions.vector(768),
    v_modelo, p_com_conclusao, pg_catalog.now()
  )
  on conflict (ocorrencia_id) do update
    set condominio_id = excluded.condominio_id,
        embedding = excluded.embedding,
        modelo = excluded.modelo,
        com_conclusao = excluded.com_conclusao,
        updated_at = excluded.updated_at;
end;
$$;

comment on function public.gravar_embedding_ocorrencia(uuid, real[], text, boolean) is
  'ai-service grava ou substitui o embedding (768 dimensões) da ocorrência. Só a service_role chama (SQUAD1-108).';

revoke all on function public.gravar_embedding_ocorrencia(uuid, real[], text, boolean)
  from public, anon, authenticated;
grant execute on function public.gravar_embedding_ocorrencia(uuid, real[], text, boolean)
  to service_role;

create function public.ocorrencias_sem_embedding(p_limite integer default 20)
returns setof uuid
language sql
stable
security definer
set search_path = ''
as $$
  select o.id
  from public.ocorrencias o
  left join public.embeddings_ocorrencia e on e.ocorrencia_id = o.id
  where (
      e.ocorrencia_id is null
      or (o.status = 'concluido' and not e.com_conclusao)
    )
    and o.created_at < pg_catalog.now() - interval '2 minutes'
  order by o.created_at asc
  limit greatest(0, least(coalesce(p_limite, 20), 100));
$$;

comment on function public.ocorrencias_sem_embedding(integer) is
  'Lista ocorrências criadas há mais de 2 minutos sem embedding ou concluídas cujo embedding ainda não inclui a conclusão (SQUAD1-108).';

revoke all on function public.ocorrencias_sem_embedding(integer)
  from public, anon, authenticated;
grant execute on function public.ocorrencias_sem_embedding(integer)
  to service_role;

-- ---------------------------------------------------------------------------
-- 4. Busca interna de casos parecidos (escopo pela carteira ativa de p_gestor_id)
-- ---------------------------------------------------------------------------

create function private.casos_parecidos(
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
    and (1.0 - (e.embedding operator(extensions.<=>) a.embedding)) >= 0.72
  order by e.embedding operator(extensions.<=>) a.embedding asc, o.concluido_em desc nulls last
  limit 3;
$$;

comment on function private.casos_parecidos(uuid, uuid) is
  'Uso interno: até 3 ocorrências concluídas acima da semelhança mínima (>= 0.72) dentro da carteira de condomínios em que p_gestor_id é gestor ativo (SQUAD1-108).';

revoke all on function private.casos_parecidos(uuid, uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 5. Busca pública autenticada para a janela da ocorrência (SQUAD1-117)
-- ---------------------------------------------------------------------------

create function public.buscar_casos_parecidos(p_ocorrencia_id uuid)
returns table (
  ocorrencia_id uuid,
  condominio_id uuid,
  condominio_nome text,
  titulo_curto text,
  local text,
  descricao text,
  concluido_em timestamptz,
  comentario_conclusao text,
  semelhanca double precision
)
language sql
stable
security definer
set search_path = ''
as $$
  select
    o.id as ocorrencia_id,
    o.condominio_id,
    c.nome as condominio_nome,
    (pg_catalog.to_jsonb(o) ->> 'titulo_curto') as titulo_curto,
    o.local,
    o.descricao,
    o.concluido_em,
    del.comentario as comentario_conclusao,
    caso.semelhanca
  from private.casos_parecidos(p_ocorrencia_id, (select auth.uid())) caso
  join public.ocorrencias o on o.id = caso.ocorrencia_id
  join public.condominios c on c.id = o.condominio_id
  left join lateral (
    select d.comentario
    from public.delegacoes d
    where d.ocorrencia_id = o.id
      and d.situacao = 'concluida'
    order by d.concluida_em desc
    limit 1
  ) del on true
  where (select auth.uid()) is not null
    and p_ocorrencia_id is not null
  order by caso.semelhanca desc, o.concluido_em desc nulls last;
$$;

comment on function public.buscar_casos_parecidos(uuid) is
  'Painel do gestor: até 3 ocorrências concluídas parecidas nos condomínios da carteira do gestor autenticado (SQUAD1-108).';

revoke all on function public.buscar_casos_parecidos(uuid) from public, anon, authenticated;
grant execute on function public.buscar_casos_parecidos(uuid) to authenticated;
