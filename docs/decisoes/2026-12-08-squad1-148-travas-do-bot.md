# Travas do bot no WhatsApp (SQUAD1-148)

Data: 08/12/2026

Teto de chamadas da Gemini substituído em 11/12/2026 por [2026-12-11-limite-de-chamadas-da-ia-do-bot](2026-12-11-limite-de-chamadas-da-ia-do-bot.md).

As travas novas ficam em `ai-service/app/bot_travas.py` e são usadas pelo agente do bot (`app/bot_agente.py`, SQUAD1-141) e pela rota `POST /whatsapp` (`app/whatsapp.py`).

## Decisões

| Decisão | Motivo |
| --- | --- |
| Limite de 10 mensagens por minuto e 100 por dia por número. Acima disso, nada vai para a Gemini: a primeira vez, o bot manda um aviso com o link do app; depois fica em silêncio até o limite liberar | Decisão da Riane. A cota da Gemini é dividida com a classificação, a sugestão, o título e os embeddings, e a cota grátis aceita 15 chamadas por minuto |
| Acima do limite, emergência (gás, fogo, fumaça, pessoa presa) recebe a orientação fixa da regra 15 e, de morador aprovado, é registrada como Urgente, respeitando 1 por hora. Sem a Gemini | Decisão da Riane. Numa emergência de verdade a pessoa pode mandar muitas mensagens seguidas. A orientação fixa tem todos os pontos e o registro não precisa da IA |
| As contagens ficam em memória e zeram se o serviço reiniciar | Decisão da Riane. Sem migração. Quem manda muitas mensagens mantém o serviço acordado, então o limite continua valendo. No máximo 2.000 números acompanhados; sai o parado há mais tempo |
| 1 emergência registrada por número por hora. Na mesma hora, a orientação sai normalmente, mas não é criado outro Urgente nem outro alerta. A IA é orientada a completar o chamado que já existe | Decisão da Riane. Vale para a ferramenta da IA, para a garantia no código e para o caminho sem a IA |
| Cada mensagem vale só até 1.000 caracteres, para a IA e para o banco. O bot responde normalmente | Decisão da Riane. Um relato real cabe com folga; um texto gigante não gasta a cota nem o banco |
| Fora da prod (`WHATSAPP_BOT_ENVIAR` falso), só os números de `WHATSAPP_NUMEROS_PERMITIDOS` falam com o bot. Os outros são ignorados em silêncio, sem Gemini e sem banco. Lista vazia: ninguém. Na prod, a lista não vale | Decisão da Riane. Os números ficam só no `.env` e no Render, nunca no repositório público |
| Botão de desligar: a variável `WHATSAPP_BOT_LIGADO` no Render (mudar leva 1 a 2 minutos para valer). Desligado, nada vai para a Gemini nem para o banco: a pessoa recebe um texto fixo com o link do app e, em emergência, a orientação fixa | Decisão da Riane. Uma tela de admin daria mais trabalho do que cabe até 11/12 |
| O filtro da resposta tira os links que não são do app e a frase inteira que fala de prioridade, urgência ou prazo ("tem prioridade alta", "será resolvido amanhã", "em 2 dias"). A frase com o 193 fica, porque é a orientação de emergência. Se não sobrar nada, vai o aviso de falha | Decisão da Riane, pelas regras 10 e 11 da S4.1 |
| Limite de uso da IA por resposta: no máximo 3 chamadas à Gemini e 3 ferramentas. Passou, conta como falha da IA | Uma resposta comum usa 1 ou 2 chamadas; abrir chamado com consulta usa até 3. Evita que uma conversa presa em ferramentas gaste a cota. Começou em 4 e baixou para 3 na revisão de segurança (decisão da Riane): as 3 ficam reservadas no teto de 6 por minuto, e assim cabem 2 respostas com a IA ao mesmo tempo |
| Texto fixo (acima do limite, com a orientação de emergência incluída, ou com o bot desligado): no máximo 1 a cada 10 minutos por número | Decisão da Riane na revisão de segurança. Sem isso, quem manda "fogo" sem parar faz o chip responder sem parar |
| Teto geral do bot: no máximo 10 respostas por minuto e 300 por dia, somando todos os números. Acima disso, o bot fica calado. A vaga é reservada antes de responder e devolvida se não houver resposta, para uma rajada de mensagens ao mesmo tempo não passar do teto | Decisão da Riane na revisão de segurança. O chip manda 1 mensagem a cada 3 s, dividida com o alerta de urgente: com a fila cheia de respostas do bot, o alerta para o síndico ficava preso. Também protege o chip de ser banido |
| Teto de 6 chamadas da Gemini por minuto para o bot, somando todos os números. Acima disso, a resposta é sem a IA: orientação fixa e registro em emergência, ou o aviso com o link do app. Antes de chamar a Gemini, a resposta reserva as 3 chamadas que pode usar e depois devolve as que não usou | Decisão da Riane na revisão de segurança. A cota grátis é de 15 por minuto e é dividida com a classificação |
| A emergência da hora é reservada no momento em que o bot decide registrar, e liberada se a gravação falhar ou a IA falhar | Decisão da Riane na revisão de segurança. Duas respostas ao mesmo tempo do mesmo número ("fogo na cozinha" e, 5 s depois, "socorro, fumaça") viravam dois Urgentes |
| O ritmo corta cada mensagem em 1.000 caracteres na chegada e guarda as 20 últimas mensagens do lote (as últimas, porque a mais nova pode ser a emergência) | Decisão da Riane na revisão de segurança. Mensagens gigantes, mandadas antes de o lote fechar, enchiam a memória e o serviço reiniciava, zerando as travas |
| O filtro compara o endereço do link com o `APP_URL` (esquema, endereço e caminho), tira também domínio sem http ("bit.ly/abc") e, com `APP_URL` vazio, tira todos os links. Numa resposta de emergência (com o 193), "com urgência" não tira a frase | Decisão da Riane na revisão de segurança. "sindicondo.vercel.app.golpe.com" passava; "saia com urgência do apartamento" saía da orientação |
| Emergência nova (a primeira da hora) de morador aprovado fura os tetos: o teto geral de respostas e o intervalo de 10 minutos do texto fixo. Recebe a orientação fixa e é registrada, sem a Gemini | Decisão da Riane na 2ª revisão de segurança. Três números sem cadastro esgotavam o teto geral em cerca de 10 minutos e calavam o bot o dia todo, inclusive numa emergência, que também não era registrada. Com 1 emergência por hora por número, isso não enche a fila do chip |
| Número sem cadastro recebe no máximo 1 texto fixo por hora e, à parte, 1 orientação de emergência por hora | Decisão da Riane na 2ª revisão de segurança, para número sem cadastro gastar pouco do teto geral. Vale também acima do limite de mensagens. Acima dos limites, a palavra de emergência consulta o banco no máximo 1 vez a cada 10 minutos por número |
| Resposta da IA com uma chamada de ferramenta escrita como texto ("registrar_emergencia(...") ou com um id interno conta como falha da IA: vai a orientação fixa e o registro, ou o aviso | Visto no teste com a Gemini (08/12): a resposta veio com `finish_reason` "stop" e o texto da chamada, com o id do condomínio. Segue a decisão da SQUAD1-141 para a chamada malformada |

## Um teste para cada trava

| Trava | Teste |
| --- | --- |
| O celular vem da Evolution, nunca da IA | `test_trava_celular_vem_da_evolution_nenhuma_ferramenta_recebe_celular` |
| O cadastro é conferido no banco | `test_numero_sem_cadastro_recebe_texto_fixo_sem_a_ia`, `test_cadastro_pendente_recebe_texto_fixo_sem_a_ia_e_a_conversa_e_gravada` |
| Fora da prod, só números permitidos | `test_fora_da_prod_numero_fora_da_lista_nao_vai_para_o_ritmo`, `test_lista_vazia_fora_da_prod_ninguem_fala_com_o_bot`, `test_na_prod_a_lista_nao_vale` |
| Segredo do webhook | `test_segredo_vazio_recusa_com_401`, `test_sem_cabecalho_recusa_com_401`, `test_segredo_errado_recusa_com_401` |
| Ignora o próprio chip e grupos | `test_ignora_outros_eventos_proprio_chip_e_grupos`, `test_sem_celular_sem_texto_proprio_chip_ou_grupo_nao_vao_para_o_ritmo` |
| Ignora mensagem repetida ou antiga | `test_mensagem_repetida_e_ignorada`, `test_mensagem_antiga_e_ignorada_e_a_do_limite_passa` |
| Concordância garantida no código | `test_chamado_so_abre_na_resposta_seguinte_a_do_resumo`, `test_confirmar_sem_rascunho_nao_abre` |
| 10 mensagens por minuto e 100 por dia | `test_trava_limite_por_minuto_avisa_uma_vez_e_depois_cala`, `test_trava_limite_por_minuto_libera_depois_de_um_minuto`, `test_trava_limite_por_dia`, `test_trava_acima_do_limite_emergencia_tem_orientacao_e_registro_sem_a_ia` |
| 1 emergência por hora | `test_trava_uma_emergencia_por_hora_a_ia_nao_registra_outra`, `test_trava_uma_emergencia_por_hora_o_codigo_tambem_respeita`, `test_trava_uma_emergencia_por_hora_libera_depois_da_hora` |
| Limite de uso da IA por resposta | `test_trava_limite_de_uso_da_ia_por_resposta` |
| Tamanho máximo de mensagem | `test_trava_tamanho_cada_mensagem_vale_ate_1000_caracteres` |
| Filtro da resposta: dados internos | `test_filtro_tira_o_bloco_interno_que_a_ia_copiou`, `test_filtro_tira_json_e_etiqueta_solta`, `test_filtro_tira_a_chamada_de_ferramenta_escrita_como_texto`, `test_ferramenta_escrita_como_texto_conta_como_falha_da_ia` |
| Filtro da resposta: links de fora, prioridade e prazo | `test_trava_filtro_links_de_fora_prioridade_e_prazo`, `test_trava_filtro_resposta_que_so_fala_de_prazo_vira_o_aviso`, `test_trava_filtro_tira_link_parecido_com_o_do_app`, `test_trava_filtro_mantem_o_link_do_app_e_numeros_com_ponto`, `test_trava_filtro_sem_app_url_tira_todo_link`, `test_trava_filtro_poupa_a_orientacao_de_emergencia`, `test_trava_filtro_nao_corta_texto_normal`, `test_trava_filtro_link_malformado_sai_sem_erro`, `test_trava_filtro_dominio_e_rapido` |
| Emergência gravada só depois da orientação | `test_emergencia_so_e_gravada_depois_de_a_orientacao_sair` |
| Aviso quando a IA falha | `test_falha_da_ia_manda_o_aviso_com_o_link_e_nao_grava_emergencia`, `test_emergencia_com_a_ia_fora_recebe_a_orientacao_fixa_e_e_registrada` |
| Botão de desligar | `test_trava_desligado_nao_chama_a_ia_nem_o_banco`, `test_trava_desligado_emergencia_recebe_a_orientacao_fixa`, `test_trava_desligado_responde_no_maximo_uma_vez_a_cada_10_minutos` |
| Texto fixo no máximo a cada 10 minutos | `test_trava_acima_do_limite_orientacao_fixa_no_maximo_a_cada_10_minutos` |
| Teto geral de respostas do bot | `test_trava_teto_geral_de_respostas_por_minuto`, `test_trava_teto_geral_de_respostas_por_dia`, `test_trava_teto_geral_reserva_a_vaga_antes_de_responder`, `test_trava_resposta_vazia_devolve_a_vaga_do_teto_geral` |
| Emergência nova fura os tetos | `test_trava_emergencia_nova_fura_o_teto_geral`, `test_trava_emergencia_depois_do_aviso_de_limite_e_registrada` |
| Número sem cadastro: 1 texto por hora | `test_trava_sem_cadastro_um_texto_por_hora_e_a_orientacao_a_parte`, `test_trava_sem_cadastro_acima_do_limite_orientacao_uma_vez_por_hora`, `test_trava_emergencia_acima_do_limite_consulta_o_banco_no_maximo_a_cada_10_minutos` |
| Teto de chamadas da Gemini | `test_trava_teto_de_chamadas_da_gemini_responde_sem_a_ia`, `test_trava_chamadas_da_gemini_sao_contadas` |
| Emergência reservada na decisão | `test_trava_emergencia_reservada_antes_do_envio_nao_duplica`, `test_trava_emergencia_que_nao_gravou_libera_a_proxima`, `test_trava_ia_que_falha_depois_de_reservar_libera_a_emergencia`, `test_trava_ferramenta_reservou_e_o_filtro_esvaziou_o_texto_registra`, `test_trava_ferramenta_reservou_sem_emergencia_no_relato_libera` |
| Memória do ritmo e dos limites | `test_ritmo_corta_cada_mensagem_e_guarda_as_20_ultimas`, `test_trava_fila_de_horarios_tem_teto` |

Os testes ficam em `ai-service/tests/test_bot_agente.py`, `test_whatsapp.py` e `test_ritmo.py`.

## Riscos conhecidos

- As contagens zeram quando o serviço reinicia. Alguém que espere o Render dormir (15 minutos sem mensagem) recomeça a contagem do dia.
- O limite é por número. Quem usa muitos números diferentes passa por ele; a cota da Gemini continua sendo o teto.
- Com o teto geral atingido (10 respostas por minuto ou 300 por dia), o bot fica calado para todos, menos na emergência nova de morador aprovado. Quem usa muitos números sem cadastro ainda consegue esgotar o teto (1 texto por hora por número). A emergência de quem não tem cadastro aprovado fica sem orientação nesse caso.
- Se o limite de uso da IA estourar depois de a ferramenta já ter aberto o chamado, a pessoa recebe o aviso de falha e pode abrir de novo pelo app, duplicando o chamado.
- A lista de permitidos deixa de valer quando `WHATSAPP_BOT_ENVIAR` é `true`. Se alguém ligar o envio na stage, qualquer número passa a falar com o bot de lá.
- Numa resposta com o 193, "urgente" e "urgência" não tiram frase nenhuma: a IA pode dizer "seu chamado é urgente" junto com a orientação. Prioridade e prazo continuam saindo.
- O filtro de domínio sem http conhece uma lista de terminações (.com, .br, .ly, .dev e outras): um domínio de terminação rara passa. As de 2 letras (.br, .me, .ai) só valem em minúsculas, para "Combinado.Me avise" não virar link. Texto sem espaço depois do ponto ("Obrigado.com certeza") pode perder um pedaço.
- O teto de 6 chamadas da Gemini conta pedidos, não tentativas: com a Gemini instável, cada pedido pode virar 2 tentativas (o serviço tenta mais 1 vez no erro 503), e o bot pode chegar a 12 chamadas por minuto.
- O filtro de prioridade e prazo olha palavras: pode tirar uma frase inofensiva ("o síndico já foi avisado com urgência") ou deixar passar uma promessa escrita de outro jeito.

## Demo (SQUAD1-150)

- O `reset_demo.sql` não zera as contagens do bot, que ficam em memória. Num ensaio repetido dentro de 1 hora, a mesma emergência do mesmo número recebe a orientação, mas não vira outro Urgente nem outro alerta; e muitos ensaios no mesmo dia podem passar das 100 mensagens do número. Depois do último ensaio, reinicie o serviço no Render (zera as contagens e as conversas guardadas).
- Demo na stage: os números de quem vai falar com o bot precisam estar em `WHATSAPP_NUMEROS_PERMITIDOS` no Render da stage, senão o bot ignora as mensagens em silêncio.
- Os moradores do seed têm celulares fictícios (`55 11 9 0000-xxxx`). Se um deles existir de verdade e a base da demo estiver na prod, o dono seria reconhecido pelo bot como aquele morador. A faixa não deve estar atribuída, mas fica o registro.
