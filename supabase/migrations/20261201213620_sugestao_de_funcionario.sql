-- Sugestão de funcionário, decisão do síndico e "Eu cuido" (SQUAD1-110, história SQUAD1-99).
-- O ai-service (SQUAD1-119) grava quem deve resolver a ocorrência, e o síndico decide: envia
-- para o sugerido, troca ou assume. Regras em
-- docs/decisoes/2026-12-01-squad1-110-sugestao-de-funcionario.md.
--
-- Leitura só para o gestor ativo do condomínio; escrita só pelas funções abaixo (regra 5).

-- ---------------------------------------------------------------------------
-- 1. Tabelas
-- ---------------------------------------------------------------------------
-- created_at usa clock_timestamp(), e não now(): as funções travam a ocorrência antes de gravar,
-- então a ordem das linhas fica certa mesmo entre transações que começaram juntas.

-- Sugestões da IA. Cada sugestão nova é outra linha, e vale a mais recente.
create table public.sugestoes_funcionario (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null,
  condominio_id uuid not null,
  -- Nulo quando ninguém do condomínio serve; o motivo explica por quê.
  funcionario_id uuid,
  motivo text not null
    constraint sugestoes_funcionario_motivo_valido
    check (motivo = pg_catalog.btrim(motivo) and pg_catalog.char_length(motivo) between 1 and 800),
  created_at timestamptz not null default pg_catalog.clock_timestamp(),
  -- Para a chave composta de decisoes_responsavel.
  unique (id, ocorrencia_id),
  foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id),
  -- O banco garante que o funcionário é do mesmo condomínio da ocorrência.
  foreign key (funcionario_id, condominio_id) references public.funcionarios (id, condominio_id)
);

alter table public.sugestoes_funcionario enable row level security;

create index sugestoes_funcionario_ocorrencia_idx
  on public.sugestoes_funcionario (ocorrencia_id, created_at desc);
create index sugestoes_funcionario_condominio_id_idx on public.sugestoes_funcionario (condominio_id);
create index sugestoes_funcionario_funcionario_id_idx on public.sugestoes_funcionario (funcionario_id);

comment on table public.sugestoes_funcionario is
  'Funcionário sugerido pela IA para cada ocorrência, com o motivo. Só inserção; vale a mais recente.';

-- Decisões do síndico sobre quem resolve. Todas ficam guardadas; a primeira de cada ocorrência
-- é a que mede os acertos da IA.
create table public.decisoes_responsavel (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null,
  condominio_id uuid not null,
  autor_id uuid not null references public.profiles (id),
  -- Sugestão que valia na hora da decisão (nulo se não havia funcionário sugerido e ativo).
  sugestao_id uuid,
  -- Quem recebeu. Nulo quando o síndico assumiu: aí quem recebeu é o autor.
  funcionario_id uuid,
  resultado text not null
    constraint decisoes_responsavel_resultado_valido
    check (resultado in ('enviou_sugerido', 'trocou', 'assumiu', 'sem_sugestao')),
  created_at timestamptz not null default pg_catalog.clock_timestamp(),
  foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id),
  foreign key (sugestao_id, ocorrencia_id)
    references public.sugestoes_funcionario (id, ocorrencia_id),
  foreign key (funcionario_id, condominio_id) references public.funcionarios (id, condominio_id),
  constraint decisoes_responsavel_dados_do_resultado check (
    (resultado in ('enviou_sugerido', 'trocou') and sugestao_id is not null and funcionario_id is not null)
    or (resultado = 'sem_sugestao' and sugestao_id is null and funcionario_id is not null)
    or (resultado = 'assumiu' and funcionario_id is null)
  )
);

alter table public.decisoes_responsavel enable row level security;

create index decisoes_responsavel_ocorrencia_idx
  on public.decisoes_responsavel (ocorrencia_id, created_at);
create index decisoes_responsavel_condominio_id_idx on public.decisoes_responsavel (condominio_id);
create index decisoes_responsavel_autor_id_idx on public.decisoes_responsavel (autor_id);
create index decisoes_responsavel_sugestao_id_idx on public.decisoes_responsavel (sugestao_id);
create index decisoes_responsavel_funcionario_id_idx on public.decisoes_responsavel (funcionario_id);

comment on table public.decisoes_responsavel is
  'Decisões do síndico sobre quem resolve a ocorrência: enviou para o sugerido, trocou, assumiu ou delegou sem sugestão. Só inserção.';

-- Síndico responsável ("Eu cuido"). Fica fora de ocorrencias porque a permissão por coluna vale
-- para todo usuário logado: o morador também leria. O funcionário responsável continua em
-- delegacoes.
create table public.responsaveis_gestor (
  ocorrencia_id uuid primary key,
  condominio_id uuid not null,
  gestor_id uuid not null references public.profiles (id),
  created_at timestamptz not null default pg_catalog.clock_timestamp(),
  foreign key (ocorrencia_id, condominio_id) references public.ocorrencias (id, condominio_id)
);

alter table public.responsaveis_gestor enable row level security;

create index responsaveis_gestor_condominio_id_idx on public.responsaveis_gestor (condominio_id);
create index responsaveis_gestor_gestor_id_idx on public.responsaveis_gestor (gestor_id);

comment on table public.responsaveis_gestor is
  'Síndico responsável pela ocorrência ("Eu cuido"). A linha sai quando ela é delegada ou volta para Novo.';

-- ---------------------------------------------------------------------------
-- 2. Acesso: só leitura, só para o gestor ativo e vigente do condomínio
-- ---------------------------------------------------------------------------
create policy sugestoes_funcionario_ler_gestor on public.sugestoes_funcionario
  for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

create policy decisoes_responsavel_ler_gestor on public.decisoes_responsavel
  for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

create policy responsaveis_gestor_ler_gestor on public.responsaveis_gestor
  for select
  to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

-- Sem políticas de insert, update ou delete. A service_role ignora o RLS, então também perde o
-- acesso direto: o ai-service grava só por gravar_sugestao_funcionario.
revoke all on
  public.sugestoes_funcionario, public.decisoes_responsavel, public.responsaveis_gestor
  from anon, authenticated, service_role;
grant select on
  public.sugestoes_funcionario, public.decisoes_responsavel, public.responsaveis_gestor
  to authenticated;

-- ---------------------------------------------------------------------------
-- 3. Sugestões e decisões só aceitam inserção (mesmos gatilhos da SQUAD1-91)
-- ---------------------------------------------------------------------------
create trigger sugestoes_funcionario_so_insercao
  before update or delete on public.sugestoes_funcionario
  for each row execute function private.recusar_alteracao_do_historico();

create trigger sugestoes_funcionario_sem_truncate
  before truncate on public.sugestoes_funcionario
  for each statement execute function private.recusar_alteracao_do_historico();

create trigger decisoes_responsavel_so_insercao
  before update or delete on public.decisoes_responsavel
  for each row execute function private.recusar_alteracao_do_historico();

create trigger decisoes_responsavel_sem_truncate
  before truncate on public.decisoes_responsavel
  for each statement execute function private.recusar_alteracao_do_historico();

alter table public.sugestoes_funcionario
  enable always trigger sugestoes_funcionario_so_insercao,
  enable always trigger sugestoes_funcionario_sem_truncate;
alter table public.decisoes_responsavel
  enable always trigger decisoes_responsavel_so_insercao,
  enable always trigger decisoes_responsavel_sem_truncate;

-- ---------------------------------------------------------------------------
-- 4. O síndico deixa de ser o responsável em Novo e em Delegado
-- ---------------------------------------------------------------------------
-- Num gatilho, vale para qualquer função que mude o status. Em Concluído a linha fica.
create function private.limpar_responsavel_gestor()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from public.responsaveis_gestor where ocorrencia_id = new.id;
  return null;
end;
$$;

comment on function private.limpar_responsavel_gestor() is
  'Gatilho que tira o síndico responsável quando a ocorrência vai para novo ou delegado (SQUAD1-110).';

revoke execute on function private.limpar_responsavel_gestor() from public, anon, authenticated;

create trigger ocorrencias_limpar_responsavel_gestor
  after update of status on public.ocorrencias
  for each row
  when (old.status is distinct from new.status and new.status in ('novo', 'delegado'))
  execute function private.limpar_responsavel_gestor();

-- ---------------------------------------------------------------------------
-- 5. Sugestão que vale agora
-- ---------------------------------------------------------------------------
-- Só a mais recente conta. Se ela não indicou ninguém ou o funcionário foi desativado, não há
-- sugestão: as anteriores não voltam a valer. Sem linha = sem sugestão.
create function private.sugestao_valida(p_ocorrencia_id uuid)
returns table (sugestao_id uuid, funcionario_id uuid)
language sql
stable
set search_path = ''
as $$
  select ultima.id, ultima.funcionario_id
  from (
    select s.id, s.funcionario_id
    from public.sugestoes_funcionario s
    where s.ocorrencia_id = p_ocorrencia_id
    order by s.created_at desc, s.id desc
    limit 1
  ) ultima
  join public.funcionarios f on f.id = ultima.funcionario_id and f.ativo;
$$;

comment on function private.sugestao_valida(uuid) is
  'Sugestão mais recente da ocorrência, se indicou um funcionário que continua ativo. Uso interno (SQUAD1-110).';

revoke execute on function private.sugestao_valida(uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 6. ai-service grava a sugestão
-- ---------------------------------------------------------------------------
create function public.gravar_sugestao_funcionario(
  p_ocorrencia_id uuid,
  p_funcionario_id uuid,
  p_motivo text
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_oco public.ocorrencias%rowtype;
  v_motivo text := nullif(pg_catalog.btrim(p_motivo), '');
  v_id uuid;
begin
  if v_motivo is null then
    raise exception using errcode = '22023', message = 'Informe o motivo da sugestão.';
  end if;
  if pg_catalog.char_length(v_motivo) > 800 then
    raise exception using errcode = '22023', message = 'O motivo pode ter no máximo 800 caracteres.';
  end if;

  -- Trava a ocorrência: o síndico pode decidir ao mesmo tempo.
  select * into v_oco from public.ocorrencias where id = p_ocorrencia_id for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'Ocorrência não encontrada.';
  end if;
  if v_oco.status <> 'novo' then
    raise exception using errcode = '22023',
      message = 'Só é possível sugerir um funcionário para ocorrência em Novo.';
  end if;

  -- Nulo = ninguém serve. O "for share" faz um desativar_funcionario ao mesmo tempo esperar.
  if p_funcionario_id is not null then
    perform 1 from public.funcionarios f
    where f.id = p_funcionario_id and f.ativo and f.condominio_id = v_oco.condominio_id
    for share;
    if not found then
      raise exception using errcode = '22023',
        message = 'Funcionário não encontrado ou inativo neste condomínio.';
    end if;
  end if;

  insert into public.sugestoes_funcionario (ocorrencia_id, condominio_id, funcionario_id, motivo)
  values (p_ocorrencia_id, v_oco.condominio_id, p_funcionario_id, v_motivo)
  returning id into v_id;

  return v_id;
end;
$$;

comment on function public.gravar_sugestao_funcionario(uuid, uuid, text) is
  'ai-service grava o funcionário sugerido (nulo quando ninguém serve) e o motivo, só com a ocorrência em novo.';

-- Só o ai-service (service_role). O front nunca chama esta função.
revoke execute on function public.gravar_sugestao_funcionario(uuid, uuid, text)
  from public, anon, authenticated;
grant execute on function public.gravar_sugestao_funcionario(uuid, uuid, text) to service_role;

-- ---------------------------------------------------------------------------
-- 7. Delegar registra a decisão
-- ---------------------------------------------------------------------------
-- Mesma função de 20261124201343_delegar_ocorrencia.sql, agora gravando em decisoes_responsavel.
-- O banco compara o escolhido com o sugerido: o front não informa o resultado.
create or replace function public.delegar_ocorrencia(p_ocorrencia_id uuid, p_funcionario_id uuid)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_oco public.ocorrencias%rowtype;
  v_token text;
  v_sugestao_id uuid;
  v_sugerido_id uuid;
begin
  if v_uid is null then
    raise exception using errcode = '42501', message = 'Entre na sua conta para delegar a ocorrência.';
  end if;

  -- Autoriza antes de travar a linha. Ocorrência de outro condomínio responde igual a
  -- inexistente: não revela que ela existe.
  if not exists (
    select 1 from public.ocorrencias o
    where o.id = p_ocorrencia_id and public.eh_gestor_aprovado(o.condominio_id)
  ) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode delegar esta ocorrência.';
  end if;

  select * into v_oco from public.ocorrencias where id = p_ocorrencia_id for update;

  -- A reabertura de ocorrências concluídas está fora da US 3.
  if v_oco.status = 'concluido' then
    raise exception using errcode = '22023',
      message = 'Não é possível delegar uma ocorrência concluída.';
  end if;

  -- O funcionário precisa estar ativo e ser do mesmo condomínio da ocorrência. O "for share"
  -- trava a linha até o fim: um desativar_funcionario ao mesmo tempo espera esta delegação.
  if not exists (
    select 1 from public.funcionarios f
    where f.id = p_funcionario_id and f.ativo and f.condominio_id = v_oco.condominio_id
    for share
  ) then
    raise exception using errcode = '22023',
      message = 'Funcionário não encontrado ou inativo neste condomínio.';
  end if;

  -- Trocar o responsável: o link anterior para de valer.
  update public.delegacoes
  set situacao = 'revogada', revogada_em = now()
  where ocorrencia_id = p_ocorrencia_id and situacao = 'ativa';

  -- Token de 32 bytes aleatórios em base64url (43 caracteres, sem "=").
  v_token := pg_catalog.rtrim(
    pg_catalog.translate(pg_catalog.encode(extensions.gen_random_bytes(32), 'base64'), '+/', '-_'),
    '='
  );

  insert into public.delegacoes (ocorrencia_id, condominio_id, funcionario_id, token_hash, criado_por)
  values (
    p_ocorrencia_id, v_oco.condominio_id, p_funcionario_id,
    extensions.digest(v_token, 'sha256'), v_uid
  );

  if v_oco.status <> 'delegado' then
    update public.ocorrencias
    set status = 'delegado',
        concluido_em = null,
        updated_at = now()
    where id = p_ocorrencia_id;

    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
    values (p_ocorrencia_id, v_uid, v_oco.status, 'delegado');
  else
    update public.ocorrencias set updated_at = now() where id = p_ocorrencia_id;
  end if;

  -- Sem linha, as duas variáveis ficam nulas: o resultado é 'sem_sugestao'.
  select s.sugestao_id, s.funcionario_id into v_sugestao_id, v_sugerido_id
  from private.sugestao_valida(p_ocorrencia_id) s;

  insert into public.decisoes_responsavel (
    ocorrencia_id, condominio_id, autor_id, sugestao_id, funcionario_id, resultado
  )
  values (
    p_ocorrencia_id, v_oco.condominio_id, v_uid, v_sugestao_id, p_funcionario_id,
    case
      when v_sugestao_id is null then 'sem_sugestao'
      when v_sugerido_id = p_funcionario_id then 'enviou_sugerido'
      else 'trocou'
    end
  );

  return v_token;
end;
$$;

comment on function public.delegar_ocorrencia(uuid, uuid) is
  'Gestor ativo delega a ocorrência a um funcionário ativo do mesmo condomínio. Revoga a delegação anterior, muda o status para delegado, registra se seguiu a sugestão e devolve o token do link uma vez.';

-- create or replace mantém os grants (só authenticated executa).

-- ---------------------------------------------------------------------------
-- 8. "Eu cuido"
-- ---------------------------------------------------------------------------
create function public.assumir_ocorrencia(p_ocorrencia_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_oco public.ocorrencias%rowtype;
  v_sugestao_id uuid;
begin
  if v_uid is null then
    raise exception using errcode = '42501', message = 'Entre na sua conta para assumir a ocorrência.';
  end if;

  -- Autoriza antes de travar a linha. Ocorrência de outro condomínio responde igual a
  -- inexistente: não revela que ela existe.
  if not exists (
    select 1 from public.ocorrencias o
    where o.id = p_ocorrencia_id and public.eh_gestor_aprovado(o.condominio_id)
  ) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor do condomínio pode assumir esta ocorrência.';
  end if;

  select * into v_oco from public.ocorrencias where id = p_ocorrencia_id for update;

  if v_oco.status = 'concluido' then
    raise exception using errcode = '22023',
      message = 'Não é possível assumir uma ocorrência concluída.';
  end if;

  -- Clique repetido: quem já é o responsável não gera outra decisão.
  if v_oco.status = 'em_andamento' and exists (
    select 1 from public.responsaveis_gestor r
    where r.ocorrencia_id = p_ocorrencia_id and r.gestor_id = v_uid
  ) then
    return;
  end if;

  -- O link do funcionário para de valer (mesma regra da troca de status, SQUAD1-72).
  update public.delegacoes
  set situacao = 'revogada', revogada_em = now()
  where ocorrencia_id = p_ocorrencia_id and situacao = 'ativa';

  if v_oco.status <> 'em_andamento' then
    update public.ocorrencias
    set status = 'em_andamento',
        updated_at = now()
    where id = p_ocorrencia_id;

    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
    values (p_ocorrencia_id, v_uid, v_oco.status, 'em_andamento');
  else
    update public.ocorrencias set updated_at = now() where id = p_ocorrencia_id;
  end if;

  insert into public.responsaveis_gestor (ocorrencia_id, condominio_id, gestor_id)
  values (p_ocorrencia_id, v_oco.condominio_id, v_uid)
  on conflict (ocorrencia_id) do update
    set gestor_id = excluded.gestor_id,
        created_at = excluded.created_at;

  select s.sugestao_id into v_sugestao_id
  from private.sugestao_valida(p_ocorrencia_id) s;

  insert into public.decisoes_responsavel (
    ocorrencia_id, condominio_id, autor_id, sugestao_id, resultado
  )
  values (p_ocorrencia_id, v_oco.condominio_id, v_uid, v_sugestao_id, 'assumiu');
end;
$$;

comment on function public.assumir_ocorrencia(uuid) is
  '"Eu cuido": gestor ativo do condomínio vira o responsável, a ocorrência vai para em_andamento, a delegação ativa é revogada e a decisão fica registrada.';

revoke execute on function public.assumir_ocorrencia(uuid) from public, anon;
grant execute on function public.assumir_ocorrencia(uuid) to authenticated;
