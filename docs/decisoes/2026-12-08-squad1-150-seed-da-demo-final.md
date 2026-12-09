# Seed da demo final (SQUAD1-150)

Data: 08/12/2026

## Conteúdo

| Decisão | Motivo |
| --- | --- |
| Ipê Amarelo vira Residencial Jardim Botânico e Vila das Palmeiras vira Condomínio Serra Verde, com os mesmos IDs. Residencial das Acácias e Edifício Ouro Preto são novos | Decisão da Riane, pela regra da issue "renomear em vez de duplicar". Os casos parecidos da SQUAD1-109 e os testes que usam esses IDs continuam valendo |
| Renomeados onde a pessoa já existia: Helena Prado → Helena Moura, Sebastião Moura → Sebastião Ramos, Cláudia Reis → Marcos Lima, Renan Duarte → Rosana Dias e os três cadastros pendentes (Juliana Alves → Beatriz Gomes, Thiago Barros → Lucas Andrade, Renata Dias → Priscila Martins). O e-mail de login não muda | Decisão da Riane. Mudar o e-mail mexeria no `auth` da stage e da produção sem necessidade |
| Josué, Márcia, Antônio Silveira, Vera e os moradores antigos continuam | Os testes e os casos parecidos da SQUAD1-109 usam esses registros |
| No Jacarandá, o gás antigo do Carlos vira o relato #1 da issue (Pedro Henrique, 305) e continua em Novo. O elevador com pessoa presa e a lâmpada da escada são concluídos pela Helena | Decisão da Riane. Concluir o gás antigo faria ele aparecer primeiro nos casos parecidos do gás da demo, sem comentário do funcionário, e a issue pede que o caso mostrado não seja do Jacarandá |
| No gás, os casos parecidos continuam os da SQUAD1-109. O do Jardim Botânico já conta o que foi feito (registro, janelas, distribuidora, conexão trocada, teste), então o comentário não foi trocado | Regra da issue: trocar só se nenhum dos dois contar bem o que foi feito |
| As ocorrências abertas entram sem local, só com o relato do morador | A issue traz só o relato; o título curto vem da IA |

## Técnica

| Decisão | Motivo |
| --- | --- |
| O bloco da SQUAD1-150 roda sozinho e pode rodar de novo sem duplicar: IDs fixos, `on conflict do nothing` e nada muda em conta ou ocorrência que já existia | Na stage e na produção roda só o bloco no SQL Editor, como o da SQUAD1-109 |
| Aprovações, status e delegações passam por `aprovar_solicitacao_vinculo`, `alterar_status_ocorrencia` e `delegar_ocorrencia`, em nome da Helena | O mesmo resultado do painel, com o histórico de status certo |
| Os funcionários novos entram numa seção só do banco local, antes do bloco. Na nuvem, o bloco para com uma mensagem clara se faltar o funcionário de uma delegação | Combinado da SQUAD1-71: na stage e na produção, funcionário é cadastrado pela tela |
| As delegações abertas (#4, #14, #20 e #24) geram o link pela função de verdade, mas o token não fica guardado | O banco só guarda o hash (SQUAD1-73). Para abrir uma dessas tarefas na demo, delegue de novo pelo painel |
| Os celulares de verdade (Helena, Juliana e o funcionário sugerido no gás) entram por `supabase/demo/celulares.sql`, cópia de `celulares.exemplo.sql`, ignorada pelo git | Regra da issue e regra 6 do `AGENTS.md`: nada real no repositório |
| O reset (`supabase/demo/reset_demo.sql`) não apaga nada: desfaz os grupos do Jacarandá, volta os dois gás para Novo (revogando a delegação) e conclui o que o bot abriu | Decisão da Riane. O histórico de status, a classificação e as decisões não aceitam DELETE (SQUAD1-91), e desligar as travas abriria exceção até na produção |
| As contas novas do bloco nascem com uma senha aleatória que ninguém sabe. A `senha123` vem só no banco local, por um `update` do `seed.sql` depois do bloco, que nunca roda na nuvem | Revisão da #92: o repositório é público, e com a `senha123` as contas novas nasceriam na produção com uma senha conhecida. Decisão da Riane. Moradores e funcionários não entram no app na demo |
| Na stage e na produção, os celulares de verdade entram por último, depois de trocar a senha de todas as contas de teste e derrubar as sessões abertas. O `celulares.sql` para sozinho se ainda houver conta de teste com a `senha123` | Revisão da #92: com a senha pública, os números reais ficariam em contas que qualquer pessoa acessa. Trocar a senha não derruba quem já entrou. Decisão da Riane, para os dois ambientes |
| O reset só mexe nos cinco condomínios da demo (IDs fixos) | Revisão de segurança da #92: com a busca pelos vínculos da Helena, um condomínio novo dela entraria no reset |
| O `.gitignore` ignora qualquer `supabase/demo/celulares*.sql`, menos o exemplo | Revisão de segurança da #92: uma cópia com outro nome (`celulares-prod.sql`) entraria no repositório público com números reais |
| A prioridade confirmada pela Helena e os comentários internos feitos no ensaio continuam depois do reset | As decisões fazem parte do histórico imutável |

## Para rodar na nuvem

Primeiro na stage, depois na produção, nesta ordem:

1. Trocar a senha de todas as contas de teste que já existem (`@teste.local`) por uma senha que só o time sabe. A senha nova não vai para o repositório. Depois, no SQL Editor, conferir e derrubar as sessões abertas:

   ```sql
   -- tem que voltar vazio
   select email from auth.users
   where encrypted_password = extensions.crypt('senha123', encrypted_password);
   -- quem entrou com a senha antiga sai
   delete from auth.refresh_tokens where user_id::uuid in (select id from auth.users where email like '%@teste.local');
   delete from auth.sessions where user_id in (select id from auth.users where email like '%@teste.local');
   ```

   Quem já tinha entrado ainda pode usar o acesso atual por até 1 hora, então o passo 5 só depois desse prazo.
2. Cadastrar os funcionários da issue pela tela de Funcionários, como a Helena.
3. Rodar no SQL Editor só o bloco `do $demo150$ ... $demo150$;` do `seed.sql`, sem o `update` da senha123 que vem logo depois dele. As contas novas nascem com senha aleatória.
4. Classificar as ocorrências novas (o gatilho chama o ai-service; o "classificar pendentes" pega o que faltar) e conferir a coluna "Esperado" da issue.
5. Por último, rodar o `celulares.sql` preenchido, com `v_banco_local = false`. Só depois do passo 1 e de 1 hora da limpeza das sessões; se ainda houver conta de teste com a `senha123`, ele para.

Ao classificar, as ocorrências urgentes disparam o alerta de WhatsApp para o celular da Helena (SQUAD1-106).
Como os celulares de verdade entram no passo 5, os alertas da classificação vão para o celular que a Helena já tinha no ambiente, não para o da Júlia.
