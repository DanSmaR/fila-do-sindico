-- SQUAD1-130: aviso no WhatsApp ao morador quando o chamado é encaminhado ou concluído.
-- Reaproveita o envio e os limites da S3.3 (SQUAD1-106 / SQUAD1-115 / SQUAD1-146):
-- no máximo 1 aviso de encaminhada e 1 de concluída por ocorrência, tratando também grupos.

create table public.avisos_morador (
  id uuid primary key default gen_random_uuid(),
  ocorrencia_id uuid not null,
  condominio_id uuid not null,
  tipo text not null check (tipo in ('encaminhada', 'concluida')),
  situacao text not null default 'pendente'
    check (situacao in ('pendente', 'enviando', 'enviado', 'simulado', 'falha')),
  detalhe text check (char_length(detalhe) <= 800),
  mensagens integer not null default 0 check (mensagens >= 0),
  created_at timestamptz not null default now(),
  reservado_em timestamptz,
  dia_reserva date,
  finalizado_em timestamptz,
  unique (ocorrencia_id, tipo),
  foreign key (ocorrencia_id, condominio_id)
    references public.ocorrencias (id, condominio_id) on delete cascade
);

alter table public.avisos_morador enable row level security;

create index on public.avisos_morador (condominio_id);
create index on public.avisos_morador (dia_reserva)
  where situacao in ('enviando', 'enviado');
create index on public.avisos_morador (situacao, (coalesce(reservado_em, created_at)), id)
  where situacao in ('pendente', 'enviando');

create policy "gestor le avisos ao morador dos seus condominios"
  on public.avisos_morador for select to authenticated
  using (public.eh_gestor_aprovado(condominio_id));

revoke all on public.avisos_morador from public, anon, authenticated, service_role;
grant select on public.avisos_morador to authenticated;

-- Cota global de envios por dia no chip do projeto (alertas urgentes + avisos ao morador).
create or replace function private.mensagens_whatsapp_do_dia(p_dia date)
returns bigint
language sql
stable
set search_path = ''
as $$
  select
    coalesce((
      select sum(mensagens)
      from public.alertas_urgentes
      where dia_reserva = p_dia and situacao in ('enviando', 'enviado')
    ), 0)
    + coalesce((
      select sum(mensagens)
      from public.avisos_morador
      where dia_reserva = p_dia and situacao in ('enviando', 'enviado')
    ), 0);
$$;

revoke execute on function private.mensagens_whatsapp_do_dia(date)
  from public, anon, authenticated, service_role;

create or replace function private.mensagens_alerta_do_dia(p_dia date)
returns bigint
language sql
stable
set search_path = ''
as $$
  select private.mensagens_whatsapp_do_dia(p_dia);
$$;

revoke execute on function private.mensagens_alerta_do_dia(date)
  from public, anon, authenticated, service_role;

create function private.pedir_aviso_morador_para(
  p_ocorrencia_id uuid,
  p_condominio_id uuid,
  p_origem text,
  p_registrado_por uuid,
  p_relatado_por uuid,
  p_tipo text
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_morador_id uuid;
  v_aviso_id uuid;
  v_url text;
  v_segredo text;
begin
  if p_origem not in ('aplicativo', 'whatsapp')
      or p_tipo not in ('encaminhada', 'concluida') then
    return;
  end if;

  v_morador_id := case
    when p_origem = 'aplicativo' then p_registrado_por
    else p_relatado_por
  end;

  if v_morador_id is null then
    return;
  end if;

  insert into public.avisos_morador (ocorrencia_id, condominio_id, tipo)
  values (p_ocorrencia_id, p_condominio_id, p_tipo)
  on conflict (ocorrencia_id, tipo) do nothing
  returning id into v_aviso_id;

  if v_aviso_id is null then
    return;
  end if;

  -- A falha ao avisar o ai-service nunca bloqueia delegação, "Eu cuido" nem conclusão.
  begin
    select decrypted_secret into v_url
    from vault.decrypted_secrets where name = 'ai_service_url';
    select decrypted_secret into v_segredo
    from vault.decrypted_secrets where name = 'ai_webhook_secret';

    if nullif(btrim(v_url), '') is not null and nullif(btrim(v_segredo), '') is not null then
      perform net.http_post(
        url := rtrim(btrim(v_url), '/') || '/aviso-morador',
        body := jsonb_build_object('id', v_aviso_id),
        headers := jsonb_build_object(
          'Content-Type', 'application/json',
          'X-Webhook-Secret', v_segredo
        ),
        timeout_milliseconds := 90000
      );
    end if;
  exception when others then
    raise log 'pedir_aviso_morador_para: falha ao avisar o ai-service (%)', sqlstate;
  end;
end;
$$;

revoke execute on function private.pedir_aviso_morador_para(uuid, uuid, text, uuid, uuid, text)
  from public, anon, authenticated, service_role;

create function private.pedir_aviso_morador_status()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform private.pedir_aviso_morador_para(
    new.id,
    new.condominio_id,
    new.origem,
    new.registrado_por,
    new.relatado_por,
    case new.status
      when 'delegado' then 'encaminhada'
      else 'concluida'
    end
  );
  return new;
end;
$$;

revoke execute on function private.pedir_aviso_morador_status()
  from public, anon, authenticated, service_role;

create trigger pedir_aviso_morador_status
  after update of status on public.ocorrencias
  for each row
  when (old.status is distinct from new.status and new.status in ('delegado', 'concluido'))
  execute function private.pedir_aviso_morador_status();

create function private.pedir_aviso_morador_eu_cuido()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_linha record;
begin
  for v_linha in
    select o.id, o.condominio_id, o.origem, o.registrado_por, o.relatado_por
    from public.ocorrencias o
    where o.id = new.ocorrencia_id
    union all
    select o.id, o.condominio_id, o.origem, o.registrado_por, o.relatado_por
    from public.ocorrencias_agrupadas g
    join public.ocorrencias o on o.id = g.ocorrencia_id
    where g.principal_id = new.ocorrencia_id
    order by 1
  loop
    perform private.pedir_aviso_morador_para(
      v_linha.id,
      v_linha.condominio_id,
      v_linha.origem,
      v_linha.registrado_por,
      v_linha.relatado_por,
      'encaminhada'
    );
  end loop;
  return new;
end;
$$;

revoke execute on function private.pedir_aviso_morador_eu_cuido()
  from public, anon, authenticated, service_role;

create trigger pedir_aviso_morador_eu_cuido
  after insert on public.responsaveis_gestor
  for each row
  execute function private.pedir_aviso_morador_eu_cuido();

create function private.pedir_aviso_morador_ao_agrupar()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_oco public.ocorrencias%rowtype;
begin
  if not exists (
    select 1 from public.responsaveis_gestor r where r.ocorrencia_id = new.principal_id
  ) then
    return new;
  end if;

  select * into v_oco from public.ocorrencias where id = new.ocorrencia_id;
  if found then
    perform private.pedir_aviso_morador_para(
      v_oco.id,
      v_oco.condominio_id,
      v_oco.origem,
      v_oco.registrado_por,
      v_oco.relatado_por,
      'encaminhada'
    );
  end if;
  return new;
end;
$$;

revoke execute on function private.pedir_aviso_morador_ao_agrupar()
  from public, anon, authenticated, service_role;

create trigger pedir_aviso_morador_ao_agrupar
  after insert on public.ocorrencias_agrupadas
  for each row
  execute function private.pedir_aviso_morador_ao_agrupar();

-- RPCs para o ai-service (service_role). Nunca expõem prioridade, número, relato livre,
-- comentário do funcionário nem nome do funcionário.
create function public.dados_do_aviso_morador(p_aviso_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'situacao', a.situacao,
    'tipo', a.tipo,
    'ocorrencia_id', o.id,
    'nome_condominio', c.nome,
    'titulo', nullif(btrim(o.titulo_curto), ''),
    'celular', morador.celular,
    'mensagens_hoje', private.mensagens_whatsapp_do_dia(
      (statement_timestamp() at time zone 'America/Sao_Paulo')::date
    )
  )
  from public.avisos_morador a
  join public.ocorrencias o on o.id = a.ocorrencia_id
  join public.condominios c on c.id = o.condominio_id
  left join public.profiles morador
    on morador.id = case when o.origem = 'aplicativo' then o.registrado_por else o.relatado_por end
  where a.id = p_aviso_id;
$$;

create function public.reservar_aviso_morador(
  p_aviso_id uuid, p_mensagens integer, p_limite_do_dia integer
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

  if current_setting('transaction_isolation') not in ('read committed', 'read uncommitted') then
    raise exception 'A reserva exige isolamento READ COMMITTED.' using errcode = '0A000';
  end if;

  -- Mesma trava global da cota do chip (SQUAD1-106).
  perform pg_advisory_xact_lock(106, 1);
  select situacao into v_situacao
  from public.avisos_morador where id = p_aviso_id for update;
  if v_situacao is distinct from 'pendente' then
    return 'ocupado';
  end if;

  v_agora := clock_timestamp();
  v_dia := (v_agora at time zone 'America/Sao_Paulo')::date;
  v_total := private.mensagens_whatsapp_do_dia(v_dia);

  if v_total + p_mensagens > p_limite_do_dia then
    update public.avisos_morador
    set situacao = 'falha', finalizado_em = v_agora,
        detalhe = format('Limite de %s mensagens por dia.', p_limite_do_dia)
    where id = p_aviso_id;
    return 'limite';
  end if;

  update public.avisos_morador
  set situacao = 'enviando', mensagens = p_mensagens, reservado_em = v_agora, dia_reserva = v_dia
  where id = p_aviso_id;
  return 'ok';
end;
$$;

create function public.registrar_aviso_morador(
  p_aviso_id uuid, p_situacao text, p_detalhe text, p_mensagens integer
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
    raise exception 'Resultado do aviso inválido.' using errcode = '22023';
  end if;

  update public.avisos_morador
  set situacao = p_situacao, detalhe = left(p_detalhe, 800),
      mensagens = p_mensagens, finalizado_em = clock_timestamp()
  where id = p_aviso_id and (
    (situacao = 'pendente' and p_situacao in ('simulado', 'falha'))
    or (situacao = 'enviando' and p_situacao in ('enviado', 'falha') and p_mensagens <= mensagens)
  );
end;
$$;

create function public.listar_avisos_morador_parados(p_situacao text default 'pendente')
returns table (id uuid, situacao text, parado_desde timestamptz)
language sql
stable
security definer
set search_path = ''
as $$
  select a.id, a.situacao, coalesce(a.reservado_em, a.created_at)
  from public.avisos_morador a
  where a.situacao in ('pendente', 'enviando')
    and a.situacao = p_situacao
    and coalesce(a.reservado_em, a.created_at) <= now() - interval '5 minutes'
  order by coalesce(a.reservado_em, a.created_at), a.id
  limit 100;
$$;

revoke execute on function public.dados_do_aviso_morador(uuid),
  public.listar_avisos_morador_parados(text),
  public.registrar_aviso_morador(uuid, text, text, integer),
  public.reservar_aviso_morador(uuid, integer, integer)
  from public, anon, authenticated, service_role;

grant execute on function public.dados_do_aviso_morador(uuid),
  public.listar_avisos_morador_parados(text),
  public.registrar_aviso_morador(uuid, text, text, integer),
  public.reservar_aviso_morador(uuid, integer, integer)
  to service_role;
