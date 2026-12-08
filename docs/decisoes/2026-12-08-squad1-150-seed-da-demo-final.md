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
| A prioridade confirmada pela Helena e os comentários internos feitos no ensaio continuam depois do reset | As decisões fazem parte do histórico imutável |

## Para rodar na nuvem

1. Cadastrar os funcionários da issue pela tela de Funcionários, como a Helena.
2. Na stage, rodar no SQL Editor só o bloco `do $demo150$ ... $demo150$;` do `seed.sql`.
3. Rodar o `celulares.sql` preenchido.
4. Classificar as ocorrências novas (o gatilho chama o ai-service; o "classificar pendentes" pega o que faltar) e conferir a coluna "Esperado" da issue.
5. Repetir na produção, depois de trocar a senha das contas de teste.

Ao classificar, as ocorrências urgentes disparam o alerta de WhatsApp para o celular da Helena (SQUAD1-106).
Com o número da Júlia já gravado, ela recebe esses alertas.
