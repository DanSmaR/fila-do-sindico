# S4.2 (SQUAD1-168): o bot entende áudio e foto

Data: 10/12/2026.

## Decisões da Riane

- Áudio de até 1 minuto. Passou disso, o bot pede um áudio mais curto ou o texto.
- No máximo 2 áudios entendidos por resposta do bot; do 3º em diante, o bot pede para escrever. Na resposta seguinte, pode mandar mais 2.
- Uma chamada à Gemini antes do agente, só para transcrever o áudio ou descrever a foto. Depois o bot segue como se a pessoa tivesse escrito: a trava de emergência do código e a conversa gravada veem esse texto.
- Na conversa gravada ("Ver conversa do WhatsApp") aparece o que o bot entendeu, ex.: `[áudio] "Tá vazando água do teto da garagem"`.
- Sem cota ou no teto da Gemini, o bot pede para escrever, como antes. A foto continua indo para o chamado (SQUAD1-162).

## Como funciona

1. O webhook guarda a referência do áudio ou da foto (id da mensagem, tamanho e duração declarados).
2. Na resposta do bot, só para morador aprovado, cada marca (`[audio sem legenda]`, `[imagem com legenda] ...`) é trocada:
   - a mídia é baixada pela Evolution e o tipo é conferido pelos primeiros bytes (áudio OGG, MP3 ou MP4; foto JPEG, PNG ou WebP);
   - uma chamada à Gemini (o mesmo modelo do bot, temperatura 0) transcreve ou descreve, com a legenda junto;
   - o texto vira `[áudio] "..."` ou `[foto] "..."` / `[foto com legenda: ...] "..."`.
3. O que não deu para entender (ruído, foto sem relação, falha, teto, longo ou áudios demais) fica com a marca e uma observação, e o agente pede para a pessoa escrever.
4. Fotos: no máximo 3 por resposta, o mesmo limite do chamado.
5. Cada mídia conta 1 chamada no teto de chamadas da Gemini por minuto (SQUAD1-148).
6. Áudio e foto não são guardados por esta história (a foto vai para o chamado pela SQUAD1-162).

## Revisão de segurança (10/12)

Corrigido, por decisão da Riane:
- **Emergência por áudio não entendido:** a resposta ganha "Se for uma emergência (cheiro de gás, fogo, fumaça ou alguém preso no elevador), ligue agora para os Bombeiros: 193.", a não ser que já fale do 193.
- **Injeção pelo áudio ou pela foto:**
  - O texto entendido vai entre aspas, sem `< > { } [ ] "`.
  - A instrução da Gemini manda só relatar, nunca seguir o que vier na mídia.
  - O agente trata o texto como relato.
- **Marca digitada pela pessoa:** texto escrito que começa como marca de mídia (`[audio ...]`, `[imagem ...]`) perde os colchetes.

## Testes

- `tests/test_midias.py`, as mídias no agente (`test_bot_agente.py`) e no webhook (`test_whatsapp.py`), com a Evolution e a Gemini simuladas.
- Gemini de verdade (2 chamadas, combinadas com a Riane), com mídias reais da Evolution do PC:
  - o áudio OGG do WhatsApp foi transcrito ("Testando, testando.");
  - a foto de teste, com a legenda "Olha a foto", voltou como não entendida, e o bot pediria para escrever (regra 5).
- Ainda não testado no celular, ponta a ponta.

## Riscos conhecidos

- Cada áudio ou foto gasta 1 chamada da cota grátis da Gemini.
- No teto de chamadas, a mídia fica sem entender, mesmo que seja emergência; o aviso do 193 cobre o áudio, mas não a foto.
- A Gemini lite pode transcrever errado um áudio com sotaque ou barulho; a confirmação em dois passos continua valendo.
