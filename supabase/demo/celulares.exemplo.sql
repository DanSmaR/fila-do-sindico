-- Celulares de verdade da demo final (SQUAD1-150). Ficam fora do repositório.
--
-- 1. Copie este arquivo para supabase/demo/celulares.sql (o .gitignore já ignora esse nome).
-- 2. Preencha os números, só dígitos, no formato 55 + DDD + 9 + 8 dígitos (ex.: 5511912345678).
--    Campo vazio é pulado.
-- 3. No banco local, rode depois do seed, com v_banco_local = true. Na stage e na produção, deixe
--    false e rode por último, só depois de trocar a senha de todas as contas de teste (o seed é
--    público e usa senha123): o script para se ainda houver conta de teste com essa senha.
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
  v_banco_local boolean := false;    -- true só no banco local (npx supabase start)
begin
  -- Número real não entra em conta com a senha pública do seed.
  if not v_banco_local and exists (
    select 1 from auth.users
    where email like '%@teste.local'
      and encrypted_password = extensions.crypt('senha123', encrypted_password)
  ) then
    raise exception 'Ainda há conta de teste com a senha123. Troque as senhas antes de gravar celulares reais.';
  end if;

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
