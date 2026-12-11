begin;

create extension if not exists pgtap with schema extensions;
select plan(38);

-- Contas do seed:
--   gestor.aurora: 00000000-0000-0000-0000-00000000a002 (Condomínio Aurora c001)
--   gestor.bosque: 00000000-0000-0000-0000-00000000a003 (Residencial Bosque c002)
--   admin:         00000000-0000-0000-0000-00000000a001
--   morador.ana:   00000000-0000-0000-0000-00000000a005 (aprovada Aurora c001, 5511900000301)
--   morador.bruno: 00000000-0000-0000-0000-00000000a006 (pendente Bosque c002, 5511900000302)
--   morador.carlos:00000000-0000-0000-0000-00000000a111 (aprovado Jacarandá c101, 5511900000303)

-- Dados extras da transação: Ana com um segundo imóvel no Bosque para testar >1 condomínio
-- com morador.carlos ganhando vínculo extra e imóvel em c102.
insert into public.vinculos (id, usuario_id, condominio_id, tipo, aprovado_por)
values (
  '00000000-0000-0000-0000-00000000bf01',
  '00000000-0000-0000-0000-00000000a111',
  '00000000-0000-0000-0000-00000000c102',
  'morador',
  '00000000-0000-0000-0000-00000000a101'
);

-- Moradora Patrícia (a114) recebe temporariamente um celular com 9º dígito para validar
-- que uma entrada Twilio antiga sem 9º dígito ('whatsapp:+551188887777') encontra a moradora.
update public.profiles
set celular = '5511988887777'
where id = '00000000-0000-0000-0000-00000000a114';

-- ---------------------------------------------------------------------------
-- 1. Permissões: authenticated e anon NÃO executam as RPCs do bot
-- ---------------------------------------------------------------------------

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a005","role":"authenticated"}';

select throws_like(
  $$select public.bot_identificar_morador('5511900000301')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_identificar_morador'
);
select throws_like(
  $$select public.bot_abrir_chamado('5511900000301', 'Teste')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_abrir_chamado'
);
select throws_like(
  $$select public.bot_registrar_emergencia('5511900000301', 'Gás')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_registrar_emergencia'
);
select throws_like(
  $$select public.bot_atualizar_chamado('5511900000301', gen_random_uuid(), 'Local', null)$$,
  '%permission denied%',
  'authenticated não pode chamar bot_atualizar_chamado'
);
select throws_like(
  $$select public.bot_consultar_chamados('5511900000301')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_consultar_chamados'
);
select throws_like(
  $$select public.bot_registrar_mensagem_conversa('5511900000301', 'entrada', 'Oi')$$,
  '%permission denied%',
  'authenticated não pode chamar bot_registrar_mensagem_conversa'
);

set local role anon;
select throws_like(
  $$select public.bot_identificar_morador('5511900000301')$$,
  '%permission denied%',
  'anon não pode chamar bot_identificar_morador'
);

-- ---------------------------------------------------------------------------
-- 2. bot_identificar_morador (aprovado, >1 condomínio, pendente, não cadastrado, 9º dígito)
-- ---------------------------------------------------------------------------

set local role service_role;

select is(
  public.bot_identificar_morador('whatsapp:+5511900000301') ->> 'situacao',
  'aprovado',
  'Ana identificada como aprovada pelo formato Twilio whatsapp:+55'
);
select is(
  public.bot_identificar_morador('5511900000301') -> 'condominios' -> 0 ->> 'condominio_nome',
  'Condomínio Aurora',
  'Identificação devolve o condomínio da Ana'
);
select is(
  public.bot_identificar_morador('5511900000301') -> 'condominios' -> 0 -> 'unidades' -> 0 ->> 'unidade',
  '101',
  'Identificação devolve a unidade vinculada da Ana'
);
select is(
  jsonb_array_length(public.bot_identificar_morador('5511900000303') -> 'condominios'),
  2,
  'Carlos com 2 vínculos devolve os 2 condomínios'
);
select is(
  public.bot_identificar_morador('5511900000302') ->> 'situacao',
  'pendente',
  'Bruno pendente identificado como pendente'
);
select is(
  public.bot_identificar_morador('whatsapp:+5511977776666') ->> 'situacao',
  'nao_cadastrado',
  'Celular sem cadastro retorna nao_cadastrado'
);
select is(
  public.bot_identificar_morador('whatsapp:+551188887777') ->> 'morador_id',
  '00000000-0000-0000-0000-00000000a114',
  'Entrada sem o 9º dígito encontra morador com 9º dígito cadastrado'
);

-- ---------------------------------------------------------------------------
-- 3. Trava: pendente e sem cadastro NUNCA abrem nem registram emergência
-- ---------------------------------------------------------------------------

select throws_like(
  $$select public.bot_abrir_chamado('5511900000302', 'Portão travado', 'Entrada')$$,
  '%aprovado%',
  'Cadastro pendente não consegue abrir chamado'
);
select throws_like(
  $$select public.bot_abrir_chamado('5511977776666', 'Lâmpada queimada', 'Garagem')$$,
  '%aprovado%',
  'Celular sem cadastro não consegue abrir chamado'
);
select throws_like(
  $$select public.bot_registrar_emergencia('5511900000302', 'Cheiro de gás')$$,
  '%aprovado%',
  'Cadastro pendente não consegue registrar emergência'
);
select throws_like(
  $$select public.bot_registrar_emergencia('5511977776666', 'Fogo no hall')$$,
  '%aprovado%',
  'Celular sem cadastro não consegue registrar emergência'
);

-- >1 condomínio sem escolha falha com 22023; com condomínio alheio falha com 42501
select throws_like(
  $$select public.bot_abrir_chamado('5511900000303', 'Torneira vazando', 'Salão')$$,
  '%Escolha o condomínio%',
  'Morador com >1 condomínio precisa escolher condomínio'
);
select throws_like(
  $$select public.bot_abrir_chamado('5511900000301', 'Teste', 'Hall', '00000000-0000-0000-0000-00000000c002')$$,
  '%não tem vínculo ativo%',
  'Morador não abre chamado em condomínio alheio'
);

-- ---------------------------------------------------------------------------
-- 4. Fluxo real: conversa -> abertura de chamado -> consulta -> emergência -> atualização
-- ---------------------------------------------------------------------------

create temp table ids_teste (
  conversa_ana uuid,
  conversa_anon uuid,
  chamado_ana uuid,
  emergencia_ana uuid
);

do $$
declare
  v_conv jsonb;
  v_conv_anon jsonb;
  v_chamado jsonb;
  v_emergencia jsonb;
begin
  v_conv := public.bot_registrar_mensagem_conversa('whatsapp:+5511900000301', 'entrada', 'Lâmpada queimada na garagem perto da vaga 5', null, 'SM_TEST_1');
  perform public.bot_registrar_mensagem_conversa('whatsapp:+5511900000301', 'saida', 'Posso confirmar a abertura do chamado?', (v_conv ->> 'conversa_id')::uuid, null);
  v_chamado := public.bot_abrir_chamado('whatsapp:+5511900000301', 'Lâmpada queimada perto da vaga 5', 'Garagem subsolo', null, null, (v_conv ->> 'conversa_id')::uuid);

  v_conv_anon := public.bot_registrar_mensagem_conversa('whatsapp:+551177776666', 'entrada', 'Oi, quero abrir chamado', null, 'SM_ANON_1');
  v_emergencia := public.bot_registrar_emergencia('5511900000301', 'Cheiro forte de gás');

  insert into ids_teste (conversa_ana, conversa_anon, chamado_ana, emergencia_ana)
  values (
    (v_conv ->> 'conversa_id')::uuid,
    (v_conv_anon ->> 'conversa_id')::uuid,
    (v_chamado ->> 'ocorrencia_id')::uuid,
    (v_emergencia ->> 'ocorrencia_id')::uuid
  );
end;
$$;

grant select on ids_teste to service_role;

select is(
  (select origem from public.ocorrencias o join ids_teste t on t.chamado_ana = o.id),
  'whatsapp',
  'Chamado aberto pelo bot registra origem whatsapp'
);
select ok(
  (select numero > 0 from public.ocorrencias o join ids_teste t on t.chamado_ana = o.id),
  'Chamado aberto pelo bot recebe numero sequencial'
);
select is(
  (select public.gravar_classificacao(t.emergencia_ana, 'normal', 'outros', 'Rebaixar', 'regra', 'regras-provisorias') is not null from ids_teste t),
  true,
  'gravar_classificacao após emergência retorna classificação existente'
);
select is(
  (select urgencia_atual from public.ocorrencias o join ids_teste t on t.emergencia_ana = o.id),
  'urgente',
  'Emergência permanece urgente mesmo após gravar_classificacao posterior'
);
select throws_like(
  $$select count(*) from public.conversas_whatsapp$$,
  '%permission denied%',
  'service_role não lê conversas_whatsapp diretamente'
);
select throws_like(
  $$select count(*) from public.mensagens_whatsapp$$,
  '%permission denied%',
  'service_role não lê mensagens_whatsapp diretamente'
);

reset role;
select is(
  (select celular from public.conversas_whatsapp c join ids_teste t on t.conversa_anon = c.id),
  '5511977776666',
  'Conversa sem vínculo normaliza o celular com 9º dígito ao registrar'
);
select is(
  (select situacao from public.alertas_urgentes a join ids_teste t on t.emergencia_ana = a.ocorrencia_id),
  'pendente',
  'Emergência registrada pelo bot dispara alerta urgente da S3.3'
);
set local role service_role;

-- Atualiza emergência da Ana com localização e detalhe extra
select is(
  (select public.bot_atualizar_chamado('5511900000301', t.emergencia_ana, 'Perto da caixa de medição.', 'Subsolo bloco A') ->> 'local' from ids_teste t),
  'Subsolo bloco A',
  'bot_atualizar_chamado atualiza o local da emergência'
);

-- Morador outro não atualiza emergência da Ana e chamado comum não usa bot_atualizar_chamado
select throws_like(
  $$select public.bot_atualizar_chamado('5511900000303', (select emergencia_ana from ids_teste), 'Outro', null)$$,
  '%não pertence ao morador%',
  'Outro morador não altera ocorrência da Ana'
);
select throws_like(
  $$select public.bot_atualizar_chamado('5511900000301', (select chamado_ana from ids_teste), 'Complemento', null)$$,
  '%Apenas emergências%',
  'bot_atualizar_chamado só atualiza emergências abertas pelo WhatsApp'
);

-- Consultar chamados retorna numero e status, sem chave urgencia_atual
select ok(
  not (public.bot_consultar_chamados('5511900000301', true) -> 0 ? 'urgencia_atual'),
  'bot_consultar_chamados não expõe urgencia_atual'
);
select is(
  public.bot_consultar_chamados('5511900000302', true),
  '[]'::jsonb,
  'bot_consultar_chamados retorna lista vazia para cadastro pendente'
);

-- Histórico de mensagens é imutável (nem o dono da tabela altera ou apaga)
reset role;
select throws_like(
  $$update public.mensagens_whatsapp set conteudo = 'alterado'$$,
  '%histórico não pode ser alterado%',
  'Gatilho impede alterar mensagens_whatsapp'
);

-- ---------------------------------------------------------------------------
-- 5. Isolamento RLS: Gestor Aurora vs Gestor Bosque vs Morador Ana vs Admin
-- ---------------------------------------------------------------------------

-- Gestor Aurora vê chamado aberto pelo bot e conversa vinculada do Aurora
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a002","role":"authenticated"}';

select is(
  (select count(*) from public.conversas_whatsapp),
  1::bigint,
  'Gestor Aurora lê apenas a conversa vinculada ao Aurora'
);
select is(
  (select count(*) from public.mensagens_whatsapp),
  2::bigint,
  'Gestor Aurora lê apenas as 2 mensagens da conversa vinculada'
);

-- Gestor Bosque não vê conversa vinculada do Aurora nem conversa sem vínculo
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003","role":"authenticated"}';

select is(
  (select count(*) from public.conversas_whatsapp),
  0::bigint,
  'Gestor Bosque vê 0 conversas do Aurora ou sem vínculo'
);

-- Moradora Ana vê as próprias ocorrências abertas pelo WhatsApp (ex.: Minhas ocorrências), mas não conversas direto
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a005","role":"authenticated"}';

select is(
  (select count(*) from public.ocorrencias where origem = 'whatsapp'),
  2::bigint,
  'Ana lê suas próprias ocorrências abertas pelo WhatsApp em Minhas ocorrências'
);

select * from finish();
rollback;
