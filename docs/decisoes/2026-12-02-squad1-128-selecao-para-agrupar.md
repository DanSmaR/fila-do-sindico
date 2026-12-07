# Seleção para agrupar ocorrências no quadro (SQUAD1-128)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Os textos são "Selecionar para agrupar", "Cancelar seleção" e "Agrupar ocorrências" | Decisão da Riane: seguir a história SQUAD1-124 |
| A ocorrência de outro condomínio e a concluída aparecem com a caixa desabilitada e o motivo escrito no lugar de "Selecionar" | História SQUAD1-124, regra 2 e cenário "Condomínios diferentes" |
| A barra embaixo aparece com 2 ou mais marcadas e mostra a quantidade, o condomínio e qual fica como principal | História SQUAD1-124, regra 3 |
| Depois de agrupar, aparece o aviso com a coluna em que o grupo ficou, e o card do grupo fica em destaque | Decisão da Riane: a regra 6 sem o botão "Abrir ocorrência", que entra quando a janela da ocorrência existir (SQUAD1-114 e SQUAD1-122) |
| A etiqueta "N relatos" conta a principal junto ("3 relatos" = a principal e mais 2) | História SQUAD1-124, cenário "Agrupar relatos do mesmo problema" |
| A seleção continua valendo quando o gestor muda os filtros | Os filtros são só de interface; o gestor pode procurar os relatos em outra prioridade |

## Técnica

| Decisão | Motivo |
| --- | --- |
| As regras da seleção ficam em `web/src/lib/agrupamento.ts`, com testes | Ficam testáveis fora da tela; a regra de verdade continua em `juntar_ocorrencias` |
| A etiqueta "N relatos" lê `ocorrencias_agrupadas` direto, sem mudar `listar_ocorrencias_gestor` | Só o gestor do condomínio lê a tabela (RLS), e a função da fila não muda de novo |
| Depois de agrupar, o quadro recarrega a fila, os grupos, as delegações e os motivos | A principal pode ganhar prioridade, e a delegação de um relato é revogada |
