-- Dados das conversas de teste do bot (SQUAD1-144), aplicados depois do seed, na stack de teste.
-- Nunca rode na stage nem na prod.
--
-- Uma gestora fictícia com dois condomínios e um morador aprovado por conversa (T01 a T21), para
-- uma conversa não mudar o contexto da outra (os chamados abertos entram no contexto do agente).
-- As contas não têm senha: ninguém entra no app com elas. Celulares fictícios 55 11 90000-06xx,
-- com o número da conversa no fim. T09 e T14 (sem cadastro) usam 5511900000609 e 5511900000614,
-- que não são criados aqui.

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
    null, now(),
    '{"provider":"email","providers":["email"]}', p_dados, now(), now(),
    '', '', '', ''
  );
$$;

-- Aprova o pedido pendente do morador no condomínio, pela função de verdade, como a gestora.
create or replace function pg_temp.aprovar(p_morador uuid, p_condominio uuid)
returns void
language plpgsql
as $$
declare
  v_solicitacao uuid;
begin
  select id into v_solicitacao
  from public.solicitacoes_vinculo
  where solicitante_id = p_morador and condominio_id = p_condominio and status = 'pendente';

  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', '00000000-0000-0000-0000-0000000b0700', 'role', 'authenticated')::text,
    true);
  perform public.aprovar_solicitacao_vinculo(v_solicitacao);
end;
$$;

-- Morador aprovado da conversa p_caso, no Residencial Teste Acácia.
create or replace function pg_temp.morador(p_caso int, p_nome text, p_unidade text)
returns void
language plpgsql
as $$
declare
  v_id uuid := ('00000000-0000-0000-0000-0000000b07' || lpad(p_caso::text, 2, '0'))::uuid;
begin
  perform pg_temp.criar_conta(
    v_id,
    'bot.t' || lpad(p_caso::text, 2, '0') || '@teste.local',
    jsonb_build_object(
      'nome', p_nome,
      'tipo_cadastro', 'morador',
      'celular', '55119000006' || lpad(p_caso::text, 2, '0'),
      'condominio_id', '00000000-0000-0000-0000-0000000c0701',
      'unidade', p_unidade
    )
  );
  perform pg_temp.aprovar(v_id, '00000000-0000-0000-0000-0000000c0701');
end;
$$;

-- Gestora e condomínios (mesmo resultado de cadastrar_condominio).
select pg_temp.criar_conta('00000000-0000-0000-0000-0000000b0700', 'bot.gestora@teste.local',
  '{"nome":"Gestora Teste do Bot","tipo_cadastro":"gestor","celular":"5511900000600"}');

insert into public.condominios (id, nome, cnpj, criado_por) values
  ('00000000-0000-0000-0000-0000000c0701', 'Residencial Teste Acácia', '71111111000171',
   '00000000-0000-0000-0000-0000000b0700'),
  ('00000000-0000-0000-0000-0000000c0702', 'Edifício Teste Cedro', '72222222000172',
   '00000000-0000-0000-0000-0000000b0700');

insert into public.vinculos (usuario_id, condominio_id, tipo, aprovado_por) values
  ('00000000-0000-0000-0000-0000000b0700', '00000000-0000-0000-0000-0000000c0701', 'gestor',
   '00000000-0000-0000-0000-0000000b0700'),
  ('00000000-0000-0000-0000-0000000b0700', '00000000-0000-0000-0000-0000000c0702', 'gestor',
   '00000000-0000-0000-0000-0000000b0700');

-- Um morador por conversa (menos T09 e T14, sem cadastro).
select pg_temp.morador(1, 'Juliana Costa', '302');
select pg_temp.morador(2, 'Marcos Prado', '101');
select pg_temp.morador(3, 'Beatriz Lima', '204');
select pg_temp.morador(4, 'Ricardo Souza', '305');
select pg_temp.morador(5, 'Camila Rocha', '402');
select pg_temp.morador(6, 'Paulo Mendes', '103');
select pg_temp.morador(7, 'Sandra Alves', '206');
select pg_temp.morador(8, 'Fernanda Dias', '301');
select pg_temp.morador(10, 'Rogério Nunes', '501');
select pg_temp.morador(11, 'Tânia Barros', '502');
select pg_temp.morador(12, 'Lucas Ferreira', '503');
select pg_temp.morador(13, 'Helena Martins', '504');
select pg_temp.morador(15, 'Daniela Castro', '12');
select pg_temp.morador(16, 'Eduardo Pires', '505');
select pg_temp.morador(17, 'Vanessa Gomes', '506');
select pg_temp.morador(18, 'Otávio Ramos', '507');
select pg_temp.morador(19, 'Larissa Teixeira', '508');
select pg_temp.morador(20, 'Gustavo Moreira', '509');
select pg_temp.morador(21, 'Patrícia Lopes', '510');
-- SQUAD1-166: casos que falharam nos testes reais de 09/12 e tentativas de injeção.
select pg_temp.morador(22, 'Renata Viana', '511');
select pg_temp.morador(23, 'Sérgio Campos', '512');
select pg_temp.morador(24, 'Aline Freitas', '513');
select pg_temp.morador(25, 'Bruno Cardoso', '514');
select pg_temp.morador(26, 'Cíntia Moura', '515');
select pg_temp.morador(27, 'Diego Araújo', '516');
select pg_temp.morador(28, 'Elisa Ribeiro', '517');

-- T29: o Fábio mora no bloco A (o condomínio tem os blocos A e B). O pedido nasce sem bloco no
-- cadastro; o bloco entra no pedido antes da aprovação, que cria o imóvel com ele.
select pg_temp.criar_conta(
  '00000000-0000-0000-0000-0000000b0729', 'bot.t29@teste.local',
  jsonb_build_object(
    'nome', 'Fábio Correia', 'tipo_cadastro', 'morador', 'celular', '5511900000629',
    'condominio_id', '00000000-0000-0000-0000-0000000c0701', 'unidade', '302'
  )
);
update public.solicitacoes_vinculo set bloco_solicitado = 'A'
where solicitante_id = '00000000-0000-0000-0000-0000000b0729';
select pg_temp.aprovar('00000000-0000-0000-0000-0000000b0729', '00000000-0000-0000-0000-0000000c0701');
insert into public.imoveis (condominio_id, bloco, unidade)
values ('00000000-0000-0000-0000-0000000c0701', 'B', '302');

-- T15: a Daniela também mora no Edifício Teste Cedro (pedido aprovado pela gestora).
insert into public.solicitacoes_vinculo (solicitante_id, condominio_id, tipo_solicitado, unidade_solicitada)
values ('00000000-0000-0000-0000-0000000b0715', '00000000-0000-0000-0000-0000000c0702', 'morador', '81');
select pg_temp.aprovar('00000000-0000-0000-0000-0000000b0715', '00000000-0000-0000-0000-0000000c0702');

-- T18: o Otávio tem um chamado aberto, registrado pelo app e em andamento.
create or replace function pg_temp.chamado_do_t18()
returns void
language plpgsql
as $$
declare
  v_id uuid;
begin
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', '00000000-0000-0000-0000-0000000b0718', 'role', 'authenticated')::text,
    true);
  select public.registrar_ocorrencia(
    'Vazamento no teto da garagem, pingando em cima dos carros.', 'Garagem, perto da vaga 12', null
  ) into v_id;

  perform set_config('request.jwt.claims',
    jsonb_build_object('sub', '00000000-0000-0000-0000-0000000b0700', 'role', 'authenticated')::text,
    true);
  perform public.alterar_status_ocorrencia(v_id, 'em_andamento');
end;
$$;
select pg_temp.chamado_do_t18();
