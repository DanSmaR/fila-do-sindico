-- Embedding da ocorrência ao concluir (SQUAD1-116, história SQUAD1-98).
-- Regras em docs/decisoes/2026-12-02-squad1-116-embeddings.md.
--
-- Ao registrar, o ai-service já é avisado pelo gatilho classificar_ocorrencia e gera o embedding
-- depois da classificação. Esta migração faz o mesmo na conclusão, quando o comentário do
-- funcionário passa a fazer parte do texto, e dá ao ai-service só o texto que ele precisa.
-- Onde o embedding fica guardado e a busca são da SQUAD1-108.

-- ---------------------------------------------------------------------------
-- 1. Texto da ocorrência para o embedding (só o ai-service chama)
-- ---------------------------------------------------------------------------
-- Status, local, descrição e o comentário da última delegação concluída. Nada de quem registrou,
-- do funcionário nem do condomínio. Nulo se a ocorrência não existe.
create function public.dados_do_embedding(p_ocorrencia_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select pg_catalog.jsonb_build_object(
    'status', o.status,
    'local', o.local,
    'descricao', o.descricao,
    'comentario', (
      select d.comentario
      from public.delegacoes d
      where d.ocorrencia_id = o.id and d.situacao = 'concluida'
      order by d.concluida_em desc
      limit 1
    )
  )
  from public.ocorrencias o
  where o.id = p_ocorrencia_id;
$$;

comment on function public.dados_do_embedding(uuid) is
  'Status, local, descrição e comentário de conclusão da ocorrência, para o embedding. Só o ai-service chama (SQUAD1-116).';

revoke execute on function public.dados_do_embedding(uuid) from public, anon, authenticated;
grant execute on function public.dados_do_embedding(uuid) to service_role;

-- ---------------------------------------------------------------------------
-- 2. Gatilho: avisa o ai-service quando a ocorrência é concluída
-- ---------------------------------------------------------------------------
-- Mesmo Vault e mesmo cuidado de private.avisar_ai_service (20261124035604_classificacao_ia.sql):
-- nada aqui pode desfazer a conclusão. Se o aviso se perder, o "classificar pendentes" gera o
-- embedding depois.
--
-- No máximo um aviso a cada 10 minutos por ocorrência. Sem isso, concluir e reabrir em loop
-- gastaria a cota da Gemini, que é a mesma da classificação (revisor-rls).
create table private.embedding_conclusao_controle (
  ocorrencia_id uuid primary key references public.ocorrencias (id) on delete cascade,
  ultimo_aviso timestamptz not null
);
revoke all on private.embedding_conclusao_controle from public, anon, authenticated;

create function private.avisar_ai_service_conclusao()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_url text;
  v_segredo text;
begin
  begin
    insert into private.embedding_conclusao_controle as c (ocorrencia_id, ultimo_aviso)
    values (new.id, now())
    on conflict (ocorrencia_id) do update set ultimo_aviso = excluded.ultimo_aviso
      where c.ultimo_aviso < now() - interval '10 minutes';
    if not found then
      return null;
    end if;

    select decrypted_secret into v_url
    from vault.decrypted_secrets where name = 'ai_service_url';
    select decrypted_secret into v_segredo
    from vault.decrypted_secrets where name = 'ai_webhook_secret';

    if nullif(btrim(v_url), '') is null or nullif(btrim(v_segredo), '') is null then
      raise log 'avisar_ai_service_conclusao: ai_service_url ou ai_webhook_secret ausente no Vault';
      return null;
    end if;

    -- Só o id: o texto o ai-service lê pela dados_do_embedding.
    perform net.http_post(
      url := rtrim(btrim(v_url), '/') || '/embedding',
      body := jsonb_build_object('id', new.id),
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'X-Webhook-Secret', v_segredo
      ),
      timeout_milliseconds := 90000
    );
  exception when others then
    raise log 'avisar_ai_service_conclusao: falha ao avisar o ai-service: %', sqlerrm;
  end;

  return null;
end;
$$;

comment on function private.avisar_ai_service_conclusao() is
  'Gatilho que avisa o ai-service para gerar o embedding com o comentário de conclusão (SQUAD1-116).';

revoke execute on function private.avisar_ai_service_conclusao() from public, anon, authenticated;

create trigger embedding_ao_concluir
  after update of status on public.ocorrencias
  for each row
  when (old.status is distinct from new.status and new.status = 'concluido')
  execute function private.avisar_ai_service_conclusao();

-- ---------------------------------------------------------------------------
-- 3. "Classificar pendentes" também chama quando falta embedding
-- ---------------------------------------------------------------------------
-- Mesma função de 20261125161720_classificar_pendentes.sql. Antes, só chamava o ai-service se
-- houvesse ocorrência sem prioridade; os casos da demo e um aviso de conclusão perdido já têm
-- prioridade e ficariam sem embedding (revisor-rls). A lista de quem não tem embedding é da
-- SQUAD1-108: até ela entrar, a checagem é pulada e nada muda.
create or replace function public.classificar_pendentes()
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_url text;
  v_segredo text;
  v_falta_embedding boolean := false;
begin
  -- Mesma regra de eh_gestor_aprovado, sem filtrar o condomínio: acompanhe se ela mudar.
  if v_uid is null or not exists (
    select 1
    from public.vinculos v
    where v.usuario_id = v_uid
      and v.tipo = 'gestor'
      and v.status = 'ativo'
      and v.inicio_vigencia <= current_date
      and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
  ) then
    raise exception using errcode = '42501',
      message = 'Apenas o gestor de um condomínio pode pedir a classificação das pendentes.';
  end if;

  -- Também só as de mais de 2 minutos: uma ocorrência recém-criada ainda está sendo classificada
  -- pelo webhook, e chamar agora classificaria a mesma ocorrência duas vezes (revisão de
  -- segurança). A lista vem das mais antigas para as mais novas, então basta olhar a primeira.
  if pg_catalog.to_regprocedure('public.ocorrencias_sem_embedding(integer)') is not null then
    execute $q$
      select exists (
        select 1
        from public.ocorrencias_sem_embedding(1) as falta(ocorrencia_id)
        join public.ocorrencias o on o.id = falta.ocorrencia_id
        where o.created_at < now() - interval '2 minutes'
      )
    $q$
      into v_falta_embedding;
  end if;

  -- Sem pendente, não acorda o ai-service (o Render dorme no plano grátis). As de menos de
  -- 2 minutos ficam de fora: o aviso do gatilho ainda pode estar a caminho (espera até 90 s).
  if not v_falta_embedding and not exists (
    select 1
    from public.ocorrencias o
    where o.urgencia_atual is null
      and o.created_at < now() - interval '2 minutes'
  ) then
    return;
  end if;

  -- Fora do bloco de exceção: um erro lá não pode desfazer a marcação. Chamadas simultâneas
  -- esperam o lock da linha e, na nova checagem, só a primeira passa.
  update private.classificar_pendentes_controle
  set ultimo_pedido = now()
  where id and ultimo_pedido < now() - interval '1 minute';
  if not found then
    return;
  end if;

  -- Falha aqui não pode quebrar o painel: só vai para o log.
  begin
    select decrypted_secret into v_url
    from vault.decrypted_secrets where name = 'ai_service_url';
    select decrypted_secret into v_segredo
    from vault.decrypted_secrets where name = 'ai_webhook_secret';

    if nullif(btrim(v_url), '') is null or nullif(btrim(v_segredo), '') is null then
      raise log 'classificar_pendentes: ai_service_url ou ai_webhook_secret ausente no Vault';
      return;
    end if;

    perform net.http_post(
      url := rtrim(btrim(v_url), '/') || '/classificar-pendentes',
      body := '{}'::jsonb,
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'X-Webhook-Secret', v_segredo
      ),
      -- 90 s, como o gatilho: o Render leva de 13 a 18 s para acordar.
      timeout_milliseconds := 90000
    );
  exception when others then
    raise log 'classificar_pendentes: falha ao chamar o ai-service: %', sqlerrm;
  end;
end;
$$;

comment on function public.classificar_pendentes() is
  'Gestor ativo pede ao ai-service a classificação das ocorrências sem prioridade e os embeddings que faltam (SQUAD1-116). Só chama se houver pendência, no máximo uma vez por minuto. Não devolve dado nenhum.';
