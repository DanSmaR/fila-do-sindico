# SQUAD1-162: fotos do WhatsApp no chamado aberto pelo bot

Data: 10/12/2026.

## Decisões da Riane

- 09/12: antes de abrir o chamado, o bot pergunta se a pessoa quer mandar fotos; as fotos entram no chamado.
- 10/12:
  - Até 3 fotos por chamado, de até 5 MB cada. Passou de 3, o bot avisa que só as 3 primeiras vão junto.
  - A pergunta vai junto com a confirmação, numa mensagem só ("Posso abrir o chamado…? Se quiser, mande fotos antes.").
  - Valem as fotos desde o começo do assunto até o "pode", inclusive a que veio antes do resumo. Se a pessoa desistir, elas são descartadas.
  - Depois de o chamado estar aberto, foto não entra: o bot diz que por ali não dá para anexar.
  - Em emergência, o bot não pede foto; orienta e abre na hora, como antes.
  - Só o gestor vê as fotos, na janela da ocorrência. A tela do morador fica para depois (o RLS já deixaria o morador ler as próprias).

## Como funciona

1. O webhook guarda só a referência da foto (id da mensagem e o tamanho declarado), sem baixar nada.
2. Na resposta seguinte, o bot junta ao assunto até 3 fotos e avisa o agente ("FOTOS: …"). A IA não vê a foto.
3. Quando a pessoa confirma, o chamado abre e, depois de a resposta sair, cada foto:
   - é baixada pela Evolution (`/chat/getBase64FromMediaMessage`);
   - tem o tipo conferido pelos primeiros bytes (JPEG, PNG ou WebP), não pelo que a mensagem diz, e o tamanho (até 5 MB);
   - vai para o bucket privado `fotos_chamados`, em `<ocorrencia_id>/<uuid>.<extensão>`;
   - é ligada ao chamado por `bot_anexar_foto`.
4. Uma foto que falha não impede as outras nem a resposta. O log não leva o celular nem o conteúdo.

## Segurança

- Bucket privado, só JPEG, PNG e WebP, até 5 MB (o Storage também recusa).
- Só a `service_role` grava: não há política de escrita no bucket nem em `anexos`.
- `bot_anexar_foto` só aceita o chamado `whatsapp` daquele celular aberto na última hora, com o caminho na pasta do chamado e no máximo 3 fotos.
- A leitura no Storage segue o RLS de `anexos`: gestor do condomínio, quem registrou e admin. Arquivo sem linha em `anexos` ninguém lê.
- O gestor abre cada foto por um link assinado que vale 1 hora.

## Testes

- pgTAP `supabase/tests/fotos_bot_test.sql` (22): bucket, permissões, limite de 3, tipo, tamanho, caminho, outra pessoa, chamado do app, chamado antigo e leitura por gestor, outro gestor, moradora, outro morador e anônimo.
- ai-service: `tests/test_fotos.py`, as fotos no agente (`test_bot_agente.py`) e no webhook (`test_whatsapp.py`).
- Integração (`test_integracao_supabase.py`): banco e Storage de verdade; o gestor do condomínio baixa a foto e o de outro condomínio não.
- Conferido na Evolution do PC (v2.3.7): uma foto recebida de verdade voltou como JPEG de 121 KB.
- Front conferido no navegador, no computador e com largura de celular, com o gestor do Aurora.

## Revisão de segurança (10/12)

O `revisor-rls` não achou nada crítico, alto nem médio.
Corrigido: se o banco recusar a foto depois do envio ao Storage, o arquivo é apagado do bucket.

## Riscos conhecidos

- `bot_anexar_foto` confere o dono do chamado só pelo celular. Duas contas de morador com o mesmo número, em condomínios diferentes, passariam; na prática é a mesma pessoa, e só o ai-service chama.
- A resposta da Evolution é lida inteira antes de conferir o tamanho (até uns 20 MB em memória por foto). A Evolution é do próprio sistema.
- A referência da foto fica só na memória: se o serviço reiniciar antes do "pode", a foto não entra.
- Se um dia o front puder gravar em `anexos`, a política de `insert` precisa exigir que o `storage_path` fique na pasta do próprio chamado.
