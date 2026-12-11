-- Dados de desenvolvimento, carregados por `npx supabase db reset`.
-- Só dados de teste, nunca dados reais. Senha de todas as contas: senha123
-- Atenção: inclui um admin com senha conhecida. Num banco na nuvem, troque as senhas (ou não
-- crie o admin) antes de rodar este arquivo.
--
-- | Conta                     | Papel   | Situação                                        |
-- | ------------------------- | ------- | ----------------------------------------------- |
-- | admin@teste.local         | admin   | admin da plataforma                             |
-- | gestor.aurora@teste.local | gestor  | gestor ativo do Condomínio Aurora               |
-- | gestor.bosque@teste.local | gestor  | gestor ativo do Residencial Bosque              |
-- | gestor.novo@teste.local   | gestor  | ainda sem condomínio (para testar o cadastro)   |
-- | morador.ana@teste.local   | morador | aprovada no Aurora, bloco A, unidade 101        |
-- | morador.bruno@teste.local | morador | pedido pendente no Bosque, unidade 12           |
--
-- Para o teste de isolamento (skill nova-tabela): o gestor do Aurora não pode ver nada do
-- Bosque, e vice-versa.
--
-- Demo final (SQUAD1-150): a gestora Helena Moura tem 5 condomínios fictícios, com moradores,
-- ocorrências abertas em várias colunas, casos concluídos e um cadastro pendente em cada
-- condomínio. Ipê Amarelo e Vila das Palmeiras foram renomeados para Jardim Botânico e Serra
-- Verde (mesmos IDs). Quem foi renomeado mantém o e-mail de login antigo.
--
-- | Conta                                | Papel   | Situação                                    |
-- | ------------------------------------ | ------- | ------------------------------------------- |
-- | gestora.helena@teste.local           | gestor  | Helena Moura, gestora dos 5 condomínios     |
-- | morador.carlos@teste.local           | morador | Edifício Jacarandá, bloco A, 302            |
-- | morador.fernanda@teste.local         | morador | Edifício Jacarandá, bloco A, 104            |
-- | morador.marcos@teste.local           | morador | Edifício Jacarandá, bloco B, 201            |
-- | morador.juliana.costa@teste.local    | morador | Juliana Costa, Jacarandá, bloco A, 301      |
-- | morador.pedro@teste.local            | morador | Pedro Henrique Lopes, Jacarandá, A 305      |
-- | morador.marta@teste.local            | morador | Marta Oliveira, Jacarandá, A 303            |
-- | morador.anapaula@teste.local         | morador | Ana Paula Reis, Jacarandá, A 102            |
-- | morador.rogerio@teste.local          | morador | Rogério Campos, Jacarandá, A 704            |
-- | morador.patricia@teste.local         | morador | Jardim Botânico, unidade 12                 |
-- | morador.roberto@teste.local          | morador | Jardim Botânico, unidade 34                 |
-- | morador.lucia@teste.local            | morador | Jardim Botânico, unidade 51                 |
-- | morador.carla / rafael / mariana /   | morador | Jardim Botânico, bloco B (201, 302, 104,    |
-- |   luciabarros / jorge                |         |   403, 303)                                 |
-- | morador.eduardo / sonia / andre      | morador | Serra Verde, casas 7, 15 e 3                |
-- | morador.paulo / debora               | morador | Serra Verde, 501 e 802                      |
-- | morador.soniaprates / fernando       | morador | Residencial das Acácias, 12 e 31            |
-- | morador.claudia / hugo               | morador | Edifício Ouro Preto, 604 e 1102             |
-- | morador.juliana@teste.local          | morador | Beatriz Gomes, pendente no Jacarandá, A 501 |
-- | morador.thiago@teste.local           | morador | Lucas Andrade, pendente no J. Botânico, A 102 |
-- | morador.renata@teste.local           | morador | Priscila Martins, pendente no S. Verde, 204 |
-- | morador.carloseduardo@teste.local    | morador | pendente nas Acácias, 22                    |
-- | morador.robertoalves@teste.local     | morador | pendente no Ouro Preto, 701                 |
--
-- Funcionários da Helena (SQUAD1-71 e SQUAD1-150), para a delegação da US 3. Não têm conta. Os
-- celulares são fictícios (55 11 90000-01xx): não mande mensagem para eles. O Josué e o Edson
-- trabalham em dois condomínios, com o mesmo celular.
--
-- | Funcionário       | Função              | Condomínio                                      |
-- | ----------------- | ------------------- | ----------------------------------------------- |
-- | Sebastião Ramos   | Zelador             | Edifício Jacarandá                              |
-- | Marcos Lima       | Porteiro            | Edifício Jacarandá                              |
-- | Cleide Souza      | Faxineira           | Edifício Jacarandá                              |
-- | Josué Almeida     | Eletricista         | Edifício Jacarandá e Residencial Jardim Botânico |
-- | Márcia Lopes      | Auxiliar de limpeza | Residencial Jardim Botânico                     |
-- | Rosana Dias       | Porteira            | Residencial Jardim Botânico                     |
-- | Valdir Nunes      | Zelador             | Residencial Jardim Botânico                     |
-- | Edson Prado       | Manutenção          | Residencial Jardim Botânico e Condomínio Serra Verde |
-- | Antônio Silveira  | Jardineiro          | Condomínio Serra Verde                          |
-- | Vera Campos       | Zelador             | Condomínio Serra Verde                          |
-- | Joana Ferreira    | Porteira            | Condomínio Serra Verde                          |
-- | Gilberto Alves    | Zelador             | Residencial das Acácias                         |
-- | Simone Rocha      | Faxineira           | Residencial das Acácias                         |
-- | Antônio Melo      | Zelador             | Edifício Ouro Preto                             |
-- | Fátima Costa      | Porteira            | Edifício Ouro Preto                             |

-- ---------------------------------------------------------------------------
-- Contas (auth.users + auth.identities). O trigger handle_new_user cria os perfis.
-- ---------------------------------------------------------------------------
create or replace function pg_temp.criar_conta(p_id uuid, p_email text, p_dados jsonb)
returns void
language sql
as $$
  insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change_token_new, email_change
  ) values (
    '00000000-0000-0000-0000-000000000000', p_id, 'authenticated', 'authenticated', p_email,
    extensions.crypt('senha123', extensions.gen_salt('bf')), now(),
    '{"provider":"email","providers":["email"]}', p_dados, now(), now(),
    '', '', '', ''
  );

  insert into auth.identities (id, user_id, provider_id, provider, identity_data, last_sign_in_at, created_at, updated_at)
  values (
    gen_random_uuid(), p_id, p_id::text, 'email',
    jsonb_build_object('sub', p_id::text, 'email', p_email, 'email_verified', true),
    now(), now(), now()
  );
$$;

select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a001', 'admin@teste.local',
  '{"nome":"Admin Teste","tipo_cadastro":"gestor","celular":"5511900000201"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a002', 'gestor.aurora@teste.local',
  '{"nome":"Gestora Aurora","tipo_cadastro":"gestor","celular":"5511900000202"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a003', 'gestor.bosque@teste.local',
  '{"nome":"Gestor Bosque","tipo_cadastro":"gestor","celular":"5511900000203"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a004', 'gestor.novo@teste.local',
  '{"nome":"Gestor Novo","tipo_cadastro":"gestor","celular":"5511900000204"}');

-- Admin da plataforma (o trigger muda profiles.role para 'admin').
insert into public.administradores_plataforma (usuario_id)
values ('00000000-0000-0000-0000-00000000a001');

-- ---------------------------------------------------------------------------
-- Condomínios cadastrados pelos próprios gestores (Sprint 1: vínculo já nasce ativo,
-- mesmo resultado de cadastrar_condominio).
-- ---------------------------------------------------------------------------
insert into public.condominios (id, nome, cnpj, criado_por) values
  ('00000000-0000-0000-0000-00000000c001', 'Condomínio Aurora', '11111111000191', '00000000-0000-0000-0000-00000000a002'),
  ('00000000-0000-0000-0000-00000000c002', 'Residencial Bosque', '22222222000191', '00000000-0000-0000-0000-00000000a003');

insert into public.vinculos (id, usuario_id, condominio_id, tipo, aprovado_por) values
  ('00000000-0000-0000-0000-00000000b001', '00000000-0000-0000-0000-00000000a002', '00000000-0000-0000-0000-00000000c001', 'gestor', '00000000-0000-0000-0000-00000000a002'),
  ('00000000-0000-0000-0000-00000000b002', '00000000-0000-0000-0000-00000000a003', '00000000-0000-0000-0000-00000000c002', 'gestor', '00000000-0000-0000-0000-00000000a003');

-- ---------------------------------------------------------------------------
-- Moradores: o trigger cria o perfil e a solicitação de vínculo pendente.
-- ---------------------------------------------------------------------------
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a005', 'morador.ana@teste.local',
  '{"nome":"Ana Moradora","tipo_cadastro":"morador","celular":"5511900000301","condominio_id":"00000000-0000-0000-0000-00000000c001","unidade":"101"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a006', 'morador.bruno@teste.local',
  '{"nome":"Bruno Morador","tipo_cadastro":"morador","celular":"5511900000302","condominio_id":"00000000-0000-0000-0000-00000000c002","unidade":"12"}');

-- Ana aprovada pela gestora do Aurora (mesmo resultado de aprovar_solicitacao_vinculo).
update public.solicitacoes_vinculo set bloco_solicitado = 'A'
where solicitante_id = '00000000-0000-0000-0000-00000000a005';

insert into public.imoveis (id, condominio_id, bloco, unidade)
values ('00000000-0000-0000-0000-00000000d001', '00000000-0000-0000-0000-00000000c001', 'A', '101');

insert into public.vinculos (id, usuario_id, condominio_id, tipo, aprovado_por)
values ('00000000-0000-0000-0000-00000000b003', '00000000-0000-0000-0000-00000000a005',
        '00000000-0000-0000-0000-00000000c001', 'morador', '00000000-0000-0000-0000-00000000a002');

insert into public.vinculos_imovel (vinculo_id, imovel_id, condominio_id)
values ('00000000-0000-0000-0000-00000000b003', '00000000-0000-0000-0000-00000000d001', '00000000-0000-0000-0000-00000000c001');

update public.solicitacoes_vinculo
set status = 'aprovada',
    analisado_por = '00000000-0000-0000-0000-00000000a002',
    analisado_em = now(),
    imovel_id = '00000000-0000-0000-0000-00000000d001',
    vinculo_aprovado_id = '00000000-0000-0000-0000-00000000b003'
where solicitante_id = '00000000-0000-0000-0000-00000000a005';

-- ===========================================================================
-- Demo: gestora com 3 condomínios, moradores e ocorrências.
-- Aprovações passam pela função de verdade (aprovar_solicitacao_vinculo), como se a gestora
-- clicasse em "Aprovar". Urgência e categoria ficam vazias: quem preenche é a IA (Sprint 2).
-- ===========================================================================

-- Aprova o pedido do morador em nome da gestora. O bloco é gravado antes, porque o cadastro
-- só envia a unidade.
create or replace function pg_temp.aprovar_morador(p_gestor uuid, p_morador uuid, p_bloco text)
returns void
language plpgsql
as $$
declare
  v_solicitacao uuid;
begin
  update public.solicitacoes_vinculo
  set bloco_solicitado = p_bloco
  where solicitante_id = p_morador and status = 'pendente'
  returning id into v_solicitacao;

  -- auth.uid() passa a ser a gestora até o fim da transação.
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', p_gestor, 'role', 'authenticated')::text, true);
  perform public.aprovar_solicitacao_vinculo(v_solicitacao);
end;
$$;

-- Cadastra um funcionário em nome da gestora, pela função de verdade (cadastrar_funcionario).
create or replace function pg_temp.cadastrar_funcionario(
  p_gestor uuid, p_condominio uuid, p_nome text, p_celular text, p_funcao text)
returns void
language plpgsql
as $$
begin
  -- auth.uid() passa a ser a gestora até o fim da transação.
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', p_gestor, 'role', 'authenticated')::text, true);
  perform public.cadastrar_funcionario(p_condominio, p_nome, p_celular, p_funcao);
end;
$$;

-- Ocorrência registrada pelo morador há p_idade. Em andamento e concluída ganham o histórico
-- de status, como se a gestora tivesse mudado pelo painel.
create or replace function pg_temp.criar_ocorrencia(
  p_morador uuid, p_local text, p_descricao text, p_status text, p_idade interval)
returns void
language plpgsql
as $$
declare
  v_condominio uuid;
  v_gestor uuid;
  v_id uuid;
  v_criada timestamptz := now() - p_idade;
  v_em_andamento timestamptz := now() - p_idade / 2;
  v_concluida timestamptz := now() - p_idade / 4;
begin
  select v.condominio_id, v.aprovado_por into v_condominio, v_gestor
  from public.vinculos v
  where v.usuario_id = p_morador and v.tipo = 'morador' and v.status = 'ativo';

  insert into public.ocorrencias (
    condominio_id, registrado_por, local, descricao, status, created_at, updated_at, concluido_em
  ) values (
    v_condominio, p_morador, p_local, p_descricao, p_status, v_criada,
    case p_status when 'novo' then v_criada when 'em_andamento' then v_em_andamento else v_concluida end,
    case when p_status = 'concluido' then v_concluida end
  )
  returning id into v_id;

  if p_status in ('em_andamento', 'concluido') then
    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo, created_at)
    values (v_id, v_gestor, 'novo', 'em_andamento', v_em_andamento);
  end if;
  if p_status = 'concluido' then
    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo, created_at)
    values (v_id, v_gestor, 'em_andamento', 'concluido', v_concluida);
  end if;
end;
$$;

-- Gestora e condomínios (mesmo resultado de cadastrar_condominio). Celulares fictícios (55 11 90000-02xx / 03xx).
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a101', 'gestora.helena@teste.local',
  '{"nome":"Helena Prado","tipo_cadastro":"gestor","celular":"5511900000205"}');

insert into public.condominios (id, nome, cnpj, criado_por) values
  ('00000000-0000-0000-0000-00000000c101', 'Edifício Jacarandá', '61111111000160', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000c102', 'Residencial Ipê Amarelo', '62222222000106', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000c103', 'Vila das Palmeiras', '63333333000152', '00000000-0000-0000-0000-00000000a101');

insert into public.vinculos (usuario_id, condominio_id, tipo, aprovado_por) values
  ('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c101', 'gestor', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102', 'gestor', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c103', 'gestor', '00000000-0000-0000-0000-00000000a101');

-- Moradores: o trigger cria o perfil e o pedido pendente.
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a111', 'morador.carlos@teste.local',
  '{"nome":"Carlos Lima","tipo_cadastro":"morador","celular":"5511900000303","condominio_id":"00000000-0000-0000-0000-00000000c101","unidade":"302"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a112', 'morador.fernanda@teste.local',
  '{"nome":"Fernanda Rocha","tipo_cadastro":"morador","celular":"5511900000304","condominio_id":"00000000-0000-0000-0000-00000000c101","unidade":"104"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a113', 'morador.marcos@teste.local',
  '{"nome":"Marcos Teixeira","tipo_cadastro":"morador","celular":"5511900000305","condominio_id":"00000000-0000-0000-0000-00000000c101","unidade":"201"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a114', 'morador.patricia@teste.local',
  '{"nome":"Patrícia Gomes","tipo_cadastro":"morador","celular":"5511900000306","condominio_id":"00000000-0000-0000-0000-00000000c102","unidade":"12"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a115', 'morador.roberto@teste.local',
  '{"nome":"Roberto Nunes","tipo_cadastro":"morador","celular":"5511900000307","condominio_id":"00000000-0000-0000-0000-00000000c102","unidade":"34"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a116', 'morador.lucia@teste.local',
  '{"nome":"Lúcia Ferraz","tipo_cadastro":"morador","celular":"5511900000308","condominio_id":"00000000-0000-0000-0000-00000000c102","unidade":"51"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a117', 'morador.eduardo@teste.local',
  '{"nome":"Eduardo Pires","tipo_cadastro":"morador","celular":"5511900000309","condominio_id":"00000000-0000-0000-0000-00000000c103","unidade":"Casa 7"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a118', 'morador.sonia@teste.local',
  '{"nome":"Sônia Ribeiro","tipo_cadastro":"morador","celular":"5511900000310","condominio_id":"00000000-0000-0000-0000-00000000c103","unidade":"Casa 15"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a119', 'morador.andre@teste.local',
  '{"nome":"André Costa","tipo_cadastro":"morador","celular":"5511900000311","condominio_id":"00000000-0000-0000-0000-00000000c103","unidade":"Casa 3"}');

-- Pendentes, um por condomínio, para mostrar a aprovação.
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a121', 'morador.juliana@teste.local',
  '{"nome":"Juliana Alves","tipo_cadastro":"morador","celular":"5511900000312","condominio_id":"00000000-0000-0000-0000-00000000c101","unidade":"403"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a122', 'morador.thiago@teste.local',
  '{"nome":"Thiago Barros","tipo_cadastro":"morador","celular":"5511900000313","condominio_id":"00000000-0000-0000-0000-00000000c102","unidade":"22"}');
select pg_temp.criar_conta('00000000-0000-0000-0000-00000000a123', 'morador.renata@teste.local',
  '{"nome":"Renata Dias","tipo_cadastro":"morador","celular":"5511900000314","condominio_id":"00000000-0000-0000-0000-00000000c103","unidade":"Casa 21"}');

update public.solicitacoes_vinculo set bloco_solicitado = 'B', created_at = now() - interval '3 hours'
where solicitante_id = '00000000-0000-0000-0000-00000000a121';
update public.solicitacoes_vinculo set created_at = now() - interval '1 day 2 hours'
where solicitante_id = '00000000-0000-0000-0000-00000000a122';
update public.solicitacoes_vinculo set created_at = now() - interval '35 minutes'
where solicitante_id = '00000000-0000-0000-0000-00000000a123';

-- Aprovados pela gestora.
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a111', 'A');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a112', 'A');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a113', 'B');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a114', '');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a115', '');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a116', '');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a117', '');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a118', '');
select pg_temp.aprovar_morador('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000a119', '');

-- Ocorrências: urgentes (gás, elevador com gente presa, vazamento, fio solto) e simples.
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a112', 'Elevador social',
  'Elevador parado entre o 2º e o 3º andar com uma pessoa presa dentro.', 'novo', interval '10 minutes');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a111', 'Corredor do 3º andar, bloco A',
  'Cheiro forte de gás no corredor, perto dos apartamentos 301 e 302.', 'novo', interval '25 minutes');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a113', 'Escada do bloco B',
  'Lâmpada da escada queimada entre o 1º e o 2º andar.', 'em_andamento', interval '2 days');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a111', 'Apartamento 402, bloco A',
  'Barulho de obra depois das 22h no apartamento de cima.', 'concluido', interval '6 days');

select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a114', 'Garagem do subsolo',
  'Vazamento forte no teto da garagem. A água está escorrendo pela parede do quadro de luz.', 'novo', interval '1 hour');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a115', 'Portão da garagem',
  'Portão da garagem abrindo e fechando muito devagar.', 'novo', interval '1 day 3 hours');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a116', 'Apartamento 51',
  'Interfone do apartamento não toca quando chamam da portaria.', 'em_andamento', interval '3 days');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a114', 'Lixeira do térreo',
  'Lixo acumulado na lixeira do térreo desde sábado.', 'concluido', interval '8 days');

select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a117', 'Rua interna, perto da casa 7',
  'Fio da rede elétrica caído na rua interna, soltando faíscas.', 'novo', interval '40 minutes');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a118', 'Área da piscina',
  'Som alto na área da piscina depois das 23h.', 'novo', interval '5 hours');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a119', 'Entrada do condomínio',
  'Lâmpada do poste da entrada queimada.', 'em_andamento', interval '1 day 6 hours');
select pg_temp.criar_ocorrencia('00000000-0000-0000-0000-00000000a118', 'Rua interna, perto da casa 15',
  'Buraco no asfalto da rua interna.', 'concluido', interval '10 days');

-- Funcionários da Helena (SQUAD1-71): dois ou três por condomínio, com funções variadas. O Josué
-- trabalha nos dois prédios com o mesmo celular, como a regra permite (único só dentro de cada
-- condomínio). Celulares fictícios.
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c101',
  'Sebastião Moura', '5511900000101', 'Zelador');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c101',
  'Cláudia Reis', '5511900000102', 'Porteiro');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c101',
  'Josué Almeida', '5511900000103', 'Eletricista');

select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102',
  'Márcia Lopes', '5511900000104', 'Auxiliar de limpeza');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102',
  'Renan Duarte', '5511900000105', 'Porteiro');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102',
  'Josué Almeida', '5511900000103', 'Eletricista');

select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c103',
  'Antônio Silveira', '5511900000106', 'Jardineiro');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c103',
  'Vera Campos', '5511900000107', 'Zelador');

-- ---------------------------------------------------------------------------
-- Ocorrências (urgência e categoria vazias: "Aguardando triagem").
-- ---------------------------------------------------------------------------
-- As duas da Ana foram registradas pelo app; a do Bosque, pelo gestor, a partir de um telefonema.
insert into public.ocorrencias (condominio_id, registrado_por, imovel_id, local, descricao, status, origem) values
  ('00000000-0000-0000-0000-00000000c001', '00000000-0000-0000-0000-00000000a005', '00000000-0000-0000-0000-00000000d001',
   'Apartamento 101', 'Infiltração no teto do banheiro, vindo do andar de cima.', 'novo', 'aplicativo'),
  ('00000000-0000-0000-0000-00000000c001', '00000000-0000-0000-0000-00000000a005', null,
   'Garagem', 'Lâmpada da vaga 14 queimada há uma semana.', 'em_andamento', 'aplicativo'),
  ('00000000-0000-0000-0000-00000000c002', '00000000-0000-0000-0000-00000000a003', null,
   'Portão principal', 'Portão eletrônico fechando devagar.', 'novo', 'telefone');

-- ---------------------------------------------------------------------------
-- Título curto e comentários internos de teste (SQUAD1-105)
-- ---------------------------------------------------------------------------
update public.ocorrencias
set titulo_curto = 'Infiltração no teto do banheiro'
where condominio_id = '00000000-0000-0000-0000-00000000c001'
  and registrado_por = '00000000-0000-0000-0000-00000000a005'
  and local = 'Apartamento 101';

update public.ocorrencias
set titulo_curto = 'Portão principal fechando devagar'
where condominio_id = '00000000-0000-0000-0000-00000000c002'
  and registrado_por = '00000000-0000-0000-0000-00000000a003'
  and local = 'Portão principal';

insert into public.comentarios_ocorrencia (ocorrencia_id, condominio_id, autor_id, texto)
select o.id, o.condominio_id, '00000000-0000-0000-0000-00000000a002',
       'Agendada vistoria com encanador para confirmar origem no apartamento superior.'
from public.ocorrencias o
where o.condominio_id = '00000000-0000-0000-0000-00000000c001'
  and o.registrado_por = '00000000-0000-0000-0000-00000000a005'
  and o.local = 'Apartamento 101';

insert into public.comentarios_ocorrencia (ocorrencia_id, condominio_id, autor_id, texto)
select o.id, o.condominio_id, '00000000-0000-0000-0000-00000000a003',
       'Solicitado orçamento de manutenção para o motor do portão.'
from public.ocorrencias o
where o.condominio_id = '00000000-0000-0000-0000-00000000c002'
  and o.registrado_por = '00000000-0000-0000-0000-00000000a003'
  and o.local = 'Portão principal';

-- ===========================================================================
-- Casos parecidos da demo (SQUAD1-109, história SQUAD1-98): ocorrências concluídas sobre gás,
-- elevador, infiltração e lâmpada nos condomínios da Helena, com o comentário do funcionário.
-- Regras em docs/decisoes/2026-12-01-squad1-109-casos-parecidos-no-seed.md.
--
-- Este bloco roda sozinho. Num banco da nuvem que já tem o seed, rode só ele no SQL Editor,
-- nunca o arquivo inteiro. Os IDs são fixos: rodar de novo não duplica nem altera nada.
--
-- Prioridade, categoria e embedding ficam de fora: quem preenche é o ai-service. O token do link
-- nunca existe (o hash é de bytes aleatórios descartados) e a delegação já nasce concluída.
-- ===========================================================================
do $casos$
declare
  v_gestora constant uuid := '00000000-0000-0000-0000-00000000a101';
  c record;
  v_funcionario uuid;
  v_criada timestamptz;
  v_delegada timestamptz;
  v_concluida timestamptz;
begin
  for c in
    select *
    from (values
      -- Gás
      ('00000000-0000-0000-0000-00000000e101'::uuid, '00000000-0000-0000-0000-00000000c102'::uuid,
       '00000000-0000-0000-0000-00000000a114'::uuid, '5511900000105',
       'Hall do 2º andar', 'Cheiro forte de gás no hall do 2º andar, perto dos medidores.',
       'Fechei o registro geral, abri as janelas e chamei a distribuidora. Trocaram uma conexão que estava vazando e só liberaram o gás depois do teste.',
       interval '34 days', interval '6 minutes', interval '3 hours'),
      ('00000000-0000-0000-0000-00000000e102', '00000000-0000-0000-0000-00000000c103',
       '00000000-0000-0000-0000-00000000a117', '5511900000107',
       'Salão de festas', 'Cheiro de gás perto da churrasqueira do salão de festas.',
       'Tirei todo mundo de perto, fechei o registro e chamei a empresa do gás. A mangueira estava rachada. Eles trocaram e testaram antes de liberar.',
       interval '52 days', interval '8 minutes', interval '4 hours'),
      -- Elevador
      ('00000000-0000-0000-0000-00000000e103', '00000000-0000-0000-0000-00000000c102',
       '00000000-0000-0000-0000-00000000a115', '5511900000105',
       'Elevador social', 'Elevador parou entre o térreo e o 1º andar com um morador dentro.',
       'Falei com o morador pelo interfone e chamei a assistência, sem forçar a porta. O técnico tirou ele bem e trocou o sensor da porta. Depois testou e liberou.',
       interval '27 days', interval '4 minutes', interval '2 hours'),
      ('00000000-0000-0000-0000-00000000e104', '00000000-0000-0000-0000-00000000c101',
       '00000000-0000-0000-0000-00000000a113', '5511900000101',
       'Elevador de serviço', 'Elevador de serviço travou no 5º andar com duas pessoas presas.',
       'Desliguei o uso do elevador, fiquei falando com as pessoas e chamei a assistência e os bombeiros. Todo mundo saiu bem. Só liberei depois do conserto e do teste do técnico.',
       interval '61 days', interval '5 minutes', interval '5 hours'),
      -- Infiltração
      ('00000000-0000-0000-0000-00000000e105', '00000000-0000-0000-0000-00000000c101',
       '00000000-0000-0000-0000-00000000a112', '5511900000101',
       'Garagem', 'Infiltração no teto da garagem, com água pingando perto das vagas.',
       'Isolei as vagas e vi que o ralo de cima estava entupido. Limpei o ralo, e o pedreiro refez a vedação. Olhei de novo depois da chuva e não pingou mais.',
       interval '40 days', interval '2 hours', interval '6 days'),
      ('00000000-0000-0000-0000-00000000e106', '00000000-0000-0000-0000-00000000c103',
       '00000000-0000-0000-0000-00000000a118', '5511900000107',
       'Salão de festas', 'Água escorrendo pela parede do salão de festas quando chove.',
       'Afastei as mesas e chamei a empresa para arrumar a calha, que estava solta. Vedaram a parede também. Choveu depois e ficou seco.',
       interval '47 days', interval '3 hours', interval '5 days'),
      -- Lâmpada
      ('00000000-0000-0000-0000-00000000e107', '00000000-0000-0000-0000-00000000c102',
       '00000000-0000-0000-0000-00000000a116', '5511900000103',
       'Corredor do 4º andar', 'Lâmpada do corredor do 4º andar queimada.',
       'Desliguei o disjuntor e troquei a lâmpada por uma de LED. O soquete também estava ruim e foi trocado. Testei e ficou acendendo normal.',
       interval '19 days', interval '5 hours', interval '1 day'),
      ('00000000-0000-0000-0000-00000000e108', '00000000-0000-0000-0000-00000000c103',
       '00000000-0000-0000-0000-00000000a119', '5511900000107',
       'Rua interna, perto da casa 3', 'Lâmpada do poste perto da casa 3 fica piscando à noite.',
       'Chamei o eletricista porque precisava mexer no poste. Ele desligou a energia, trocou a lâmpada e o relé. Conferi à noite e parou de piscar.',
       interval '23 days', interval '4 hours', interval '2 days')
    ) as casos (
      id, condominio_id, morador_id, celular, local, descricao, comentario,
      idade, ate_delegar, ate_concluir
    )
  loop
    v_criada := now() - c.idade;
    v_delegada := v_criada + c.ate_delegar;
    v_concluida := v_criada + c.ate_concluir;

    insert into public.ocorrencias (
      id, condominio_id, registrado_por, local, descricao, status, origem,
      created_at, updated_at, concluido_em
    ) values (
      c.id, c.condominio_id, c.morador_id, c.local, c.descricao, 'concluido', 'aplicativo',
      v_criada, v_concluida, v_concluida
    )
    on conflict (id) do nothing;

    -- Este caso já existe: não mexe na delegação nem no histórico dele.
    if not found then
      continue;
    end if;

    -- Como em delegar_ocorrencia, só funcionário ativo recebe a tarefa.
    select f.id into v_funcionario
    from public.funcionarios f
    where f.condominio_id = c.condominio_id and f.celular = c.celular and f.ativo
    order by f.created_at desc
    limit 1;
    if v_funcionario is null then
      raise exception 'Funcionário ativo % não encontrado no condomínio %: nenhum caso foi criado.',
        c.celular, c.condominio_id;
    end if;

    insert into public.delegacoes (
      ocorrencia_id, condominio_id, funcionario_id, token_hash, situacao, comentario,
      criado_por, created_at, concluida_em
    ) values (
      c.id, c.condominio_id, v_funcionario,
      extensions.digest(extensions.gen_random_bytes(32), 'sha256'), 'concluida', c.comentario,
      v_gestora, v_delegada, v_concluida
    );

    -- Mesmo histórico de delegar_ocorrencia e concluir_tarefa: quem conclui pelo link não tem
    -- conta (autor nulo), com o mesmo horário da delegação, que é o que o painel compara.
    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo, created_at)
    values
      (c.id, v_gestora, 'novo', 'delegado', v_delegada),
      (c.id, null, 'delegado', 'concluido', v_concluida);
  end loop;

  -- Os comentários são fictícios e escritos para ajudar casos parecidos: podem aparecer na
  -- página da tarefa (SQUAD1-118). A coluna só existe depois da SQUAD1-118; antes dela, nada
  -- muda. Vale também para os casos que já existiam, então rodar o bloco de novo depois da 118
  -- marca os que ficaram sem.
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'delegacoes'
      and column_name = 'comentario_compartilhavel'
  ) then
    execute $marcar$
      update public.delegacoes
      set comentario_compartilhavel = true
      where situacao = 'concluida'
        and comentario is not null
        and not comentario_compartilhavel
        and ocorrencia_id in (
          '00000000-0000-0000-0000-00000000e101', '00000000-0000-0000-0000-00000000e102',
          '00000000-0000-0000-0000-00000000e103', '00000000-0000-0000-0000-00000000e104',
          '00000000-0000-0000-0000-00000000e105', '00000000-0000-0000-0000-00000000e106',
          '00000000-0000-0000-0000-00000000e107', '00000000-0000-0000-0000-00000000e108'
        )
    $marcar$;
  end if;
end
$casos$;

-- Alertas fictícios para conferir o isolamento entre os gestores sem acionar o WhatsApp.
insert into public.alertas_urgentes (ocorrencia_id, condominio_id, situacao, detalhe, finalizado_em)
select id, condominio_id, 'simulado', 'Alerta de demonstração.', now()
from public.ocorrencias
where id = '00000000-0000-0000-0000-00000000e101'
   or (condominio_id = '00000000-0000-0000-0000-00000000c002'
     and registrado_por = '00000000-0000-0000-0000-00000000a003'
     and local = 'Portão principal')
on conflict (ocorrencia_id) do nothing;

-- ===========================================================================
-- Funcionários da demo final (SQUAD1-150). Só no banco local: na stage e na produção eles são
-- cadastrados pela tela de Funcionários (SQUAD1-71), antes de rodar o bloco abaixo.
-- Quem já existia com outro nome é renomeado; o celular continua o mesmo.
-- ===========================================================================
update public.funcionarios set nome = 'Sebastião Ramos'
where condominio_id = '00000000-0000-0000-0000-00000000c101' and nome = 'Sebastião Moura';
update public.funcionarios set nome = 'Marcos Lima'
where condominio_id = '00000000-0000-0000-0000-00000000c101' and nome = 'Cláudia Reis';
update public.funcionarios set nome = 'Rosana Dias', funcao = 'Porteira'
where condominio_id = '00000000-0000-0000-0000-00000000c102' and nome = 'Renan Duarte';

-- Acácias e Ouro Preto nascem no bloco abaixo; aqui entram antes, para os funcionários.
insert into public.condominios (id, nome, cnpj, criado_por) values
  ('00000000-0000-0000-0000-00000000c104', 'Residencial das Acácias', '64444444000107', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000c105', 'Edifício Ouro Preto', '65555555000145', '00000000-0000-0000-0000-00000000a101')
on conflict (id) do nothing;
insert into public.vinculos (usuario_id, condominio_id, tipo, aprovado_por) values
  ('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c104', 'gestor', '00000000-0000-0000-0000-00000000a101'),
  ('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c105', 'gestor', '00000000-0000-0000-0000-00000000a101');

select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c101',
  'Cleide Souza', '5511900000108', 'Faxineira');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102',
  'Valdir Nunes', '5511900000109', 'Zelador');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c102',
  'Edson Prado', '5511900000110', 'Manutenção');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c103',
  'Edson Prado', '5511900000110', 'Manutenção');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c103',
  'Joana Ferreira', '5511900000111', 'Porteira');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c104',
  'Gilberto Alves', '5511900000112', 'Zelador');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c104',
  'Simone Rocha', '5511900000113', 'Faxineira');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c105',
  'Antônio Melo', '5511900000114', 'Zelador');
select pg_temp.cadastrar_funcionario('00000000-0000-0000-0000-00000000a101', '00000000-0000-0000-0000-00000000c105',
  'Fátima Costa', '5511900000115', 'Porteira');

-- ===========================================================================
-- Base da demo final (SQUAD1-150): cinco condomínios da Helena, moradores, cadastros
-- pendentes, 27 ocorrências abertas e 3 casos concluídos de temas novos.
-- Regras em docs/decisoes/2026-12-08-squad1-150-seed-da-demo-final.md.
--
-- Este bloco roda sozinho. Na stage e na produção, rode só ele no SQL Editor, nunca o arquivo
-- inteiro: primeiro na stage, depois na produção, e só depois de cadastrar os funcionários pela
-- tela. Os IDs são fixos: rodar de novo não duplica nem altera o que já foi criado.
--
-- Aprovações, status e delegações passam pelas funções de verdade, em nome da Helena.
-- Prioridade, categoria e embedding ficam de fora: quem preenche é o ai-service.
-- Os celulares de verdade (Helena e Juliana) ficam fora do repositório: supabase/demo/.
--
-- Senha das contas novas: cada uma nasce com uma senha aleatória que ninguém sabe (o repositório
-- é público). A senha123 vem só no banco local, pelo update logo depois do bloco, que nunca roda
-- na nuvem.
-- ===========================================================================
do $demo150$
declare
  v_gestora constant uuid := '00000000-0000-0000-0000-00000000a101';
  v_claims_antes text := current_setting('request.jwt.claims', true);
  m record;
  o record;
  c record;
  v_solicitacao uuid;
  v_imovel uuid;
  v_id uuid;
  v_funcionario uuid;
  v_criada timestamptz;
  v_delegada timestamptz;
  v_concluida timestamptz;
begin
  -- As funções de verdade conferem auth.uid(): até o fim do bloco, quem age é a Helena.
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', v_gestora, 'role', 'authenticated')::text, true);

  -- Síndica e condomínios. Ipê Amarelo e Vila das Palmeiras são renomeados (mesmos IDs, mesmos
  -- casos parecidos); Acácias e Ouro Preto são novos.
  update public.profiles set nome = 'Helena Moura' where id = v_gestora;
  update public.condominios set nome = 'Residencial Jardim Botânico'
  where id = '00000000-0000-0000-0000-00000000c102';
  update public.condominios set nome = 'Condomínio Serra Verde'
  where id = '00000000-0000-0000-0000-00000000c103';

  insert into public.condominios (id, nome, cnpj, criado_por) values
    ('00000000-0000-0000-0000-00000000c104', 'Residencial das Acácias', '64444444000107', v_gestora),
    ('00000000-0000-0000-0000-00000000c105', 'Edifício Ouro Preto', '65555555000145', v_gestora)
  on conflict (id) do nothing;
  insert into public.vinculos (usuario_id, condominio_id, tipo, aprovado_por)
  select v_gestora, x.id, 'gestor', v_gestora
  from (values ('00000000-0000-0000-0000-00000000c104'::uuid), ('00000000-0000-0000-0000-00000000c105'::uuid)) x (id)
  where not exists (
    select 1 from public.vinculos v
    where v.usuario_id = v_gestora and v.condominio_id = x.id and v.tipo = 'gestor' and v.status = 'ativo'
  );

  -- Cadastros pendentes que já existiam com outro nome (o e-mail de login não muda).
  update public.profiles set nome = 'Beatriz Gomes' where id = '00000000-0000-0000-0000-00000000a121';
  update public.solicitacoes_vinculo set bloco_solicitado = 'A', unidade_solicitada = '501'
  where solicitante_id = '00000000-0000-0000-0000-00000000a121' and status = 'pendente';
  update public.profiles set nome = 'Lucas Andrade' where id = '00000000-0000-0000-0000-00000000a122';
  update public.solicitacoes_vinculo set bloco_solicitado = 'A', unidade_solicitada = '102'
  where solicitante_id = '00000000-0000-0000-0000-00000000a122' and status = 'pendente';
  update public.profiles set nome = 'Priscila Martins' where id = '00000000-0000-0000-0000-00000000a123';
  update public.solicitacoes_vinculo set bloco_solicitado = '', unidade_solicitada = '204'
  where solicitante_id = '00000000-0000-0000-0000-00000000a123' and status = 'pendente';

  -- Moradores novos. O gatilho handle_new_user cria o perfil e o pedido pendente; os aprovados
  -- passam por aprovar_solicitacao_vinculo, como se a Helena clicasse em "Aprovar".
  -- Celulares fictícios (55 11 90000-03xx). A Juliana recebe o eSIM da Júlia pelo script de
  -- supabase/demo/, fora do repositório.
  for m in
    select *
    from (values
      ('00000000-0000-0000-0000-00000000a131'::uuid, 'Juliana Costa', 'morador.juliana.costa', '5511900000315', '00000000-0000-0000-0000-00000000c101'::uuid, 'A', '301', true),
      ('00000000-0000-0000-0000-00000000a132', 'Pedro Henrique Lopes', 'morador.pedro', '5511900000316', '00000000-0000-0000-0000-00000000c101', 'A', '305', true),
      ('00000000-0000-0000-0000-00000000a133', 'Marta Oliveira', 'morador.marta', '5511900000317', '00000000-0000-0000-0000-00000000c101', 'A', '303', true),
      ('00000000-0000-0000-0000-00000000a134', 'Ana Paula Reis', 'morador.anapaula', '5511900000318', '00000000-0000-0000-0000-00000000c101', 'A', '102', true),
      ('00000000-0000-0000-0000-00000000a135', 'Rogério Campos', 'morador.rogerio', '5511900000319', '00000000-0000-0000-0000-00000000c101', 'A', '704', true),
      ('00000000-0000-0000-0000-00000000a136', 'Carla Mendes', 'morador.carla', '5511900000320', '00000000-0000-0000-0000-00000000c102', 'B', '201', true),
      ('00000000-0000-0000-0000-00000000a137', 'Rafael Torres', 'morador.rafael', '5511900000321', '00000000-0000-0000-0000-00000000c102', 'B', '302', true),
      ('00000000-0000-0000-0000-00000000a138', 'Mariana Freitas', 'morador.mariana', '5511900000322', '00000000-0000-0000-0000-00000000c102', 'B', '104', true),
      ('00000000-0000-0000-0000-00000000a139', 'Lúcia Barros', 'morador.luciabarros', '5511900000323', '00000000-0000-0000-0000-00000000c102', 'B', '403', true),
      ('00000000-0000-0000-0000-00000000a140', 'Jorge Santana', 'morador.jorge', '5511900000324', '00000000-0000-0000-0000-00000000c102', 'B', '303', true),
      ('00000000-0000-0000-0000-00000000a141', 'Paulo Vieira', 'morador.paulo', '5511900000325', '00000000-0000-0000-0000-00000000c103', '', '501', true),
      ('00000000-0000-0000-0000-00000000a142', 'Débora Lins', 'morador.debora', '5511900000326', '00000000-0000-0000-0000-00000000c103', '', '802', true),
      ('00000000-0000-0000-0000-00000000a143', 'Sônia Prates', 'morador.soniaprates', '5511900000327', '00000000-0000-0000-0000-00000000c104', '', '12', true),
      ('00000000-0000-0000-0000-00000000a144', 'Fernando Brito', 'morador.fernando', '5511900000328', '00000000-0000-0000-0000-00000000c104', '', '31', true),
      ('00000000-0000-0000-0000-00000000a145', 'Cláudia Neves', 'morador.claudia', '5511900000329', '00000000-0000-0000-0000-00000000c105', '', '604', true),
      ('00000000-0000-0000-0000-00000000a146', 'Hugo Matos', 'morador.hugo', '5511900000330', '00000000-0000-0000-0000-00000000c105', '', '1102', true),
      ('00000000-0000-0000-0000-00000000a147', 'Carlos Eduardo Pinto', 'morador.carloseduardo', '5511900000331', '00000000-0000-0000-0000-00000000c104', '', '22', false),
      ('00000000-0000-0000-0000-00000000a148', 'Roberto Alves', 'morador.robertoalves', '5511900000332', '00000000-0000-0000-0000-00000000c105', '', '701', false)
    ) as moradores (id, nome, login, celular, condominio_id, bloco, unidade, aprovado)
  loop
    insert into auth.users (
      instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
      raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
      confirmation_token, recovery_token, email_change_token_new, email_change
    ) values (
      '00000000-0000-0000-0000-000000000000', m.id, 'authenticated', 'authenticated',
      m.login || '@teste.local',
      extensions.crypt(
        encode(extensions.gen_random_bytes(32), 'base64'),
        extensions.gen_salt('bf')),
      now(),
      '{"provider":"email","providers":["email"]}',
      jsonb_build_object('nome', m.nome, 'tipo_cadastro', 'morador', 'celular', m.celular,
        'condominio_id', m.condominio_id, 'unidade', m.unidade),
      now(), now(), '', '', '', ''
    )
    on conflict (id) do nothing;

    -- Conta já existia: não mexe no cadastro dela.
    if not found then
      continue;
    end if;

    insert into auth.identities (id, user_id, provider_id, provider, identity_data, last_sign_in_at, created_at, updated_at)
    values (
      gen_random_uuid(), m.id, m.id::text, 'email',
      jsonb_build_object('sub', m.id::text, 'email', m.login || '@teste.local', 'email_verified', true),
      now(), now(), now()
    );

    update public.solicitacoes_vinculo
    set bloco_solicitado = m.bloco
    where solicitante_id = m.id and status = 'pendente'
    returning id into v_solicitacao;

    if m.aprovado then
      perform public.aprovar_solicitacao_vinculo(v_solicitacao);
    end if;
  end loop;

  -- Jacarandá: só os dois relatos de gás podem ficar urgentes e abertos. O gás antigo do Carlos
  -- vira o relato #1 (renomear em vez de duplicar); o elevador e a lâmpada da escada são
  -- concluídos pela Helena.
  select vi.imovel_id into v_imovel
  from public.vinculos v
  join public.vinculos_imovel vi on vi.vinculo_id = v.id
  where v.usuario_id = '00000000-0000-0000-0000-00000000a132' and v.status = 'ativo'
  limit 1;

  update public.ocorrencias
  set registrado_por = '00000000-0000-0000-0000-00000000a132',
      imovel_id = v_imovel,
      descricao = 'cheiro de gas no corredor do 3 andar, bem forte, acho q vem do 302'
  where condominio_id = '00000000-0000-0000-0000-00000000c101'
    and descricao = 'Cheiro forte de gás no corredor, perto dos apartamentos 301 e 302.';

  for v_id in
    select oc.id
    from public.ocorrencias oc
    where oc.condominio_id = '00000000-0000-0000-0000-00000000c101'
      and oc.status <> 'concluido'
      and oc.descricao in (
        'Elevador parado entre o 2º e o 3º andar com uma pessoa presa dentro.',
        'Lâmpada da escada queimada entre o 1º e o 2º andar.'
      )
  loop
    perform public.alterar_status_ocorrencia(v_id, 'concluido');
  end loop;

  -- Ocorrências abertas, com o texto do jeito que o morador escreveu. Entram em Novo e sem
  -- prioridade; as marcadas mudam de status pela função de verdade. Delegadas vão para o
  -- zelador ou para a manutenção do condomínio, e o link da tarefa é gerado (o token fica só
  -- com quem delegou, como no painel).
  for o in
    select *
    from (values
      ('00000000-0000-0000-0000-000000150001'::uuid, '00000000-0000-0000-0000-00000000a132'::uuid, 'cheiro de gas no corredor do 3 andar, bem forte, acho q vem do 302', 'novo', null, interval '25 minutes'),
      ('00000000-0000-0000-0000-000000150002', '00000000-0000-0000-0000-00000000a133', 'Boa noite. Estou sentindo cheiro de gás no andar desde cedo, já bati no 302 e ninguém atende.', 'novo', null, interval '15 minutes'),
      ('00000000-0000-0000-0000-000000150003', '00000000-0000-0000-0000-00000000a134', 'a lampada da garagem perto da vaga 14 ta piscando faz uns dias', 'novo', null, interval '2 days 3 hours'),
      ('00000000-0000-0000-0000-000000150004', '00000000-0000-0000-0000-00000000a135', 'Portão da garagem tá demorando pra fechar, fica aberto uns 2 minutos', 'delegado', 'Sebastião Ramos', interval '1 day 5 hours'),
      ('00000000-0000-0000-0000-000000150005', '00000000-0000-0000-0000-00000000a134', 'vazando agua do teto do banheiro, acho q vem do apto de cima', 'novo', null, interval '6 hours'),
      ('00000000-0000-0000-0000-000000150006', '00000000-0000-0000-0000-00000000a135', 'interfone nao toca aqui em casa', 'novo', null, interval '3 days 2 hours'),
      ('00000000-0000-0000-0000-000000150007', '00000000-0000-0000-0000-00000000a136', 'acabou a luz aqui', 'novo', null, interval '50 minutes'),
      ('00000000-0000-0000-0000-000000150008', '00000000-0000-0000-0000-00000000a137', 'Sem luz no bloco B', 'novo', null, interval '48 minutes'),
      ('00000000-0000-0000-0000-000000150009', '00000000-0000-0000-0000-00000000a138', 'alguem sabe o que houve com a energia? a geladeira desligou', 'novo', null, interval '45 minutes'),
      ('00000000-0000-0000-0000-000000150010', '00000000-0000-0000-0000-00000000a139', 'caiu a energia de novo, segunda vez essa semana', 'novo', null, interval '42 minutes'),
      ('00000000-0000-0000-0000-000000150011', '00000000-0000-0000-0000-00000000a140', 'Sem energia no apartamento e no corredor tb', 'novo', null, interval '38 minutes'),
      ('00000000-0000-0000-0000-000000150012', '00000000-0000-0000-0000-00000000a136', 'a agua da piscina ta verde', 'em_andamento', null, interval '2 days 6 hours'),
      ('00000000-0000-0000-0000-000000150013', '00000000-0000-0000-0000-00000000a141', 'tem um fio solto saindo do quadro de luz da garagem, faiscou qdo passei do lado', 'novo', null, interval '1 hour 10 minutes'),
      ('00000000-0000-0000-0000-000000150014', '00000000-0000-0000-0000-00000000a142', 'Elevador social parando entre o 6 e o 7. Hoje fiquei uns minutos presa', 'delegado', 'Edson Prado', interval '20 hours'),
      ('00000000-0000-0000-0000-000000150015', '00000000-0000-0000-0000-00000000a141', 'apareceu mofo na parede da sala, acho q é infiltração', 'novo', null, interval '4 days'),
      ('00000000-0000-0000-0000-000000150016', '00000000-0000-0000-0000-00000000a142', 'lixeira do terreo transbordando, ta com cheiro ruim', 'novo', null, interval '9 hours'),
      ('00000000-0000-0000-0000-000000150017', '00000000-0000-0000-0000-00000000a143', 'cheiro forte de esgoto saindo do ralo da area de servico', 'novo', null, interval '1 day 2 hours'),
      ('00000000-0000-0000-0000-000000150018', '00000000-0000-0000-0000-00000000a144', 'Lâmpada queimada na escada do 3º andar, fica tudo escuro à noite', 'novo', null, interval '2 days'),
      ('00000000-0000-0000-0000-000000150019', '00000000-0000-0000-0000-00000000a143', 'a grade da janela do hall ta solta, as criancas brincam ali', 'em_andamento', null, interval '1 day 8 hours'),
      ('00000000-0000-0000-0000-000000150020', '00000000-0000-0000-0000-00000000a144', 'Tá descendo água pela fachada, acho que é a caixa d''água', 'delegado', 'Gilberto Alves', interval '14 hours'),
      ('00000000-0000-0000-0000-000000150021', '00000000-0000-0000-0000-00000000a143', 'camera do portao de pedestres nao ta gravando', 'novo', null, interval '5 days'),
      ('00000000-0000-0000-0000-000000150022', '00000000-0000-0000-0000-00000000a145', 'Barulho de obra no 802 depois das 18h de novo', 'novo', null, interval '1 day 1 hour'),
      ('00000000-0000-0000-0000-000000150023', '00000000-0000-0000-0000-00000000a146', 'porta corta fogo do 5 andar nao fecha sozinha', 'novo', null, interval '7 hours'),
      ('00000000-0000-0000-0000-000000150024', '00000000-0000-0000-0000-00000000a145', 'Infiltração no teto da garagem pingando em cima dos carros', 'delegado', 'Antônio Melo', interval '3 days 4 hours'),
      ('00000000-0000-0000-0000-000000150025', '00000000-0000-0000-0000-00000000a146', 'bomba da piscina fazendo um barulho alto', 'novo', null, interval '2 days 9 hours'),
      ('00000000-0000-0000-0000-000000150026', '00000000-0000-0000-0000-00000000a145', 'bateram no meu carro na garagem e nao deixaram recado, preciso ver a camera', 'novo', null, interval '11 hours'),
      ('00000000-0000-0000-0000-000000150027', '00000000-0000-0000-0000-00000000a146', 'lampada do salao de festas queimada, tenho festa sabado', 'novo', null, interval '1 day 4 hours')
    ) as abertas (id, morador_id, descricao, status, funcionario, idade)
  loop
    -- O #1 pode ser o gás antigo do Carlos, já renomeado acima: não cria outro.
    if exists (
      select 1 from public.ocorrencias x
      where x.registrado_por = o.morador_id and x.descricao = o.descricao and x.id <> o.id
    ) then
      continue;
    end if;

    select v.condominio_id, vi.imovel_id into c
    from public.vinculos v
    join public.vinculos_imovel vi on vi.vinculo_id = v.id
    where v.usuario_id = o.morador_id and v.tipo = 'morador' and v.status = 'ativo'
    limit 1;
    if c.condominio_id is null then
      raise exception 'Morador % sem vínculo ativo: nenhuma ocorrência foi criada.', o.morador_id;
    end if;

    v_criada := now() - o.idade;
    insert into public.ocorrencias (
      id, condominio_id, registrado_por, imovel_id, descricao, status, origem, created_at, updated_at
    ) values (
      o.id, c.condominio_id, o.morador_id, c.imovel_id, o.descricao, 'novo', 'aplicativo', v_criada, v_criada
    )
    on conflict (id) do nothing;

    -- Ocorrência já existia: não mexe no status nem na delegação dela.
    if not found then
      continue;
    end if;

    if o.status = 'em_andamento' then
      perform public.alterar_status_ocorrencia(o.id, 'em_andamento');
    elsif o.status = 'delegado' then
      select f.id into v_funcionario
      from public.funcionarios f
      where f.condominio_id = c.condominio_id and f.nome = o.funcionario and f.ativo
      order by f.created_at desc
      limit 1;
      if v_funcionario is null then
        raise exception 'Cadastre % no condomínio % pela tela de Funcionários antes de rodar este bloco.',
          o.funcionario, c.condominio_id;
      end if;
      perform public.delegar_ocorrencia(o.id, v_funcionario);
    end if;
  end loop;

  -- Casos concluídos de temas novos (luz, portão e esgoto), no formato dos casos parecidos da
  -- SQUAD1-109: delegação já concluída, com o comentário do funcionário compartilhável. O token
  -- do link nunca existe (o hash é de bytes aleatórios descartados).
  for c in
    select *
    from (values
      ('00000000-0000-0000-0000-00000000e109'::uuid, '00000000-0000-0000-0000-00000000c102'::uuid,
       '00000000-0000-0000-0000-00000000a137'::uuid, 'Valdir Nunes', 'Sem luz no bloco B inteiro',
       'Disjuntor geral do bloco B desarmou por sobrecarga. Religuei, mas caiu de novo. Chamei o eletricista, que trocou o disjuntor. Avisei os moradores no grupo.',
       interval '14 days', interval '10 minutes', interval '5 hours'),
      ('00000000-0000-0000-0000-00000000e110', '00000000-0000-0000-0000-00000000c101',
       '00000000-0000-0000-0000-00000000a135', 'Sebastião Ramos', 'portão da garagem não abre com o controle',
       'Era a bateria do receptor do portão. Troquei e testei com três controles. Tudo funcionando.',
       interval '14 days', interval '1 hour', interval '1 day'),
      ('00000000-0000-0000-0000-00000000e111', '00000000-0000-0000-0000-00000000c104',
       '00000000-0000-0000-0000-00000000a144', 'Gilberto Alves', 'cheiro de esgoto no hall de entrada',
       'Caixa de gordura entupida. Chamei a desentupidora, que limpou a caixa. Deixei agendada limpeza a cada 3 meses.',
       interval '21 days', interval '2 hours', interval '2 days')
    ) as casos (id, condominio_id, morador_id, funcionario, descricao, comentario, idade, ate_delegar, ate_concluir)
  loop
    v_criada := now() - c.idade;
    v_delegada := v_criada + c.ate_delegar;
    v_concluida := v_criada + c.ate_concluir;

    select f.id into v_funcionario
    from public.funcionarios f
    where f.condominio_id = c.condominio_id and f.nome = c.funcionario and f.ativo
    order by f.created_at desc
    limit 1;
    if v_funcionario is null then
      raise exception 'Cadastre % no condomínio % pela tela de Funcionários antes de rodar este bloco.',
        c.funcionario, c.condominio_id;
    end if;

    insert into public.ocorrencias (
      id, condominio_id, registrado_por, descricao, status, origem, created_at, updated_at, concluido_em
    ) values (
      c.id, c.condominio_id, c.morador_id, c.descricao, 'concluido', 'aplicativo',
      v_criada, v_concluida, v_concluida
    )
    on conflict (id) do nothing;

    if not found then
      continue;
    end if;

    insert into public.delegacoes (
      ocorrencia_id, condominio_id, funcionario_id, token_hash, situacao, comentario,
      comentario_compartilhavel, criado_por, created_at, concluida_em
    ) values (
      c.id, c.condominio_id, v_funcionario,
      extensions.digest(extensions.gen_random_bytes(32), 'sha256'), 'concluida', c.comentario,
      true, v_gestora, v_delegada, v_concluida
    );

    insert into public.historico_status (ocorrencia_id, autor_id, status_anterior, status_novo, created_at)
    values
      (c.id, v_gestora, 'novo', 'delegado', v_delegada),
      (c.id, null, 'delegado', 'concluido', v_concluida);
  end loop;

  perform set_config('request.jwt.claims', coalesce(v_claims_antes, ''), true);
end
$demo150$;

-- Só no banco local: as contas novas da SQUAD1-150 com a senha123, como as outras do seed.
-- Na stage e na produção, nunca rode esta linha.
update auth.users
set encrypted_password = extensions.crypt('senha123', extensions.gen_salt('bf'))
where id between '00000000-0000-0000-0000-00000000a131' and '00000000-0000-0000-0000-00000000a148';
