-- Ferramentas do bot de WhatsApp e histórico de conversas (SQUAD1-142, história SQUAD1-133 / S4.1).
--
-- Regras aplicadas:
--   - ocorrencias.numero oferece identificador sequencial legível ao morador sem expor prioridade.
--   - Morador (profiles.role = 'morador') lê suas próprias ocorrências abertas pelo WhatsApp
--     (ex-gestor segue sem acesso às ocorrências que registrou como gestor).
--   - conversas_whatsapp e mensagens_whatsapp têm RLS ligado e leitura restrita a gestor ativo
--     apenas quando a conversa já está vinculada a uma ocorrência do condomínio; mensagens são
--     somente inserção (gatilhos SQUAD1-91).
--   - Seis RPCs exclusivas da service_role garantem identificação, abertura, registro imediato
--     de emergência, atualização, consulta sem prioridade e persistência de conversas; cadastro
--     pendente ou sem cadastro jamais abre ou atualiza chamados.

-- ---------------------------------------------------------------------------
-- 1. Número sequencial em public.ocorrencias e leitura de chamados WhatsApp pelo morador
-- ---------------------------------------------------------------------------

alter table public.ocorrencias
  add column numero bigint generated always as identity not null,
  add constraint ocorrencias_numero_key unique (numero);

comment on column public.ocorrencias.numero is
  'Número sequencial legível do chamado, exibido ao morador no WhatsApp e na consulta (SQUAD1-142).';

grant select (numero) on public.ocorrencias to authenticated;

alter policy ocorrencias_ler_registrante_gestor_ou_admin on public.ocorrencias
  using (
    (
      registrado_por = (select auth.uid())
      and (
        origem = 'aplicativo'
        or (
          origem = 'whatsapp'
          and exists (
            select 1
            from public.profiles p
            where p.id = (select auth.uid())
              and p.role = 'morador'
          )
        )
      )
    )
    or public.eh_gestor_aprovado(condominio_id)
    or (select public.eh_admin_plataforma())
  );

alter policy anexos_ler_ocorrencia_autorizada on public.anexos
  using (exists (
    select 1
    from public.ocorrencias o
    where o.id = anexos.ocorrencia_id
      and (
        (
          o.registrado_por = (select auth.uid())
          and (
            o.origem = 'aplicativo'
            or (
              o.origem = 'whatsapp'
              and exists (
                select 1
                from public.profiles p
                where p.id = (select auth.uid())
                  and p.role = 'morador'
              )
            )
          )
        )
        or public.eh_gestor_aprovado(o.condominio_id)
        or (select public.eh_admin_plataforma())
      )
  ));

alter policy historico_status_ler_ocorrencia_autorizada on public.historico_status
  using (exists (
    select 1
    from public.ocorrencias o
    where o.id = historico_status.ocorrencia_id
      and (
        (
          o.registrado_por = (select auth.uid())
          and (
            o.origem = 'aplicativo'
            or (
              o.origem = 'whatsapp'
              and exists (
                select 1
                from public.profiles p
                where p.id = (select auth.uid())
                  and p.role = 'morador'
              )
            )
          )
        )
        or public.eh_gestor_aprovado(o.condominio_id)
        or (select public.eh_admin_plataforma())
      )
  ));

-- ---------------------------------------------------------------------------
-- 2. Tabelas de conversas e mensagens do WhatsApp (com RLS e histórico imutável)
-- ---------------------------------------------------------------------------

create table public.conversas_whatsapp (
  id uuid primary key default gen_random_uuid(),
  celular text not null
    check (celular ~ '^55[1-9]{2}9[0-9]{8}$'),
  morador_id uuid references public.profiles (id),
  condominio_id uuid references public.condominios (id),
  ocorrencia_id uuid,
  status text not null default 'aberta'
    check (status in ('aberta', 'encerrada')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint conversas_whatsapp_condominio_se_ocorrencia
    check (ocorrencia_id is null or condominio_id is not null),
  constraint conversas_whatsapp_ocorrencia_fkey
    foreign key (ocorrencia_id, condominio_id)
    references public.ocorrencias (id, condominio_id) on delete set null
);

alter table public.conversas_whatsapp enable row level security;

create index conversas_whatsapp_celular_idx
  on public.conversas_whatsapp (celular, created_at desc);

create index conversas_whatsapp_ocorrencia_idx
  on public.conversas_whatsapp (ocorrencia_id);

create index conversas_whatsapp_condominio_idx
  on public.conversas_whatsapp (condominio_id);

revoke all on public.conversas_whatsapp from public, anon, authenticated, service_role;
grant select on public.conversas_whatsapp to authenticated;

create policy conversas_whatsapp_gestor_ler
  on public.conversas_whatsapp for select
  to authenticated
  using (
    condominio_id is not null
    and ocorrencia_id is not null
    and public.eh_gestor_aprovado(condominio_id)
  );

comment on table public.conversas_whatsapp is
  'Sessões de atendimento do bot no WhatsApp. Visíveis apenas ao gestor ativo quando vinculadas a uma ocorrência do condomínio (SQUAD1-142).';

create table public.mensagens_whatsapp (
  id uuid primary key default gen_random_uuid(),
  conversa_id uuid not null references public.conversas_whatsapp (id) on delete cascade,
  direcao text not null
    check (direcao in ('entrada', 'saida')),
  conteudo text not null
    check (pg_catalog.btrim(conteudo) <> '' and pg_catalog.char_length(conteudo) <= 4000),
  message_sid text,
  created_at timestamptz not null default now()
);

alter table public.mensagens_whatsapp enable row level security;

create index mensagens_whatsapp_conversa_ordem_idx
  on public.mensagens_whatsapp (conversa_id, created_at, id);

revoke all on public.mensagens_whatsapp from public, anon, authenticated, service_role;
grant select on public.mensagens_whatsapp to authenticated;

create policy mensagens_whatsapp_gestor_ler
  on public.mensagens_whatsapp for select
  to authenticated
  using (exists (
    select 1
    from public.conversas_whatsapp c
    where c.id = mensagens_whatsapp.conversa_id
      and c.condominio_id is not null
      and c.ocorrencia_id is not null
      and public.eh_gestor_aprovado(c.condominio_id)
  ));

create trigger mensagens_whatsapp_so_insercao
  before update or delete on public.mensagens_whatsapp
  for each row execute function private.recusar_alteracao_do_historico();

create trigger mensagens_whatsapp_sem_truncate
  before truncate on public.mensagens_whatsapp
  for each statement execute function private.recusar_alteracao_do_historico();

alter table public.mensagens_whatsapp
  enable always trigger mensagens_whatsapp_so_insercao,
  enable always trigger mensagens_whatsapp_sem_truncate;

comment on table public.mensagens_whatsapp is
  'Mensagens trocadas com o bot no WhatsApp (somente inserção; leitura restrita ao gestor ativo da ocorrência vinculada).';

-- ---------------------------------------------------------------------------
-- 3. Helpers internos (schema private)
-- ---------------------------------------------------------------------------

create function private.bot_normalizar_celular(p_celular text)
returns text
language sql
immutable
set search_path = ''
as $$
  select private.normalizar_celular_whatsapp(
    pg_catalog.regexp_replace(coalesce(p_celular, ''), '^whatsapp:', '', 'i')
  );
$$;

revoke execute on function private.bot_normalizar_celular(text) from public, anon, authenticated, service_role;

create function private.bot_resolver_morador_e_destino(
  p_celular text,
  p_condominio_id uuid,
  p_imovel_id uuid,
  out out_morador_id uuid,
  out out_celular text,
  out out_condominio_id uuid,
  out out_imovel_id uuid
)
returns record
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_condominios uuid[];
  v_imoveis uuid[];
begin
  if v_celular is null then
    raise exception using
      errcode = '42501',
      message = 'Cadastro precisa estar aprovado para registrar ocorrências.';
  end if;

  select p.id into out_morador_id
  from public.profiles p
  where p.celular = v_celular
    and p.role = 'morador'
  order by exists (
    select 1
    from public.vinculos v
    where v.usuario_id = p.id
      and v.tipo in ('morador', 'funcionario')
      and v.status = 'ativo'
      and v.inicio_vigencia <= current_date
      and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
  ) desc, p.created_at asc
  limit 1;

  if out_morador_id is null then
    raise exception using
      errcode = '42501',
      message = 'Cadastro precisa estar aprovado para registrar ocorrências.';
  end if;

  select coalesce(array_agg(distinct v.condominio_id), '{}') into v_condominios
  from public.vinculos v
  where v.usuario_id = out_morador_id
    and v.tipo in ('morador', 'funcionario')
    and v.status = 'ativo'
    and v.inicio_vigencia <= current_date
    and (v.fim_vigencia is null or v.fim_vigencia >= current_date);

  if pg_catalog.cardinality(v_condominios) = 0 then
    raise exception using
      errcode = '42501',
      message = 'Cadastro precisa estar aprovado para registrar ocorrências.';
  end if;

  if p_condominio_id is not null then
    if not (p_condominio_id = any (v_condominios)) then
      raise exception using
        errcode = '42501',
        message = 'O morador não tem vínculo ativo com este condomínio.';
    end if;
    out_condominio_id := p_condominio_id;
  elsif pg_catalog.cardinality(v_condominios) = 1 then
    out_condominio_id := v_condominios[1];
  else
    raise exception using
      errcode = '22023',
      message = 'Escolha o condomínio da ocorrência.';
  end if;

  select coalesce(array_agg(distinct vi.imovel_id), '{}') into v_imoveis
  from public.vinculos v
  join public.vinculos_imovel vi
    on vi.vinculo_id = v.id
   and vi.condominio_id = v.condominio_id
  where v.usuario_id = out_morador_id
    and v.condominio_id = out_condominio_id
    and v.tipo in ('morador', 'funcionario')
    and v.status = 'ativo'
    and v.inicio_vigencia <= current_date
    and (v.fim_vigencia is null or v.fim_vigencia >= current_date);

  if p_imovel_id is not null then
    if not (p_imovel_id = any (v_imoveis)) then
      raise exception using
        errcode = '42501',
        message = 'Unidade não vinculada ao cadastro do morador neste condomínio.';
    end if;
    out_imovel_id := p_imovel_id;
  elsif pg_catalog.cardinality(v_imoveis) = 1 then
    out_imovel_id := v_imoveis[1];
  else
    out_imovel_id := null;
  end if;

  out_celular := v_celular;
end;
$$;

revoke execute on function private.bot_resolver_morador_e_destino(text, uuid, uuid)
  from public, anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 4. RPCs para o ai-service (exclusivas da service_role)
-- ---------------------------------------------------------------------------

create function public.bot_identificar_morador(p_celular text)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_morador_id uuid;
  v_nome text;
  v_condominios jsonb;
  v_chamados jsonb;
  v_tem_pendente boolean;
begin
  if v_celular is null then
    return jsonb_build_object(
      'situacao', 'nao_cadastrado',
      'celular', null,
      'morador_id', null,
      'nome', null,
      'condominios', '[]'::jsonb,
      'chamados_abertos', '[]'::jsonb
    );
  end if;

  select p.id, p.nome into v_morador_id, v_nome
  from public.profiles p
  where p.celular = v_celular
    and p.role = 'morador'
  order by exists (
    select 1
    from public.vinculos v
    where v.usuario_id = p.id
      and v.tipo in ('morador', 'funcionario')
      and v.status = 'ativo'
      and v.inicio_vigencia <= current_date
      and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
  ) desc, p.created_at asc
  limit 1;

  if v_morador_id is null then
    return jsonb_build_object(
      'situacao', 'nao_cadastrado',
      'celular', v_celular,
      'morador_id', null,
      'nome', null,
      'condominios', '[]'::jsonb,
      'chamados_abertos', '[]'::jsonb
    );
  end if;

  select coalesce(jsonb_agg(
    jsonb_build_object(
      'condominio_id', c.id,
      'condominio_nome', c.nome,
      'unidades', coalesce((
        select jsonb_agg(
          jsonb_build_object(
            'imovel_id', i.id,
            'bloco', i.bloco,
            'unidade', i.unidade
          )
          order by i.bloco, i.unidade
        )
        from (
          select distinct i2.id, i2.bloco, i2.unidade
          from public.vinculos v2
          join public.vinculos_imovel vi on vi.vinculo_id = v2.id and vi.condominio_id = v2.condominio_id
          join public.imoveis i2 on i2.id = vi.imovel_id
          where v2.usuario_id = v_morador_id
            and v2.condominio_id = c.id
            and v2.tipo in ('morador', 'funcionario')
            and v2.status = 'ativo'
            and v2.inicio_vigencia <= current_date
            and (v2.fim_vigencia is null or v2.fim_vigencia >= current_date)
        ) i
      ), '[]'::jsonb)
    )
    order by c.nome
  ), '[]'::jsonb)
  into v_condominios
  from (
    select distinct c2.id, c2.nome
    from public.vinculos v
    join public.condominios c2 on c2.id = v.condominio_id
    where v.usuario_id = v_morador_id
      and v.tipo in ('morador', 'funcionario')
      and v.status = 'ativo'
      and v.inicio_vigencia <= current_date
      and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
  ) c;

  if jsonb_array_length(v_condominios) > 0 then
    select coalesce(jsonb_agg(
      jsonb_build_object(
        'ocorrencia_id', o.id,
        'numero', o.numero,
        'condominio_id', o.condominio_id,
        'condominio_nome', o.condominio_nome,
        'local', o.local,
        'descricao', o.descricao,
        'status', o.status,
        'created_at', o.created_at
      )
      order by o.created_at desc
    ), '[]'::jsonb)
    into v_chamados
    from (
      select oc.id, oc.numero, oc.condominio_id, co.nome as condominio_nome,
             oc.local, oc.descricao, oc.status, oc.created_at
      from public.ocorrencias oc
      join public.condominios co on co.id = oc.condominio_id
      where oc.registrado_por = v_morador_id
        and oc.status <> 'concluido'
      order by oc.created_at desc
      limit 20
    ) o;

    return jsonb_build_object(
      'situacao', 'aprovado',
      'celular', v_celular,
      'morador_id', v_morador_id,
      'nome', v_nome,
      'condominios', v_condominios,
      'chamados_abertos', v_chamados
    );
  end if;

  select exists (
    select 1
    from public.solicitacoes_vinculo sv
    where sv.solicitante_id = v_morador_id
      and sv.tipo_solicitado = 'morador'
      and sv.status = 'pendente'
  ) into v_tem_pendente;

  if v_tem_pendente then
    return jsonb_build_object(
      'situacao', 'pendente',
      'celular', v_celular,
      'morador_id', v_morador_id,
      'nome', v_nome,
      'condominios', '[]'::jsonb,
      'chamados_abertos', '[]'::jsonb
    );
  end if;

  return jsonb_build_object(
    'situacao', 'nao_cadastrado',
    'celular', v_celular,
    'morador_id', null,
    'nome', null,
    'condominios', '[]'::jsonb,
    'chamados_abertos', '[]'::jsonb
  );
end;
$$;

revoke execute on function public.bot_identificar_morador(text) from public, anon, authenticated;
grant execute on function public.bot_identificar_morador(text) to service_role;

create function public.bot_abrir_chamado(
  p_celular text,
  p_descricao text,
  p_local text default null,
  p_condominio_id uuid default null,
  p_imovel_id uuid default null,
  p_conversa_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_morador_id uuid;
  v_celular text;
  v_condominio_id uuid;
  v_imovel_id uuid;
  v_descricao text := pg_catalog.btrim(coalesce(p_descricao, ''));
  v_local text := nullif(pg_catalog.btrim(coalesce(p_local, '')), '');
  v_ocorrencia_id uuid;
  v_numero bigint;
begin
  select r.out_morador_id, r.out_celular, r.out_condominio_id, r.out_imovel_id
  into v_morador_id, v_celular, v_condominio_id, v_imovel_id
  from private.bot_resolver_morador_e_destino(p_celular, p_condominio_id, p_imovel_id) r;

  if v_descricao = '' then
    raise exception using errcode = '22023', message = 'Descreva o problema.';
  end if;
  if pg_catalog.char_length(v_descricao) > 800 then
    raise exception using errcode = '22023', message = 'A descrição pode ter no máximo 800 caracteres.';
  end if;

  if p_conversa_id is not null and not exists (
    select 1
    from public.conversas_whatsapp c
    where c.id = p_conversa_id
      and c.celular = v_celular
  ) then
    raise exception using errcode = '42501', message = 'Conversa inválida para este celular.';
  end if;

  insert into public.ocorrencias (
    condominio_id, registrado_por, relatado_por, imovel_id, local, descricao, origem
  )
  values (
    v_condominio_id, v_morador_id, v_morador_id, v_imovel_id, v_local, v_descricao, 'whatsapp'
  )
  returning id, numero into v_ocorrencia_id, v_numero;

  if p_conversa_id is not null then
    update public.conversas_whatsapp
    set morador_id = v_morador_id,
        condominio_id = v_condominio_id,
        ocorrencia_id = v_ocorrencia_id,
        updated_at = now()
    where id = p_conversa_id
      and celular = v_celular;
  end if;

  return jsonb_build_object(
    'ocorrencia_id', v_ocorrencia_id,
    'numero', v_numero,
    'condominio_id', v_condominio_id,
    'imovel_id', v_imovel_id,
    'status', 'novo'
  );
end;
$$;

revoke execute on function public.bot_abrir_chamado(text, text, text, uuid, uuid, uuid)
  from public, anon, authenticated;
grant execute on function public.bot_abrir_chamado(text, text, text, uuid, uuid, uuid)
  to service_role;

create function public.bot_registrar_emergencia(
  p_celular text,
  p_descricao text,
  p_local text default null,
  p_condominio_id uuid default null,
  p_imovel_id uuid default null,
  p_conversa_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_morador_id uuid;
  v_celular text;
  v_condominio_id uuid;
  v_imovel_id uuid;
  v_descricao text := pg_catalog.btrim(coalesce(p_descricao, ''));
  v_local text := nullif(pg_catalog.btrim(coalesce(p_local, '')), '');
  v_ocorrencia_id uuid;
  v_numero bigint;
begin
  select r.out_morador_id, r.out_celular, r.out_condominio_id, r.out_imovel_id
  into v_morador_id, v_celular, v_condominio_id, v_imovel_id
  from private.bot_resolver_morador_e_destino(p_celular, p_condominio_id, p_imovel_id) r;

  if v_descricao = '' then
    raise exception using errcode = '22023', message = 'Descreva o problema.';
  end if;
  if pg_catalog.char_length(v_descricao) > 800 then
    raise exception using errcode = '22023', message = 'A descrição pode ter no máximo 800 caracteres.';
  end if;

  if p_conversa_id is not null and not exists (
    select 1
    from public.conversas_whatsapp c
    where c.id = p_conversa_id
      and c.celular = v_celular
  ) then
    raise exception using errcode = '42501', message = 'Conversa inválida para este celular.';
  end if;

  insert into public.ocorrencias (
    condominio_id, registrado_por, relatado_por, imovel_id, local, descricao, origem,
    urgencia_atual, categoria_atual
  )
  values (
    v_condominio_id, v_morador_id, v_morador_id, v_imovel_id, v_local, v_descricao, 'whatsapp',
    'urgente', 'seguranca'
  )
  returning id, numero into v_ocorrencia_id, v_numero;

  insert into public.classificacoes_ia (
    ocorrencia_id, prioridade_sugerida, categoria_sugerida, justificativa,
    status_processamento, modelo_versao, origem
  )
  values (
    v_ocorrencia_id, 'urgente', 'seguranca',
    'Emergência relatada pelo morador no WhatsApp.',
    'sucesso', 'emergencia-whatsapp', 'ia+trava'
  );

  if p_conversa_id is not null then
    update public.conversas_whatsapp
    set morador_id = v_morador_id,
        condominio_id = v_condominio_id,
        ocorrencia_id = v_ocorrencia_id,
        updated_at = now()
    where id = p_conversa_id
      and celular = v_celular;
  end if;

  return jsonb_build_object(
    'ocorrencia_id', v_ocorrencia_id,
    'numero', v_numero,
    'condominio_id', v_condominio_id,
    'imovel_id', v_imovel_id,
    'status', 'novo'
  );
end;
$$;

revoke execute on function public.bot_registrar_emergencia(text, text, text, uuid, uuid, uuid)
  from public, anon, authenticated;
grant execute on function public.bot_registrar_emergencia(text, text, text, uuid, uuid, uuid)
  to service_role;

create function public.bot_atualizar_chamado(
  p_celular text,
  p_ocorrencia_id uuid,
  p_descricao_complemento text default null,
  p_local text default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_morador_id uuid;
  v_complemento text := nullif(pg_catalog.btrim(coalesce(p_descricao_complemento, '')), '');
  v_local text := nullif(pg_catalog.btrim(coalesce(p_local, '')), '');
  v_ocorrencia record;
  v_nova_descricao text;
  v_novo_local text;
begin
  if v_celular is null then
    raise exception using
      errcode = '42501',
      message = 'Cadastro precisa estar aprovado para atualizar ocorrências.';
  end if;

  select p.id into v_morador_id
  from public.profiles p
  where p.celular = v_celular
    and p.role = 'morador'
    and exists (
      select 1
      from public.vinculos v
      where v.usuario_id = p.id
        and v.tipo in ('morador', 'funcionario')
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
    )
  order by p.created_at asc
  limit 1;

  if v_morador_id is null then
    raise exception using
      errcode = '42501',
      message = 'Cadastro precisa estar aprovado para atualizar ocorrências.';
  end if;

  if p_ocorrencia_id is null then
    raise exception using errcode = '22023', message = 'Informe a ocorrência.';
  end if;

  if v_complemento is null and v_local is null then
    raise exception using
      errcode = '22023',
      message = 'Informe o complemento ou o local da ocorrência.';
  end if;

  select id, numero, registrado_por, origem, urgencia_atual, status, local, descricao
  into v_ocorrencia
  from public.ocorrencias
  where id = p_ocorrencia_id
  for update;

  if not found then
    raise exception using errcode = 'P0002', message = 'Ocorrência não encontrada.';
  end if;

  if v_ocorrencia.registrado_por is distinct from v_morador_id then
    raise exception using
      errcode = '42501',
      message = 'Esta ocorrência não pertence ao morador.';
  end if;

  if v_ocorrencia.origem is distinct from 'whatsapp'
     or v_ocorrencia.urgencia_atual is distinct from 'urgente' then
    raise exception using
      errcode = '42501',
      message = 'Apenas emergências abertas pelo WhatsApp podem ser complementadas por aqui.';
  end if;

  if v_ocorrencia.status = 'concluido' then
    raise exception using
      errcode = '22023',
      message = 'Ocorrência concluída não pode ser atualizada.';
  end if;

  if v_complemento is not null then
    v_nova_descricao := v_ocorrencia.descricao || ' ' || v_complemento;
    if pg_catalog.char_length(v_nova_descricao) > 800 then
      raise exception using
        errcode = '22023',
        message = 'A descrição completa pode ter no máximo 800 caracteres.';
    end if;
  else
    v_nova_descricao := v_ocorrencia.descricao;
  end if;

  v_novo_local := coalesce(v_local, v_ocorrencia.local);

  update public.ocorrencias
  set descricao = v_nova_descricao,
      local = v_novo_local,
      updated_at = now()
  where id = p_ocorrencia_id;

  return jsonb_build_object(
    'ocorrencia_id', v_ocorrencia.id,
    'numero', v_ocorrencia.numero,
    'local', v_novo_local,
    'descricao', v_nova_descricao,
    'status', v_ocorrencia.status
  );
end;
$$;

revoke execute on function public.bot_atualizar_chamado(text, uuid, text, text)
  from public, anon, authenticated;
grant execute on function public.bot_atualizar_chamado(text, uuid, text, text)
  to service_role;

create function public.bot_consultar_chamados(
  p_celular text,
  p_apenas_abertos boolean default true
)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_morador_id uuid;
begin
  if v_celular is null then
    return '[]'::jsonb;
  end if;

  select p.id into v_morador_id
  from public.profiles p
  where p.celular = v_celular
    and p.role = 'morador'
    and exists (
      select 1
      from public.vinculos v
      where v.usuario_id = p.id
        and v.tipo in ('morador', 'funcionario')
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
    )
  order by p.created_at asc
  limit 1;

  if v_morador_id is null then
    return '[]'::jsonb;
  end if;

  return coalesce((
    select jsonb_agg(
      jsonb_build_object(
        'ocorrencia_id', o.id,
        'numero', o.numero,
        'condominio_id', o.condominio_id,
        'condominio_nome', o.condominio_nome,
        'local', o.local,
        'descricao', o.descricao,
        'status', o.status,
        'created_at', o.created_at
      )
      order by o.created_at desc
    )
    from (
      select oc.id, oc.numero, oc.condominio_id, co.nome as condominio_nome,
             oc.local, oc.descricao, oc.status, oc.created_at
      from public.ocorrencias oc
      join public.condominios co on co.id = oc.condominio_id
      where oc.registrado_por = v_morador_id
        and (not coalesce(p_apenas_abertos, true) or oc.status <> 'concluido')
      order by oc.created_at desc
      limit 20
    ) o
  ), '[]'::jsonb);
end;
$$;

revoke execute on function public.bot_consultar_chamados(text, boolean)
  from public, anon, authenticated;
grant execute on function public.bot_consultar_chamados(text, boolean)
  to service_role;

create function public.bot_registrar_mensagem_conversa(
  p_celular text,
  p_direcao text,
  p_conteudo text,
  p_conversa_id uuid default null,
  p_message_sid text default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_direcao text := pg_catalog.btrim(coalesce(p_direcao, ''));
  v_conteudo text := pg_catalog.btrim(coalesce(p_conteudo, ''));
  v_sid text := nullif(pg_catalog.btrim(coalesce(p_message_sid, '')), '');
  v_conversa_id uuid;
  v_morador_id uuid;
  v_mensagem_id uuid;
begin
  if v_celular is null then
    raise exception using errcode = '22023', message = 'Celular inválido.';
  end if;
  if v_direcao not in ('entrada', 'saida') then
    raise exception using errcode = '22023', message = 'Direção da mensagem inválida.';
  end if;
  if v_conteudo = '' then
    raise exception using errcode = '22023', message = 'Informe o conteúdo da mensagem.';
  end if;
  if pg_catalog.char_length(v_conteudo) > 4000 then
    raise exception using
      errcode = '22023',
      message = 'A mensagem pode ter no máximo 4000 caracteres.';
  end if;

  if p_conversa_id is not null then
    select c.id into v_conversa_id
    from public.conversas_whatsapp c
    where c.id = p_conversa_id
      and c.celular = v_celular;

    if not found then
      raise exception using errcode = '42501', message = 'Conversa inválida para este celular.';
    end if;
  else
    select c.id into v_conversa_id
    from public.conversas_whatsapp c
    where c.celular = v_celular
      and c.status = 'aberta'
      and c.ocorrencia_id is null
    order by c.updated_at desc, c.created_at desc
    limit 1;

    if v_conversa_id is null then
      select p.id into v_morador_id
      from public.profiles p
      where p.celular = v_celular
        and p.role = 'morador'
      order by p.created_at asc
      limit 1;

      insert into public.conversas_whatsapp (celular, morador_id)
      values (v_celular, v_morador_id)
      returning id into v_conversa_id;
    end if;
  end if;

  insert into public.mensagens_whatsapp (conversa_id, direcao, conteudo, message_sid)
  values (v_conversa_id, v_direcao, v_conteudo, v_sid)
  returning id into v_mensagem_id;

  update public.conversas_whatsapp
  set updated_at = now()
  where id = v_conversa_id;

  return jsonb_build_object(
    'conversa_id', v_conversa_id,
    'mensagem_id', v_mensagem_id
  );
end;
$$;

revoke execute on function public.bot_registrar_mensagem_conversa(text, text, text, uuid, text)
  from public, anon, authenticated;
grant execute on function public.bot_registrar_mensagem_conversa(text, text, text, uuid, text)
  to service_role;
