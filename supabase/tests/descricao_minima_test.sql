-- Descrição com pelo menos 20 caracteres no app do morador (SQUAD1-171).
begin;

create extension if not exists pgtap with schema extensions;
select plan(8);

-- Segredos do pg_net no cofre (a requisição só sairia no commit; o teste termina em rollback).
do $$
declare
  v_segredo record;
  v_id uuid;
begin
  for v_segredo in select * from (values
    ('ai_service_url', 'http://127.0.0.1:1'),
    ('ai_webhook_secret', 'valor-ficticio-do-teste')
  ) as segredos(nome, valor)
  loop
    select id into v_id from vault.secrets where name = v_segredo.nome;
    if found then
      perform vault.update_secret(v_id, v_segredo.valor);
    else
      perform vault.create_secret(v_segredo.valor, v_segredo.nome);
    end if;
  end loop;
end;
$$;

-- Carlos (a111), morador ativo no Edifício Jacarandá (c101).
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a111","role":"authenticated"}';

select throws_ok(
  $$ select public.registrar_ocorrencia('Lâmpada queimada.') $$,
  '22023',
  'Descreva o problema com pelo menos 20 caracteres.',
  'Morador: descrição com 17 caracteres é recusada'
);

select throws_ok(
  $$ select public.registrar_ocorrencia(repeat('a', 19)) $$,
  '22023',
  'Descreva o problema com pelo menos 20 caracteres.',
  'Morador: 19 caracteres é recusado'
);

select throws_ok(
  $$ select public.registrar_ocorrencia('      ' || repeat('a', 19) || '      ') $$,
  '22023',
  'Descreva o problema com pelo menos 20 caracteres.',
  'Morador: espaços nas pontas não contam'
);

select throws_ok(
  $$ select public.registrar_ocorrencia('   ') $$,
  '22023',
  'Descreva o problema.',
  'Morador: descrição vazia continua com a mensagem de antes'
);

select lives_ok(
  $$ select public.registrar_ocorrencia(repeat('a', 20)) $$,
  'Morador: exatamente 20 caracteres é aceito'
);

select lives_ok(
  $$ select public.registrar_ocorrencia('Lâmpada queimada na escada do bloco A.', 'Escada') $$,
  'Morador: uma frase curta é aceita'
);

select throws_ok(
  $$ select public.registrar_ocorrencia(repeat('a', 801)) $$,
  '22023',
  'A descrição pode ter no máximo 800 caracteres.',
  'Morador: o máximo de 800 continua valendo'
);

-- Helena (a101), gestora do Jacarandá: o mínimo não vale para o registro feito pelo gestor.
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101","role":"authenticated"}';

select lives_ok(
  $$ select public.registrar_ocorrencia_gestor(
       '00000000-0000-0000-0000-00000000c101', 'Portão travado.', 'telefone') $$,
  'Gestor: descrição curta continua aceita (o mínimo é só do app do morador)'
);

select * from finish();
rollback;
