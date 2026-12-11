# ai-service/ — serviço de IA (Python + FastAPI)

Siga também o `AGENTS.md` da raiz.

## Comandos

```bash
uv sync
uv run uvicorn app.main:app --reload --port 8000   # docs em http://localhost:8000/docs
uv run pytest
uv run ruff check . && uv run ruff format .
uv add <pacote>          # nunca pip install
```

## Estrutura

- `app/alerta.py` — `POST /alerta`: alerta de urgente pelo WhatsApp, via Evolution API (SQUAD1-115); simulado fora da prod (`ALERTA_ENVIAR`), uma mensagem a cada 3 s e até 50 por dia
- `app/aviso_morador.py` — `POST /aviso-morador`: aviso no WhatsApp ao morador quando o chamado é encaminhado ou concluído (SQUAD1-130), reaproveitando o envio, o intervalo de 3 s e a cota diária de `app/alerta.py`
- `app/main.py` — rotas (`GET /health`; `POST /classificar`, com o mesmo `X-Webhook-Secret` do webhook)
- `app/webhook.py` — `POST /webhook`: aviso do gatilho do banco (segredo, 202, classificação e embedding em segundo plano); `POST /embedding`: aviso da conclusão (SQUAD1-116); `POST /resumo`: refazer o resumo (SQUAD1-169)
- `app/whatsapp.py` — `POST /whatsapp`: recebe mensagens do WhatsApp pela Evolution API (valida `X-Webhook-Secret`, ignora próprio chip e grupos, trata `@s.whatsapp.net`/`@lid` com 9º dígito e registra em log; SQUAD1-102)
- `app/fotos.py` — fotos do WhatsApp no chamado aberto pelo bot (SQUAD1-162): guarda a referência que chega no webhook e, depois de o chamado abrir, baixa pela Evolution, confere o tipo real e o tamanho, envia ao bucket `fotos_chamados` e anexa por `bot_anexar_foto` (até 3)
- `app/midias.py` — o bot entende áudio e foto (S4.2, SQUAD1-168): baixa pela Evolution e uma chamada à Gemini transcreve ou descreve antes do agente; até 1 minuto de áudio, 2 áudios e 3 fotos por resposta, dentro do teto de chamadas; o que não entende fica com a marca, e áudio não entendido leva o aviso do 193
- `app/ritmo.py` — ritmo do bot no WhatsApp (SQUAD1-143): ignora mensagem repetida ou antiga, espera a pessoa terminar, responde uma vez, mostra "digitando…" enquanto a IA trabalha (SQUAD1-163), avisa que o chamado não foi aberto quando a pessoa não confirma em 10 min (SQUAD1-167) e divide com o alerta os 3 s entre envios; simulado fora da prod (`WHATSAPP_BOT_ENVIAR`)
- `app/pendentes.py` — `POST /classificar-pendentes`: rede de segurança do webhook (até 20 ocorrências sem prioridade e até 20 sem embedding por chamada, em segundo plano)
- `app/bot_agente.py` — agente do bot no WhatsApp (SQUAD1-141): identifica antes, texto fixo para pendente e sem cadastro, conversa pela Gemini só com morador aprovado com contexto e histórico, abre chamado em dois passos, grava a emergência depois da orientação (e garante no código), filtra o que é interno e responde sem a IA quando ela falha
- `app/bot_travas.py` — travas do bot (SQUAD1-148): números permitidos fora da prod, tamanho máximo, 10 mensagens por minuto e 100 por dia, 1 emergência por hora e o filtro de links de fora, prioridade e prazo; o botão de desligar é `WHATSAPP_BOT_LIGADO`
- `app/bot_ferramentas.py` — ferramentas do bot no WhatsApp (`identificar_morador`, `abrir_chamado`, `registrar_emergencia`, `atualizar_chamado`, `consultar_chamados`, `registrar_mensagem_conversa`; SQUAD1-142)
- `app/banco.py` — API REST do Supabase com a chave secreta (ler a ocorrência, chamar
  `gravar_classificacao`)
- `app/schemas.py` — contratos Pydantic de entrada e saída
- `app/simulacao.py` — `POST /bot/simular`: o bot sem o WhatsApp, para os testes (SQUAD1-144); só com `BOT_SIMULACAO` (404 na prod) e o mesmo segredo do `/whatsapp`; as conversas T01 a T29 ficam em `tests/conversas_bot/`
- `app/contrato.py` — urgências e categorias com as descrições (fonte única do contrato)
- `app/classifier.py` — orquestração: trava → Decision 1 → regras de reserva → justificativa
- `app/decisao.py` — System 1: Gemini Decision 1 (Decisions API, `v1beta`)
- `app/resumo.py` — resumo da ocorrência (S4.3, SQUAD1-169): chamada à Gemini separada da do título, depois da classificação e no `POST /resumo` (gatilhos do banco); até 500 caracteres, sem nome, telefone, origem nem prioridade; 10 por hora por ocorrência
- `app/embedding.py` — embedding da ocorrência para os casos parecidos (`gemini-embedding-001`, 768 dimensões), ao registrar e ao concluir (SQUAD1-116)
- `app/justificativa.py` — System 2: frase da justificativa e título curto, numa chamada só (Pydantic AI + Gemini 3.5 Flash Lite)
- `app/sugestao.py` — sugestão de funcionário com motivo, depois da classificação: função que serve para a categoria (Gemini pelo sentido, regra por palavra como reserva) e menos tarefas abertas (SQUAD1-119)
- `app/titulo.py` — título pelas primeiras palavras do relato quando a IA não escreve, e a limpeza de dados pessoais (e-mail, telefone, CPF, unidade) nos dois caminhos (SQUAD1-113)
- `app/trava.py` — trava de palavras de risco (força `urgente`) e a comparação por palavra usada
  também pelas regras
- `app/config.py` — variáveis de ambiente via `pydantic-settings`
- `tests/` — pytest com `TestClient`

## Padrões

- O contrato de saída (`urgencia`, `categoria`, `justificativa`) é usado pelo banco e pelo
  front. Mudar um campo exige combinar com o time e atualizar a migração e o front juntos.
- A `justificativa` é para o gestor ler: uma frase clara, em português.
- Chamadas ao LLM usam saída estruturada validada pelo schema Pydantic. Nunca faça parse de
  texto livre.
- Toda rota nova tem teste. Mudou o prompt? Rode a avaliação com o conjunto de exemplos antes
  de abrir a PR (a partir da Sprint 2).
- Chaves (`LLM_API_KEY`, `WEBHOOK_SECRET`, `SUPABASE_SECRET_KEY`) só em `.env`; atualize o
  `.env.example`. A chave secreta do Supabase (papel `service_role`) existe só aqui no servidor,
  nunca no front. A chave nova (`sb_secret_...`) vai só no cabeçalho `apikey`.
- Passou a ler uma tabela nova pela REST (inclusive num embed como `classificacoes_ia(id)`)?
  A migração precisa de `grant select on public.<tabela> to service_role`.
  Sem ele, projetos novos do Supabase respondem 403 (SQUAD1-94).
- Urgência só com os valores do banco: `urgente`, `alta`, `normal`, `baixa` (SQUAD1-56).
- Type hints em tudo; formatação pelo ruff.
