# Sugestão de funcionário e "Eu cuido" na janela de Delegar (SQUAD1-121)

Data: 03/12/2026

## Interface e fluxo da janela de Delegar

| Decisão | Motivo |
| --- | --- |
| Na janela de Delegar, o sugerido ativo aparece no topo já marcado com a etiqueta `"Sugerido"` e o motivo | Facilita a conferência do síndico ao abrir a lista e mantém a escolha de outro funcionário na mesma lista |
| Quando a sugestão não indica ninguém (`funcionario_id` nulo), o motivo aparece em um aviso acima da lista | Explica por que nenhum funcionário foi sugerido (ex.: falta de função compatível no condomínio) sem misturar com funcionários desativados |
| Quando o funcionário sugerido foi desativado, nem o nome nem o motivo antigo aparecem e nenhum rádio abre marcado | Segue a regra de [Sugestão de funcionário (SQUAD1-110)](2026-12-01-squad1-110-sugestao-de-funcionario.md) de esconder sugestão de quem não está ativo |
| O botão `"Eu cuido"` aparece na janela de Delegar mesmo sem funcionários ativos no condomínio | Permite que o síndico assuma qualquer ocorrência delegável, enviando `assumir_ocorrencia` e mostrando `Responsável: você` (ou o nome do gestor) em `Em andamento` e `Concluído` via `responsaveis_gestor` |
