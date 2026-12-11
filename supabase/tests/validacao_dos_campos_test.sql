-- Regras dos campos de texto no banco (SQUAD1-172). Usa os dados do seed: condomínio Aurora (c001),
-- os gestores a002 e a004, o admin a001 e o morador pendente a006. Tudo termina em rollback.
begin;

create extension if not exists pgtap with schema extensions;
select plan(43);

-- Nome de pessoa
select ok(private.nome_de_pessoa_valido('João da Silva'), 'Nome com acento passa');
select ok(private.nome_de_pessoa_valido('Maria D''Ávila'), 'Nome com apóstrofo passa');
select ok(private.nome_de_pessoa_valido('Ana-Clara'), 'Nome com hífen passa');
select ok(not private.nome_de_pessoa_valido('A'), 'Nome de 1 letra não passa');
select ok(not private.nome_de_pessoa_valido(pg_catalog.repeat('a', 101)), 'Nome com 101 letras não passa');
select ok(not private.nome_de_pessoa_valido('Ana 2'), 'Nome com número não passa');
select ok(not private.nome_de_pessoa_valido('@@@'), 'Nome só com símbolos não passa');
select ok(not private.nome_de_pessoa_valido('Ana.'), 'Nome com ponto não passa');

-- CNPJ
select ok(private.cnpj_valido('11222333000181'), 'CNPJ com dígitos certos passa');
select ok(not private.cnpj_valido('11222333000182'), 'CNPJ com dígito errado não passa');
select ok(not private.cnpj_valido('00000000000000'), 'CNPJ repetido não passa');
select ok(not private.cnpj_valido('1122233300018'), 'CNPJ com 13 dígitos não passa');
select ok(private.cnpj_valido('12ABC34501DE35'), 'CNPJ com letras e números (exemplo da Receita) passa');
select ok(not private.cnpj_valido('12ABC34501DE36'), 'CNPJ com letras e dígito errado não passa');
select ok(not private.cnpj_valido('12ABC34501DEA5'), 'CNPJ com letra nos 2 últimos não passa');

-- profiles: o nome entra normalizado e com a regra
update public.profiles set nome = '  Bruno   Costa  '
where id = '00000000-0000-0000-0000-00000000a004';
select is(
  (select nome from public.profiles where id = '00000000-0000-0000-0000-00000000a004'),
  'Bruno Costa',
  'Nome do perfil grava sem espaços sobrando'
);
select throws_ok(
  $$update public.profiles set nome = 'Bruno 123' where id = '00000000-0000-0000-0000-00000000a004'$$,
  '23514', null, 'Perfil não aceita nome com número'
);
select throws_ok(
  $$update public.profiles set nome = '   ' where id = '00000000-0000-0000-0000-00000000a004'$$,
  '23514', null, 'Perfil não aceita nome só com espaços'
);

-- funcionarios
select throws_ok(
  $$insert into public.funcionarios (condominio_id, nome, celular, funcao, criado_por)
    values ('00000000-0000-0000-0000-00000000c001', 'Zé 2', '5511900009991', 'Zelador',
            '00000000-0000-0000-0000-00000000a002')$$,
  '23514', null, 'Funcionário não aceita nome com número'
);

-- condominios
select throws_ok(
  $$insert into public.condominios (nome, cnpj, criado_por)
    values ('Residencial Teste', '11222333000182', '00000000-0000-0000-0000-00000000a002')$$,
  '23514', null, 'Condomínio não aceita CNPJ inválido'
);
select throws_ok(
  $$insert into public.condominios (nome, cnpj, criado_por)
    values ('R', '11222333000181', '00000000-0000-0000-0000-00000000a002')$$,
  '23514', null, 'Condomínio não aceita nome de 1 caractere'
);
select throws_ok(
  $$insert into public.condominios (nome, cnpj, criado_por)
    values (pg_catalog.repeat('a', 121), '11222333000181', '00000000-0000-0000-0000-00000000a002')$$,
  '23514', null, 'Condomínio não aceita nome com mais de 120 caracteres'
);
select lives_ok(
  $$insert into public.condominios (nome, cnpj, criado_por)
    values ('  Residencial   Teste  ', '11222333000181', '00000000-0000-0000-0000-00000000a002')$$,
  'Condomínio com nome e CNPJ válidos entra'
);
select is(
  (select nome from public.condominios where cnpj = '11222333000181'),
  'Residencial Teste',
  'Nome do condomínio grava sem espaços sobrando'
);

-- imoveis e solicitacoes_vinculo
select throws_ok(
  $$insert into public.imoveis (condominio_id, unidade)
    values ('00000000-0000-0000-0000-00000000c001', pg_catalog.repeat('1', 21))$$,
  '23514', null, 'Unidade não aceita mais de 20 caracteres'
);
select throws_ok(
  $$update public.solicitacoes_vinculo set motivo_recusa = pg_catalog.repeat('a', 801)
    where id = (select id from public.solicitacoes_vinculo limit 1)$$,
  '23514', null, 'Motivo da recusa não aceita mais de 800 caracteres'
);

-- ocorrencias
select throws_ok(
  $$update public.ocorrencias set local = pg_catalog.repeat('a', 201)
    where id = (select id from public.ocorrencias limit 1)$$,
  '23514', null, 'Local não aceita mais de 200 caracteres'
);
update public.ocorrencias set local = '  Garagem,   vaga 12 '
where id = (select id from public.ocorrencias order by created_at limit 1);
select is(
  (select local from public.ocorrencias order by created_at limit 1),
  'Garagem, vaga 12',
  'Local grava sem espaços sobrando'
);

-- Linha antiga fora da regra: só o campo escrito ou alterado é conferido (decisão da Riane, 10/12).
alter table public.funcionarios disable trigger funcionarios_conferir_campos;
insert into public.funcionarios (id, condominio_id, nome, celular, funcao, criado_por)
values ('00000000-0000-0000-0000-0000000f1720', '00000000-0000-0000-0000-00000000c001',
        'Zé 2', '5511900009992', 'Zelador', '00000000-0000-0000-0000-00000000a002');
alter table public.funcionarios enable trigger funcionarios_conferir_campos;
select lives_ok(
  $$update public.funcionarios set ativo = false where id = '00000000-0000-0000-0000-0000000f1720'$$,
  'Funcionário antigo com nome fora da regra ainda pode ser desativado'
);
select throws_ok(
  $$update public.funcionarios set nome = 'Zé 3' where id = '00000000-0000-0000-0000-0000000f1720'$$,
  '23514', null, 'Mas trocar o nome por outro fora da regra não passa'
);

-- Tab e quebra de linha na ponta também saem.
update public.ocorrencias set local = E'\t101\n'
where id = (select id from public.ocorrencias order by created_at limit 1);
select is(
  (select local from public.ocorrencias order by created_at limit 1),
  '101',
  'Tab e quebra de linha na ponta do local saem'
);

-- Pedidos antigos fora da regra ainda são aprovados, copiados como estavam (decisão da Riane, 10/12).
alter table public.solicitacoes_vinculo disable trigger solicitacoes_vinculo_conferir_campos;
update public.solicitacoes_vinculo
set unidade_solicitada = 'Apartamento  1202 Torre Norte'
where solicitante_id = '00000000-0000-0000-0000-00000000a006' and status = 'pendente';
alter table public.solicitacoes_vinculo enable trigger solicitacoes_vinculo_conferir_campos;

alter table public.solicitacoes_condominio disable trigger solicitacoes_condominio_conferir_campos;
insert into public.solicitacoes_condominio (id, solicitante_id, nome_condominio, cnpj)
values ('00000000-0000-0000-0000-0000000c1720', '00000000-0000-0000-0000-00000000a004',
        'Condomínio Antigo', '11111111000111');
alter table public.solicitacoes_condominio enable trigger solicitacoes_condominio_conferir_campos;

-- Como usuário logado (pela API): o gatilho funciona sem acesso ao schema private.
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a006","role":"authenticated"}';
select throws_ok(
  $$update public.profiles set nome = 'Bruno 9' where id = '00000000-0000-0000-0000-00000000a006'$$,
  '23514', null, 'Pela API, o nome com número é recusado com a mensagem da regra'
);
select lives_ok(
  $$update public.profiles set nome = 'Bruno  Teixeira' where id = '00000000-0000-0000-0000-00000000a006'$$,
  'Pela API, o nome válido é gravado'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a002","role":"authenticated"}';
select lives_ok(
  $$select public.cadastrar_condominio('Residencial Letras', '12.abc.345/01de-35')$$,
  'Gestor cadastra condomínio com CNPJ de letras e números'
);
select throws_ok(
  $$select public.cadastrar_condominio('Residencial Errado', '12.ABC.345/01DE-36')$$,
  '23514', null, 'Gestor não cadastra condomínio com CNPJ de dígito errado'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003","role":"authenticated"}';
select lives_ok(
  $$select public.aprovar_solicitacao_vinculo(
      (select id from public.solicitacoes_vinculo
       where solicitante_id = '00000000-0000-0000-0000-00000000a006' and status = 'pendente'))$$,
  'Pedido de morador antigo com unidade longa e espaço duplo é aprovado'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a001","role":"authenticated"}';
select lives_ok(
  $$select public.aprovar_solicitacao_condominio('00000000-0000-0000-0000-0000000c1720')$$,
  'Pedido de condomínio antigo com CNPJ inválido é aprovado'
);
select is(
  pg_catalog.current_setting('fila.copiando_pedido', true),
  'off',
  'Depois da aprovação, a cópia do pedido fica desligada'
);
reset role;

-- O atalho da cópia só vale para um pedido pendente com os mesmos dados.
set local fila.copiando_pedido = 'on';
select throws_ok(
  $$insert into public.condominios (nome, cnpj, criado_por)
    values ('Sem Pedido', '11222333000182', '00000000-0000-0000-0000-00000000a002')$$,
  '23514', null, 'Com o atalho ligado, condomínio sem pedido pendente continua conferido'
);
select throws_ok(
  $$insert into public.imoveis (condominio_id, unidade)
    values ('00000000-0000-0000-0000-00000000c001', pg_catalog.repeat('9', 21))$$,
  '23514', null, 'Com o atalho ligado, unidade sem pedido pendente continua conferida'
);
set local fila.copiando_pedido = 'off';

select is(
  (select nome from public.profiles where id = '00000000-0000-0000-0000-00000000a006'),
  'Bruno Teixeira',
  'O nome gravado pela API sai sem espaços sobrando'
);
select is(
  (select cnpj from public.condominios where nome = 'Residencial Letras'),
  '12ABC34501DE35',
  'O CNPJ de letras e números é gravado limpo e em maiúscula'
);
select is(
  (select i.unidade from public.vinculos v
   join public.vinculos_imovel vi on vi.vinculo_id = v.id
   join public.imoveis i on i.id = vi.imovel_id
   where v.usuario_id = '00000000-0000-0000-0000-00000000a006'),
  'Apartamento  1202 Torre Norte',
  'O morador aprovado fica ligado à unidade do pedido, copiada como estava'
);

select * from finish();
rollback;
