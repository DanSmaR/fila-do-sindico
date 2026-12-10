begin;

create extension if not exists pgtap with schema extensions;
select plan(17);

-- SQUAD1-164: bot_ler_conversa_recente devolve as 10 últimas mensagens (até 3 horas) da
-- conversa aberta e sem chamado do celular.
--
-- Contas do seed:
--   morador.ana:    5511900000301 (aprovada, Condomínio Aurora)
--   morador.carlos: 5511900000303 (aprovado, Jacarandá)

-- ---------------------------------------------------------------------------
-- 1. Permissões: só o service_role chama
-- ---------------------------------------------------------------------------

set local role authenticated;
select throws_like(
  $$select public.bot_ler_conversa_recente('5511900000301')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_ler_conversa_recente'
);

set local role anon;
select throws_like(
  $$select public.bot_ler_conversa_recente('5511900000301')$$,
  '%permission denied%',
  'anon não pode chamar bot_ler_conversa_recente'
);

-- ---------------------------------------------------------------------------
-- 2. Sem conversa e celular inválido
-- ---------------------------------------------------------------------------

set local role service_role;

select is(
  public.bot_ler_conversa_recente('5511900000301'),
  '{"conversa_id": null, "mensagens": []}'::jsonb,
  'Sem conversa: devolve conversa_id nulo e nenhuma mensagem'
);
select throws_like(
  $$select public.bot_ler_conversa_recente('abc')$$,
  '%Celular inválido%',
  'Celular inválido é recusado'
);

-- ---------------------------------------------------------------------------
-- 3. Conversa da Ana com 12 mensagens: voltam as 10 últimas, na ordem
-- ---------------------------------------------------------------------------

reset role;
create temporary table conversa_teste as
select (public.bot_registrar_mensagem_conversa('5511900000301', 'entrada', 'mensagem 1') ->> 'conversa_id')::uuid as id;

-- Mensagens com horários diferentes (na transação, now() é o mesmo para todas). A tabela só
-- aceita inserção, então os horários entram já no insert.
insert into public.mensagens_whatsapp (conversa_id, direcao, conteudo, created_at)
select c.id,
       case when i % 2 = 0 then 'saida' else 'entrada' end,
       'mensagem ' || i,
       now() + make_interval(secs => i)
from conversa_teste c, generate_series(2, 12) as i;

-- A 1ª mensagem (gravada pela função) fica como a mais antiga.
create temporary table resultado_ana as
select public.bot_ler_conversa_recente('5511900000301') as r;
grant select on conversa_teste, resultado_ana to service_role;

select is(
  (select (r ->> 'conversa_id')::uuid from resultado_ana),
  (select id from conversa_teste),
  'Devolve a conversa em andamento da Ana'
);
select is(
  (select jsonb_array_length(r -> 'mensagens') from resultado_ana),
  10,
  'Devolve no máximo 10 mensagens'
);
select is(
  (select r -> 'mensagens' -> 0 ->> 'conteudo' from resultado_ana),
  'mensagem 3',
  'A primeira devolvida é a 3ª: as duas mais antigas ficam de fora'
);
select is(
  (select r -> 'mensagens' -> 9 from resultado_ana),
  '{"direcao": "saida", "conteudo": "mensagem 12"}'::jsonb,
  'A última devolvida é a mais recente, com a direção'
);

-- ---------------------------------------------------------------------------
-- 4. Isolamento: outro celular não lê a conversa da Ana
-- ---------------------------------------------------------------------------

set local role service_role;
select is(
  public.bot_ler_conversa_recente('5511900000303') -> 'mensagens',
  '[]'::jsonb,
  'Carlos não recebe as mensagens da Ana'
);
select throws_like(
  $$select count(*) from public.mensagens_whatsapp$$,
  '%permission denied%',
  'service_role continua sem ler mensagens_whatsapp diretamente'
);

-- ---------------------------------------------------------------------------
-- 5. Mensagens de mais de 3 horas ficam de fora
-- ---------------------------------------------------------------------------

reset role;
create temporary table conversa_antiga as
select (public.bot_registrar_mensagem_conversa('5511900000303', 'entrada', 'recente') ->> 'conversa_id')::uuid as id;
insert into public.mensagens_whatsapp (conversa_id, direcao, conteudo, created_at)
select id, 'entrada', 'de manhã', now() - interval '4 hours' from conversa_antiga;

set local role service_role;
select is(
  public.bot_ler_conversa_recente('5511900000303') -> 'mensagens',
  '[{"direcao": "entrada", "conteudo": "recente"}]'::jsonb,
  'Mensagem de 4 horas atrás não volta'
);

select is(
  (public.bot_ler_conversa_recente('whatsapp:+5511900000301') ->> 'conversa_id')::uuid,
  (select id from conversa_teste),
  'Celular no formato do WhatsApp (whatsapp:+55...) cai na mesma conversa da Ana'
);

-- ---------------------------------------------------------------------------
-- 6. Número que mudou de dono: a conversa do dono anterior não volta
-- ---------------------------------------------------------------------------

reset role;
update public.profiles
set celular = '5511911112222'
where id = '00000000-0000-0000-0000-00000000a005';

set local role service_role;
select is(
  public.bot_ler_conversa_recente('5511900000301'),
  '{"conversa_id": null, "mensagens": []}'::jsonb,
  'Se o número não é mais da Ana, a conversa dela não volta para quem escrever dele'
);

reset role;
update public.profiles
set celular = '5511900000301'
where id = '00000000-0000-0000-0000-00000000a005';
set local role service_role;

-- ---------------------------------------------------------------------------
-- 7. Conversa que virou chamado não volta (a próxima mensagem começa outra)
-- ---------------------------------------------------------------------------

select ok(
  public.bot_abrir_chamado(
    '5511900000301', 'Lâmpada queimada', 'Garagem, vaga 5', null, null,
    (select id from conversa_teste)
  ) ->> 'ocorrencia_id' is not null,
  'Chamado aberto ligado à conversa da Ana'
);
select is(
  public.bot_ler_conversa_recente('5511900000301'),
  '{"conversa_id": null, "mensagens": []}'::jsonb,
  'Depois do chamado, a conversa da Ana não volta mais'
);

-- ---------------------------------------------------------------------------
-- 8. Conversa encerrada e conversa parada há mais de 3 horas não voltam
-- ---------------------------------------------------------------------------

reset role;
update public.conversas_whatsapp
set status = 'encerrada'
where id = (select id from conversa_antiga);

set local role service_role;
select is(
  public.bot_ler_conversa_recente('5511900000303'),
  '{"conversa_id": null, "mensagens": []}'::jsonb,
  'Conversa encerrada não volta'
);

reset role;
create temporary table conversa_parada as
select (public.bot_registrar_mensagem_conversa('5511900000303', 'entrada', 'oi de novo') ->> 'conversa_id')::uuid as id;
update public.conversas_whatsapp
set updated_at = now() - interval '4 hours'
where id = (select id from conversa_parada);

set local role service_role;
select is(
  public.bot_ler_conversa_recente('5511900000303'),
  '{"conversa_id": null, "mensagens": []}'::jsonb,
  'Conversa parada há mais de 3 horas não volta'
);

select * from finish();
rollback;
