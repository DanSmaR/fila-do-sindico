# Evolution sempre ligada para a demo (SQUAD1-147)

Data: 08/12/2026

A Evolution API roda em Docker no PC da Riane, com acesso público por um túnel fixo do ngrok (decisão da [SQUAD1-146](2026-12-05-squad1-146-whatsapp-pela-evolution.md)).
Este arquivo registra como o PC está configurado, o teste de reinício, o checklist da véspera e o plano B.
O endereço do túnel, o número do chip e as chaves não ficam aqui: estão no `EVOLUTION_URL` e no `EVOLUTION_API_KEY` do Render e no `.env` da pasta da Evolution, no PC.

## Como o PC está hoje

Conferido em 08/12, só lendo as configurações.

| Item | Situação |
| --- | --- |
| Tipo de PC | De mesa, sem bateria: se a energia cair, o PC desliga |
| Suspensão e hibernação | "Nunca" (plano "Alto desempenho") |
| Túnel do ngrok | Serviço do Windows `ngrok`, início automático. Sobe com o Windows, mesmo antes do login. Domínio fixo, então o `EVOLUTION_URL` não muda |
| Docker Desktop | Abre com o Windows, mas **só depois do login** do usuário. Até 08/12 a inicialização estava desligada em dois lugares: a opção "Start Docker Desktop when you sign in" do próprio Docker e a entrada desabilitada em Gerenciador de Tarefas › Inicializar. O primeiro teste de reinício pegou isso; as duas foram ligadas no mesmo dia |
| Containers da Evolution (`evolution-api`, `postgres`, `redis`) | `restart: unless-stopped`: voltam sozinhos quando o Docker abre. A sessão do chip fica salva no volume, sem novo QR code |
| Login automático do Windows | Desligado |
| Windows Update | Horário ativo das 8h às 17h. Fora dele, o Windows pode reiniciar sozinho para instalar atualizações |
| Webhook da Evolution | Hoje aponta para o bot de teste no próprio PC (`host.docker.internal:8099`), que roda à mão e não volta sozinho depois de um reinício |

## Decisões

| Decisão | Motivo |
| --- | --- |
| O login depois de um reinício é feito por uma pessoa; o login automático do Windows continua desligado | Com o login automático, qualquer pessoa que ligar o PC entra na conta da Riane. Se o time preferir o login automático, a decisão é trocada aqui |
| Na semana da banca, as atualizações do Windows ficam pausadas | Evita um reinício sozinho na véspera ou durante a apresentação |
| "Tudo volta sozinho" quer dizer: depois do login, sem abrir terminal nem rodar comando | O túnel sobe antes do login; o Docker e a Evolution, logo depois dele |
| Antes da demo, o webhook da Evolution passa a apontar para o `/whatsapp` do ai-service do ambiente da demo (Render) | O bot de teste do PC não volta sozinho e não é o bot do projeto. Depende da SQUAD1-141 e da configuração da SQUAD1-107. Se a demo for na stage, os números de quem vai falar com o bot precisam estar em `WHATSAPP_NUMEROS_PERMITIDOS` (travas da SQUAD1-148) |

## Teste de reinício real

Feito por quem está no PC. Anote a data e o resultado no comentário da SQUAD1-147.

1. Confira que tudo está no ar (seção "Verificação rápida").
2. Reinicie o PC pelo menu Iniciar (não desligue da tomada).
3. Faça o login no Windows e não abra nada.
4. Espere 3 minutos.
5. Rode a verificação rápida de novo. Tudo tem que passar sem nenhum outro passo.
6. Mande uma mensagem de teste para o chip, de um número confirmado, e veja se ela chega no webhook.

Se algum item falhar, anote qual e não siga para a véspera sem resolver.

### Resultados

| Data | Resultado |
| --- | --- |
| 08/12/2026 | Falhou: o Docker Desktop não abriu depois do login, porque a inicialização estava desligada. As duas opções foram ligadas no mesmo dia |
| 09/12/2026 | Passou. Depois do login, sem nenhum comando: o serviço `ngrok` `Running`, os três containers `Up` e o chip `open`. A mensagem de teste chegou no webhook e o bot respondeu em 9 segundos |

Logo depois do login, a Evolution leva uns 20 segundos para subir: nesse intervalo o endereço público responde `ERR_NGROK_3004` (visto em 09/12). Espere uns 30 segundos depois que os containers aparecerem e confira de novo.

## Verificação rápida

No PowerShell (não precisa de administrador):

```powershell
Get-Service ngrok
docker ps --filter "name=evolution-teste" --format "{{.Names}}  {{.Status}}"
```

- O serviço `ngrok` tem que estar `Running`.
- Os três containers (`evolution-api`, `postgres` e `redis`) têm que estar `Up`.

Conexão do chip, pelo endereço público, com a chave lida do `.env` (a chave não aparece na tela):

```powershell
cd "C:\Users\anny\Downloads\evolution-teste"
$chave = (Select-String '^AUTHENTICATION_API_KEY=(.*)' .env).Matches.Groups[1].Value
$url = (Select-String '^SERVER_URL=(.*)' .env).Matches.Groups[1].Value
(Invoke-RestMethod "$url/instance/connectionState/sindicondo" -Headers @{ apikey = $chave; 'ngrok-skip-browser-warning' = '1' }).instance.state
```

A resposta tem que ser `open`.
O cabeçalho `ngrok-skip-browser-warning` evita a página de aviso do ngrok grátis (erro `ERR_NGROK_6024`), que aparece para o PowerShell e para navegadores.
O ai-service não precisa dele: com o identificador do httpx, a chamada chega na Evolution (conferido em 08/12: sem a chave, 401 da própria Evolution).
`close` ou `connecting` quer dizer que o chip desconectou: abra o painel (`http://localhost:8080/manager`) e leia o QR code de novo com o celular do chip.

## Checklist da véspera

Na noite anterior à banca:

- [ ] Atualizações do Windows pausadas (Configurações › Windows Update › Pausar atualizações).
- [ ] PC ligado e com o login feito.
- [ ] Docker Desktop habilitado em Gerenciador de Tarefas › Inicializar, e "Start Docker Desktop when you sign in" ligado nas configurações dele.
- [ ] Internet do PC testada; o hotspot do celular (por cabo USB) testado como reserva.
- [ ] Verificação rápida passando (túnel, containers e chip `open`).
- [ ] Webhook da Evolution apontando para o ai-service do ambiente da demo.
- [ ] Ai-service do Render acordado: abrir o `/health` da prod e esperar a resposta (ele dorme depois de 15 minutos).
- [ ] Mensagem de teste para o chip, de um número confirmado, com resposta do bot.
- [ ] Alerta de urgente de teste chegando no celular de quem apresenta.
- [ ] Celular do chip carregado, com internet e com o WhatsApp aberto pelo menos uma vez no dia.
- [ ] Gravação de reserva do fluxo do WhatsApp feita e salva fora do PC (plano B).
- [ ] Seed da demo aplicado e reset da demo rodado (SQUAD1-150).
- [ ] Depois do último ensaio, serviço do ai-service reiniciado no Render, para zerar as contagens das travas do bot (SQUAD1-148).

No dia, 15 minutos antes:

- [ ] Verificação rápida passando.
- [ ] `/health` da prod respondendo.
- [ ] Uma mensagem de teste para o chip.

## Plano B

| O que aconteceu | O que fazer |
| --- | --- |
| O PC reiniciou | Fazer o login, esperar 3 minutos e rodar a verificação rápida. Se o endereço público responder `ERR_NGROK_3004`, a Evolution ainda está subindo: esperar 30 segundos e conferir de novo |
| O PC desligou ou não liga | Seguir a apresentação pelo front (fila, quadro, delegação), que não depende do PC, e mostrar a gravação de reserva do WhatsApp |
| A internet do PC caiu | Ligar o hotspot do celular pelo cabo USB. O ngrok reconecta sozinho; conferir com a verificação rápida |
| O chip desconectou (`close`) | Ler o QR code de novo pelo painel da Evolution. Se não der tempo, usar a gravação de reserva |
| O ai-service não responde | Abrir o `/health` e esperar até 1 minuto (o Render estava dormindo). Se continuar fora, usar a gravação de reserva |
| A IA respondeu com erro ("Desculpe, não consegui responder agora") | Mandar a mensagem de novo: a Gemini às vezes recusa por excesso de demanda (erro 503) e responde na segunda tentativa |
