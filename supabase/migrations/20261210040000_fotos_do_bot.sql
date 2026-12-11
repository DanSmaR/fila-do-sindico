-- SQUAD1-162: fotos que o morador manda pelo WhatsApp entram no chamado aberto pelo bot.
--
-- Decisões da Riane (10/12): até 3 fotos por chamado, de até 5 MB cada; só JPEG, PNG ou WebP;
-- só o gestor vê as fotos na tela (o morador já pode ler pelo RLS de anexos, mas a tela dele
-- fica para depois).
--
-- 1. Bucket privado fotos_chamados. Só a service_role (ai-service) grava: não há política de
--    insert, update nem delete para authenticated.
-- 2. Leitura: quem pode ver a linha em public.anexos com aquele storage_path (a subconsulta
--    respeita o RLS de anexos: gestor do condomínio, quem registrou e admin).
-- 3. public.bot_anexar_foto: grava a linha em anexos, só para o chamado que o bot acabou de abrir
--    para aquele celular, com no máximo 3 fotos.

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'fotos_chamados',
  'fotos_chamados',
  false,
  5242880, -- 5 MB
  array['image/jpeg', 'image/png', 'image/webp']
)
on conflict (id) do nothing;

create policy fotos_chamados_ler_autorizado on storage.objects
  for select to authenticated
  using (
    bucket_id = 'fotos_chamados'
    and exists (
      select 1 from public.anexos a
      where a.storage_path = storage.objects.name
    )
  );

create function public.bot_anexar_foto(
  p_celular text,
  p_ocorrencia_id uuid,
  p_storage_path text,
  p_tipo_mime text,
  p_tamanho_bytes bigint
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_anexo_id uuid;
  v_quantidade int;
begin
  if v_celular is null then
    raise exception using errcode = '42501', message = 'Celular inválido.';
  end if;

  -- Só o chamado aberto pelo bot para este celular, na última hora: o bot anexa as fotos logo
  -- depois de abrir, nunca a um chamado antigo nem ao de outra pessoa.
  perform 1
  from public.ocorrencias o
  join public.profiles p on p.id = o.registrado_por
  where o.id = p_ocorrencia_id
    and o.origem = 'whatsapp'
    and p.celular = v_celular
    and p.role = 'morador'
    and o.created_at > now() - interval '1 hour'
  for update of o;
  if not found then
    raise exception using errcode = '42501', message = 'Chamado inválido para este celular.';
  end if;

  if p_tipo_mime is null or p_tipo_mime not in ('image/jpeg', 'image/png', 'image/webp') then
    raise exception using errcode = '22023', message = 'A foto precisa ser JPEG, PNG ou WebP.';
  end if;
  if p_tamanho_bytes is null or p_tamanho_bytes <= 0 or p_tamanho_bytes > 5242880 then
    raise exception using errcode = '22023', message = 'A foto pode ter no máximo 5 MB.';
  end if;
  -- O caminho fica na pasta do chamado: <ocorrencia_id>/<nome>, sem subpastas.
  if p_storage_path is null
    or p_storage_path !~ ('^' || p_ocorrencia_id::text || '/[0-9a-f-]{36}\.(jpg|png|webp)$')
  then
    raise exception using errcode = '22023', message = 'Caminho da foto inválido.';
  end if;

  select count(*) into v_quantidade
  from public.anexos a
  where a.ocorrencia_id = p_ocorrencia_id;
  if v_quantidade >= 3 then
    raise exception using errcode = '22023', message = 'O chamado já tem 3 fotos.';
  end if;

  insert into public.anexos (ocorrencia_id, storage_path, nome_original, tipo_mime, tamanho_bytes)
  values (
    p_ocorrencia_id,
    p_storage_path,
    'foto-' || (v_quantidade + 1)::text || '-whatsapp',
    p_tipo_mime,
    p_tamanho_bytes
  )
  returning id into v_anexo_id;

  return v_anexo_id;
end;
$$;

revoke execute on function public.bot_anexar_foto(text, uuid, text, text, bigint)
  from public, anon, authenticated;
grant execute on function public.bot_anexar_foto(text, uuid, text, text, bigint)
  to service_role;
