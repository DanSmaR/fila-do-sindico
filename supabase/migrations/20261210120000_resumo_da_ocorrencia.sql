-- Resumo da ocorrência (S4.3, SQUAD1-169), regras 1 a 7.
-- Decisões da Riane em docs/decisoes/2026-12-10-squad1-169-resumo-da-ocorrencia.md:
--   - o resumo vem de uma chamada à Gemini separada da do título, feita pelo ai-service;
--   - só o gestor do condomínio lê (num grupo, o resumo junta o que os vizinhos contaram);
--   - o banco avisa o ai-service para refazer quando o bot complementa o chamado ou a síndica
--     agrupa ou tira um relato do grupo.

-- ---------------------------------------------------------------------------
-- 1. Tabela do resumo (uma linha por ocorrência)
-- ---------------------------------------------------------------------------
create table public.resumos_ocorrencia (
  ocorrencia_id uuid primary key,
  condominio_id uuid not null,
  texto text not null
    constraint resumos_ocorrencia_texto_valido
    check (pg_catalog.btrim(texto) <> '' and pg_catalog.char_length(texto) <= 500),
  modelo_versao text not null,
  gerado_em timestamptz not null default now(),
  constraint resumos_ocorrencia_ocorrencia_fk
    foreign key (ocorrencia_id, condominio_id)
    references public.ocorrencias (id, condominio_id) on delete cascade
);

alter table public.resumos_ocorrencia enable row level security;

create index resumos_ocorrencia_condominio_id_idx on public.resumos_ocorrencia (condominio_id);

comment on table public.resumos_ocorrencia is
  'Resumo da ocorrência escrito pela IA (SQUAD1-169). Só o gestor do condomínio lê; só o ai-service escreve.';

-- O front só lê. O ai-service grava pela chave de serviço (upsert).
revoke all on table public.resumos_ocorrencia from anon, authenticated, service_role;
grant select on table public.resumos_ocorrencia to authenticated;
grant select, insert, update on table public.resumos_ocorrencia to service_role;

-- Só o gestor ativo do condomínio. O morador não lê: num grupo, o resumo da principal junta o
-- que os outros moradores relataram.
create policy resumos_ocorrencia_gestor_le
  on public.resumos_ocorrencia for select
  to authenticated
  using ((select public.eh_gestor_aprovado(condominio_id)));

-- ---------------------------------------------------------------------------
-- 2. O que o ai-service lê para escrever o resumo (só ele chama)
-- ---------------------------------------------------------------------------
-- Um relato que está num grupo vira a principal do grupo (regra 5). Devolve, da principal e de
-- cada relato do grupo: local, descrição, quando chegou e a conversa do WhatsApp. Nada de nome,
-- celular, prioridade nem origem (regra 3). Nulo se a ocorrência não existe.
create function public.dados_do_resumo(p_ocorrencia_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  with alvo as (
    select coalesce(
      (select g.principal_id from public.ocorrencias_agrupadas g
       where g.ocorrencia_id = p_ocorrencia_id),
      p_ocorrencia_id
    ) as id
  ),
  membros as (
    select o.id, o.local, o.descricao, o.created_at, (o.id = a.id) as principal
    from alvo a
    join public.ocorrencias o
      on o.id = a.id
      or o.id in (select g.ocorrencia_id from public.ocorrencias_agrupadas g
                  where g.principal_id = a.id)
  )
  select pg_catalog.jsonb_build_object(
    'ocorrencia_id', p.id,
    'condominio_id', p.condominio_id,
    'relatos', (
      select pg_catalog.jsonb_agg(
        pg_catalog.jsonb_build_object(
          'local', m.local,
          'descricao', m.descricao,
          'criado_em', m.created_at,
          'conversa', (
            -- As últimas 40 mensagens das conversas ligadas ao relato, na ordem.
            select coalesce(pg_catalog.jsonb_agg(
              pg_catalog.jsonb_build_object('direcao', u.direcao, 'conteudo', u.conteudo)
              order by u.created_at, u.id
            ), '[]'::jsonb)
            from (
              select mw.direcao, mw.conteudo, mw.created_at, mw.id
              from public.conversas_whatsapp c
              join public.mensagens_whatsapp mw on mw.conversa_id = c.id
              where c.ocorrencia_id = m.id
              order by mw.created_at desc, mw.id desc
              limit 40
            ) u
          )
        )
        order by m.principal desc, m.created_at
      )
      from membros m
    )
  )
  from alvo a
  join public.ocorrencias p on p.id = a.id;
$$;

comment on function public.dados_do_resumo(uuid) is
  'Relatos e conversas da ocorrência (ou do grupo dela) para o resumo. Só o ai-service chama (SQUAD1-169).';

revoke execute on function public.dados_do_resumo(uuid) from public, anon, authenticated;
grant execute on function public.dados_do_resumo(uuid) to service_role;

-- ---------------------------------------------------------------------------
-- 3. Aviso ao ai-service para refazer o resumo
-- ---------------------------------------------------------------------------
-- Mesmo Vault e mesmo cuidado de private.avisar_ai_service (20261124035604_classificacao_ia.sql):
-- nada aqui pode desfazer a mudança. Só o id vai no corpo; o texto o ai-service lê pela
-- dados_do_resumo.
--
-- No máximo um aviso por minuto por ocorrência (revisão de segurança, 10/12): sem isso, juntar e
-- tirar relatos em loop gastaria a cota da Gemini, e o limite do ai-service zera quando ele
-- reinicia. O ai-service também tem um teto por hora.
create table private.avisos_resumo (
  ocorrencia_id uuid primary key references public.ocorrencias (id) on delete cascade,
  ultimo_aviso timestamptz not null
);
revoke all on private.avisos_resumo from public, anon, authenticated;

create function private.avisar_resumo(p_ocorrencia_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_url text;
  v_segredo text;
begin
  begin
    insert into private.avisos_resumo as a (ocorrencia_id, ultimo_aviso)
    values (p_ocorrencia_id, now())
    on conflict (ocorrencia_id) do update set ultimo_aviso = excluded.ultimo_aviso
      where a.ultimo_aviso < now() - interval '1 minute';
    if not found then
      return;
    end if;

    select decrypted_secret into v_url
    from vault.decrypted_secrets where name = 'ai_service_url';
    select decrypted_secret into v_segredo
    from vault.decrypted_secrets where name = 'ai_webhook_secret';

    if nullif(btrim(v_url), '') is null or nullif(btrim(v_segredo), '') is null then
      raise log 'avisar_resumo: ai_service_url ou ai_webhook_secret ausente no Vault';
      return;
    end if;

    perform net.http_post(
      url := rtrim(btrim(v_url), '/') || '/resumo',
      body := jsonb_build_object('id', p_ocorrencia_id),
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'X-Webhook-Secret', v_segredo
      ),
      timeout_milliseconds := 90000
    );
  exception when others then
    raise log 'avisar_resumo: falha ao avisar o ai-service: %', sqlerrm;
  end;
end;
$$;

revoke execute on function private.avisar_resumo(uuid) from public, anon, authenticated;

-- Regra 4: o bot acrescentou informação (bot_atualizar_chamado muda descrição ou local).
create function private.resumo_ao_mudar_relato()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform private.avisar_resumo(new.id);
  return null;
end;
$$;

revoke execute on function private.resumo_ao_mudar_relato() from public, anon, authenticated;

create trigger resumo_ao_mudar_relato
  after update of descricao, local on public.ocorrencias
  for each row
  when (old.descricao is distinct from new.descricao or old.local is distinct from new.local)
  execute function private.resumo_ao_mudar_relato();

-- Regra 5: a síndica juntou ou tirou relatos. juntar_ocorrencias e tirar_do_grupo gravam um
-- evento por relato; um aviso por principal mudada, e o relato tirado ganha o próprio resumo.
-- Quem virou relato perde o resumo próprio, que falava só dele (revisão de segurança, 10/12). A
-- principal mantém o resumo anterior até o novo chegar (regra 5).
create function private.resumo_ao_mudar_grupo()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
begin
  delete from public.resumos_ocorrencia r
  where r.ocorrencia_id in (select e.ocorrencia_id from novos e where e.acao = 'juntou');

  for v_id in
    select e.principal_id from novos e
    union
    select e.ocorrencia_id from novos e where e.acao = 'tirou'
  loop
    perform private.avisar_resumo(v_id);
  end loop;
  return null;
end;
$$;

revoke execute on function private.resumo_ao_mudar_grupo() from public, anon, authenticated;

create trigger resumo_ao_mudar_grupo
  after insert on public.eventos_grupo
  referencing new table as novos
  for each statement
  execute function private.resumo_ao_mudar_grupo();
