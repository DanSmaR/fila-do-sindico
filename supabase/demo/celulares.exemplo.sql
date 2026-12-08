-- Celulares de verdade da demo final (SQUAD1-150). Ficam fora do repositório.
--
-- 1. Copie este arquivo para supabase/demo/celulares.sql (o .gitignore já ignora esse nome).
-- 2. Preencha os números, só dígitos, no formato 55 + DDD + 9 + 8 dígitos (ex.: 5511912345678).
--    Campo vazio é pulado.
-- 3. Rode depois do seed (local) ou do bloco da SQUAD1-150 (stage e produção).
--
-- O funcionário do gás: carregue a base, abra o gás do Jacarandá como a Helena, veja quem a
-- sugestão de quem resolve apontou e coloque o nome dele aqui, com o celular de alguém do grupo
-- que tenha WhatsApp. Sem WhatsApp no número, a mensagem pronta da delegação não abre.

do $celulares$
declare
  v_helena text := '';               -- síndica Helena: número da Júlia
  v_juliana text := '';              -- moradora Juliana Costa: eSIM da Júlia
  v_funcionario_nome text := '';     -- funcionário sugerido no gás do Jacarandá
  v_funcionario_celular text := '';  -- celular com WhatsApp de alguém do grupo
begin
  if v_helena <> '' then
    update public.profiles set celular = v_helena
    where id = '00000000-0000-0000-0000-00000000a101';
  end if;

  if v_juliana <> '' then
    update public.profiles set celular = v_juliana
    where id = '00000000-0000-0000-0000-00000000a131';
  end if;

  if v_funcionario_nome <> '' and v_funcionario_celular <> '' then
    update public.funcionarios set celular = v_funcionario_celular
    where condominio_id = '00000000-0000-0000-0000-00000000c101'
      and nome = v_funcionario_nome
      and ativo;
    if not found then
      raise exception 'Funcionário ativo % não encontrado no Edifício Jacarandá.', v_funcionario_nome;
    end if;
  end if;
end
$celulares$;
