-- Casos parecidos na página da tarefa (SQUAD1-118, história SQUAD1-98).
-- Regras em docs/decisoes/2026-12-02-squad1-118-casos-parecidos-na-tarefa.md.
--
-- A página abre sem login, pelo link do WhatsApp. Por isso a função devolve só o comentário de
-- conclusão de cada caso parecido: nada de link, condomínio, nome ou unidade do morador, relato,
-- funcionário ou data. A busca é a private.casos_parecidos da SQUAD1-108.

-- ---------------------------------------------------------------------------
-- 1. Só comentários escritos com o aviso novo
-- ---------------------------------------------------------------------------
-- Até aqui, a página dizia "Só o síndico vê o comentário" (SQUAD1-72). Quem escreveu com esse
-- aviso não pode ter o texto mostrado a outros funcionários. A coluna marca os comentários
-- escritos com o aviso novo; os antigos ficam falsos e nunca aparecem (decisão da Riane).
alter table public.delegacoes
  add column comentario_compartilhavel boolean not null default false;

comment on column public.delegacoes.comentario_compartilhavel is
  'Comentário escrito com o aviso de que outros funcionários da carteira podem ler (SQUAD1-118). Só a página nova da tarefa marca; os anteriores ficam falsos.';

comment on column public.delegacoes.comentario is
  'Comentário do funcionário ao concluir. O gestor vê inteiro; se comentario_compartilhavel, outros funcionários da carteira do mesmo síndico veem a versão limpa nos casos parecidos (SQUAD1-118).';

-- Quem marca é a página que mostrou o aviso novo, e não um gatilho: uma página antiga ainda
-- aberta, que diz "Só o síndico vê", continua chamando a versão de dois parâmetros, e o
-- comentário fica falso (revisão de segurança). Esta versão conclui pela função de sempre e
-- só depois grava a marcação, na mesma transação.
create function public.concluir_tarefa(p_token text, p_comentario text, p_compartilhavel boolean)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform public.concluir_tarefa(p_token, p_comentario);

  if coalesce(p_compartilhavel, false) then
    update public.delegacoes
    set comentario_compartilhavel = true
    where token_hash = extensions.digest(p_token, 'sha256')
      and situacao = 'concluida'
      and comentario is not null;
  end if;
end;
$$;

comment on function public.concluir_tarefa(text, text, boolean) is
  'Conclui pelo link, como concluir_tarefa(p_token, p_comentario), e grava se o funcionário viu o aviso de que o comentário pode ajudar casos parecidos (SQUAD1-118).';

revoke execute on function public.concluir_tarefa(text, text, boolean) from public;
grant execute on function public.concluir_tarefa(text, text, boolean) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- 2. Limpeza de dados pessoais no comentário
-- ---------------------------------------------------------------------------
-- Melhor esforço, com os padrões do título curto (ai-service/app/titulo.py, SQUAD1-113): e-mail,
-- CPF, telefone e número de apartamento, unidade, casa, sala, loja ou cobertura. Nomes, endereços
-- e unidade sem a palavra antes ("do 302") não são reconhecidos: quem protege é o aviso da tela.
-- As quebras de linha ficam.
create function private.limpar_dados_pessoais(p_texto text)
returns text
language sql
immutable
set search_path = ''
as $$
  select pg_catalog.btrim(pg_catalog.regexp_replace(
    pg_catalog.regexp_replace(
      pg_catalog.regexp_replace(
        pg_catalog.regexp_replace(
          pg_catalog.regexp_replace(
            p_texto,
            '[^\s@]+@[^\s@]+\.[A-Za-z]+', '[removido]', 'g'),
          '\m\d{3}\.?\d{3}\.?\d{3}-?\d{2}\M', '[removido]', 'g'),
        '\+?\(?\d[\d\s()./-]{6,}\d', '[removido]', 'g'),
      '\m(apto|apt|ap|apê|apartamento|unid|unidade|casa|sala|loja|cobertura)[.°º-]?\s*(n\.?\s*[º°o]?\.?\s*)?\d+(-?[a-z])?\M',
      '[removido]', 'gi'),
    '[ \t]+', ' ', 'g'));
$$;

comment on function private.limpar_dados_pessoais(text) is
  'Troca e-mail, CPF, telefone e número de unidade por [removido] (SQUAD1-118). Melhor esforço: não reconhece nomes nem endereços.';

revoke execute on function private.limpar_dados_pessoais(text) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 3. Comentários dos casos parecidos, pelo link da tarefa
-- ---------------------------------------------------------------------------
-- Só para o link que vale (delegação ativa e ocorrência em Delegado), como os dados da
-- ver_tarefa. Link inválido, concluído ou revogado: nenhuma linha. Até 3 comentários, do caso
-- mais parecido para o menos parecido; caso sem comentário compartilhável fica de fora.
--
-- A carteira é a do síndico que enviou a tarefa (delegacoes.criado_por), não a de todos os
-- gestores do condomínio: num condomínio com dois gestores, o funcionário não vê casos dos
-- condomínios que só o outro administra (revisor-rls da SQUAD1-116). Esta função confere de novo
-- a carteira, o status e o vínculo, sem depender só da busca da SQUAD1-108.
--
-- plpgsql: a busca só é resolvida na hora da chamada, então esta migração não depende da ordem
-- em que a SQUAD1-108 entrar. Antes dela, ou se a busca falhar, a função devolve vazio, sem
-- mostrar ao visitante o erro interno.
create function public.casos_parecidos_da_tarefa(p_token text)
returns table (comentario text)
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_ocorrencia_id uuid;
  v_condominio_id uuid;
  v_sindico uuid;
begin
  if p_token is null
     or pg_catalog.char_length(p_token) <> 43
     or pg_catalog.octet_length(p_token) <> 43
     or p_token !~ '^[A-Za-z0-9_-]{43}$' then
    return;
  end if;

  select d.ocorrencia_id, d.condominio_id, d.criado_por
    into v_ocorrencia_id, v_condominio_id, v_sindico
  from public.delegacoes d
  join public.ocorrencias o on o.id = d.ocorrencia_id and o.condominio_id = d.condominio_id
  where d.token_hash = extensions.digest(p_token, 'sha256')
    and d.situacao = 'ativa'
    and o.status = 'delegado';
  if v_ocorrencia_id is null then
    return;
  end if;

  if pg_catalog.to_regprocedure('private.casos_parecidos(uuid, uuid)') is null then
    return;
  end if;

  begin
    return query
    with carteira as (
      select v.condominio_id
      from public.vinculos v
      where v.usuario_id = v_sindico
        and v.tipo = 'gestor'
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
    )
    select limpo.texto
    from private.casos_parecidos(v_ocorrencia_id, v_sindico) caso
    join public.ocorrencias oc on oc.id = caso.ocorrencia_id and oc.status = 'concluido'
    cross join lateral (
      select private.limpar_dados_pessoais(d.comentario) as texto
      from public.delegacoes d
      where d.ocorrencia_id = caso.ocorrencia_id
        and d.situacao = 'concluida'
        and d.comentario_compartilhavel
      order by d.concluida_em desc
      limit 1
    ) limpo
    where caso.ocorrencia_id <> v_ocorrencia_id
      -- Quem enviou a tarefa ainda é gestor do condomínio dela e do caso.
      and v_condominio_id in (select condominio_id from carteira)
      and oc.condominio_id in (select condominio_id from carteira)
      -- Sem texto útil depois da limpeza, o caso fica de fora.
      and pg_catalog.btrim(pg_catalog.replace(limpo.texto, '[removido]', ''), E' \t\n\r.,;:-') <> ''
    order by caso.semelhanca desc
    limit 3;
  exception when others then
    raise log 'casos_parecidos_da_tarefa: busca falhou: %', sqlerrm;
    return;
  end;
end;
$$;

comment on function public.casos_parecidos_da_tarefa(text) is
  'Pelo link ativo da tarefa, até 3 comentários de conclusão compartilháveis de casos parecidos da carteira de quem enviou a tarefa, sem dados pessoais reconhecíveis (SQUAD1-118).';

revoke execute on function public.casos_parecidos_da_tarefa(text) from public;
grant execute on function public.casos_parecidos_da_tarefa(text) to anon, authenticated;
