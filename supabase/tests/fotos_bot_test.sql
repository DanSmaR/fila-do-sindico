begin;

create extension if not exists pgtap with schema extensions;
select plan(22);

-- SQUAD1-162: fotos do WhatsApp no chamado aberto pelo bot.
-- Contas do seed:
--   gestor.aurora: 00000000-0000-0000-0000-00000000a002 (Condomínio Aurora c001)
--   gestor.bosque: 00000000-0000-0000-0000-00000000a003 (Residencial Bosque c002)
--   morador.ana:   00000000-0000-0000-0000-00000000a005 (aprovada Aurora c001, 5511900000301)
--   morador.carlos:00000000-0000-0000-0000-00000000a111 (aprovado Jacarandá c101, 5511900000303)

-- ---------------------------------------------------------------------------
-- 1. Bucket privado, só imagem, até 5 MB
-- ---------------------------------------------------------------------------

select results_eq(
  $$select public, file_size_limit, allowed_mime_types from storage.buckets where id = 'fotos_chamados'$$,
  $$values (false, 5242880::bigint, array['image/jpeg', 'image/png', 'image/webp'])$$,
  'bucket fotos_chamados é privado, até 5 MB, só JPEG, PNG e WebP'
);

-- ---------------------------------------------------------------------------
-- 2. Só a service_role chama bot_anexar_foto
-- ---------------------------------------------------------------------------

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a005","role":"authenticated"}';
select throws_like(
  $$select public.bot_anexar_foto('5511900000301', gen_random_uuid(), 'x', 'image/jpeg', 10)$$,
  '%permission denied%',
  'authenticated não pode chamar bot_anexar_foto'
);
set local role anon;
select throws_like(
  $$select public.bot_anexar_foto('5511900000301', gen_random_uuid(), 'x', 'image/jpeg', 10)$$,
  '%permission denied%',
  'anon não pode chamar bot_anexar_foto'
);

-- ---------------------------------------------------------------------------
-- 3. Anexar no chamado que o bot acabou de abrir
-- ---------------------------------------------------------------------------

set local role service_role;
create temporary table t_chamado on commit drop as
select (public.bot_abrir_chamado('5511900000301', 'Infiltração na parede', 'Hall do bloco 1')
  ->> 'ocorrencia_id')::uuid as id;
grant select on t_chamado to authenticated, anon;

select lives_ok(
  format(
    $$select public.bot_anexar_foto('+55 11 90000-0301', %L, %L, 'image/jpeg', 120000)$$,
    (select id from t_chamado),
    (select id from t_chamado)::text || '/11111111-1111-1111-1111-111111111111.jpg'
  ),
  'anexa a 1ª foto no chamado da própria pessoa (celular em outro formato)'
);
select lives_ok(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/png', 300000)$$,
    (select id from t_chamado),
    (select id from t_chamado)::text || '/22222222-2222-2222-2222-222222222222.png'
  ),
  'anexa a 2ª foto'
);
select lives_ok(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/webp', 5242880)$$,
    (select id from t_chamado),
    (select id from t_chamado)::text || '/33333333-3333-3333-3333-333333333333.webp'
  ),
  'anexa a 3ª foto, com 5 MB exatos'
);
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_chamado),
    (select id from t_chamado)::text || '/44444444-4444-4444-4444-444444444444.jpg'
  ),
  '%já tem 3 fotos%',
  'a 4ª foto é recusada'
);
select is(
  (select count(*)::int from public.anexos where ocorrencia_id = (select id from t_chamado)),
  3,
  'o chamado ficou com 3 anexos'
);

-- ---------------------------------------------------------------------------
-- 4. Recusas: outra pessoa, tipo, tamanho, caminho, chamado do app e chamado antigo
-- ---------------------------------------------------------------------------

create temporary table t_outro on commit drop as
select (public.bot_abrir_chamado('5511900000301', 'Lâmpada queimada', 'Garagem, vaga 3')
  ->> 'ocorrencia_id')::uuid as id;

select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000303', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_outro),
    (select id from t_outro)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%Chamado inválido%',
  'outro morador não anexa foto no chamado da Ana'
);
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'application/pdf', 1000)$$,
    (select id from t_outro),
    (select id from t_outro)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%JPEG, PNG ou WebP%',
  'recusa tipo que não é imagem'
);
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 5242881)$$,
    (select id from t_outro),
    (select id from t_outro)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%5 MB%',
  'recusa foto acima de 5 MB'
);
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_outro),
    (select id from t_chamado)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%Caminho da foto inválido%',
  'recusa caminho na pasta de outro chamado'
);
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_outro),
    (select id from t_outro)::text || '/../55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%Caminho da foto inválido%',
  'recusa caminho com ../'
);

-- Chamado que a Ana registrou pelo app: o bot não anexa.
reset role;
create temporary table t_app on commit drop as
with nova as (
  insert into public.ocorrencias (condominio_id, registrado_por, relatado_por, local, descricao, origem)
  values (
    '00000000-0000-0000-0000-00000000c001', '00000000-0000-0000-0000-00000000a005',
    '00000000-0000-0000-0000-00000000a005', 'Portão', 'Portão travado', 'aplicativo'
  )
  returning id
)
select id from nova;
grant select on t_app to service_role;
set local role service_role;
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_app),
    (select id from t_app)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%Chamado inválido%',
  'não anexa em chamado registrado pelo app'
);

-- Chamado do bot aberto há mais de 1 hora.
reset role;
update public.ocorrencias set created_at = now() - interval '2 hours'
where id = (select id from t_outro);
set local role service_role;
select throws_like(
  format(
    $$select public.bot_anexar_foto('5511900000301', %L, %L, 'image/jpeg', 1000)$$,
    (select id from t_outro),
    (select id from t_outro)::text || '/55555555-5555-5555-5555-555555555555.jpg'
  ),
  '%Chamado inválido%',
  'não anexa em chamado aberto há mais de 1 hora'
);

-- ---------------------------------------------------------------------------
-- 5. Leitura das fotos no Storage
-- ---------------------------------------------------------------------------

reset role;
insert into storage.objects (bucket_id, name)
select 'fotos_chamados', a.storage_path
from public.anexos a where a.ocorrencia_id = (select id from t_chamado);
-- Um arquivo no bucket sem linha em anexos (ex.: upload que falhou no meio): ninguém lê.
insert into storage.objects (bucket_id, name)
values ('fotos_chamados', (select id from t_chamado)::text || '/99999999-9999-9999-9999-999999999999.jpg');

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a002","role":"authenticated"}';
select is(
  (select count(*)::int from storage.objects where bucket_id = 'fotos_chamados'),
  3,
  'gestor do condomínio vê as 3 fotos do chamado, e não o arquivo sem anexo'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003","role":"authenticated"}';
select is(
  (select count(*)::int from storage.objects where bucket_id = 'fotos_chamados'),
  0,
  'gestor de outro condomínio não vê nenhuma foto'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a005","role":"authenticated"}';
select is(
  (select count(*)::int from storage.objects where bucket_id = 'fotos_chamados'),
  3,
  'a moradora que registrou vê as próprias fotos'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a111","role":"authenticated"}';
select is(
  (select count(*)::int from storage.objects where bucket_id = 'fotos_chamados'),
  0,
  'outro morador não vê nenhuma foto'
);

select throws_matching(
  $$insert into storage.objects (bucket_id, name) values ('fotos_chamados', 'qualquer/coisa.jpg')$$,
  'row-level security|permission denied',
  'authenticated não envia arquivo para o bucket'
);

set local role anon;
select is(
  (select count(*)::int from storage.objects where bucket_id = 'fotos_chamados'),
  0,
  'anon não vê nenhuma foto'
);

-- ---------------------------------------------------------------------------
-- 6. Ninguém de fora do service_role grava em anexos direto
-- ---------------------------------------------------------------------------

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a005","role":"authenticated"}';
select throws_matching(
  format(
    $$insert into public.anexos (ocorrencia_id, storage_path, nome_original) values (%L, 'x/y.jpg', 'y')$$,
    (select id from t_chamado)
  ),
  'row-level security|permission denied',
  'morador não grava em anexos direto'
);

select * from finish();
rollback;
