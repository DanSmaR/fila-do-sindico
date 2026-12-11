-- SQUAD1-174: o alerta de urgente passa a mostrar a categoria, o local e, sem título, o tipo de
-- emergência detectado. A descrição vai para o ai-service só para detectar o tipo (gás, fogo,
-- pessoa presa): o texto do morador nunca entra no alerta. Continua só para a service_role.
create or replace function public.dados_do_alerta(p_alerta_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'situacao', a.situacao,
    'ocorrencia_id', o.id,
    'nome_condominio', c.nome,
    'titulo', nullif(btrim(o.titulo_curto), ''),
    'categoria', o.categoria_atual,
    'local', nullif(btrim(o.local), ''),
    'descricao', o.descricao,
    'relatado_por', relator.nome,
    'registrado_em', o.created_at,
    'mensagens_hoje', private.mensagens_alerta_do_dia((statement_timestamp() at time zone 'America/Sao_Paulo')::date),
    'celulares', coalesce((
      select jsonb_agg(distinct p.celular order by p.celular)
      from public.vinculos v
      join public.profiles p on p.id = v.usuario_id
      where v.condominio_id = o.condominio_id
        and v.tipo = 'gestor'
        and v.status = 'ativo'
        and v.inicio_vigencia <= current_date
        and (v.fim_vigencia is null or v.fim_vigencia >= current_date)
        and p.celular is not null
    ), '[]'::jsonb)
  )
  from public.alertas_urgentes a
  join public.ocorrencias o on o.id = a.ocorrencia_id
  join public.condominios c on c.id = o.condominio_id
  left join public.profiles relator
    on relator.id = case when o.origem = 'aplicativo' then o.registrado_por else o.relatado_por end
  where a.id = p_alerta_id;
$$;

revoke execute on function public.dados_do_alerta(uuid) from public, anon, authenticated, service_role;
grant execute on function public.dados_do_alerta(uuid) to service_role;
