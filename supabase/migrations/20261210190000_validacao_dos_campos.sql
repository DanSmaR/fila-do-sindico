-- Regras dos campos de texto dos formulários também no banco (SQUAD1-172), para quem chama a API
-- direto com a anon key, pulando o front. As mesmas regras estão em web/src/lib/validacao.ts.
--
-- - Nome de pessoa (profiles e funcionarios): letras (com acento), separadas por um espaço,
--   apóstrofo ou hífen, de 2 a 100 caracteres.
-- - Nome do condomínio: de 2 a 120. CNPJ com letras e números (regra da Receita desde julho de
--   2026): 12 caracteres de 0-9 ou A-Z e 2 dígitos verificadores certos.
-- - Unidade e bloco: até 20. Local da ocorrência: até 200. Motivo de recusa e de encerramento: até 800.
-- - Nos campos curtos, espaços nas pontas saem e os repetidos viram um, antes de gravar.
--
-- Quem confere é um gatilho, e só o campo que está sendo escrito ou alterado (decisão da Riane,
-- 10/12). Uma linha antiga fora da regra continua podendo ser aprovada, desativada ou mudar de
-- status; os dados que já existem não são conferidos nem apagados. Na aprovação de um pedido
-- antigo, o condomínio e a unidade são copiados do pedido como estavam (ver o fim do arquivo).
-- A descrição da ocorrência já tem limite de 800, inclusive com o complemento do bot (SQUAD1-27 e
-- SQUAD1-142), e o funcionário já tinha nome de até 120 e função de até 60 (SQUAD1-31).

create function private.nome_de_pessoa_valido(p_nome text)
returns boolean
language sql
immutable
set search_path = ''
as $$
  select p_nome is not null
    and pg_catalog.char_length(p_nome) between 2 and 100
    and p_nome ~ '^[[:alpha:]]+([ ''’-][[:alpha:]]+)*$';
$$;

comment on function private.nome_de_pessoa_valido(text) is
  'Nome de pessoa: letras, separadas por um espaço, apóstrofo ou hífen, de 2 a 100 caracteres (SQUAD1-172).';

create function private.cnpj_valido(p_cnpj text)
returns boolean
language plpgsql
immutable
set search_path = ''
as $$
declare
  v_soma integer;
  v_resto integer;
  v_primeiro integer;
  v_segundo integer;
  v_pesos_1 constant integer[] := array[5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  v_pesos_2 constant integer[] := array[6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
begin
  if p_cnpj is null or p_cnpj !~ '^[0-9A-Z]{12}[0-9]{2}$' or p_cnpj ~ '^(.)\1{13}$' then
    return false;
  end if;

  v_soma := 0;
  for i in 1..12 loop
    v_soma := v_soma + v_pesos_1[i] * (pg_catalog.ascii(pg_catalog.substr(p_cnpj, i, 1)) - 48);
  end loop;
  v_resto := v_soma % 11;
  v_primeiro := case when v_resto < 2 then 0 else 11 - v_resto end;

  v_soma := 0;
  for i in 1..13 loop
    v_soma := v_soma + v_pesos_2[i] * (pg_catalog.ascii(pg_catalog.substr(p_cnpj, i, 1)) - 48);
  end loop;
  v_resto := v_soma % 11;
  v_segundo := case when v_resto < 2 then 0 else 11 - v_resto end;

  return pg_catalog.substr(p_cnpj, 13, 2) = v_primeiro::text || v_segundo::text;
end;
$$;

comment on function private.cnpj_valido(text) is
  'CNPJ com 12 caracteres 0-9 ou A-Z e 2 dígitos verificadores certos; cada caractere vale o código ASCII menos 48, como no cálculo da Receita (SQUAD1-172).';

-- O formato antigo da tabela só aceitava 14 números.
alter table public.condominios
  drop constraint condominios_cnpj_formato,
  add constraint condominios_cnpj_formato
  check (cnpj is null or cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$');

alter table public.solicitacoes_condominio
  drop constraint solicitacoes_condominio_cnpj_formato,
  add constraint solicitacoes_condominio_cnpj_formato
  check (cnpj is null or cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$');

-- Gatilho: cada argumento é 'coluna:regra[:mínimo:máximo]'. Só confere a coluna quando ela é
-- escrita (insert) ou muda (update). Regras:
--   pessoa  -> junta os espaços e exige private.nome_de_pessoa_valido
--   curto   -> junta os espaços e exige o tamanho entre mínimo e máximo
--   longo   -> só o tamanho máximo (mantém as quebras de linha)
--   cnpj    -> exige private.cnpj_valido
--
-- Roda com a permissão do dono (security definer): quem escreve não tem acesso ao schema private.
-- Na aprovação de um pedido, a função de aprovação liga 'fila.copiando_pedido' na transação e o
-- insert em condominios e imoveis é aceito como está no pedido, mas só se existir mesmo um pedido
-- pendente com esses dados. A API (PostgREST) não consegue ligar essa configuração.
create function private.conferir_campos_texto()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_novo jsonb := pg_catalog.to_jsonb(new);
  v_antigo jsonb;
  v_argumento text;
  v_coluna text;
  v_regra text;
  v_minimo integer;
  v_maximo integer;
  v_valor text;
begin
  if tg_op = 'INSERT'
    and pg_catalog.current_setting('fila.copiando_pedido', true) = 'on'
    and (
      (tg_table_name = 'condominios' and exists (
        select 1 from public.solicitacoes_condominio s
        where s.status = 'pendente'
          and s.solicitante_id = (v_novo ->> 'criado_por')::uuid
          and s.nome_condominio is not distinct from (v_novo ->> 'nome')
          and s.cnpj is not distinct from (v_novo ->> 'cnpj')))
      or (tg_table_name = 'imoveis' and exists (
        select 1 from public.solicitacoes_vinculo s
        where s.status = 'pendente'
          and s.condominio_id = (v_novo ->> 'condominio_id')::uuid
          and s.bloco_solicitado is not distinct from (v_novo ->> 'bloco')
          and pg_catalog.btrim(s.unidade_solicitada) = (v_novo ->> 'unidade')))
    ) then
    return new;
  end if;
  if tg_op = 'UPDATE' then
    v_antigo := pg_catalog.to_jsonb(old);
  end if;

  foreach v_argumento in array tg_argv loop
    v_coluna := pg_catalog.split_part(v_argumento, ':', 1);
    v_regra := pg_catalog.split_part(v_argumento, ':', 2);
    v_minimo := nullif(pg_catalog.split_part(v_argumento, ':', 3), '')::integer;
    v_maximo := nullif(pg_catalog.split_part(v_argumento, ':', 4), '')::integer;

    if tg_op = 'UPDATE' and (v_novo -> v_coluna) is not distinct from (v_antigo -> v_coluna) then
      continue;
    end if;
    v_valor := v_novo ->> v_coluna;
    if v_valor is null then
      continue;
    end if;

    if v_regra in ('pessoa', 'curto') then
      v_valor := pg_catalog.btrim(pg_catalog.regexp_replace(v_valor, '\s+', ' ', 'g'));
      v_novo := pg_catalog.jsonb_set(v_novo, array[v_coluna], pg_catalog.to_jsonb(v_valor));
    end if;

    if v_regra = 'pessoa' and not private.nome_de_pessoa_valido(v_valor) then
      raise exception using
        errcode = '23514',
        message = 'O nome só pode ter letras, espaço, apóstrofo e hífen, de 2 a 100 caracteres.';
    elsif v_regra = 'cnpj' and not private.cnpj_valido(v_valor) then
      raise exception using errcode = '23514', message = 'CNPJ inválido. Confira as letras e os números.';
    elsif v_regra in ('curto', 'longo')
      and pg_catalog.char_length(v_valor) not between coalesce(v_minimo, 0) and v_maximo then
      raise exception using
        errcode = '23514',
        message = pg_catalog.format(
          'O campo %s precisa ter de %s a %s caracteres.',
          v_coluna, coalesce(v_minimo, 0), v_maximo
        );
    end if;
  end loop;

  return pg_catalog.jsonb_populate_record(new, v_novo);
end;
$$;

comment on function private.conferir_campos_texto() is
  'Gatilho: confere e limpa os campos de texto que foram escritos ou alterados (SQUAD1-172).';

revoke all on function private.conferir_campos_texto() from public, anon, authenticated;

create trigger profiles_conferir_campos
  before insert or update of nome on public.profiles
  for each row execute function private.conferir_campos_texto('nome:pessoa');

create trigger funcionarios_conferir_campos
  before insert or update of nome, funcao on public.funcionarios
  for each row execute function private.conferir_campos_texto('nome:pessoa', 'funcao:curto:1:60');

create trigger condominios_conferir_campos
  before insert or update of nome, cnpj on public.condominios
  for each row execute function private.conferir_campos_texto('nome:curto:2:120', 'cnpj:cnpj');

create trigger solicitacoes_condominio_conferir_campos
  before insert or update of nome_condominio, cnpj, motivo_recusa on public.solicitacoes_condominio
  for each row execute function private.conferir_campos_texto(
    'nome_condominio:curto:2:120', 'cnpj:cnpj', 'motivo_recusa:longo:0:800'
  );

create trigger imoveis_conferir_campos
  before insert or update of bloco, unidade on public.imoveis
  for each row execute function private.conferir_campos_texto('bloco:curto:0:20', 'unidade:curto:1:20');

create trigger solicitacoes_vinculo_conferir_campos
  before insert or update of bloco_solicitado, unidade_solicitada, motivo_recusa
  on public.solicitacoes_vinculo
  for each row execute function private.conferir_campos_texto(
    'bloco_solicitado:curto:0:20', 'unidade_solicitada:curto:0:20', 'motivo_recusa:longo:0:800'
  );

create trigger vinculos_conferir_campos
  before insert or update of motivo_encerramento on public.vinculos
  for each row execute function private.conferir_campos_texto('motivo_encerramento:longo:0:800');

create trigger ocorrencias_conferir_campos
  before insert or update of local on public.ocorrencias
  for each row execute function private.conferir_campos_texto('local:curto:0:200');

-- CNPJ com letras e números no cadastro do condomínio pelo gestor. Igual à versão anterior
-- (modelo_de_dados), menos a limpeza do CNPJ e a mensagem de tamanho.
create or replace function public.cadastrar_condominio(p_nome text, p_cnpj text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_nome text := nullif(pg_catalog.btrim(coalesce(p_nome, '')), '');
  v_cnpj text := pg_catalog.upper(pg_catalog.regexp_replace(coalesce(p_cnpj, ''), '[^0-9A-Za-z]', '', 'g'));
  v_condominio_id uuid;
begin
  if not exists (select 1 from public.profiles p where p.id = v_uid and p.role = 'gestor') then
    raise exception using errcode = '42501', message = 'Apenas gestores podem cadastrar condomínios.';
  end if;
  if v_nome is null then
    raise exception using errcode = '22023', message = 'Informe o nome do condomínio.';
  end if;
  if pg_catalog.length(v_cnpj) <> 14 then
    raise exception using errcode = '22023', message = 'Informe um CNPJ com 14 caracteres.';
  end if;
  if exists (select 1 from public.condominios c where c.cnpj = v_cnpj) then
    raise exception using errcode = '23505', message = 'Já existe um condomínio cadastrado com este CNPJ.';
  end if;

  insert into public.condominios (nome, cnpj, criado_por)
  values (v_nome, v_cnpj, v_uid)
  returning id into v_condominio_id;

  insert into public.vinculos (usuario_id, condominio_id, tipo, status, aprovado_por, aprovado_em)
  values (v_uid, v_condominio_id, 'gestor', 'ativo', v_uid, now());

  return v_condominio_id;
end;
$$;

-- Aprovações: iguais às versões anteriores (modelo_de_dados e celular_gestor_e_morador), mais a
-- cópia do pedido como está (decisão da Riane, 10/12).
create or replace function public.aprovar_solicitacao_condominio(p_solicitacao_id uuid)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_sol public.solicitacoes_condominio%rowtype;
  v_condominio_id uuid;
  v_vinculo_id uuid;
begin
  if not public.eh_admin_plataforma() then
    raise exception using errcode = '42501', message = 'Apenas administradores podem aprovar condomínios.';
  end if;

  select * into v_sol from public.solicitacoes_condominio where id = p_solicitacao_id for update;

  if not found then
    raise exception using errcode = 'P0002', message = 'Solicitação não encontrada.';
  end if;
  if v_sol.status <> 'pendente' then
    raise exception using errcode = '22023', message = 'A solicitação já foi analisada.';
  end if;
  if v_sol.solicitante_id = v_uid then
    raise exception using errcode = '42501', message = 'Não é permitido aprovar a própria solicitação.';
  end if;

  -- SQUAD1-172: o pedido antigo é copiado como está, mesmo fora das regras novas.
  perform pg_catalog.set_config('fila.copiando_pedido', 'on', true);
  insert into public.condominios (nome, cnpj, criado_por)
  values (v_sol.nome_condominio, v_sol.cnpj, v_sol.solicitante_id)
  returning id into v_condominio_id;
  perform pg_catalog.set_config('fila.copiando_pedido', 'off', true);

  insert into public.vinculos (usuario_id, condominio_id, tipo, status, aprovado_por, aprovado_em)
  values (v_sol.solicitante_id, v_condominio_id, 'gestor', 'ativo', v_uid, now())
  returning id into v_vinculo_id;

  update public.solicitacoes_condominio
  set status = 'aprovada',
      analisado_por = v_uid,
      analisado_em = now(),
      condominio_criado_id = v_condominio_id,
      vinculo_gestor_id = v_vinculo_id
  where id = p_solicitacao_id;

  return v_condominio_id;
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
      -- SQUAD1-172: a unidade do pedido antigo é copiada como está, mesmo fora das regras novas,
      -- para a busca logo abaixo achar o imóvel com o mesmo texto.
      perform pg_catalog.set_config('fila.copiando_pedido', 'on', true);
      insert into public.imoveis (condominio_id, bloco, unidade)
      values (v_sol.condominio_id, v_sol.bloco_solicitado, pg_catalog.btrim(v_sol.unidade_solicitada))
      on conflict (condominio_id, bloco, unidade) do nothing
      returning id into v_imovel_id;
      perform pg_catalog.set_config('fila.copiando_pedido', 'off', true);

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
