# ai-service

Serviço de IA da Fila do Síndico (Python + FastAPI). Classifica cada ocorrência nova com o
Gemini Decision 1 e explica a urgência com o Gemini 3.5 Flash Lite. As regras por palavra-chave
ficam de reserva (veja [Classificação](#classificação)).

## Rodar

```bash
cd ai-service
uv sync                         # instala as dependências
cp .env.example .env            # preencha quando houver chaves
uv run uvicorn app.main:app --reload --port 8000
```

Documentação interativa: http://localhost:8000/docs

## Testes e lint

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## Produção (Render)

Publicado no Render (plano Free), um serviço por ambiente:

- **stage** (branch `stage`): <https://fila-do-sindico-r38q.onrender.com>
- **prod** (branch `prod`, a demo): <https://fila-do-sindico-31lo.onrender.com>

Na `develop`, o serviço roda só local.

- **Imagem:** o Render constrói este `Dockerfile` a partir desta pasta (*Root Directory*
  `ai-service`) e usa o último estágio, o `prod`: sem reload, sem dependências de
  desenvolvimento e com usuário sem privilégios.
- **Health check:** `GET /health`.
- **Variáveis**, cadastradas no painel de cada serviço, nunca no repositório (valores
  diferentes em stage e prod):
  - `PORT=8000`: a porta do uvicorn, para o Render saber para onde mandar as requisições.
  - `WEBHOOK_SECRET`: o mesmo valor cadastrado no Vault do Supabase do mesmo ambiente.
  - `EVOLUTION_WEBHOOK_SECRET`: segredo configurado no webhook da Evolution API (`SQUAD1-107`) para validar `X-Webhook-Secret` no `POST /whatsapp`.
  - `SUPABASE_URL` e `SUPABASE_SECRET_KEY`: o projeto do Supabase do mesmo ambiente e a chave
    secreta dele (`sb_secret_...`), para ler a ocorrência e gravar a classificação.
  - `LLM_API_KEY`: chave da API da Gemini. Vazia, só as regras classificam.
  - `ALERTA_ENVIAR`: `true` só na prod; na stage fica `false` (o alerta só é registrado como simulado).
    `EVOLUTION_URL`, `EVOLUTION_API_KEY` e `EVOLUTION_INSTANCIA`: o endereço público da Evolution API, a chave e o nome da instância (SQUAD1-107).
    `APP_URL`: o endereço do front do mesmo ambiente, para o link.
  - `WHATSAPP_BOT_ENVIAR`: `true` só na prod; na stage fica `false` (a resposta do bot fica só no log).
    `WHATSAPP_ESPERA_SEGUNDOS`: quanto o bot espera depois da última mensagem (padrão 4).
    `WHATSAPP_BOT_LIGADO`: `false` desliga o bot (texto fixo, sem a Gemini e sem o banco).
    `WHATSAPP_NUMEROS_PERMITIDOS`: fora da prod, só esses números falam com o bot (separados por vírgula; vazio, ninguém).
    `LLM_MODELO_BOT` e `LLM_TIMEOUT_BOT_SEGUNDOS`: modelo do agente do bot e o tempo limite de uma resposta (padrões `gemini-3.5-flash-lite` e 30 s).
    `BOT_SIMULACAO`: `false` na stage e na prod; `true` só no local (veja "Simulação do bot").
- **Dorme depois de 15 minutos sem uso** e leva cerca de 1 minuto para voltar. Antes de uma
  demo, abra <https://fila-do-sindico-31lo.onrender.com/health> para acordá-lo.

A configuração completa está no README da raiz, seção Deploy.

## Webhook

O gatilho do banco chama `POST /webhook` a cada ocorrência nova (contrato na SQUAD1-59):

1. Confere o `X-Webhook-Secret` (comparação de tempo constante). Segredo errado, ausente ou
   `WEBHOOK_SECRET` vazio no servidor: **401**.
2. Responde **202** sem corpo, na hora.
3. Em segundo plano: lê a descrição e o local **no banco** pelo `id` (o texto do corpo não é
   usado), ignora a ocorrência que já tem classificação, classifica e grava pela função
   `gravar_classificacao`, com a `origem` e o `modelo_versao` que o `classificar()` devolve.

Falhas ficam no log, e a ocorrência continua em "Aguardando triagem".

### Alerta de urgente

Quando a prioridade vira Urgente, o banco cria um alerta (SQUAD1-106) e chama `POST /alerta` com o `id` do alerta (SQUAD1-115).
Regras em `docs/decisoes/2026-12-02-squad1-115-alerta-pela-evolution.md`.

1. Mesmo `X-Webhook-Secret` do webhook.
   Sem ele: **401**.
   Responde **202** sem corpo, na hora.
2. Em segundo plano, lê os dados pela função `dados_do_alerta`.
   Alerta que já não está pendente é ignorado.
3. Com `ALERTA_ENVIAR` falso (local e stage), registra **simulado** e nada sai.
4. Na prod, manda pela Evolution API (`POST /message/sendText/<instância>`) uma mensagem para cada síndico ativo com celular:

   ```
   🚨 *URGENTE · Edifício Jacarandá*
   Cheiro forte de gás no corredor do 3º andar
   Categoria: Segurança
   Local: corredor do 3º andar
   Relatado por Juliana Costa · há 5 min

   Abra no Sindicondo:
   <APP_URL>/quadro?ocorrencia=<id>
   ```

   Do morador, só o nome e o local (SQUAD1-174).
   Categoria e local só aparecem quando existem.
   O celular vai só com dígitos: `55`, DDD e o 9º dígito.
5. Antes de enviar, reserva o alerta no banco (`reservar_alerta`): `pendente` vira `enviando` e as mensagens entram na conta do dia de uma vez.
   Aviso repetido não reenvia.
   Limites, para o chip não ser banido: uma mensagem a cada 3 segundos (um alerta por vez, no máximo 60 s de espera pela vez) e 50 por dia.
   Passou do limite, o alerta fica como **falha**, com o motivo.
6. Registra **enviado** ou **falha** pela função `registrar_alerta`, com o código HTTP do erro, nunca o número nem o texto.
   Número sem WhatsApp (a Evolution responde 400 com `exists: false`) fica como falha `NumeroSemWhatsApp`.
   A falha não afeta a ocorrência.

Nome, título, local e condomínio entram numa linha só, sem links, sem formatação do WhatsApp e com tamanho limitado.
Sem título curto, o alerta diz o tipo de emergência que o bot detecta no relato, com texto fixo: "Incêndio relatado", "Vazamento de gás relatado" ou "Pessoa presa no elevador".
Sem título nem emergência, diz "Nova ocorrência urgente".
O relato chega do banco só para essa detecção e nunca entra no texto.
O serviço roda com um processo só: não use `--workers` nem `WEB_CONCURRENCY`.

Os testes não chamam a Evolution: usam um `httpx.MockTransport` e um relógio falso.

### Aviso ao morador

Quando uma ocorrência do formulário (`aplicativo`) ou do WhatsApp (`whatsapp` com morador identificado) recebe responsável (delegação ou "Eu cuido") ou é concluída, o banco cria um pedido em `avisos_morador` (no máximo 1 `encaminhada` e 1 `concluida` por ocorrência, inclusive em grupos) e chama `POST /aviso-morador` com `{id}` (SQUAD1-130).

1. Mesmo `X-Webhook-Secret` (**401** se inválido) e resposta **202** imediata sem corpo.
2. Fora da prod (`ALERTA_ENVIAR` falso), registra **simulado** sem enviar.
3. Na prod, compartilha o lock, o intervalo de 3 segundos entre mensagens e a cota diária de 50 envios do chip com `app/alerta.py`, enviando pela Evolution API ao celular normalizado do morador (`*Sindicondo · <Condomínio>*`, título curto sem número, texto do status e link `<APP_URL>/minhas-ocorrencias`). Nunca mostra prioridade, funcionário nem comentário.

### Classificar pendentes

Rede de segurança para quando o aviso se perde (ai-service fora do ar, reinício no meio da
classificação, Vault sem configuração). Ao abrir o painel, o front chama a função do banco
`classificar_pendentes()`, que chama `POST /classificar-pendentes` pelo `pg_net`:

1. Mesmo `X-Webhook-Secret` do webhook. Sem ele: **401**.
2. Responde **202** sem corpo, na hora.
3. Em segundo plano: lista até **20** ocorrências com `urgencia_atual` vazia, das mais antigas
   para as mais novas (as que o gestor classificou à mão já ficam de fora), e passa cada uma
   pelo mesmo caminho do webhook. Se uma rodada já está em andamento, a nova não começa.
4. Depois, com `LLM_API_KEY`, gera até **20** embeddings que faltam (veja "Embedding").

### Embedding

Para os casos parecidos (SQUAD1-116, história SQUAD1-98).
Regras em `docs/decisoes/2026-12-02-squad1-116-embeddings.md`.

- **Ao registrar:** depois de gravar a classificação, o webhook gera o embedding de "Local" e "Problema" (o relato).
  Nada de quem relatou.
- **Ao concluir:** o gatilho `embedding_ao_concluir` chama `POST /embedding` com `{id}` (mesmo segredo, **202**).
  O embedding é gerado de novo, agora com "O que foi feito" (o comentário da delegação concluída, sem e-mail, CPF, telefone e número de unidade).
  O gatilho avisa no máximo uma vez a cada 10 minutos por ocorrência.
- **Falha:** fica no log, com o código HTTP quando vem do banco, e a ocorrência segue normal.
  O "classificar pendentes" gera depois o que faltou, inclusive os casos da demo, que já nascem concluídos: o banco passa a chamá-lo também quando falta embedding.
- Modelo `gemini-embedding-001` (`LLM_MODELO_EMBEDDING`), 768 dimensões, vetor normalizado.
  Sem `LLM_API_KEY`, nada é gerado.
- Lê o texto por `dados_do_embedding` e grava por `gravar_embedding_ocorrencia`; a tabela, a gravação e a busca são da SQUAD1-108.

### Resumo da ocorrência

S4.3 (SQUAD1-169), regras 1 a 7. Regras em `docs/decisoes/2026-12-10-squad1-169-resumo-da-ocorrencia.md`.

- **Ao registrar:** depois da classificação, da sugestão e do embedding, uma chamada à Gemini (separada da do título) escreve o resumo e grava em `resumos_ocorrencia`.
- **Ao mudar:** os gatilhos do banco chamam `POST /resumo` com `{id}` (mesmo segredo do `/webhook`, **202**) quando o bot complementa o chamado ou a síndica junta ou tira relatos.
  Num grupo, o resumo é da principal e considera todos os relatos.
- **Entrada:** `dados_do_resumo` (local, relato, quando chegou e a conversa do WhatsApp, sem nome, celular, origem nem prioridade).
- **Saída:** até 500 caracteres, sem telefone, e-mail nem aspas (`app/resumo.py`).
- **Limites:** o banco avisa no máximo 1 vez por minuto por ocorrência; aqui, no máximo 10 resumos por hora por ocorrência e 30 no total; se nada mudou desde o último, não chama a Gemini.
- **Falha:** fica no log e continua o resumo anterior (ou nenhum: a janela mostra as mensagens abertas).
  Sem `LLM_API_KEY`, nada é gerado.
- Modelo `LLM_MODELO_RESUMO` (padrão `gemini-3.5-flash-lite`), tempo limite `LLM_TIMEOUT_RESUMO_SEGUNDOS` (20).

### Recebimento do WhatsApp (Evolution API)

Rota `POST /whatsapp` que prepara o recebimento de mensagens para a S4.1 (`SQUAD1-102`, usando Evolution API conforme `SQUAD1-146`).
Regras em `docs/decisoes/2026-12-05-squad1-102-recebimento-whatsapp.md`.

1. Na Evolution API (conectada ao `stage`), o webhook de eventos `messages.upsert` aponta para `<URL do ai-service no Render>/whatsapp` (`POST`) enviando o cabeçalho `X-Webhook-Secret`.
2. O serviço confere `X-Webhook-Secret` contra `EVOLUTION_WEBHOOK_SECRET`. Segredo ausente ou inválido: **401**.
3. Ignora eventos que não sejam mensagens recebidas, mensagens do próprio chip (`fromMe: true`) e grupos/transmissões (`@g.us`, `@broadcast`).
4. Extrai e normaliza o remetente brasileiro com o 9º dígito (`+55` + DDD + `9` + 8 dígitos), tratando tanto `@s.whatsapp.net` quanto o formato novo `@lid` (`remoteJidAlt` / `senderPn`), no mesmo padrão de `S3.1` e `S3.3`.
5. Registra em log apenas metadados seguros (`id`, celular mascarado, tamanho do texto e tipo de mídia) e devolve **202** na hora.
6. A mensagem com celular e texto vai para o ritmo do bot (`app/ritmo.py`, `SQUAD1-143`): repetida (mesmo `id`) ou com mais de 2 minutos é ignorada.
   O bot espera `WHATSAPP_ESPERA_SEGUNDOS` depois da última mensagem do mesmo celular e responde uma vez só, com todas juntas.
   O envio divide a vez com o alerta: no mínimo 3 s entre mensagens do chip.
   Se a resposta deixa um rascunho de chamado esperando a confirmação e a pessoa não escreve nada em 10 minutos, sai um aviso fixo, sem a Gemini: "Como não tive resposta, não abri o chamado "...". Se quiser abrir, é só me escrever de novo." (`SQUAD1-167`). O rascunho é apagado junto; qualquer mensagem nova cancela o aviso.
   Enquanto a IA prepara a resposta, a pessoa vê "digitando…" (`POST /chat/sendPresence/<instância>`, `SQUAD1-163`), renovado em blocos de 8 s por até 64 s; não é mensagem e não gasta cota da Gemini.
   O log de cada resposta traz o tempo da Gemini, quantas chamadas ela fez e o tempo total depois da espera, sem o texto nem o número.
   Com `WHATSAPP_BOT_ENVIAR` falso (local e stage), a resposta fica só no log.
   Foto, áudio, vídeo, documento e figurinha vão com uma marca (`[audio sem legenda]`, `[imagem com legenda] ...`); vídeo e arquivo, para o agente pedir que a pessoa escreva.
   Áudio e foto são entendidos (`app/midias.py`, S4.2, `SQUAD1-168`): antes do agente, cada um é baixado pela Evolution e uma chamada à Gemini transcreve o áudio ou descreve a foto, e a marca vira o texto (`[áudio] "..."`, `[foto] "..."`).
   Áudio de até 1 minuto, no máximo 2 áudios e 3 fotos por resposta, e cada um conta no teto de chamadas da Gemini; o que não for entendido fica com a marca e o bot pede para escrever, com o aviso dos Bombeiros (193) quando é áudio.
   Texto escrito que imita a marca (`[audio ...]`) perde os colchetes.
   A foto também tem a referência guardada (`app/fotos.py`, `SQUAD1-162`): até 3 fotos do assunto vão junto no chamado que o bot abrir.
   Depois de a resposta sair, cada foto é baixada pela Evolution (`/chat/getBase64FromMediaMessage`), conferida pelo tipo real (JPEG, PNG ou WebP) e pelo tamanho (até 5 MB), enviada ao bucket privado `fotos_chamados` e ligada ao chamado por `bot_anexar_foto`.
   Foto mandada depois de o chamado estar aberto não entra; o gestor vê as fotos na janela da ocorrência.
   Reação e mensagem apagada não vão.
7. Quem responde é o agente do bot (`app/bot_agente.py`, `SQUAD1-141`).
   Ele procura o celular no cadastro antes da IA e só grava pelas ferramentas da `SQUAD1-142`.
   Só morador aprovado fala com a IA; pendente e número sem cadastro recebem um texto fixo.
   Abrir chamado é em dois passos: o rascunho e, numa resposta seguinte, a confirmação.
   Emergência (gás, fogo, fumaça, pessoa presa) de morador aprovado é registrada depois de a orientação sair; se a IA orientou e não registrou, o código registra.
   Se a IA falhar, emergência recebe a orientação fixa da regra 15; o resto recebe o aviso com o link do app.
   Regras em `docs/decisoes/2026-12-08-squad1-141-agente-do-bot.md`.
   As travas (`SQUAD1-148`) ficam em `app/bot_travas.py`: 10 mensagens por minuto e 100 por dia por número, teto geral de 10 respostas por minuto e 300 por dia (a emergência nova de morador aprovado fura o teto), 1 texto por hora para número sem cadastro, 12 chamadas da Gemini por minuto, 1 emergência por hora, até 1.000 caracteres por mensagem, filtro de links de fora, prioridade e prazo, números permitidos fora da prod e o botão de desligar.
   Regras em `docs/decisoes/2026-12-08-squad1-148-travas-do-bot.md`.
   O local do chamado vai sem espaços sobrando e com até 200 caracteres, o mesmo limite do app e do banco (`SQUAD1-172`); se passar, a ferramenta recusa e a IA tenta de novo com um local mais curto.
8. Antes de qualquer demo, chame `GET /health` para acordar o serviço no plano Free do Render.

### Simulação do bot

Rota `POST /bot/simular` para testar o bot sem mandar mensagem pelo WhatsApp (`SQUAD1-144`).
Regras em `docs/decisoes/2026-12-08-squad1-144-testes-do-bot.md`.

1. Só existe com `BOT_SIMULACAO=true` (só no local, numa stack de teste) e `WHATSAPP_BOT_ENVIAR=false` (nunca na prod).
   Desligada, responde **404**, antes de conferir o segredo.
2. Pede o mesmo `X-Webhook-Secret` do `POST /whatsapp` (`EVOLUTION_WEBHOOK_SECRET`). Sem ele: **401**.
3. Corpo: `{"celular": "5511999998888", "mensagens": [{"texto": "...", "midia": "nenhuma"}], "nova_conversa": false}`.
   De 1 a 10 mensagens, que chegam juntas ao agente, como no ritmo.
   `midia` aceita `imagem`, `video`, `audio`, `documento` e `figurinha`, com a mesma marca do WhatsApp.
4. Devolve `{"resposta": "...", "ferramentas": [{"nome", "argumentos", "resultado"}]}`: o texto do bot e as ferramentas que o agente chamou nesta resposta.
5. Nada sai pelo WhatsApp, nem com `WHATSAPP_BOT_ENVIAR=true`.
   O resto é igual ao WhatsApp: a conversa é gravada e a emergência é registrada depois da resposta, pelas funções reais do banco.
6. A conversa continua na chamada seguinte do mesmo celular; `nova_conversa: true` começa do zero.
   Faça uma chamada por celular de cada vez: a rota não passa pelo ritmo, e duas ao mesmo tempo misturam o histórico.

As conversas T01 a T29 da S4.1 rodam por esta rota com `tests/conversas_bot/rodar.py` (veja o README de lá).

## Classificação

O `classificar()` (`app/classifier.py`) segue a proposta "System 1 + System 2" da Sprint 2:

1. **Trava de risco** (`app/trava.py`): gás, choque, fumaça e outras palavras de risco na
   descrição forçam `urgente`. O local não aciona a trava.
2. **System 1, Gemini Decision 1** (`app/decisao.py`): uma chamada à Decisions API (`v1beta`)
   com duas perguntas do tipo `choice`, urgência e categoria. As opções e as descrições de cada
   uma estão em `app/contrato.py`, e essas descrições fazem o papel do prompt. Devolve também
   a confiança (0 a 1), que por enquanto só vai para o log.
3. **Reserva, regras por palavra-chave:** se o Decision 1 der erro, demorar mais que cerca de 3 s ou
   a `LLM_API_KEY` estiver vazia (aí nem tenta chamar), as regras decidem. Elas vão até `alta`:
   quem marca `urgente` é só a trava.
4. **System 2, justificativa** (`app/justificativa.py`): o Gemini 3.5 Flash Lite, pelo Pydantic AI,
   escreve uma frase de até 200 caracteres explicando a urgência final para o gestor. Ele não
   decide nada: recebe a urgência já escolhida. Vão para a Gemini só a descrição e o local.
   A frase não repete nomes, telefones, e-mails, documentos nem números de unidade da descrição
   ou do local, nem fala de quem relatou ou de outras pessoas.
   Só é chamado quando o Decision 1 respondeu: se ele falhou, a Gemini provavelmente está
   fora, e fica a frase da regra ou da trava. Resposta vazia ou longa demais: pede de novo uma
   vez. Com erro ou demora de mais de cerca de 8 s, fica o motivo padrão ("Classificada como
   Alta pela IA.").
5. **Título curto** (SQUAD1-113): na mesma chamada do System 2, a Gemini escreve um título de até 60 caracteres, com o problema e onde ele está ("Cheiro de gás no corredor do 3º andar"), com as mesmas regras de dados pessoais da frase.
   Título longo é cortado em 60 caracteres e não invalida a frase.
   Quando ela não escreve (as regras decidiram, a chamada falhou ou o título veio vazio), o título são as primeiras palavras do relato, cortadas entre palavras e com "…" (`app/titulo.py`).
   Os dois caminhos tiram e-mails, telefones, CPF e números de apartamento, unidade, casa, sala, loja ou cobertura; nomes de pessoas e o número da unidade sem a palavra antes ("no 302") só a instrução da IA evita.
   O título fica em `ResultadoClassificacao.titulo`, fora do contrato do `POST /classificar`, e vai para o banco quando a SQUAD1-105 criar onde guardá-lo.

O que vai para o banco:

| Quem decidiu | `origem` | `modelo_versao` |
| --- | --- | --- |
| Decision 1 | `ia` (`ia+trava` com a trava) | `gemini-decision-1` |
| Regras | `regra` (`regra+trava` com a trava) | `regras-provisorias` |

**Sem `LLM_API_KEY`** (no local, na CI e nos testes), o serviço funciona do mesmo jeito, só
com as regras. A chave sai do [Google AI Studio](https://aistudio.google.com) e fica só no
`.env` ou no painel do Render. Opcionais: `LLM_MODELO_DECISAO` (padrão `gemini-decision-1`),
`LLM_TIMEOUT_SEGUNDOS` (padrão `3`), `LLM_MODELO_JUSTIFICATIVA` (padrão `gemini-3.5-flash-lite`) e
`LLM_TIMEOUT_JUSTIFICATIVA_SEGUNDOS` (padrão `8`).
Para o embedding (SQUAD1-116), também opcionais: `LLM_MODELO_EMBEDDING` (padrão `gemini-embedding-001`) e `LLM_TIMEOUT_EMBEDDING_SEGUNDOS` (padrão `10`).
Sem a chave, também não há embedding.

Nenhum teste chama a Gemini: o `tests/conftest.py` esvazia a chave e liga
`ALLOW_MODEL_REQUESTS = False` do Pydantic AI. Os testes do Decision 1 usam um cliente dublê, e
os da justificativa usam `TestModel` e `FunctionModel`.

### Testar com a Gemini de verdade

1. Crie a chave em <https://aistudio.google.com/apikey> e ponha em `ai-service/.env`
   (`LLM_API_KEY=...`). O `.env` não vai para o Git.
2. Só a justificativa (mostra o erro, se houver):

   ```bash
   uv run python -c "from app.justificativa import justificar; print(justificar('Infiltração no teto do banheiro, pingando no quarto', 'Bloco B, 302', 'alta'))"
   ```

3. A classificação inteira: suba o serviço (`uv run uvicorn app.main:app --reload --port 8000`) e chame com o mesmo segredo do webhook (o `WEBHOOK_SECRET` do `.env`).
   Sem ele, a rota responde **401**: aberta, qualquer pessoa gastaria a cota da Gemini (SQUAD1-125).

   ```bash
   curl -s localhost:8000/classificar -H 'Content-Type: application/json' \
     -H "X-Webhook-Secret: $WEBHOOK_SECRET" \
     -d '{"descricao": "Cheiro forte de gás no corredor", "local": "Bloco A, 3º andar"}'
   ```

   O campo `justificativa` traz a frase da Gemini. Se vier o motivo padrão, o log do uvicorn
   mostra "Justificativa falhou (...)", com o código HTTP e o status do Google (ex.: `404 NOT_FOUND`).

## Sugestão de funcionário

Logo depois de gravar a classificação (pelo webhook ou pelo "classificar pendentes"), o serviço sugere quem do condomínio resolve a ocorrência (SQUAD1-119).
Regras em `docs/decisoes/2026-12-02-squad1-119-sugestao-de-funcionario-no-ai-service.md`.

1. Lê pela função `dados_da_sugestao` o status, a categoria gravada e os funcionários ativos do condomínio, com as tarefas abertas de cada um.
   Fora de Novo, não sugere.
2. A categoria diz que tipo de função serve: zelador ou manutenção para hidráulica, elétrica, estrutura e elevador; porteiro ou zelador para segurança; auxiliar de limpeza ou zelador para limpeza.
   Convivência e "outros" ficam com o síndico, sem funcionário.
3. Como a função é texto livre, a Gemini (`LLM_MODELO_JUSTIFICATIVA`) diz quais funções do condomínio servem, pelo sentido.
   Sem `LLM_API_KEY`, com erro ou demora, uma regra por palavra decide ("Zeladora", "Manutenção predial", "Eletricista" etc.).
4. Entre os que servem, fica quem tem menos tarefas abertas; no empate, o nome em ordem alfabética.
   Ninguém servindo, grava a sugestão sem funcionário, com o motivo.
5. Grava pela `gravar_sugestao_funcionario`.
   Se a sugestão falhar, a classificação continua gravada e o erro fica no log.

Para conferir no banco local:

```sql
select o.descricao, o.categoria_atual, f.nome, f.funcao, s.motivo
from public.sugestoes_funcionario s
join public.ocorrencias o on o.id = s.ocorrencia_id
left join public.funcionarios f on f.id = s.funcionario_id
order by s.created_at desc;
```

## Estrutura

- `app/alerta.py`: `POST /alerta`, o alerta de urgente pelo WhatsApp (veja "Alerta de urgente")
- `app/aviso_morador.py`: `POST /aviso-morador`, aviso no WhatsApp ao morador ao encaminhar ou concluir (veja "Aviso ao morador")
- `app/main.py`: rotas (`GET /health` e `POST /classificar`, este com o mesmo segredo do webhook)
- `app/webhook.py`: `POST /webhook`, o aviso do banco, e `POST /embedding`, o aviso da conclusão
- `app/pendentes.py`: `POST /classificar-pendentes`, a rede de segurança do webhook e dos embeddings
- `app/banco.py`: leitura e listagem das ocorrências e gravação da classificação pela API do Supabase
- `app/contrato.py`: urgências e categorias, com a descrição de cada uma (fonte única)
- `app/schemas.py`: contratos de entrada e saída (urgência, categoria, justificativa, origem)
- `app/simulacao.py`: `POST /bot/simular`, o bot sem o WhatsApp, para os testes (veja "Simulação do bot")
- `app/classifier.py`: orquestração da classificação e as regras de reserva
- `app/decisao.py`: System 1, a chamada ao Gemini Decision 1
- `app/embedding.py`: embedding da ocorrência para os casos parecidos (veja "Embedding")
- `app/justificativa.py`: System 2, a frase da justificativa e o título curto (Pydantic AI + Gemini 3.5 Flash Lite)
- `app/sugestao.py`: sugestão de funcionário com motivo, logo depois da classificação (veja "Sugestão de funcionário")
- `app/titulo.py`: título pelas primeiras palavras do relato e a limpeza de dados pessoais do título
- `app/trava.py`: trava de palavras de risco (força urgência `urgente`)
- `app/whatsapp.py`: recebimento e registro das mensagens do WhatsApp enviadas pela Evolution API (`POST /whatsapp`)
- `app/config.py`: variáveis de ambiente
- `scripts/`: avaliação da classificação contra o gabarito (`avaliar_gabarito.py` e `metricas.py`)
- `tests/conversas_bot/`: as conversas de teste do bot (T01 a T29), os dados, o roteiro e os resultados (veja o README de lá)
- `tests/gabarito/`: o gabarito de relatos rotulados e os resultados das rodadas (veja o README de lá)

## Trava de palavras de risco

Antes de qualquer classificação, `app/trava.py` procura na **descrição** (nunca no local)
termos de risco. Se achar, a urgência vira `urgente`, a categoria continua a da classificação e
a justificativa cita o termo ("Trava de risco: a descrição menciona 'gás'.").

- Termos: gás (e "gases"), choque, elétrica, fumaça, vazamento grave, rachadura, fogo e incêndio.
- Pessoa presa no elevador: "preso", "presa", "presos" ou "presas" **e** "elevador" na mesma
  descrição, em qualquer ordem.
- Sem diferenciar maiúsculas e acentos, com plural ("rachaduras", "choques") e só palavra
  inteira ("gasto", "vagas" e "desgaste" não disparam).
- Exceções (`EXCECOES`): expressões em que a palavra tem outro sentido, como "fumaça de cigarro" e "choque de realidade", não disparam.
  Um risco real na mesma frase continua disparando, e o Decision 1 lê o texto original e pode marcar `urgente`.
- Equipamentos de incêndio (extintor de incêndio, porta corta-fogo e escada de incêndio) também são exceções: a IA decide, e o mínimo é `alta`.
  O mínimo é um piso no código, depois do Decision 1 (normal ou baixa sobe para alta), e não uma frase no prompt.

As regras provisórias (`app/classifier.py`) usam a mesma comparação por palavra e as mesmas exceções.
Equipamento de incêndio nas regras dá `seguranca` / `alta`.
Decisões em `docs/decisoes/2026-11-25-squad1-58-trava-de-palavras-de-risco.md` e `docs/decisoes/2026-11-26-squad1-88-excecoes-da-trava.md`.
