-- Juntar ocorrências do mesmo problema num grupo (SQUAD1-127, história SQUAD1-124).
-- O gestor junta relatos repetidos (ex.: três moradores avisando do mesmo portão) e trata só a
-- ocorrência principal. Os relatos seguem a principal em toda mudança de status, inclusive
-- quando o funcionário conclui pelo link. Decisões em
-- docs/decisoes/2026-12-02-squad1-127-juntar-ocorrencias.md.
--
-- Os relatos seguem a principal por gatilho, e não reescrevendo alterar_status_ocorrencia,
-- delegar_ocorrencia e concluir_tarefa: qualquer caminho que mude o status da principal leva o
-- grupo junto, e mudar o status direto num relato é recusado.

-- ---------------------------------------------------------------------------
-- 1. Quem está em qual grupo
-- ---------------------------------------------------------------------------
-- Uma linha por relato (a ocorrência que não é a principal). A principal não tem linha.
-- As chaves compostas garantem no banco que relato e principal são do mesmo condomínio.
create table public.ocorrencias_agrupadas (
  ocorrencia_id uuid primary key,
  principal_id uuid not null,
  condominio_id uuid not null,
  agrupado_por uuid not null references public.profiles (id),
  created_at timestamptz not null default now(),
  constraint ocorrencias_agrupadas_relato_fk
    foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id),
  constraint ocorrencias_agrupadas_principal_fk
    foreign key (principal_id, condominio_id) references public.ocorrencias (id, condominio_id),
  constraint ocorrencias_agrupadas_principal_diferente check (ocorrencia_id <> principal_id)
);

alter table public.ocorrencias_agrupadas enable row level security;

create index ocorrencias_agrupadas_principal_id_idx on public.ocorrencias_agrupadas (principal_id);
create index ocorrencias_agrupadas_condominio_id_idx on public.ocorrencias_agrupadas (condominio_id);
create index ocorrencias_agrupadas_agrupado_por_idx on public.ocorrencias_agrupadas (agrupado_por);

comment on table public.ocorrencias_agrupadas is
  'Relatos juntados a uma ocorrência principal (SQUAD1-127). Escrita só por juntar_ocorrencias e tirar_do_grupo.';

-- Só leitura, e só para o gestor ativo do condomínio. A escrita é pelas funções.
revoke all on table public.ocorrencias_agrupadas from anon, authenticated, service_role;
grant select on table public.ocorrencias_agrupadas to authenticated;

create policy "gestor le os grupos dos seus condominios"
  on public.ocorrencias_agrupadas for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

-- ---------------------------------------------------------------------------
-- 2. Quem juntou e quem tirou do grupo (para a atividade da ocorrência, SQUAD1-112)
-- ---------------------------------------------------------------------------
create table public.eventos_grupo (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null,
  principal_id uuid not null,
  condominio_id uuid not null,
  acao text not null constraint eventos_grupo_acao_valida check (acao in ('juntou', 'tirou')),
  autor_id uuid not null references public.profiles (id),
  created_at timestamptz not null default now(),
  constraint eventos_grupo_relato_fk
    foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id),
  constraint eventos_grupo_principal_fk
    foreign key (principal_id, condominio_id) references public.ocorrencias (id, condominio_id)
);

alter table public.eventos_grupo enable row level security;

create index eventos_grupo_ocorrencia_id_idx on public.eventos_grupo (ocorrencia_id);
create index eventos_grupo_principal_id_idx on public.eventos_grupo (principal_id);
create index eventos_grupo_condominio_id_idx on public.eventos_grupo (condominio_id);
create index eventos_grupo_autor_id_idx on public.eventos_grupo (autor_id);

comment on table public.eventos_grupo is
  'Histórico de quem juntou e quem tirou ocorrências do grupo (SQUAD1-127). Só inserção.';

revoke all on table public.eventos_grupo from anon, authenticated, service_role;
grant select on table public.eventos_grupo to authenticated;

create policy "gestor le os eventos de grupo dos seus condominios"
  on public.eventos_grupo for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

-- Histórico: só inserção, como decisoes e historico_status (SQUAD1-91).
create trigger eventos_grupo_so_insercao
  before update or delete on public.eventos_grupo
  for each row execute function private.recusar_alteracao_do_historico();

create trigger eventos_grupo_sem_truncate
  before truncate on public.eventos_grupo
  for each statement execute function private.recusar_alteracao_do_historico();

alter table public.eventos_grupo
  enable always trigger eventos_grupo_so_insercao,
  enable always trigger eventos_grupo_sem_truncate;

-- ---------------------------------------------------------------------------
-- 3. Os relatos seguem a principal
-- ---------------------------------------------------------------------------
-- As funções abaixo ligam app.sincronizando_grupo só enquanto copiam o status para os relatos.
-- Fora disso, mudar o status de um relato é recusado.

-- Recusa mudar o status direto num relato (alterar_status_ocorrencia, delegar_ocorrencia ou
-- qualquer outro caminho). SECURITY DEFINER para ler ocorrencias_agrupadas mesmo quando quem
-- muda a ocorrência não tem leitura nela (ex.: service_role).
create or replace function private.recusar_status_no_relato()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if pg_catalog.current_setting('app.sincronizando_grupo', true) = 'on' then
    return new;
  end if;

  if exists (select 1 from public.ocorrencias_agrupadas g where g.ocorrencia_id = new.id) then
    raise exception using errcode = '22023',
      message = 'Esta ocorrência está junto com outras. Mude o status da ocorrência principal do grupo.';
  end if;

  return new;
end;
$$;

comment on function private.recusar_status_no_relato() is
  'Gatilho: o status de um relato só muda junto com a principal do grupo (SQUAD1-127).';

revoke execute on function private.recusar_status_no_relato() from public, anon, authenticated;

create trigger ocorrencias_recusar_status_no_relato
  before update of status on public.ocorrencias
  for each row
  when (old.status is distinct from new.status)
  execute function private.recusar_status_no_relato();

-- "always": dispara também com session_replication_role = replica, como os do histórico.
alter table public.ocorrencias enable always trigger ocorrencias_recusar_status_no_relato;

-- Quando a principal muda de status, os relatos vão junto, com histórico. Vale para o síndico
-- (alterar_status_ocorrencia, delegar_ocorrencia) e para o funcionário (concluir_tarefa).
-- O autor do histórico só é gravado se for gestor ativo do condomínio: quem conclui pelo link
-- pode estar logado com outra conta (ex.: morador de outro condomínio), e aí fica nulo, como o
-- da principal.
create or replace function private.relatos_seguem_a_principal()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_antes text := pg_catalog.current_setting('app.sincronizando_grupo', true);
begin
  if not exists (select 1 from public.ocorrencias_agrupadas g where g.principal_id = new.id) then
    return null;
  end if;

  -- A principal já está travada por quem a mudou; os relatos, pela ordem do id, como no juntar.
  perform 1
  from public.ocorrencias o
  join public.ocorrencias_agrupadas g on g.ocorrencia_id = o.id
  where g.principal_id = new.id
  order by o.id
  for update of o;

  perform pg_catalog.set_config('app.sincronizando_grupo', 'on', true);

  insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
  select o.id,
         case when public.eh_gestor_aprovado(new.condominio_id) then (select auth.uid()) end,
         o.status, new.status
  from public.ocorrencias o
  join public.ocorrencias_agrupadas g on g.ocorrencia_id = o.id
  where g.principal_id = new.id and o.status <> new.status;

  update public.ocorrencias o
  set status = new.status,
      concluido_em = new.concluido_em,
      updated_at = pg_catalog.now()
  from public.ocorrencias_agrupadas g
  where g.principal_id = new.id
    and o.id = g.ocorrencia_id
    and o.status <> new.status;

  perform pg_catalog.set_config('app.sincronizando_grupo', coalesce(v_antes, ''), true);

  return null;
end;
$$;

comment on function private.relatos_seguem_a_principal() is
  'Gatilho: copia o status e a data de conclusão da principal para os relatos do grupo (SQUAD1-127).';

revoke execute on function private.relatos_seguem_a_principal() from public, anon, authenticated;

create trigger ocorrencias_relatos_seguem_a_principal
  after update of status on public.ocorrencias
  for each row
  when (old.status is distinct from new.status)
  execute function private.relatos_seguem_a_principal();

-- Relato não é delegado: quem vai ao local é o responsável pela principal.
create or replace function private.recusar_delegacao_do_relato()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if exists (select 1 from public.ocorrencias_agrupadas g where g.ocorrencia_id = new.ocorrencia_id) then
    raise exception using errcode = '22023',
      message = 'Esta ocorrência está junto com outras. Delegue a ocorrência principal do grupo.';
  end if;
  return new;
end;
$$;

comment on function private.recusar_delegacao_do_relato() is
  'Gatilho: só a principal do grupo é delegada (SQUAD1-127).';

revoke execute on function private.recusar_delegacao_do_relato() from public, anon, authenticated;

create trigger delegacoes_recusar_relato
  before insert on public.delegacoes
  for each row execute function private.recusar_delegacao_do_relato();

-- ---------------------------------------------------------------------------
-- 4. Juntar
-- ---------------------------------------------------------------------------
-- Recebe as ocorrências marcadas no quadro e devolve o id da principal.
-- - Só do mesmo condomínio, nenhuma concluída, e quem chama é gestor ativo dele.
-- - Sem grupo dentro de grupo: um relato conta como a principal dele, e juntar duas principais
--   junta os dois grupos num só.
-- - A principal é a mais avançada (delegado, em_andamento, novo) e, no empate, a mais antiga.
-- - Os relatos ficam com o status da principal, e a delegação ativa de um relato é revogada.
-- - A principal fica com a prioridade mais alta do grupo, gravada em decisoes como escolha do
--   gestor que juntou (a IA não muda mais).
create or replace function public.juntar_ocorrencias(p_ocorrencia_ids uuid[])
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_ids uuid[];
  v_principal public.ocorrencias%rowtype;
  v_urgencia text;
begin
  if v_uid is null then
    raise exception using errcode = '42501', message = 'Entre na sua conta para juntar ocorrências.';
  end if;
  if p_ocorrencia_ids is null or pg_catalog.cardinality(p_ocorrencia_ids) > 50 then
    raise exception using errcode = '22023', message = 'Escolha de 2 a 50 ocorrências para juntar.';
  end if;

  -- Autoriza os ids recebidos antes de olhar os grupos: quem não é gestor de todas recebe o
  -- mesmo erro, sem saber se elas estão juntas. Ocorrência de outro condomínio responde igual
  -- a inexistente.
  if exists (
    select 1 from pg_catalog.unnest(p_ocorrencia_ids) as x(id)
    where x.id is not null
      and not exists (
        select 1 from public.ocorrencias o
        where o.id = x.id and public.eh_gestor_aprovado(o.condominio_id)
      )
  ) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode juntar estas ocorrências.';
  end if;

  -- Um relato conta como a principal do grupo dele.
  select pg_catalog.array_agg(distinct coalesce(g.principal_id, x.id))
    into v_ids
  from pg_catalog.unnest(p_ocorrencia_ids) as x(id)
  left join public.ocorrencias_agrupadas g on g.ocorrencia_id = x.id
  where x.id is not null;

  if coalesce(pg_catalog.cardinality(v_ids), 0) < 2 then
    raise exception using errcode = '22023', message = 'Escolha pelo menos duas ocorrências para juntar.';
  end if;

  -- As principais também precisam ser do gestor (mesmo condomínio, pelas chaves compostas).
  if (
    select pg_catalog.count(*) from public.ocorrencias o
    where o.id = any (v_ids) and public.eh_gestor_aprovado(o.condominio_id)
  ) <> pg_catalog.cardinality(v_ids) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode juntar estas ocorrências.';
  end if;

  if (
    select pg_catalog.count(distinct o.condominio_id) from public.ocorrencias o where o.id = any (v_ids)
  ) > 1 then
    raise exception using errcode = '22023', message = 'Só é possível juntar ocorrências do mesmo condomínio.';
  end if;

  -- Mesma ordem de trava de todos os caminhos: primeiro as principais (aqui, as escolhidas),
  -- pela ordem do id; depois os relatos, pela ordem do id.
  perform 1
  from public.ocorrencias o
  where o.id = any (v_ids)
  order by o.id
  for update;

  perform 1
  from public.ocorrencias o
  where o.id in (select g.ocorrencia_id from public.ocorrencias_agrupadas g where g.principal_id = any (v_ids))
  order by o.id
  for update;

  -- Outro gestor pode ter juntado uma delas enquanto esta chamada esperava a trava.
  if exists (select 1 from public.ocorrencias_agrupadas g where g.ocorrencia_id = any (v_ids)) then
    raise exception using errcode = '22023',
      message = 'As ocorrências mudaram enquanto você juntava. Atualize o quadro e tente de novo.';
  end if;

  if exists (select 1 from public.ocorrencias o where o.id = any (v_ids) and o.status = 'concluido') then
    raise exception using errcode = '22023', message = 'Não é possível juntar uma ocorrência concluída.';
  end if;

  select o.* into v_principal
  from public.ocorrencias o
  where o.id = any (v_ids)
  order by
    case o.status when 'delegado' then 1 when 'em_andamento' then 2 else 3 end,
    o.created_at,
    o.id
  limit 1;

  -- Os relatos de uma principal que deixou de ser principal passam para a nova.
  with movidos as (
    update public.ocorrencias_agrupadas g
    set principal_id = v_principal.id
    where g.principal_id = any (v_ids) and g.principal_id <> v_principal.id
    returning g.ocorrencia_id
  )
  insert into public.eventos_grupo (ocorrencia_id, principal_id, condominio_id, acao, autor_id)
  select m.ocorrencia_id, v_principal.id, v_principal.condominio_id, 'juntou', v_uid
  from movidos m;

  -- As escolhidas que não são a principal viram relatos dela.
  with novos as (
    insert into public.ocorrencias_agrupadas (ocorrencia_id, principal_id, condominio_id, agrupado_por)
    select x.id, v_principal.id, v_principal.condominio_id, v_uid
    from pg_catalog.unnest(v_ids) as x(id)
    where x.id <> v_principal.id
    returning ocorrencia_id
  )
  insert into public.eventos_grupo (ocorrencia_id, principal_id, condominio_id, acao, autor_id)
  select n.ocorrencia_id, v_principal.id, v_principal.condominio_id, 'juntou', v_uid
  from novos n;

  -- Relato não fica delegado a ninguém: o link dele para de valer.
  update public.delegacoes d
  set situacao = 'revogada', revogada_em = pg_catalog.now()
  where d.situacao = 'ativa'
    and d.ocorrencia_id in (
      select g.ocorrencia_id from public.ocorrencias_agrupadas g where g.principal_id = v_principal.id
    );

  -- Os relatos ficam com o status da principal.
  perform pg_catalog.set_config('app.sincronizando_grupo', 'on', true);

  insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
  select o.id, v_uid, o.status, v_principal.status
  from public.ocorrencias o
  join public.ocorrencias_agrupadas g on g.ocorrencia_id = o.id
  where g.principal_id = v_principal.id and o.status <> v_principal.status;

  update public.ocorrencias o
  set status = v_principal.status,
      concluido_em = null,
      updated_at = pg_catalog.now()
  from public.ocorrencias_agrupadas g
  where g.principal_id = v_principal.id
    and o.id = g.ocorrencia_id
    and o.status <> v_principal.status;

  perform pg_catalog.set_config('app.sincronizando_grupo', '', true);

  -- A principal fica com a prioridade mais alta do grupo.
  select o.urgencia_atual into v_urgencia
  from public.ocorrencias o
  where o.urgencia_atual is not null
    and (
      o.id = v_principal.id
      or o.id in (select g.ocorrencia_id from public.ocorrencias_agrupadas g where g.principal_id = v_principal.id)
    )
  order by case o.urgencia_atual when 'urgente' then 1 when 'alta' then 2 when 'normal' then 3 else 4 end
  limit 1;

  if v_urgencia is not null and v_urgencia is distinct from v_principal.urgencia_atual then
    insert into public.decisoes (ocorrencia_id, autor_id, urgencia_definida, justificativa, acao)
    values (
      v_principal.id, v_uid, v_urgencia,
      'Prioridade mais alta do grupo, ao juntar ocorrências.', 'definir_prioridade'
    );

    update public.ocorrencias
    set urgencia_atual = v_urgencia
    where id = v_principal.id;
  end if;

  update public.ocorrencias set updated_at = pg_catalog.now() where id = v_principal.id;

  return v_principal.id;
end;
$$;

comment on function public.juntar_ocorrencias(uuid[]) is
  'Gestor ativo junta de 2 a 50 ocorrências não concluídas do mesmo condomínio num grupo. Devolve a principal (SQUAD1-127).';

revoke execute on function public.juntar_ocorrencias(uuid[]) from public, anon;
grant execute on function public.juntar_ocorrencias(uuid[]) to authenticated;

-- ---------------------------------------------------------------------------
-- 5. Tirar do grupo
-- ---------------------------------------------------------------------------
-- O relato volta a ser uma ocorrência sozinha, com status novo. Não vale para grupo concluído
-- (decisão da Riane).
create or replace function public.tirar_do_grupo(p_ocorrencia_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_principal_id uuid;
  v_principal_atual uuid;
  v_condominio_id uuid;
  v_status text;
  v_status_principal text;
begin
  if v_uid is null then
    raise exception using errcode = '42501', message = 'Entre na sua conta para tirar a ocorrência do grupo.';
  end if;

  -- Autoriza antes de travar. Ocorrência de outro condomínio responde igual a inexistente.
  if not exists (
    select 1 from public.ocorrencias o
    where o.id = p_ocorrencia_id and public.eh_gestor_aprovado(o.condominio_id)
  ) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode tirar esta ocorrência do grupo.';
  end if;

  select g.principal_id into v_principal_id
  from public.ocorrencias_agrupadas g
  where g.ocorrencia_id = p_ocorrencia_id;

  if v_principal_id is null then
    raise exception using errcode = '22023', message = 'Esta ocorrência não está junto com outras.';
  end if;

  -- Mesma ordem de trava de todos os caminhos: primeiro a principal, depois o relato.
  perform 1 from public.ocorrencias o where o.id = v_principal_id for update;
  perform 1 from public.ocorrencias o where o.id = p_ocorrencia_id for update;

  -- Confere de novo depois da trava: outro gestor pode ter mudado o grupo.
  select g.principal_id, g.condominio_id into v_principal_atual, v_condominio_id
  from public.ocorrencias_agrupadas g
  where g.ocorrencia_id = p_ocorrencia_id;

  if v_principal_atual is distinct from v_principal_id then
    raise exception using errcode = '22023',
      message = 'O grupo mudou enquanto você tirava a ocorrência. Atualize o quadro e tente de novo.';
  end if;

  select o.status into v_status_principal from public.ocorrencias o where o.id = v_principal_id;
  if v_status_principal = 'concluido' then
    raise exception using errcode = '22023',
      message = 'Não é possível tirar uma ocorrência de um grupo concluído.';
  end if;

  delete from public.ocorrencias_agrupadas where ocorrencia_id = p_ocorrencia_id;

  insert into public.eventos_grupo (ocorrencia_id, principal_id, condominio_id, acao, autor_id)
  values (p_ocorrencia_id, v_principal_id, v_condominio_id, 'tirou', v_uid);

  select o.status into v_status from public.ocorrencias o where o.id = p_ocorrencia_id;
  if v_status <> 'novo' then
    update public.ocorrencias
    set status = 'novo', concluido_em = null, updated_at = pg_catalog.now()
    where id = p_ocorrencia_id;

    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
    values (p_ocorrencia_id, v_uid, v_status, 'novo');
  else
    update public.ocorrencias set updated_at = pg_catalog.now() where id = p_ocorrencia_id;
  end if;

  update public.ocorrencias set updated_at = pg_catalog.now() where id = v_principal_id;
end;
$$;

comment on function public.tirar_do_grupo(uuid) is
  'Gestor ativo tira um relato do grupo: ele volta a ser uma ocorrência sozinha, com status novo. Não vale para grupo concluído (SQUAD1-127).';

revoke execute on function public.tirar_do_grupo(uuid) from public, anon;
grant execute on function public.tirar_do_grupo(uuid) to authenticated;

-- ---------------------------------------------------------------------------
-- 6. A fila do gestor mostra só a principal
-- ---------------------------------------------------------------------------
-- Mesma função de 20261202140945_titulo_curto_e_comentarios.sql (SQUAD1-105), sem os relatos de
-- grupo. As colunas não mudam, então create or replace mantém as permissões.
create or replace function public.listar_ocorrencias_gestor()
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
    and not exists (select 1 from public.ocorrencias_agrupadas g where g.ocorrencia_id = o.id)
  order by o.created_at desc;
$$;

comment on function public.listar_ocorrencias_gestor() is
  'Painel do gestor: ocorrências dos condomínios em que ele é gestor ativo, sem os relatos de grupo, com urgência, categoria, data de conclusão e título curto.';
