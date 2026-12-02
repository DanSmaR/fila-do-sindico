# Casos parecidos no seed da demo (SQUAD1-109)

Data: 01/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| O seed tem 8 ocorrências concluídas fictícias, 2 por tema: gás, elevador, infiltração e lâmpada. Todas ficam nos condomínios da Helena | Decisão da Riane: os casos parecidos só aparecem nos condomínios do mesmo síndico (SQUAD1-98). A ocorrência aberta sobre infiltração é do Aurora, de outro gestor; nos condomínios da Helena, a mais próxima é o vazamento no teto da garagem do Ipê Amarelo |
| Cada caso tem uma delegação já concluída, com o comentário do funcionário, e o histórico Novo → Delegado → Concluído | Decisão da Riane: o painel mostra quem concluiu e o que foi feito a partir da delegação concluída |
| O seed não grava prioridade, categoria, embedding nem decisões da SQUAD1-110 | Decisão da Riane: a classificação precisa vir da IA, como na SQUAD1-89 (cancelada), e decisões de teste entrariam na medição dos acertos da IA |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Os casos são gravados direto nas tabelas, e não por `delegar_ocorrencia` e `concluir_tarefa` | As funções gravam a data de hoje, e o histórico não pode ser corrigido depois (SQUAD1-91). Os casos precisam de datas antigas |
| O `token_hash` é o hash de bytes aleatórios descartados | A coluna é obrigatória, mas nenhum link existe. A delegação também já nasce concluída |
| Os casos ficam num bloco separado no fim do `seed.sql`, com IDs fixos. Se um caso já existe, ele é pulado | O bloco pode rodar de novo sem duplicar nem alterar os casos |
| Os comentários dos 8 casos ficam marcados como compartilháveis (`comentario_compartilhavel`), só se a coluna da SQUAD1-118 já existir. Rodar o bloco de novo depois da 118 marca também os casos que já existiam | Decisão da Riane: os comentários são fictícios e escritos para ajudar casos parecidos. Sem a marcação, eles não aparecem na página da tarefa, porque os casos não passam pela `concluir_tarefa` |
| Na nuvem, roda só esse bloco no SQL Editor: primeiro na stage e, depois dos testes, na produção. Nunca o seed inteiro nem uma migração | O seed inteiro é só para banco novo. Migrações rodam antes do seed: num banco novo, as contas e os condomínios ainda não existiriam |
| Em cada ambiente, rodar depois que a SQUAD1-108 e a SQUAD1-116 chegarem lá | Os casos já nascem concluídos e não passam por uma troca de status: a SQUAD1-116 precisa gerar o embedding deles com o comentário |
