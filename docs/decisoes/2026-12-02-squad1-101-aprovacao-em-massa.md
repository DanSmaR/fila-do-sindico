# Aprovação de cadastros em massa (SQUAD1-101)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Os cadastros aguardando aprovação viram linhas compactas: nome, condomínio e unidade e há quanto tempo pediu. Cada linha tem uma caixa de seleção, Recusar e Aprovar | História SQUAD1-101 |
| O celular ainda não aparece na linha | Decisão da Riane: o celular só existe depois da SQUAD1-104 (#59), que tem um ponto de segurança aberto justamente sobre o gestor ver o celular. Entra depois que a #59 estiver na `develop` |
| "Aprovar selecionados" fica desabilitado sem nada marcado e pede uma confirmação na própria seção ("Aprovar N cadastros?") | Decisão da Riane: aprovar dá acesso ao condomínio |
| Se um cadastro falhar, os outros são aprovados e o que falhou continua na lista, com o motivo | Decisão da Riane |
| Recusar continua pedindo o motivo, na própria linha | Decisão da Riane: o morador lê o motivo |
| Sem cadastro pendente, a seção não aparece. Depois de aprovar o último, fica só o aviso de sucesso | História SQUAD1-101, regra 4 |

## Técnica

| Decisão | Motivo |
| --- | --- |
| A aprovação em massa chama `aprovar_solicitacao_vinculo` um cadastro por vez, sem função nova no banco | Decisão da Riane: a regra continua toda na função que já existe e já foi revisada (regra 5 do AGENTS.md) |
| A sequência fica em `web/src/lib/aprovacaoEmLote.ts`, com testes | A regra de "um falha, os outros seguem" fica testável fora da tela |
| A confirmação é feita na própria seção, sem `window.confirm` | Fica no estilo da tela e funciona no celular |
