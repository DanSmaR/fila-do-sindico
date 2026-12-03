# Título curto da ocorrência (SQUAD1-113)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| O título tem no máximo 60 caracteres e diz o problema e onde ele está, como "Cheiro de gás no corredor do 3º andar" | História S3.2 (SQUAD1-96): "até uns 60 caracteres"; o título aparece no card, na janela e no alerta |
| Quando a IA não escreve o título (as regras decidiram, a chamada falhou ou o título veio vazio), ele são as primeiras palavras da primeira linha do relato, cortadas entre palavras e com "…" | História S3.2 e decisão da Riane |
| A IA recebe a mesma regra do motivo (SQUAD1-92): não usar nomes, telefones, e-mails, documentos nem números de unidade | O título vai no alerta (S3.3) e não pode levar dados do morador |
| O código tira e-mails, telefones, CPF e números de apartamento, unidade, casa, sala, loja ou cobertura do título, venha ele da IA ou das primeiras palavras. Andar e bloco ficam. Se a primeira linha só tinha dados pessoais, vale a linha seguinte | Decisão da Riane: segunda proteção para o alerta. Andar e bloco dizem onde está o problema, não quem relatou |
| Nomes de pessoas o código não reconhece. Se a IA falhar com um relato como "Sou a Ana e…", o nome pode aparecer no título | Decisão da Riane: limite conhecido, aceito nesta tarefa |
| O número da unidade sem a palavra antes ("Vazamento no 302") também passa pela limpeza. E números longos que não são telefone ("10.000.000 litros") saem do título | Decisão da Riane: limite conhecido, como os nomes. Tirar todo número de 3 ou 4 dígitos apagaria também anos e outros números do problema |

## Técnica

| Decisão | Motivo |
| --- | --- |
| O título sai da mesma chamada que escreve o motivo da prioridade, como um segundo campo da saída estruturada | Sugestão da história: nenhuma chamada nem cota a mais |
| Título longo ou vazio não invalida a resposta da IA: o código corta em 60 caracteres ou usa as primeiras palavras. Só a frase pede nova tentativa, como antes | Um título ruim não pode apagar uma frase válida do motivo |
| A avaliação com o gabarito (`scripts/avaliar_gabarito.py`) não cobre o título nem a frase: ela mede só a urgência e a categoria, cujo prompt não mudou | O título ainda não foi conferido com a Gemini de verdade |
| O título fica em `ResultadoClassificacao.titulo`, fora da `Classificacao` | O contrato do `POST /classificar` (`urgencia`, `categoria`, `justificativa`) não muda para o banco nem para o front |
| A gravação no banco fica para quando a SQUAD1-105 criar onde guardar o título | A coluna e a função de escrita são da SQUAD1-105 |
