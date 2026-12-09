# Limiar de casos parecidos (SQUAD1-158)

O reteste com `gemini-embedding-001` mostrou que o limiar inicial de 0,72 aceitava problemas distintos.
Para o fio caído soltando faíscas, as similaridades foram 0,9466 para o reparo de fio, 0,8629 para a troca de lâmpada e 0,8334 para o reparo de cano.
Para a lâmpada queimada na garagem, a troca de lâmpada teve similaridade de 0,9510.

A busca compartilhada pelo painel e pelo link da tarefa usa similaridade mínima de 0,88.
Esse corte também mantém a troca de lâmpada para o relato do corredor, com similaridade de 0,8893.
Com o seed da SQUAD1-150 (PR #92), o primeiro relato de gás do Jacarandá encontra o caso concluído do hall perto dos medidores, com similaridade de 0,8802.
O segundo relato de gás fica abaixo do corte, com similaridade de 0,8599 para esse caso concluído.
Na avaliação com 60 chamados fictícios e 20 históricos, o corte de 0,885 retornou sugestões úteis para 34 de 40 relatos reformulados, contra 26 de 40 no corte de 0,90.
No corte de 0,885, 2 dos 60 chamados também retornaram uma sugestão irrelevante.
