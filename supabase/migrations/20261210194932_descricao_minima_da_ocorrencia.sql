-- Descrição com pelo menos 20 caracteres no app do morador (SQUAD1-171, decisão da Riane em
-- 10/12). Vale só para registrar_ocorrencia: o gestor (registrar_ocorrencia_gestor) e o bot do
-- WhatsApp seguem como estavam, e as ocorrências antigas curtas não mudam (sem check na tabela).
-- Mesma função de 20261118180436_registrar_ocorrencia.sql, com a checagem do mínimo. A
-- assinatura não muda, então create or replace mantém as permissões.

create or replace function public.registrar_ocorrencia(
  p_descricao text,
  p_local text default null,
  p_condominio_id uuid default null
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_descricao text := pg_catalog.btrim(coalesce(p_descricao, ''));
  v_local text := nullif(pg_catalog.btrim(coalesce(p_local, '')), '');
  v_condominios uuid[];
  v_condominio_id uuid;
  v_id uuid;
begin
  if v_uid is null then
    raise exception using errcode = '42501', message = 'Entre na sua conta para registrar uma ocorrência.';
  end if;
  -- Funcionário se cadastra como morador (role morador); gestor e admin não registram por aqui.
  if not exists (select 1 from public.profiles p where p.id = v_uid and p.role = 'morador') then
    raise exception using errcode = '42501', message = 'Apenas moradores registram ocorrências.';
  end if;
  if v_descricao = '' then
    raise exception using errcode = '22023', message = 'Descreva o problema.';
  end if;
  -- Conta os caracteres sem os espaços das pontas, como o formulário.
  if pg_catalog.char_length(v_descricao) < 20 then
    raise exception using errcode = '22023',
      message = 'Descreva o problema com pelo menos 20 caracteres.';
  end if;
  if pg_catalog.char_length(v_descricao) > 800 then
    raise exception using errcode = '22023', message = 'A descrição pode ter no máximo 800 caracteres.';
  end if;

  -- Condomínios em que a pessoa é morador (ou funcionário) com vínculo ativo e vigente.
  select coalesce(array_agg(distinct v.condominio_id), '{}') into v_condominios
  from public.vinculos v
  where v.usuario_id = v_uid
    and v.tipo in ('morador', 'funcionario')
    and v.status = 'ativo'
    and v.inicio_vigencia <= current_date
    and (v.fim_vigencia is null or v.fim_vigencia >= current_date);

  if pg_catalog.cardinality(v_condominios) = 0 then
    raise exception using errcode = '42501',
      message = 'Você precisa ter o cadastro aprovado em um condomínio para registrar ocorrências.';
  end if;

  if p_condominio_id is not null then
    if not (p_condominio_id = any (v_condominios)) then
      raise exception using errcode = '42501', message = 'Você não tem vínculo ativo com este condomínio.';
    end if;
    v_condominio_id := p_condominio_id;
  elsif pg_catalog.cardinality(v_condominios) = 1 then
    v_condominio_id := v_condominios[1];
  else
    raise exception using errcode = '22023', message = 'Escolha o condomínio da ocorrência.';
  end if;

  insert into public.ocorrencias (condominio_id, registrado_por, local, descricao)
  values (v_condominio_id, v_uid, v_local, v_descricao)
  returning id into v_id;

  return v_id;
end;
$$;

comment on function public.registrar_ocorrencia(text, text, uuid) is
  'Morador (ou funcionário) com vínculo ativo registra uma ocorrência em nome próprio, com descrição de 20 a 800 caracteres. Status inicial novo; campos da IA vazios.';
