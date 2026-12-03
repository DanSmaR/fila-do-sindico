# Sugestão de funcionário, decisão do síndico e "Eu cuido" (SQUAD1-110)

Data: 01/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| "Eu cuido" vale em Novo, Em andamento e Delegado, nunca em Concluído. A ocorrência vai para Em andamento, com o síndico como responsável. Se estava delegada, o link do funcionário deixa de valer | Decisão da Riane. A história (SQUAD1-99) põe o botão na janela de Delegar, que abre nesses status; o link segue a regra da SQUAD1-72 |
| "Eu cuido" complementa o "assumir de volta" de [Link de delegação](2026-11-23-link-de-delegacao-us-3.md): mudar o status continua revogando o link, mas só o "Eu cuido" define um responsável | Decisão da Riane: a regra antiga continua valendo |
| O síndico deixa de ser o responsável quando a ocorrência é delegada ou volta para Novo. Se ela for concluída, o nome dele continua registrado | Decisão da Riane: mostra quem cuida agora e, depois da conclusão, quem cuidou |
| Mudar só o status para Em andamento não define um responsável | Decisão da Riane: só o "Eu cuido" define o síndico como responsável |
| Cada decisão guarda o resultado: `enviou_sugerido`, `trocou`, `assumiu` ou `sem_sugestao`. Delegar sem haver um funcionário sugerido é `sem_sugestao`, e "Eu cuido" é sempre `assumiu` | Decisão da Riane: registrar como "trocou" daria a impressão de que o síndico recusou uma sugestão que não existiu |
| Todas as decisões ficam guardadas. Para medir os acertos da IA, vale só a primeira de cada ocorrência | Decisão da Riane: as trocas seguintes podem ter outros motivos, como a folga do funcionário |
| A sugestão só pode ser gravada com a ocorrência em Novo. Cada sugestão nova é outra linha, e vale a mais recente. Se o funcionário for desativado, ela não é mostrada e não conta na decisão | Decisão da Riane: mantém o histórico e não sugere quem não pode receber a tarefa |
| No card, a sugestão aparece só em Novo. Na janela de Delegar, aparece sempre que ela abrir, se o funcionário sugerido continuar ativo | Decisão da Riane: a história pede a janela com o sugerido marcado, e o banco compara a escolha com a sugestão em qualquer status que permita delegar. Assim, "trocou" não conta uma sugestão que a janela deixou de mostrar por causa do status. Se uma sugestão nova chegar com a tela já aberta, ainda pode haver diferença |
| Ao reabrir uma ocorrência de Concluído para Em andamento, o síndico responsável continua | Decisão da Riane: o responsável só sai em Novo e em Delegado |
| Se o responsável deixar de ser gestor, perde o acesso, mas o nome dele fica até outro gestor assumir ou até a ocorrência ser delegada ou voltar para Novo | Decisão da Riane: o registro não dá acesso, e outro gestor pode assumir |
| Só o gestor ativo do condomínio lê as sugestões, as decisões e o responsável. Morador, visitante e admin não leem | Mesmo acesso de `funcionarios` e `delegacoes` |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Tabelas novas `sugestoes_funcionario` e `decisoes_responsavel`, só de inserção, com os gatilhos da SQUAD1-91. A tabela `decisoes` não muda | Sugestão da história (tabela nova, só de acréscimo). O destinatário em `decisoes` é texto livre, sem ligação com `funcionarios` |
| O síndico responsável fica na tabela `responsaveis_gestor`, e não numa coluna de `ocorrencias` | A permissão por coluna vale para todo usuário logado: liberar a coluna para o gestor liberaria também para o morador |
| Um gatilho em `ocorrencias` apaga o responsável quando o status muda para `novo` ou `delegado` | Vale para qualquer função que mude o status, sem recriar `alterar_status_ocorrencia` |
| `delegar_ocorrencia` continua com os mesmos parâmetros. O banco compara o escolhido com o sugerido | O front não informa o resultado, então não consegue registrar um resultado errado. O botão Enviar e a lista usam a mesma função |
| `listar_ocorrencias_gestor` não muda. O front lê a sugestão e o responsável direto das tabelas novas | Evita conflito com a SQUAD1-105, que pode precisar mudar essa função |
