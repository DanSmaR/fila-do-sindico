-- Tarefas abertas do funcionário (SQUAD1-131).
-- Regras em docs/decisoes/2026-12-06-squad1-131-tarefas-abertas-do-funcionario.md.
--
-- O funcionário continua sem conta e sem link novo: o link de uma tarefa dele (SQUAD1-75) dá
-- acesso à lista das outras tarefas abertas dele no mesmo condomínio. O banco guarda só o hash
-- dos tokens, então as outras tarefas são abertas pelo id da delegação, sempre junto com o token
-- que dá o acesso. As funções da SQUAD1-75 e da SQUAD1-118 não mudam.
--
-- Quem tem acesso à lista, pelo link da tarefa:
--   * o link vale ou a tarefa foi encerrada com ele (concluída por ele, ou pelo gestor enquanto
--     estava com ele) há no máximo 30 dias;
--   * o link revogado (a tarefa foi tirada dele) não dá acesso, nem depois que outra pessoa
--     concluir a ocorrência;
--   * funcionário desativado não vê a lista: a função avisa "acesso encerrado". A página da tarefa
--     ativa dele continua funcionando (decisão da US 3, mantida pela Riane).

-- ---------------------------------------------------------------------------
-- 1. Delegação do link: o token tem o formato certo e existe
-- ---------------------------------------------------------------------------
-- Mesmo formato conferido pela SQUAD1-75: 32 bytes em base64url, 43 caracteres.
create function private.delegacao_do_token(p_token text)
returns uuid
language sql
stable
set search_path = ''
as $$
  select d.id
  from public.delegacoes d
  where p_token is not null
    and pg_catalog.char_length(p_token) = 43
    and pg_catalog.octet_length(p_token) = 43
    and p_token ~ '^[A-Za-z0-9_-]{43}$'
    and d.token_hash = extensions.digest(p_token, 'sha256');
$$;

comment on function private.delegacao_do_token(text) is
  'Id da delegação do token do link, ou nulo para token inválido ou inexistente (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- 2. O link dá acesso à lista?
-- ---------------------------------------------------------------------------
-- Devolve o funcionário e o condomínio do link quando ele dá acesso, e se o funcionário está
-- ativo. Sem linha: token inválido, inexistente ou revogado.
create function private.acesso_pela_tarefa(p_token text)
returns table (delegacao_id uuid, funcionario_id uuid, condominio_id uuid, funcionario_ativo boolean)
language sql
stable
set search_path = ''
as $$
  select d.id, d.funcionario_id, d.condominio_id, f.ativo
  from public.delegacoes d
  join public.ocorrencias o on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  join public.funcionarios f on f.id = d.funcionario_id and f.condominio_id = d.condominio_id
  where d.id = private.delegacao_do_token(p_token)
    -- Tarefa ativa ou encerrada. A revogada não dá acesso, mesmo que outra pessoa conclua a
    -- ocorrência depois (troca de responsável, ocorrência juntada): por isso não basta repetir
    -- a ver_tarefa. A exceção é o gestor concluir a tarefa que estava com o funcionário: a
    -- alterar_status_ocorrencia revoga e conclui na mesma transação, com o mesmo horário.
    -- O link encerrado vale por 30 dias depois da conclusão (decisão da Riane, a partir do
    -- revisor-rls): um link antigo, encaminhado ou num celular trocado, não fica valendo para
    -- sempre.
    and (
      (d.situacao = 'ativa' and o.status = 'delegado')
      or (d.situacao = 'concluida' and d.concluida_em > pg_catalog.now() - interval '30 days')
      or (
        d.situacao = 'revogada' and o.status = 'concluido' and d.revogada_em = o.concluido_em
        and o.concluido_em > pg_catalog.now() - interval '30 days'
      )
    );
$$;

comment on function private.acesso_pela_tarefa(text) is
  'Funcionário e condomínio do link que dá acesso à lista de tarefas abertas (link ativo ou encerrado com o funcionário, nunca revogado), com o funcionário ativo ou não (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- 3. Outra tarefa aberta pela lista
-- ---------------------------------------------------------------------------
-- Delegação escolhida na lista, desde que seja do mesmo funcionário e condomínio do link e o
-- funcionário esteja ativo. Não confere a situação dela: quem chama decide (ativa, concluída ou
-- revogada, como a página da tarefa já mostra).
create function private.delegacao_pela_lista(p_token text, p_delegacao_id uuid)
returns uuid
language sql
stable
set search_path = ''
as $$
  select d.id
  from private.acesso_pela_tarefa(p_token) a
  join public.delegacoes d
    on d.funcionario_id = a.funcionario_id and d.condominio_id = a.condominio_id
  where a.funcionario_ativo
    and p_delegacao_id is not null
    and d.id = p_delegacao_id;
$$;

comment on function private.delegacao_pela_lista(text, uuid) is
  'Delegação escolhida na lista de tarefas abertas, se for do mesmo funcionário ativo e do mesmo condomínio do link (SQUAD1-131).';

revoke all on function private.delegacao_do_token(text) from public, anon, authenticated;
revoke all on function private.acesso_pela_tarefa(text) from public, anon, authenticated;
revoke all on function private.delegacao_pela_lista(text, uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 4. Lista das tarefas abertas
-- ---------------------------------------------------------------------------
-- Todas as tarefas abertas do funcionário no condomínio do link: delegação ativa e ocorrência em
-- Delegado. Só o que a página da tarefa mostra (regra 11): título curto, prioridade, local e a
-- data da delegação, mais o nome do condomínio. Nada do morador, do comentário nem de outros
-- chamados.
--
-- Ordem (regra 5): Urgente, Alta, Normal, Baixa e, no fim, as que a IA ainda não classificou
-- (decisão da Riane); na mesma prioridade, a mais antiga primeiro.
--
-- p_delegacao_id marca qual linha é a tarefa aberta na tela (eh_esta), para o aviso contar só as
-- outras. Sem ele, vale a tarefa do próprio link.
--
-- Link inválido, inexistente ou revogado: nenhuma linha. Funcionário desativado: erro 42501 com
-- o aviso de acesso encerrado (regra 9), que a página mostra no lugar da lista.
create function public.tarefas_abertas_do_link(p_token text, p_delegacao_id uuid default null)
returns table (
  delegacao_id uuid,
  eh_esta boolean,
  nome_condominio text,
  titulo text,
  urgencia text,
  local text,
  delegada_em timestamptz
)
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_acesso record;
begin
  select * into v_acesso from private.acesso_pela_tarefa(p_token);
  if not found then
    return;
  end if;

  if not v_acesso.funcionario_ativo then
    raise exception using errcode = '42501',
      message = 'Seu acesso às tarefas deste condomínio foi encerrado. Se tiver dúvida, fale com o síndico.';
  end if;

  return query
  select
    d.id,
    d.id = coalesce(p_delegacao_id, v_acesso.delegacao_id),
    c.nome,
    -- Sem título curto (a IA ainda não gerou), o relato, que a página da tarefa já mostra.
    coalesce(nullif(pg_catalog.btrim(o.titulo_curto), ''), o.descricao),
    o.urgencia_atual,
    o.local,
    d.created_at
  from public.delegacoes d
  join public.ocorrencias o on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  join public.condominios c on c.id = d.condominio_id
  where d.funcionario_id = v_acesso.funcionario_id
    and d.condominio_id = v_acesso.condominio_id
    and d.situacao = 'ativa'
    and o.status = 'delegado'
  order by
    case o.urgencia_atual
      when 'urgente' then 1
      when 'alta' then 2
      when 'normal' then 3
      when 'baixa' then 4
      else 5
    end,
    d.created_at,
    d.id;
end;
$$;

comment on function public.tarefas_abertas_do_link(text, uuid) is
  'Pelo link de uma tarefa (ativa ou encerrada), as tarefas abertas do mesmo funcionário no mesmo condomínio, por prioridade e da mais antiga para a mais nova. Funcionário desativado recebe o aviso de acesso encerrado (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- 5. Ver uma tarefa, pelo próprio link ou pela lista
-- ---------------------------------------------------------------------------
-- Sem p_delegacao_id: a tarefa do próprio link, com as mesmas regras da ver_tarefa (inclusive
-- para funcionário desativado). Com p_delegacao_id: a tarefa escolhida na lista, se for do
-- mesmo funcionário ativo e do mesmo condomínio.
--
-- Além do que a ver_tarefa devolve, traz o título curto e a prioridade (regra 7), só para a
-- tarefa que vale. Nenhuma linha: link inválido, inexistente ou sem acesso à tarefa escolhida.
create function public.ver_tarefa_do_link(p_token text, p_delegacao_id uuid default null)
returns table (
  nome_condominio text,
  titulo_curto text,
  urgencia text,
  local text,
  descricao text,
  situacao text
)
language sql
stable
security definer
set search_path = ''
as $$
  select
    case when t.vale then t.nome end,
    case when t.vale then t.titulo_curto end,
    case when t.vale then t.urgencia_atual end,
    case when t.vale then t.local end,
    case when t.vale then t.descricao end,
    case
      when t.vale then 'ativa'
      when t.d_situacao = 'concluida' or t.o_status = 'concluido' then 'concluida'
      else 'revogada'
    end
  from (
    select
      c.nome, nullif(pg_catalog.btrim(o.titulo_curto), '') as titulo_curto, o.urgencia_atual,
      o.local, o.descricao, d.situacao as d_situacao, o.status as o_status,
      (d.situacao = 'ativa' and o.status = 'delegado') as vale
    from public.delegacoes d
    join public.ocorrencias o
      on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
    join public.condominios c on c.id = d.condominio_id
    where d.id = case
      when p_delegacao_id is null then private.delegacao_do_token(p_token)
      else private.delegacao_pela_lista(p_token, p_delegacao_id)
    end
  ) t;
$$;

comment on function public.ver_tarefa_do_link(text, uuid) is
  'Como ver_tarefa, com título curto e prioridade, para a tarefa do link ou para uma tarefa escolhida na lista de tarefas abertas do mesmo funcionário (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- 6. Concluir uma tarefa escolhida na lista
-- ---------------------------------------------------------------------------
-- A tarefa do próprio link continua com concluir_tarefa. Esta segue os mesmos passos, pelo id
-- da delegação: trava a ocorrência, confere de novo a delegação e o status depois da espera,
-- grava o comentário e o histórico sem autor. Dá as mesmas mensagens.
create function public.concluir_tarefa_da_lista(
  p_token text,
  p_delegacao_id uuid,
  p_comentario text,
  p_compartilhavel boolean
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_alvo uuid;
  v_ocorrencia_id uuid;
  v_comentario text;
  v_encerrada boolean;
begin
  if p_comentario is not null and pg_catalog.octet_length(p_comentario) > 8000 then
    raise exception using errcode = '22023', message = 'O comentário deve ter até 800 caracteres.';
  end if;

  v_comentario := nullif(pg_catalog.btrim(p_comentario), '');
  if v_comentario is not null and pg_catalog.char_length(v_comentario) > 800 then
    raise exception using errcode = '22023', message = 'O comentário deve ter até 800 caracteres.';
  end if;

  v_alvo := private.delegacao_pela_lista(p_token, p_delegacao_id);
  if v_alvo is null then
    raise exception using errcode = '22023', message = 'Este link não está mais disponível.';
  end if;

  -- Trava a ocorrência primeiro, na mesma ordem de concluir_tarefa e delegar_ocorrencia.
  select o.id
    into v_ocorrencia_id
  from public.delegacoes d
  join public.ocorrencias o
    on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  where d.id = v_alvo
  for update of o;

  -- Trava o funcionário, como a delegar_ocorrencia: um desativar_funcionario ao mesmo tempo
  -- espera esta conclusão (revisor-rls).
  perform 1
  from public.funcionarios f
  join public.delegacoes d on d.funcionario_id = f.id and d.condominio_id = f.condominio_id
  where d.id = v_alvo
  for share of f;

  -- Depois da espera, confere de novo: o funcionário pode ter sido desativado, e a tarefa
  -- revogada ou concluída por outra pessoa.
  if private.delegacao_pela_lista(p_token, p_delegacao_id) is distinct from v_alvo then
    raise exception using errcode = '22023', message = 'Este link não está mais disponível.';
  end if;

  perform 1
  from public.delegacoes d
  join public.ocorrencias o
    on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  where d.id = v_alvo
    and d.situacao = 'ativa'
    and o.id = v_ocorrencia_id
    and o.status = 'delegado'
  for update of d;

  if not found then
    select d.situacao = 'concluida' or o.status = 'concluido'
      into v_encerrada
    from public.delegacoes d
    join public.ocorrencias o
      on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
    where d.id = v_alvo;

    if v_encerrada then
      raise exception using errcode = '22023', message = 'Esta tarefa já foi encerrada.';
    end if;
    raise exception using errcode = '22023', message = 'Esta tarefa não está mais atribuída a você.';
  end if;

  -- O aviso de que o comentário ajuda casos parecidos está na mesma página (SQUAD1-118).
  update public.delegacoes
  set situacao = 'concluida',
      comentario = v_comentario,
      concluida_em = pg_catalog.now(),
      comentario_compartilhavel = coalesce(p_compartilhavel, false) and v_comentario is not null
  where id = v_alvo;

  update public.ocorrencias
  set status = 'concluido', concluido_em = pg_catalog.now(), updated_at = pg_catalog.now()
  where id = v_ocorrencia_id;

  insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo)
  values (v_ocorrencia_id, null, 'delegado', 'concluido');
end;
$$;

comment on function public.concluir_tarefa_da_lista(text, uuid, text, boolean) is
  'Conclui uma tarefa escolhida na lista de tarefas abertas, pelo link de outra tarefa do mesmo funcionário ativo, com as regras de concluir_tarefa (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- 7. Casos parecidos de uma tarefa escolhida na lista
-- ---------------------------------------------------------------------------
-- A busca da SQUAD1-118 é pelo token. Para a tarefa escolhida na lista, esta função resolve a
-- delegação e repete a mesma busca, com as mesmas conferências: link que vale, carteira de quem
-- enviou a tarefa, até 3 comentários compartilháveis e limpos. Se falhar, devolve vazio.
create function public.casos_parecidos_da_tarefa_da_lista(p_token text, p_delegacao_id uuid)
returns table (comentario text)
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_ocorrencia_id uuid;
  v_condominio_id uuid;
  v_sindico uuid;
begin
  select d.ocorrencia_id, d.condominio_id, d.criado_por
    into v_ocorrencia_id, v_condominio_id, v_sindico
  from public.delegacoes d
  join public.ocorrencias o on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  where d.id = private.delegacao_pela_lista(p_token, p_delegacao_id)
    and d.situacao = 'ativa'
    and o.status = 'delegado';
  if v_ocorrencia_id is null then
    return;
  end if;

  if pg_catalog.to_regprocedure('private.casos_parecidos(uuid, uuid)') is null then
    return;
  end if;

  begin
    return query
    with carteira as (
      select v.condominio_id
      from public.vinculos v
      where v.usuario_id = v_sindico
        and v.tipo = 'gestor'
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
    )
    select limpo.texto
    from private.casos_parecidos(v_ocorrencia_id, v_sindico) caso
    join public.ocorrencias oc on oc.id = caso.ocorrencia_id and oc.status = 'concluido'
    cross join lateral (
      select private.limpar_dados_pessoais(d.comentario) as texto
      from public.delegacoes d
      where d.ocorrencia_id = caso.ocorrencia_id
        and d.situacao = 'concluida'
        and d.comentario_compartilhavel
      order by d.concluida_em desc
      limit 1
    ) limpo
    where caso.ocorrencia_id <> v_ocorrencia_id
      and v_condominio_id in (select condominio_id from carteira)
      and oc.condominio_id in (select condominio_id from carteira)
      and pg_catalog.btrim(pg_catalog.replace(limpo.texto, '[removido]', ''), E' \t\n\r.,;:-') <> ''
    order by caso.semelhanca desc
    limit 3;
  exception when others then
    raise log 'casos_parecidos_da_tarefa_da_lista: busca falhou: %', sqlerrm;
    return;
  end;
end;
$$;

comment on function public.casos_parecidos_da_tarefa_da_lista(text, uuid) is
  'Como casos_parecidos_da_tarefa, para uma tarefa escolhida na lista de tarefas abertas do mesmo funcionário ativo (SQUAD1-131).';

-- ---------------------------------------------------------------------------
-- Permissões
-- ---------------------------------------------------------------------------
-- Como as funções da SQUAD1-75: para visitantes sem conta e para quem está logado. O acesso vem
-- do token, não do papel.
revoke all on function public.tarefas_abertas_do_link(text, uuid) from public, anon, authenticated;
revoke all on function public.ver_tarefa_do_link(text, uuid) from public, anon, authenticated;
revoke all on function public.concluir_tarefa_da_lista(text, uuid, text, boolean) from public, anon, authenticated;
revoke all on function public.casos_parecidos_da_tarefa_da_lista(text, uuid) from public, anon, authenticated;
grant execute on function public.tarefas_abertas_do_link(text, uuid) to anon, authenticated;
grant execute on function public.ver_tarefa_do_link(text, uuid) to anon, authenticated;
grant execute on function public.concluir_tarefa_da_lista(text, uuid, text, boolean) to anon, authenticated;
grant execute on function public.casos_parecidos_da_tarefa_da_lista(text, uuid) to anon, authenticated;
