begin;

create extension if not exists pgtap with schema extensions;
select plan(4);

-- Os vetores unitários de teste reproduzem as similaridades do reteste sem chamar a Gemini.
with casos(sufixo, condominio, descricao, status, x, y, z) as (
  values
    ('1581', 'c001', 'Fio caído soltando faíscas', 'novo', 1.0, 0.0, 0.0),
    ('1582', 'c001', 'Reparo de fio', 'concluido', 0.9466, 0.0, -sqrt(1 - 0.9466 ^ 2)),
    ('1583', 'c001', 'Troca de lâmpada', 'concluido', 0.8629, sqrt(1 - 0.8629 ^ 2), 0.0),
    ('1584', 'c001', 'Reparo de cano', 'concluido', 0.8334, 0.0, -sqrt(1 - 0.8334 ^ 2)),
    ('1585', 'c001', 'Lâmpadas do corredor queimadas', 'novo', 0.75, 0.47909996, 0.45602985),
    ('1586', 'c002', 'Reparo de fio fora da carteira', 'concluido', 1.0, 0.0, 0.0),
    ('1587', 'c001', 'Cheiro de gás no Jacarandá', 'novo', 1.0, 0.0, 0.0),
    ('1588', 'c001', 'Reparo de gás perto dos medidores', 'concluido', 0.8802, sqrt(1 - 0.8802 ^ 2), 0.0)
), inseridas as (
  insert into public.ocorrencias (id, condominio_id, registrado_por, descricao, status, origem, concluido_em)
  select ('00000000-0000-0000-0000-00000000' || sufixo)::uuid,
         ('00000000-0000-0000-0000-00000000' || condominio)::uuid,
         '00000000-0000-0000-0000-00000000a002', descricao, status, 'vistoria',
         case when status = 'concluido' then now() end
  from casos
  returning id, condominio_id
)
insert into public.embeddings_ocorrencia (ocorrencia_id, condominio_id, embedding, modelo)
select i.id, i.condominio_id,
       (array_fill(0::numeric, array[762])
        || case when c.sufixo in ('1587', '1588')
                then array[c.x, c.y, c.z, 0, 0, 0]
                else array[0, 0, 0, c.x, c.y, c.z]
           end)::extensions.vector,
       'teste-squad1-158'
from inseridas i
join casos c on right(i.id::text, 4) = c.sufixo;

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a002"}';

select is(
  array(select descricao from public.buscar_casos_parecidos('00000000-0000-0000-0000-000000001581')),
  array['Reparo de fio'],
  'Mantém o fio e exclui lâmpada, cano e o fio idêntico de outra carteira'
);

select is(
  array(select descricao from public.buscar_casos_parecidos('00000000-0000-0000-0000-000000001585')),
  array['Troca de lâmpada'],
  'Lâmpadas do corredor encontram a troca de lâmpada com similaridade de 88,93%'
);

select is(
  array(select descricao from public.buscar_casos_parecidos('00000000-0000-0000-0000-000000001587')),
  array['Reparo de gás perto dos medidores'],
  'Gás do Jacarandá encontra o reparo com similaridade de 88,02%'
);

set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a003"}';

select is_empty(
  $$select * from public.buscar_casos_parecidos('00000000-0000-0000-0000-000000001581')$$,
  'Gestor de outra carteira não consulta a ocorrência alvo'
);

select * from finish();
rollback;
