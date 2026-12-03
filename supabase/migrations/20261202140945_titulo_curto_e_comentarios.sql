-- Título curto da ocorrência e comentários internos do síndico (SQUAD1-105, história SQUAD1-96).
--
-- Regras aplicadas:
--   - ocorrencias.titulo_curto guarda o resumo curto gerado na classificação (até 60 caracteres pela IA
--     na SQUAD1-113, com teto de 80 caracteres no banco). Fica fora do select direto de authenticated
--     para não expor ao morador; o painel lê por listar_ocorrencias_gestor().
--   - classificacoes_ia.titulo_sugerido guarda o histórico do título sugerido pela classificação.
--   - public.gravar_classificacao passa a aceitar p_titulo_curto (default null), sem sobrecarga.
--   - public.comentarios_ocorrencia guarda comentários internos (até 800 caracteres), visíveis só
--     ao gestor ativo do condomínio, somente inserção (gatilhos SQUAD1-91) e escrita só por função.

-- ---------------------------------------------------------------------------
-- 1. Colunas de título curto em ocorrencias e classificacoes_ia
-- ---------------------------------------------------------------------------

alter table public.ocorrencias
  add column titulo_curto text
    constraint ocorrencias_titulo_curto_valido
    check (
      titulo_curto is null
      or (
        pg_catalog.btrim(titulo_curto) <> ''
        and pg_catalog.char_length(titulo_curto) <= 80
      )
    );

comment on column public.ocorrencias.titulo_curto is
  'Título curto da ocorrência (até 60 caracteres pela IA, teto de 80 no banco) exibido no painel do gestor, na janela da ocorrência e no alerta. Fora da leitura direta de authenticated para não expor ao morador.';

alter table public.classificacoes_ia
  add column titulo_sugerido text
    constraint classificacoes_ia_titulo_sugerido_valido
    check (
      titulo_sugerido is null
      or (
        pg_catalog.btrim(titulo_sugerido) <> ''
        and pg_catalog.char_length(titulo_sugerido) <= 80
      )
    );

comment on column public.classificacoes_ia.titulo_sugerido is
  'Título curto sugerido na classificação (SQUAD1-105 / SQUAD1-113).';

-- ---------------------------------------------------------------------------
-- 2. Atualização de gravar_classificacao com p_titulo_curto opcional
-- ---------------------------------------------------------------------------
-- Remove a assinatura anterior de 6 argumentos para evitar sobrecarga no PostgREST (PGRST203).

drop function public.gravar_classificacao(uuid, text, text, text, text, text);

create function public.gravar_classificacao(
  p_ocorrencia_id uuid,
  p_urgencia text,
  p_categoria text,
  p_justificativa text,
  p_origem text,
  p_modelo_versao text default null,
  p_titulo_curto text default null
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
  v_gestor_escolheu boolean;
  v_titulo_curto text;
begin
  if p_urgencia is null or p_urgencia not in ('urgente', 'alta', 'normal', 'baixa') then
    raise exception using errcode = '22023', message = 'Urgência inválida.';
  end if;
  if nullif(pg_catalog.btrim(p_categoria), '') is null then
    raise exception using errcode = '22023', message = 'Informe a categoria.';
  end if;
  if nullif(pg_catalog.btrim(p_justificativa), '') is null then
    raise exception using errcode = '22023', message = 'Informe a justificativa.';
  end if;
  if p_origem is null or p_origem not in ('ia', 'regra', 'ia+trava', 'regra+trava') then
    raise exception using errcode = '22023', message = 'Origem da classificação inválida.';
  end if;

  if p_titulo_curto is not null and pg_catalog.octet_length(p_titulo_curto) > 400 then
    raise exception using errcode = '22023', message = 'O título curto pode ter no máximo 80 caracteres.';
  end if;

  v_titulo_curto := nullif(pg_catalog.btrim(coalesce(p_titulo_curto, '')), '');
  if v_titulo_curto is not null and pg_catalog.char_length(v_titulo_curto) > 80 then
    raise exception using errcode = '22023', message = 'O título curto pode ter no máximo 80 caracteres.';
  end if;

  -- Trava a ocorrência: o webhook, o "classificar pendentes" e o gestor podem chegar juntos.
  perform 1 from public.ocorrencias where id = p_ocorrencia_id for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'Ocorrência não encontrada.';
  end if;

  -- Já classificada: devolve a classificação existente sem mudar nada.
  select c.id into v_id
  from public.classificacoes_ia c
  where c.ocorrencia_id = p_ocorrencia_id and c.status_processamento = 'sucesso'
  order by c.created_at
  limit 1;
  if v_id is not null then
    return v_id;
  end if;

  insert into public.classificacoes_ia (
    ocorrencia_id, prioridade_sugerida, categoria_sugerida, justificativa,
    status_processamento, modelo_versao, origem, titulo_sugerido
  )
  values (
    p_ocorrencia_id, p_urgencia, pg_catalog.btrim(p_categoria), pg_catalog.btrim(p_justificativa),
    'sucesso', nullif(pg_catalog.btrim(p_modelo_versao), ''), p_origem, v_titulo_curto
  )
  returning id into v_id;

  v_gestor_escolheu := exists (
    select 1 from public.decisoes d
    where d.ocorrencia_id = p_ocorrencia_id and d.acao = 'definir_prioridade'
  );

  update public.ocorrencias
  set urgencia_atual = case when v_gestor_escolheu then urgencia_atual else p_urgencia end,
      categoria_atual = pg_catalog.btrim(p_categoria),
      titulo_curto = coalesce(v_titulo_curto, titulo_curto),
      updated_at = now()
  where id = p_ocorrencia_id;

  return v_id;
end;
$$;

comment on function public.gravar_classificacao(uuid, text, text, text, text, text, text) is
  'ai-service grava a classificação: histórico em classificacoes_ia, categoria_atual, titulo_curto e urgencia_atual (esta só se o gestor ainda não definiu a prioridade). Repetir a chamada não duplica.';

revoke all on function public.gravar_classificacao(uuid, text, text, text, text, text, text)
  from public, anon, authenticated;
grant execute on function public.gravar_classificacao(uuid, text, text, text, text, text, text)
  to service_role;

-- ---------------------------------------------------------------------------
-- 3. Painel do gestor passa a retornar titulo_curto
-- ---------------------------------------------------------------------------

drop function public.listar_ocorrencias_gestor();

create function public.listar_ocorrencias_gestor()
returns table (
  id uuid,
  condominio_id uuid,
  condominio_nome text,
  local text,
  descricao text,
  status text,
  urgencia_atual text,
  categoria_atual text,
  created_at timestamptz,
  registrado_por_nome text,
  concluido_em timestamptz,
  titulo_curto text
)
language sql
stable
security definer
set search_path = ''
as $$
  select o.id, o.condominio_id, c.nome, o.local, o.descricao, o.status,
         o.urgencia_atual, o.categoria_atual, o.created_at, p.nome, o.concluido_em,
         o.titulo_curto
  from public.ocorrencias o
  join public.condominios c on c.id = o.condominio_id
  left join public.profiles p on p.id = o.registrado_por
  where (select auth.uid()) is not null
    and public.eh_gestor_aprovado(o.condominio_id)
  order by o.created_at desc;
$$;

comment on function public.listar_ocorrencias_gestor() is
  'Painel do gestor: ocorrências dos condomínios em que ele é gestor ativo, com urgência, categoria, data de conclusão e título curto.';

revoke all on function public.listar_ocorrencias_gestor() from public, anon, authenticated;
grant execute on function public.listar_ocorrencias_gestor() to authenticated;

-- ---------------------------------------------------------------------------
-- 4. Tabela de comentários internos do síndico (somente inserção + RLS do gestor)
-- ---------------------------------------------------------------------------

create table public.comentarios_ocorrencia (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null,
  condominio_id uuid not null,
  autor_id uuid not null references public.profiles (id),
  texto text not null
    constraint comentarios_ocorrencia_texto_valido
    check (
      pg_catalog.btrim(texto) <> ''
      and pg_catalog.char_length(texto) <= 800
    ),
  created_at timestamptz not null default now(),
  foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id)
);

alter table public.comentarios_ocorrencia enable row level security;

create index comentarios_ocorrencia_ocorrencia_criacao_idx
  on public.comentarios_ocorrencia (ocorrencia_id, created_at);
create index comentarios_ocorrencia_condominio_id_idx
  on public.comentarios_ocorrencia (condominio_id);
create index comentarios_ocorrencia_autor_id_idx
  on public.comentarios_ocorrencia (autor_id);

comment on table public.comentarios_ocorrencia is
  'Comentários internos do síndico em uma ocorrência (SQUAD1-105). Visíveis apenas ao gestor ativo do condomínio; somente inserção.';

create policy comentarios_ocorrencia_ler_gestor
  on public.comentarios_ocorrencia
  for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

revoke all on public.comentarios_ocorrencia from public, anon, authenticated;
grant select on public.comentarios_ocorrencia to authenticated;

create trigger comentarios_ocorrencia_so_insercao
  before update or delete on public.comentarios_ocorrencia
  for each row execute function private.recusar_alteracao_do_historico();

create trigger comentarios_ocorrencia_sem_truncate
  before truncate on public.comentarios_ocorrencia
  for each statement execute function private.recusar_alteracao_do_historico();

alter table public.comentarios_ocorrencia
  enable always trigger comentarios_ocorrencia_so_insercao,
  enable always trigger comentarios_ocorrencia_sem_truncate;

-- ---------------------------------------------------------------------------
-- 5. Função de escrita dos comentários do síndico
-- ---------------------------------------------------------------------------

create function public.adicionar_comentario_ocorrencia(
  p_ocorrencia_id uuid,
  p_texto text
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_condominio_id uuid;
  v_texto text;
  v_id uuid;
begin
  if v_uid is null then
    raise exception using errcode = '42501',
      message = 'Entre na sua conta para comentar nesta ocorrência.';
  end if;

  if p_texto is not null and pg_catalog.octet_length(p_texto) > 8000 then
    raise exception using errcode = '22023',
      message = 'O comentário pode ter no máximo 800 caracteres.';
  end if;

  v_texto := nullif(pg_catalog.btrim(coalesce(p_texto, '')), '');
  if v_texto is null then
    raise exception using errcode = '22023',
      message = 'O comentário não pode ficar vazio.';
  end if;

  if pg_catalog.char_length(v_texto) > 800 then
    raise exception using errcode = '22023',
      message = 'O comentário pode ter no máximo 800 caracteres.';
  end if;

  -- Autoriza antes de gravar; ocorrência de outro condomínio responde igual a inexistente.
  select o.condominio_id into v_condominio_id
  from public.ocorrencias o
  where o.id = p_ocorrencia_id
    and public.eh_gestor_aprovado(o.condominio_id);

  if v_condominio_id is null then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode comentar nesta ocorrência.';
  end if;

  insert into public.comentarios_ocorrencia (ocorrencia_id, condominio_id, autor_id, texto)
  values (p_ocorrencia_id, v_condominio_id, v_uid, v_texto)
  returning id into v_id;

  return v_id;
end;
$$;

comment on function public.adicionar_comentario_ocorrencia(uuid, text) is
  'Gestor ativo do condomínio adiciona comentário interno (até 800 caracteres) em qualquer ocorrência do condomínio.';

revoke all on function public.adicionar_comentario_ocorrencia(uuid, text) from public, anon, authenticated;
grant execute on function public.adicionar_comentario_ocorrencia(uuid, text) to authenticated;
