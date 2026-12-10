# SQUAD1-172: validação dos campos dos formulários (front e banco)

Data: 10/12/2026. Decisões da Riane.

## Problema

Os formulários do app aceitavam nome com número ou só com espaços, CNPJ com dígito errado e textos sem limite de tamanho.
O banco também aceitava, então quem chamasse a API direto com a anon key passava por cima do front.

## Decisões

| Decisão | Motivo |
| --- | --- |
| As regras valem no front e no banco | O repositório é público e a anon key fica no front: só o banco garante |
| CNPJ com os dois dígitos verificadores certos, e não todos iguais (`00000000000000`) | CNPJ digitado errado era aceito |
| CNPJ com letras e números: 12 caracteres de 0-9 ou A-Z e 2 dígitos verificadores, com o cálculo da Receita (cada caractere vale o código ASCII menos 48). A máscara aceita letras e passa para maiúscula | A Receita emite CNPJ assim desde julho de 2026, e o app só aceitava números. Escolha da Riane, nesta tarefa, depois da revisão de segurança |
| Descrição da ocorrência continua com até 800 caracteres, inclusive com o complemento do bot | O limite já existia no banco, nas funções e na tabela: o complemento não passa de 800 no total desde a SQUAD1-142 |
| Local da ocorrência com até 200 caracteres no app, no gestor e no bot | Escolha da Riane ("deixe com 200"), no lugar dos 120 propostos. No bot, a ferramenta recusa o local longo e a IA tenta de novo mais curto. Na emergência, a recusa vem antes de reservar o registro, para a emergência não ficar sem registro |
| Motivo de recusa e de encerramento com até 800 caracteres | O mesmo limite dos outros textos longos |
| Nome de pessoa (gestor, morador e funcionário): letras com acento, separadas por um espaço, apóstrofo ou hífen, de 2 a 100 caracteres | Nome com número, ponto ou símbolo era aceito. Apóstrofo e hífen cobrem D'Ávila e Ana-Clara |
| Nome do condomínio com 2 a 120 caracteres; unidade e bloco com até 20 | Limites propostos e aceitos pela Riane |
| Nos campos curtos, os espaços das pontas saem e os repetidos viram um, antes de gravar | Campo só com espaços deixa de passar como preenchido |
| O banco confere só o campo que está sendo escrito ou alterado | Escolha da Riane: uma linha antiga fora da regra (CNPJ inválido, nome com número, local longo) continua podendo ser aprovada, desativada ou mudar de status. Os dados que já existem não são conferidos nem apagados |
| Pedido antigo (de morador ou de condomínio) fora das regras ainda é aprovado: o condomínio e a unidade são copiados do pedido como estavam | Escolha da Riane depois da revisão de segurança: sem isso, um pedido antigo com CNPJ inválido ou unidade longa não poderia ser aprovado, e um com espaço duplo seria aprovado sem a unidade ligada |
| O gatilho roda com a permissão do banco (`security definer`) | A revisão de segurança achou que quem muda o próprio nome pela API recebia "permission denied for schema private", mesmo com nome válido |
| O seed passou a usar CNPJs válidos | Os do seed tinham o dígito errado e seriam recusados |
| Senha continua como está (mínimo de 6, regra do Supabase Auth) | Escolha da Riane |
| Os campos de e-mail e senha ganharam limite de tamanho (254 e 72) | Os limites do próprio e-mail e da senha do Supabase |

O app não tem campo de CPF, então não há regra de CPF.

## Testes

| Teste | Resultado |
| --- | --- |
| `web/src/lib/validacao.test.ts` | Nome com acento, apóstrofo e hífen passa; com número, símbolo, 1 letra ou mais de 100 não passa; CNPJ com dígito certo passa, com dígito errado, repetido ou 13 dígitos não passa |
| `supabase/tests/validacao_dos_campos_test.sql` (43) | As mesmas regras no banco; os espaços, tabs e quebras de linha sobrando saindo; a linha antiga fora da regra ainda sendo alterada em outro campo; o nome mudado pela API como usuário logado; o CNPJ com letras pelo `cadastrar_condominio`; a aprovação de pedidos antigos fora da regra; e o atalho da cópia recusando o que não tem pedido pendente |
| `ai-service`: `test_local_acima_do_limite_e_recusado_sem_chamar_o_banco`, `test_complemento_com_local_acima_do_limite_e_recusado`, `test_local_vai_sem_espacos_sobrando` e `test_emergencia_com_local_longo_volta_para_a_ia_antes_de_reservar` | O local longo volta para a IA e a emergência é registrada na tentativa seguinte |
| Navegador, banco local de teste | Cadastro de morador barrou "Ana 2" e a unidade só com espaços; o válido gravou "Ana Clara" e "apto 302" sem os espaços sobrando. Cadastro de condomínio barrou o CNPJ 11.222.333/0001-82; "12abc34501de35" virou "12.ABC.345/01DE-35" na tela e foi gravado como `12ABC34501DE35` |
| `web/src/lib/cnpj.test.ts` | A limpeza e a máscara do CNPJ com letras |

## Riscos conhecidos

- Erro de regra no cadastro (`signUp`) chega ao front como mensagem genérica do Supabase. O front confere antes, então só acontece com quem chama a API direto.
- Senha com mínimo de 6 caracteres, sem exigência de letra e número.
- Os CNPJs do seed agora têm dígitos certos e podem coincidir com o de uma empresa real. Só importa se o seed for aplicado num ambiente visível.
- A cópia do pedido antigo na aprovação depende de `fila.copiando_pedido`, ligada só dentro das funções de aprovação, e só vale se existir um pedido pendente com os mesmos dados (escolha da Riane depois da 2ª revisão de RLS). A API (PostgREST) não consegue ligar essa configuração; quem tem SQL direto no banco consegue, mas já passa por cima de tudo.
- Unidade com até 20 caracteres pode ser curta para quem escreve por extenso ("Torre Norte, apartamento 1202").
