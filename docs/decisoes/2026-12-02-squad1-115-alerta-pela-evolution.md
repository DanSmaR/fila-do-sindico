# Alerta de urgente pela Evolution API (SQUAD1-115)

Data: 02/12/2026. Atualizada em 05/12/2026: o envio passou da Twilio para a Evolution API (SQUAD1-146).

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| O alerta vai para todos os síndicos ativos do condomínio que tenham celular. O mesmo número recebe uma vez só | História S3.3: "o celular do síndico do condomínio". Um condomínio pode ter mais de um gestor |
| Texto: "*Urgente · [condomínio]*", o título curto, "Relatado por [nome] · há [tempo]" e "Abrir no Sindicondo: [link]". Sem quem relatou, "Registrado há [tempo]" | História S3.3, regra 4 e o texto esperado do layout |
| Sem título curto, o alerta diz "Nova ocorrência urgente". Nunca usa o relato | História S3.3, regra 5: o relato é texto livre do morador e pode ter unidade, telefone ou nome de vizinhos (revisor-pr) |
| Do morador, só o nome | História S3.3, regra 5 |
| O link é `APP_URL/quadro?ocorrencia=<id>`, o link próprio da janela da ocorrência (SQUAD1-114) | Abre a janela no quadro; sem login, o login volta para o link |
| O celular vai no formato do WhatsApp: +55, DDD e o 9º dígito. Número antigo sem o 9º dígito ganha o 9; o que não é celular fica de fora | História S3.3 e SQUAD1-104, que guarda o celular já com o 9º dígito |
| Fora da prod (`ALERTA_ENVIAR` falso), o alerta fica registrado como simulado e nada é enviado | História S3.3, regra 8 |
| Uma mensagem a cada 3 segundos, para todos os alertas, e até 50 por dia. Se as mensagens de um alerta passariam de 50, nenhuma sai e o alerta fica como falha, com o motivo | A Evolution não tem cota, mas não é a API oficial: volume baixo evita o banimento do chip (SQUAD1-146). O limite do dia é uma proteção e o valor final é do time. Mandar para só parte dos síndicos esconderia a falha |
| Se o envio falhar, o alerta fica como falha e a ocorrência segue normal. Se ao menos um síndico recebeu, fica como enviado, com as falhas no detalhe | História S3.3, regra 6 |
| "Enviado" quer dizer aceito pela Evolution. Número sem WhatsApp volta na hora como erro 400 com `exists: false` e o alerta registra a falha `NumeroSemWhatsApp` | Testado em 05/12 com a Evolution v2.3.7. Não existe join: qualquer número com WhatsApp recebe |
| O detalhe registrado tem só o tipo do erro e o código HTTP, nunca o número, o texto nem a chave | O registro é lido no painel (atividade da S3.2) |
| Nome de quem relatou, título e condomínio entram numa linha só, sem links nem formatação do WhatsApp, cortados em 60 a 80 caracteres | São texto livre: com quebra de linha e link, um morador forjaria uma linha "Abrir no Sindicondo" falsa num alerta oficial (revisão de segurança) |
| **Em aberto:** o limite de 50 por dia é de todos os condomínios juntos. Um morador que registra muitas ocorrências com palavras da trava pode gastar o dia inteiro e os alertas verdadeiros falham | Precisa de limite por condomínio ou por morador, ou de juntar alertas, no banco (SQUAD1-106). Decisão do time |

## Técnica

| Decisão | Motivo |
| --- | --- |
| A Evolution é chamada pelo `httpx`, que o ai-service já usa, sem biblioteca nova: `POST /message/sendText/<instância>` com `{number, text}` e o cabeçalho `apikey`. O número vai só com dígitos (`55`, DDD e o 9º dígito). Tempo limite de 10 s (5 s para conectar) | Uma chamada só e o mesmo jeito de testar do banco (`MockTransport`). A Evolution responde depois de entregar ao WhatsApp e o caminho passa pelo túnel. Enquanto envia, o alerta segura a vez dos outros |
| Antes de enviar, o banco reserva o alerta (`pendente` vira `enviando`) e conta as mensagens no dia, de uma vez só | Aviso repetido, ou um segundo processo, não reenvia e não passa de 50 (revisor-pr). Se o registro falhar depois do envio, o alerta fica em `enviando` e não é reenviado |
| Um alerta por vez no processo, com espera de no máximo 60 s pela vez. Quem não conseguiu fica pendente | Garante os 3 s entre mensagens sem prender todas as threads do serviço numa rajada. Com mais de um processo, os 3 s podem não valer: o serviço roda com um processo só (Dockerfile), sem `--workers` nem `WEB_CONCURRENCY` |
| Alerta que já não está pendente é ignorado, antes de esperar a vez | Um aviso repetido do banco não manda a mensagem duas vezes nem espera à toa |
| Variáveis novas: `ALERTA_ENVIAR` (padrão falso; vazio impede o serviço de subir), `EVOLUTION_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCIA` e `APP_URL`. Os valores da Evolution só no Render | Regra 6 do AGENTS.md. A configuração no Render é da SQUAD1-107 |
| **Pendência:** alerta que ficou pendente (serviço reiniciado, banco fora do ar, sem a vez) não tem rede de segurança, como o "classificar pendentes" | Fica para a SQUAD1-106 ou para outra tarefa |

## Contrato da SQUAD1-106

A SQUAD1-106 já está na `develop` (PR #80), com as funções abaixo.

| Objeto | Formato |
| --- | --- |
| Tabela de alertas | Um alerta por ocorrência (único), com `situacao` (`pendente`, `enviando`, `enviado`, `simulado` ou `falha`), `detalhe` e a quantidade de mensagens. RLS: só o gestor ativo do condomínio lê |
| Gatilho | Quando a urgência vira `urgente` (IA, trava ou síndico), cria o alerta, se ainda não existe, e chama `<ai_service_url>/alerta` com `{id}` do alerta, pelo `pg_net` e com o mesmo segredo do webhook |
| `dados_do_alerta(p_alerta_id uuid) returns jsonb` | Só a `service_role`. `situacao`, `ocorrencia_id`, `nome_condominio`, `titulo` (o título curto da SQUAD1-105, ou nulo; nunca o relato), `relatado_por` (só o nome, ou nulo), `registrado_em` (`timestamptz`) e `celulares` (dos gestores ativos do condomínio, SQUAD1-104). Nulo se não existe |
| `reservar_alerta(p_alerta_id uuid, p_mensagens integer, p_limite_do_dia integer) returns text` | Só a `service_role`. Atômica: se o alerta não está `pendente`, devolve `ocupado`; se as mensagens do dia (`enviando` e `enviado`, no fuso de São Paulo) mais `p_mensagens` passam do limite, `limite`; senão, marca `enviando`, guarda `p_mensagens` e devolve `ok` |
| `registrar_alerta(p_alerta_id uuid, p_situacao text, p_detalhe text, p_mensagens integer)` | Só a `service_role`. Grava o resultado se o alerta estiver `pendente` ou `enviando` |
| `relatado_por` | O nome de quem relatou. Nas origens do gestor (telefone, WhatsApp...) é o nome do morador escolhido, nunca texto livre |
