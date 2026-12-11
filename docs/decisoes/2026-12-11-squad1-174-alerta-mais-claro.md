# SQUAD1-174: alerta de urgente mais claro no WhatsApp da síndica

Data: 11/12/2026. Decisões da Riane.

## Problema

Quando o bot registra uma emergência (fogo, gás, pessoa presa), a ocorrência vira Urgente na hora, antes de a IA gerar o título curto.
O alerta saía como "Nova ocorrência urgente", sem dizer o que aconteceu nem onde.

## Decisões

| Decisão | Motivo |
| --- | --- |
| A categoria entra numa linha "Categoria: [nome]", com acento ("Segurança", "Hidráulica"...) | Texto fixo do sistema, sem risco; a síndica sabe o tipo de problema de cara |
| O local informado entra numa linha "Local: [local]", com a mesma limpeza do nome: uma linha, sem links nem formatação do WhatsApp, até 80 caracteres | Muda a decisão da SQUAD1-115, que só levava o nome do morador: sem o local, a síndica não sabe para onde ir |
| Categoria e local só aparecem quando existem | Linha vazia não ajuda |
| Sem título curto, a segunda linha é o tipo de emergência detectado pelo bot, com texto fixo: "Incêndio relatado", "Vazamento de gás relatado", "Pessoa presa no elevador" (mais de um, ligados por "e") | Nada escrito pelo morador entra; a detecção é a mesma da regra 15 do bot |
| Sem título nem emergência, continua "Nova ocorrência urgente" | Mesmo texto da SQUAD1-115 |
| `dados_do_alerta` passa a entregar `categoria`, `local` e `descricao`, e continua só para a `service_role` | A descrição serve só para detectar a emergência no ai-service e nunca entra no texto (teste `test_descricao_nunca_entra_no_alerta`) |
| Visual: "🚨 *URGENTE · [condomínio]*" no topo, uma linha em branco e o link numa linha própria, depois de "Abra no Sindicondo:" | O alerta chama mais atenção e o link fica fácil de tocar |
