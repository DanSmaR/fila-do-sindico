# Embeddings ao registrar e concluir a ocorrência (SQUAD1-116)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Modelo `gemini-embedding-001`, com 768 dimensões | Decisão da Riane: usa a mesma chave da Gemini, sem custo novo. 768 é o tamanho da coluna combinado com a SQUAD1-108 |
| Ao registrar, o texto é o local e o relato. Ao concluir, entra também o comentário de conclusão ("O que foi feito") | Decisão da Riane: os casos parecidos mostram o que foi feito, e o comentário ajuda a achar casos resolvidos do mesmo jeito (decisões da SQUAD1-109) |
| Nada de quem relatou, do funcionário nem do condomínio vai para a Gemini | Mesma regra da SQUAD1-85 |
| O comentário do funcionário passa a ir para a Gemini, sem e-mail, CPF, telefone e número de unidade (trocados por "[removido]"). Nomes de pessoas não são reconhecidos | **Em aberto**, como na SQUAD1-85: no plano grátis, o Google pode usar e ler o que é enviado. Antes de usar com moradores reais, o time decide entre o plano pago ou um aviso |
| Se a geração falhar, a ocorrência segue normal. O "classificar pendentes" gera depois o que faltou, até 20 por vez | Decisão da Riane: a mesma rede de segurança da classificação. Pega também os casos da demo da SQUAD1-109, que já nascem concluídos |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Gatilho `embedding_ao_concluir` em `ocorrencias`, só na mudança para `concluido`, avisa `POST /embedding` com o id. Mesmo Vault e mesmo segredo do webhook | Vale para qualquer forma de concluir: pelo link do funcionário ou pelo síndico |
| O ai-service lê o texto pela função `dados_do_embedding`, só da `service_role` | Ele não precisa ler `delegacoes` direto |
| O vetor é normalizado (comprimento 1) e conferido: sem 768 dimensões, não grava | Recomendação do Google para menos de 3072 dimensões; protege a coluna da SQUAD1-108 |
| Nenhuma variável nova obrigatória. `LLM_MODELO_EMBEDDING` e `LLM_TIMEOUT_EMBEDDING_SEGUNDOS` são opcionais | Sem `LLM_API_KEY`, nada é gerado |
| O gatilho avisa no máximo uma vez a cada 10 minutos por ocorrência | Concluir e reabrir em loop gastaria a cota da Gemini, que é a mesma da classificação (revisor-rls). Se um aviso for pulado, o "classificar pendentes" gera o que faltou |
| `classificar_pendentes()` passa a chamar o ai-service também quando falta embedding. A checagem usa a `ocorrencias_sem_embedding` só se ela já existir | Antes, só chamava se houvesse ocorrência sem prioridade, e os casos da demo nunca ganhariam embedding (revisor-rls) |
| Uma abertura do painel pode gerar até 40 embeddings: as até 20 pendentes classificadas e até 20 que faltavam | Fica de olho na cota grátis; a rodada só acontece uma vez por minuto |
| Tanto a checagem do banco quanto a lista do ai-service ignoram ocorrências com menos de 2 minutos | O webhook ainda pode estar classificando: sem a espera, abrir o painel logo depois de registrar classificaria a mesma ocorrência duas vezes (revisão de segurança) |
| Se o embedding do registro terminar depois do da conclusão, grava "sem conclusão" por cima. O próximo "classificar pendentes" corrige | `ocorrencias_sem_embedding` lista também as concluídas sem a conclusão |

## Contrato suposto da SQUAD1-108

Esta tarefa depende da SQUAD1-108, que ainda não existe. O ai-service usa este formato; se a 108
mudar algo, esta PR acompanha.

| Objeto | Formato |
| --- | --- |
| Tabela | `embeddings_ocorrencia (ocorrencia_id, condominio_id, embedding vector(768), modelo, com_conclusao, updated_at)`, uma linha por ocorrência, com RLS e sem acesso direto para `anon`, `authenticated` nem `service_role`. Fica fora de `ocorrencias` porque a permissão por coluna valeria também para o morador (mesmo motivo da SQUAD1-110) |
| `gravar_embedding_ocorrencia(p_ocorrencia_id uuid, p_embedding real[], p_modelo text, p_com_conclusao boolean)` | Só a `service_role`. Grava ou substitui o embedding da ocorrência |
| `ocorrencias_sem_embedding(p_limite integer) returns setof uuid` | Só a `service_role`. Sem embedding, ou concluídas cujo embedding ainda não tem a conclusão, das mais antigas para as mais novas |
| `private.casos_parecidos(p_ocorrencia_id uuid, p_gestor_id uuid) returns table (ocorrencia_id uuid, semelhanca double precision)` | Uso interno, para a busca do gestor e para a página da tarefa (SQUAD1-118): até 3 ocorrências com status `concluido` **no momento da busca**, só dos condomínios em que `p_gestor_id` tem vínculo de gestor ativo e vigente, acima da semelhança mínima. Se a própria ocorrência não for da carteira dele, nada. Na busca do gestor, `p_gestor_id` é quem chama (`auth.uid()`), depois de conferir que ele vê a ocorrência; na página da tarefa, é quem delegou (`delegacoes.criado_por`) |

**Por que o síndico é parâmetro (revisor-rls):** "os condomínios dos gestores do condomínio da
ocorrência" vazaria casos quando um condomínio tem dois gestores e um deles administra um
condomínio a mais. Com o síndico como parâmetro, cada um vê só a própria carteira.
