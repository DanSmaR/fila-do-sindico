-- SQUAD1-164: o bot relê a conversa do banco depois de um reinício.
--
-- O histórico da conversa fica na memória do ai-service (SQUAD1-141). Se o serviço reinicia
-- (o Render grátis dorme depois de 15 minutos), o bot esquece o que perguntou. Esta função
-- devolve as mensagens recentes da conversa em andamento de um celular, para o bot montar o
-- histórico de novo.
--
-- Decisões da Riane (09/12):
--   - as 10 últimas mensagens, de até 3 horas atrás (o mesmo prazo da memória);
--   - o rascunho do chamado não volta: o bot monta de novo e pede a confirmação.
--
-- Acesso: só o service_role (o ai-service). Lê apenas a conversa aberta, ainda sem chamado,
-- do próprio celular. As tabelas continuam fechadas para o service_role (SQUAD1-142).

create function public.bot_ler_conversa_recente(p_celular text)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_celular text := private.bot_normalizar_celular(p_celular);
  v_conversa_id uuid;
  v_mensagens jsonb;
begin
  if v_celular is null then
    raise exception using errcode = '22023', message = 'Celular inválido.';
  end if;

  -- A mesma conversa que bot_registrar_mensagem_conversa continuaria: aberta e sem chamado.
  select c.id into v_conversa_id
  from public.conversas_whatsapp c
  where c.celular = v_celular
    and c.status = 'aberta'
    and c.ocorrencia_id is null
    and c.updated_at > pg_catalog.now() - interval '3 hours'
    -- O número pode ter mudado de dono: a conversa de um morador só volta se ele ainda é o
    -- dono do celular (revisão de RLS da SQUAD1-164).
    and (
      c.morador_id is null
      or exists (
        select 1
        from public.profiles p
        where p.id = c.morador_id
          and p.celular = v_celular
      )
    )
  order by c.updated_at desc, c.created_at desc
  limit 1;

  if v_conversa_id is null then
    return jsonb_build_object('conversa_id', null, 'mensagens', '[]'::jsonb);
  end if;

  select coalesce(
    jsonb_agg(
      jsonb_build_object('direcao', m.direcao, 'conteudo', m.conteudo)
      order by m.created_at, m.id
    ),
    '[]'::jsonb
  )
  into v_mensagens
  from (
    select mw.direcao, mw.conteudo, mw.created_at, mw.id
    from public.mensagens_whatsapp mw
    where mw.conversa_id = v_conversa_id
      and mw.created_at > pg_catalog.now() - interval '3 hours'
    order by mw.created_at desc, mw.id desc
    limit 10
  ) m;

  return jsonb_build_object('conversa_id', v_conversa_id, 'mensagens', v_mensagens);
end;
$$;

revoke execute on function public.bot_ler_conversa_recente(text)
  from public, anon, authenticated;
grant execute on function public.bot_ler_conversa_recente(text)
  to service_role;

comment on function public.bot_ler_conversa_recente(text) is
  'Bot do WhatsApp: as 10 últimas mensagens (até 3 horas) da conversa aberta e sem chamado do celular, para refazer o histórico depois de um reinício (SQUAD1-164). Só service_role.';
