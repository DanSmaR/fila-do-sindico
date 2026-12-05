-- SQUAD1-106: pedido, reserva e histórico do alerta de ocorrência urgente.
create table public.alertas_urgentes (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null unique,
  condominio_id uuid not null,
  situacao text not null default 'pendente'
    check (situacao in ('pendente', 'enviando', 'enviado', 'simulado', 'falha')),
  detalhe text check (char_length(detalhe) <= 800),
  mensagens integer not null default 0 check (mensagens >= 0),
  created_at timestamptz not null default now(),
  reservado_em timestamptz,
  dia_reserva date,
  finalizado_em timestamptz,
  foreign key (ocorrencia_id, condominio_id)
    references public.ocorrencias (id, condominio_id) on delete cascade
);

alter table public.alertas_urgentes enable row level security;
create index on public.alertas_urgentes (condominio_id);
create index on public.alertas_urgentes (dia_reserva)
  where situacao in ('enviando', 'enviado');
create index on public.alertas_urgentes (situacao, (coalesce(reservado_em, created_at)), id)
  where situacao in ('pendente', 'enviando');

create policy "gestor le alertas dos seus condominios"
  on public.alertas_urgentes for select to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

revoke all on public.alertas_urgentes from public, anon, authenticated, service_role;
grant select on public.alertas_urgentes to authenticated;

create function private.pedir_alerta_urgente()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_alerta_id uuid;
  v_url text;
  v_segredo text;
begin
  if tg_op = 'UPDATE' and old.urgencia_atual is not distinct from new.urgencia_atual then
    return new;
  end if;

  insert into public.alertas_urgentes (ocorrencia_id, condominio_id)
  values (new.id, new.condominio_id)
  on conflict (ocorrencia_id) do nothing
  returning id into v_alerta_id;

  if v_alerta_id is null then
    return new;
  end if;

  -- A falha no aviso deixa o alerta pendente para recuperação.
  begin
    select decrypted_secret into v_url
    from vault.decrypted_secrets where name = 'ai_service_url';
    select decrypted_secret into v_segredo
    from vault.decrypted_secrets where name = 'ai_webhook_secret';

    if nullif(btrim(v_url), '') is not null and nullif(btrim(v_segredo), '') is not null then
      perform net.http_post(
        url := rtrim(btrim(v_url), '/') || '/alerta',
        body := jsonb_build_object('id', v_alerta_id),
        headers := jsonb_build_object(
          'Content-Type', 'application/json',
          'X-Webhook-Secret', v_segredo
        ),
        timeout_milliseconds := 90000
      );
    end if;
  exception when others then
    raise log 'pedir_alerta_urgente: falha ao avisar o ai-service (%)', sqlstate;
  end;
  return new;
end;
$$;

revoke execute on function private.pedir_alerta_urgente() from public, anon, authenticated, service_role;

create trigger pedir_alerta_urgente
  after insert or update of urgencia_atual on public.ocorrencias
  for each row when (new.urgencia_atual = 'urgente')
  execute function private.pedir_alerta_urgente();

create function private.mensagens_alerta_do_dia(p_dia date)
returns bigint
language sql
stable
set search_path = ''
as $$
  select coalesce(sum(mensagens), 0)
  from public.alertas_urgentes
  where dia_reserva = p_dia and situacao in ('enviando', 'enviado');
$$;

revoke execute on function private.mensagens_alerta_do_dia(date) from public, anon, authenticated, service_role;

create function public.dados_do_alerta(p_alerta_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'situacao', a.situacao,
    'ocorrencia_id', o.id,
    'nome_condominio', c.nome,
    'titulo', nullif(btrim(o.titulo_curto), ''),
    'relatado_por', relator.nome,
    'registrado_em', o.created_at,
    'mensagens_hoje', private.mensagens_alerta_do_dia((statement_timestamp() at time zone 'America/Sao_Paulo')::date),
    'celulares', coalesce((
      select jsonb_agg(distinct p.celular order by p.celular)
      from public.vinculos v
      join public.profiles p on p.id = v.usuario_id
      where v.condominio_id = o.condominio_id
        and v.tipo = 'gestor'
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
        and p.celular is not null
    ), '[]'::jsonb)
  )
  from public.alertas_urgentes a
  join public.ocorrencias o on o.id = a.ocorrencia_id
  join public.condominios c on c.id = o.condominio_id
  left join public.profiles relator
    on relator.id = case when o.origem = 'aplicativo' then o.registrado_por else o.relatado_por end
  where a.id = p_alerta_id;
$$;

create function public.reservar_alerta(
  p_alerta_id uuid, p_mensagens integer, p_limite_do_dia integer
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_situacao text;
  v_agora timestamptz;
  v_dia date;
  v_total bigint;
begin
  if p_mensagens is null or p_mensagens <= 0
      or p_limite_do_dia is null or p_limite_do_dia < 0 then
    raise exception 'Quantidade de mensagens ou limite diário inválido.' using errcode = '22023';
  end if;

  -- A leitura da cota precisa enxergar reservas confirmadas enquanto espera o bloqueio.
  if current_setting('transaction_isolation') not in ('read committed', 'read uncommitted') then
    raise exception 'A reserva exige isolamento READ COMMITTED.' using errcode = '0A000';
  end if;

  -- Serializa a cota global, inclusive para alertas de ocorrências diferentes.
  perform pg_advisory_xact_lock(106, 1);
  select situacao into v_situacao
  from public.alertas_urgentes where id = p_alerta_id for update;
  if v_situacao is distinct from 'pendente' then
    return 'ocupado';
  end if;

  v_agora := clock_timestamp();
  v_dia := (v_agora at time zone 'America/Sao_Paulo')::date;
  v_total := private.mensagens_alerta_do_dia(v_dia);

  if v_total + p_mensagens > p_limite_do_dia then
    -- Finaliza ainda sob a trava para que outro processo não reserve antes do registro da falha.
    update public.alertas_urgentes
    set situacao = 'falha', finalizado_em = v_agora,
        detalhe = format('Limite de %s mensagens por dia.', p_limite_do_dia)
    where id = p_alerta_id;
    return 'limite';
  end if;

  update public.alertas_urgentes
  set situacao = 'enviando', mensagens = p_mensagens, reservado_em = v_agora, dia_reserva = v_dia
  where id = p_alerta_id;
  return 'ok';
end;
$$;

create function public.registrar_alerta(
  p_alerta_id uuid, p_situacao text, p_detalhe text, p_mensagens integer
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_situacao is null or p_situacao not in ('enviado', 'simulado', 'falha')
      or p_mensagens is null or (p_situacao = 'enviado' and p_mensagens <= 0)
      or (p_situacao <> 'enviado' and p_mensagens <> 0) then
    raise exception 'Resultado do alerta inválido.' using errcode = '22023';
  end if;

  update public.alertas_urgentes
  set situacao = p_situacao, detalhe = left(p_detalhe, 800),
      mensagens = p_mensagens, finalizado_em = clock_timestamp()
  where id = p_alerta_id and (
    (situacao = 'pendente' and p_situacao in ('simulado', 'falha'))
    or (situacao = 'enviando' and p_situacao in ('enviado', 'falha') and p_mensagens <= mensagens)
  );
end;
$$;

create function public.listar_alertas_parados(p_situacao text default 'pendente')
returns table (id uuid, situacao text, parado_desde timestamptz)
language sql
stable
security definer
set search_path = ''
as $$
  select a.id, a.situacao, coalesce(a.reservado_em, a.created_at)
  from public.alertas_urgentes a
  where a.situacao in ('pendente', 'enviando')
    and a.situacao = p_situacao
    and coalesce(a.reservado_em, a.created_at) <= now() - interval '5 minutes'
  order by coalesce(a.reservado_em, a.created_at), a.id
  limit 100;
$$;

revoke execute on function public.dados_do_alerta(uuid),
  public.listar_alertas_parados(text), public.registrar_alerta(uuid, text, text, integer),
  public.reservar_alerta(uuid, integer, integer)
  from public, anon, authenticated, service_role;
grant execute on function public.dados_do_alerta(uuid),
  public.listar_alertas_parados(text), public.registrar_alerta(uuid, text, text, integer),
  public.reservar_alerta(uuid, integer, integer)
  to service_role;

create or replace function public.consultar_atividade_ocorrencia(p_ocorrencia_id uuid)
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

    union all

    select a.id, 'alerta_enviado', a.finalizado_em, null, null,
           jsonb_build_object('mensagens', a.mensagens), 7
    from ocorrencia o
    join public.alertas_urgentes a on a.ocorrencia_id = o.id
    where a.situacao = 'enviado'
  )
  select e.id, e.tipo, e.horario, e.autor_id, coalesce(p.nome, f.nome), e.funcionario_id, e.dados
  from eventos e
  left join public.profiles p on p.id = e.autor_id
  left join public.funcionarios f on f.id = e.funcionario_id
  order by e.horario, e.ordem, e.id;
$$;
