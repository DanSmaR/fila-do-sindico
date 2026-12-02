-- Celular obrigatório no cadastro de gestor e morador (SQUAD1-104).
--
-- Regras aplicadas:
--   - profiles.celular guarda apenas dígitos no formato canônico WhatsApp: 55 + DDD + 9 + 8 dígitos.
--   - A coluna é anulável apenas para preservar contas legadas criadas antes desta migração em stage/prod;
--     todo novo cadastro de gestor ou morador passa por handle_new_user(), que exige e normaliza o celular.
--   - A normalização aceita formatos com ou sem +55, máscara comum e números antigos sem o 9º dígito,
--     preservando DDD 55 (ex.: 55999998888 e 5588887777).
--   - O mesmo celular não pode pertencer a dois moradores ativos (ou pedidos pendentes) do mesmo condomínio.

create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 1. Coluna celular em public.profiles
-- ---------------------------------------------------------------------------

alter table public.profiles
  add column celular text
    constraint profiles_celular_valido
    check (celular is null or celular ~ '^55[1-9]{2}9[0-9]{8}$');

comment on column public.profiles.celular is
  'Celular WhatsApp normalizado em 13 dígitos (55 + DDD + 9 + 8 dígitos). Obrigatório em novos cadastros de gestor e morador (handle_new_user); nulo apenas em contas legadas anteriores à SQUAD1-104.';

create index profiles_celular_idx
  on public.profiles (celular)
  where celular is not null;

-- ---------------------------------------------------------------------------
-- 2. Normalização canônica do celular (9º dígito + preservação do DDD 55)
-- ---------------------------------------------------------------------------

create or replace function private.normalizar_celular_whatsapp(p_celular text)
returns text
language plpgsql
immutable
set search_path = ''
as $$
declare
  v_limpo text;
  v_digitos text;
  v_tamanho int;
begin
  v_limpo := nullif(pg_catalog.btrim(coalesce(p_celular, '')), '');
  if v_limpo is null then
    return null;
  end if;

  -- Aceita apenas dígitos, espaços, parênteses, "+", "." e "-". Qualquer outro caractere invalida.
  if v_limpo ~ '[^0-9[:space:]()+.-]' then
    return null;
  end if;

  v_digitos := pg_catalog.regexp_replace(v_limpo, '[^0-9]', '', 'g');
  v_tamanho := pg_catalog.length(v_digitos);

  -- Já completo com código do país (13 dígitos): 55 + DDD + 9 + 8 dígitos.
  if v_tamanho = 13 and v_digitos ~ '^55[1-9]{2}9[0-9]{8}$' then
    return v_digitos;
  end if;

  -- Nacional moderno (11 dígitos): DDD + 9 + 8 dígitos (inclui DDD 55).
  if v_tamanho = 11 and v_digitos ~ '^[1-9]{2}9[0-9]{8}$' then
    return '55' || v_digitos;
  end if;

  -- Legado com código do país sem o 9º dígito (12 dígitos): 55 + DDD + [6-9] + 7 dígitos.
  if v_tamanho = 12 and v_digitos ~ '^55[1-9]{2}[6-9][0-9]{7}$' then
    return pg_catalog.substr(v_digitos, 1, 4) || '9' || pg_catalog.substr(v_digitos, 5);
  end if;

  -- Legado nacional sem 55 e sem o 9º dígito (10 dígitos): DDD + [6-9] + 7 dígitos (inclui DDD 55).
  if v_tamanho = 10 and v_digitos ~ '^[1-9]{2}[6-9][0-9]{7}$' then
    return '55' || pg_catalog.substr(v_digitos, 1, 2) || '9' || pg_catalog.substr(v_digitos, 3);
  end if;

  return null;
end;
$$;

revoke execute on function private.normalizar_celular_whatsapp(text) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 3. Unicidade de celular entre moradores ativos/pendentes do mesmo condomínio
-- ---------------------------------------------------------------------------

create or replace function private.garantir_celular_morador_unico(
  p_condominio_id uuid,
  p_celular text,
  p_usuario_id uuid
)
returns void
language plpgsql
set search_path = ''
as $$
begin
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('celular_morador:' || p_condominio_id::text || ':' || p_celular)
  );

  if exists (
    select 1
    from public.profiles p
    where p.id <> p_usuario_id
      and p.celular = p_celular
      and (
        exists (
          select 1
          from public.vinculos v
          where v.usuario_id = p.id
            and v.condominio_id = p_condominio_id
            and v.tipo = 'morador'
            and v.status = 'ativo'
            and v.inicio_vigencia <= current_date
            and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
        )
        or exists (
          select 1
          from public.solicitacoes_vinculo s
          where s.solicitante_id = p.id
            and s.condominio_id = p_condominio_id
            and s.tipo_solicitado = 'morador'
            and s.status = 'pendente'
        )
      )
  ) then
    raise exception using errcode = '23505',
      message = 'Já existe um morador cadastrado com este celular neste condomínio.';
  end if;
end;
$$;

revoke execute on function private.garantir_celular_morador_unico(uuid, text, uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 4. Atualização do cadastro (handle_new_user) e aprovação (aprovar_solicitacao_vinculo)
-- ---------------------------------------------------------------------------

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_nome text;
  v_tipo_cadastro text;
  v_celular_bruto text;
  v_celular text;
  v_condominio_texto text;
  v_condominio_id uuid;
  v_unidade text;
begin
  v_nome := nullif(pg_catalog.btrim(coalesce(new.raw_user_meta_data ->> 'nome', '')), '');
  v_tipo_cadastro := pg_catalog.lower(pg_catalog.btrim(coalesce(new.raw_user_meta_data ->> 'tipo_cadastro', '')));
  v_celular_bruto := nullif(pg_catalog.btrim(coalesce(new.raw_user_meta_data ->> 'celular', '')), '');

  if v_nome is null then
    raise exception using errcode = '22023', message = 'O campo nome é obrigatório.';
  end if;

  if v_tipo_cadastro not in ('gestor', 'morador') then
    raise exception using errcode = '22023', message = 'tipo_cadastro deve ser gestor ou morador.';
  end if;

  if v_celular_bruto is null then
    raise exception using errcode = '22023', message = 'Informe o celular com DDD.';
  end if;

  v_celular := private.normalizar_celular_whatsapp(v_celular_bruto);
  if v_celular is null then
    raise exception using errcode = '22023',
      message = 'Celular inválido: informe DDD e número de celular válido.';
  end if;

  if v_tipo_cadastro = 'morador' then
    v_condominio_texto := nullif(pg_catalog.btrim(coalesce(new.raw_user_meta_data ->> 'condominio_id', '')), '');
    if v_condominio_texto is null then
      raise exception using errcode = '22023', message = 'condominio_id é obrigatório para cadastro de morador.';
    end if;

    begin
      v_condominio_id := v_condominio_texto::uuid;
    exception
      when invalid_text_representation then
        raise exception using errcode = '22023', message = 'condominio_id deve ser um UUID válido.';
    end;

    v_unidade := nullif(pg_catalog.btrim(coalesce(new.raw_user_meta_data ->> 'unidade', '')), '');
    if v_unidade is null then
      raise exception using errcode = '22023', message = 'unidade é obrigatória para cadastro de morador.';
    end if;

    if not exists (select 1 from public.condominios c where c.id = v_condominio_id) then
      raise exception using errcode = '22023', message = 'O condomínio informado não existe.';
    end if;

    if not public.condominio_aceita_cadastro(v_condominio_id) then
      raise exception using errcode = '22023',
        message = 'O condomínio ainda não possui gestor ativo para analisar a solicitação.';
    end if;

    perform private.garantir_celular_morador_unico(v_condominio_id, v_celular, new.id);
  end if;

  insert into public.profiles (id, role, nome, celular)
  values (new.id, v_tipo_cadastro, v_nome, v_celular);

  if v_tipo_cadastro = 'morador' then
    insert into public.solicitacoes_vinculo (solicitante_id, condominio_id, tipo_solicitado, unidade_solicitada)
    values (new.id, v_condominio_id, 'morador', v_unidade);
  end if;

  return new;
end;
$$;

create or replace function public.aprovar_solicitacao_vinculo(p_solicitacao_id uuid)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_sol public.solicitacoes_vinculo%rowtype;
  v_celular text;
  v_imovel_id uuid;
  v_vinculo_id uuid;
  v_vinculo_novo boolean := false;
begin
  select * into v_sol from public.solicitacoes_vinculo where id = p_solicitacao_id for update;

  if not found then
    raise exception using errcode = 'P0002', message = 'Solicitação não encontrada.';
  end if;
  if not public.eh_gestor_aprovado(v_sol.condominio_id) then
    raise exception using errcode = '42501', message = 'Apenas o gestor do condomínio pode aprovar esta solicitação.';
  end if;
  if v_sol.status <> 'pendente' then
    raise exception using errcode = '22023', message = 'A solicitação já foi analisada.';
  end if;
  if v_sol.solicitante_id = v_uid then
    raise exception using errcode = '42501', message = 'Não é permitido aprovar a própria solicitação.';
  end if;

  if v_sol.tipo_solicitado = 'morador' then
    select p.celular into v_celular
    from public.profiles p
    where p.id = v_sol.solicitante_id;

    if v_celular is not null then
      perform pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('celular_morador:' || v_sol.condominio_id::text || ':' || v_celular)
      );

      if exists (
        select 1
        from public.profiles p
        join public.vinculos v on v.usuario_id = p.id
        where p.id <> v_sol.solicitante_id
          and p.celular = v_celular
          and v.condominio_id = v_sol.condominio_id
          and v.tipo = 'morador'
          and v.status = 'ativo'
          and v.inicio_vigencia <= current_date
          and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
      ) then
        raise exception using errcode = '23505',
          message = 'Já existe um morador ativo com este celular neste condomínio.';
      end if;
    end if;

    v_imovel_id := v_sol.imovel_id;

    if v_imovel_id is null then
      insert into public.imoveis (condominio_id, bloco, unidade)
      values (v_sol.condominio_id, v_sol.bloco_solicitado, pg_catalog.btrim(v_sol.unidade_solicitada))
      on conflict (condominio_id, bloco, unidade) do nothing
      returning id into v_imovel_id;

      if v_imovel_id is null then
        select i.id into v_imovel_id
        from public.imoveis i
        where i.condominio_id = v_sol.condominio_id
          and i.bloco = v_sol.bloco_solicitado
          and i.unidade = pg_catalog.btrim(v_sol.unidade_solicitada);
      end if;
    end if;
  end if;

  select v.id into v_vinculo_id
  from public.vinculos v
  where v.usuario_id = v_sol.solicitante_id
    and v.condominio_id = v_sol.condominio_id
    and v.tipo = v_sol.tipo_solicitado
    and v.status = 'ativo';

  if v_vinculo_id is null then
    insert into public.vinculos (usuario_id, condominio_id, tipo, status, aprovado_por, aprovado_em)
    values (v_sol.solicitante_id, v_sol.condominio_id, v_sol.tipo_solicitado, 'ativo', v_uid, now())
    returning id into v_vinculo_id;
    v_vinculo_novo := true;
  end if;

  if v_imovel_id is not null then
    insert into public.vinculos_imovel (vinculo_id, imovel_id, condominio_id)
    values (v_vinculo_id, v_imovel_id, v_sol.condominio_id)
    on conflict (vinculo_id, imovel_id) do nothing;
  end if;

  -- vinculo_aprovado_id é único: só é preenchido quando esta solicitação criou o vínculo.
  update public.solicitacoes_vinculo
  set status = 'aprovada',
      analisado_por = v_uid,
      analisado_em = now(),
      imovel_id = coalesce(v_imovel_id, imovel_id),
      vinculo_aprovado_id = case when v_vinculo_novo then v_vinculo_id else null end
  where id = p_solicitacao_id;

  return v_vinculo_id;
end;
$$;

-- ---------------------------------------------------------------------------
-- 5. Consulta de disponibilidade de celular para o cadastro de morador
-- ---------------------------------------------------------------------------
-- O Supabase Auth (signUp) mascara exceções vindas de triggers em um erro genérico
-- ("Database error saving new user"). Esta função permite ao front checar duplicidade
-- antes do signUp sem expor nenhum dado pessoal; a trava definitiva continua em
-- handle_new_user() e aprovar_solicitacao_vinculo().

create or replace function public.celular_morador_disponivel(
  p_condominio_id uuid,
  p_celular text
)
returns boolean
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_celular text;
begin
  if p_condominio_id is null or not public.condominio_aceita_cadastro(p_condominio_id) then
    raise exception using errcode = '22023',
      message = 'O condomínio informado não aceita novos cadastros.';
  end if;

  if p_celular is null or pg_catalog.octet_length(p_celular) > 64 then
    raise exception using errcode = '22023',
      message = 'Celular inválido: informe DDD e número de celular válido.';
  end if;

  v_celular := private.normalizar_celular_whatsapp(p_celular);
  if v_celular is null then
    raise exception using errcode = '22023',
      message = 'Celular inválido: informe DDD e número de celular válido.';
  end if;

  return not exists (
    select 1
    from public.profiles p
    where p.celular = v_celular
      and (
        exists (
          select 1
          from public.vinculos v
          where v.usuario_id = p.id
            and v.condominio_id = p_condominio_id
            and v.tipo = 'morador'
            and v.status = 'ativo'
            and v.inicio_vigencia <= current_date
            and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
        )
        or exists (
          select 1
          from public.solicitacoes_vinculo s
          where s.solicitante_id = p.id
            and s.condominio_id = p_condominio_id
            and s.tipo_solicitado = 'morador'
            and s.status = 'pendente'
        )
      )
  );
end;
$$;

comment on function public.celular_morador_disponivel(uuid, text) is
  'Informa se o celular está livre para novo cadastro de morador no condomínio (sem vínculo ativo nem solicitação pendente), retornando apenas boolean.';

-- ---------------------------------------------------------------------------
-- 6. Permissões
-- ---------------------------------------------------------------------------
-- Não conceder update(celular) para authenticated: evita burlar normalização e unicidade direto via API.
-- Leitura para service_role prepara alertas (S3.3) e identificação pelo WhatsApp (Sprint 4).
revoke all on function public.celular_morador_disponivel(uuid, text) from public, anon, authenticated;
grant execute on function public.celular_morador_disponivel(uuid, text) to anon, authenticated;
grant select on public.profiles, public.vinculos to service_role;
