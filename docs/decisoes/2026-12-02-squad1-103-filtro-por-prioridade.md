# Filtro por prioridade na fila (SQUAD1-103)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Ao lado de "Mostrar [condomínio]", o seletor "Prioridade": Todas as prioridades, Urgente, Alta, Normal e Baixa. Os dois filtros se combinam e valem para as quatro colunas e para as contagens | História SQUAD1-103 |
| Ocorrência ainda sem prioridade ("Aguardando triagem") só aparece em "Todas as prioridades", sem opção própria | Decisão da Riane: a história lista só as quatro prioridades |
| O filtro não é lembrado ao recarregar a página | Decisão da Riane: igual ao filtro por condomínio ([Filtro por condomínio](2026-11-19-filtro-por-condominio-no-painel.md)) |

## Técnica

| Decisão | Motivo |
| --- | --- |
| O filtro é só de interface, sobre o que o banco já devolveu, numa função própria (`web/src/lib/filtroFila.ts`) com testes | O RLS já devolve só o que o gestor pode ver; a função separada deixa a regra testável |
| A lista e os rótulos das prioridades saíram do `PrioridadeNoCard.tsx` para `web/src/lib/prioridade.ts` | O seletor do card e o filtro usam a mesma lista; arquivo de componente não deve exportar constantes (aviso do lint) |
