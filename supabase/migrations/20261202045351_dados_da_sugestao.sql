-- Dados para o ai-service sugerir um funcionário (SQUAD1-119, história SQUAD1-99).
-- Regras em docs/decisoes/2026-12-02-squad1-119-sugestao-de-funcionario-no-ai-service.md.
--
-- O ai-service (service_role) lê os funcionários só por esta função, que devolve apenas o que a
-- sugestão usa: o código dele não pede o celular nem o token_hash do link. A service_role ainda
-- tem os privilégios padrão do Supabase em funcionarios e delegacoes; esta migração não muda isso.

create function public.dados_da_sugestao(p_ocorrencia_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select pg_catalog.jsonb_build_object(
    'status', o.status,
    'categoria', o.categoria_atual,
    -- Só funcionários ativos do condomínio da ocorrência, com as tarefas abertas de cada um.
    'funcionarios', coalesce((
      select pg_catalog.jsonb_agg(
        pg_catalog.jsonb_build_object(
          'id', f.id,
          'nome', f.nome,
          'funcao', f.funcao,
          'tarefas_abertas', (
            select pg_catalog.count(*)
            from public.delegacoes d
            where d.funcionario_id = f.id and d.situacao = 'ativa'
          )
        )
        order by f.nome, f.id
      )
      from public.funcionarios f
      where f.condominio_id = o.condominio_id and f.ativo
    ), '[]'::jsonb)
  )
  from public.ocorrencias o
  where o.id = p_ocorrencia_id;
$$;

comment on function public.dados_da_sugestao(uuid) is
  'Status, categoria e funcionários ativos do condomínio da ocorrência, com as tarefas abertas. Só o ai-service chama (SQUAD1-119).';

-- Só o ai-service (service_role). O front nunca chama esta função.
revoke execute on function public.dados_da_sugestao(uuid) from public, anon, authenticated;
grant execute on function public.dados_da_sugestao(uuid) to service_role;
