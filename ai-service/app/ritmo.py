"""Ritmo do bot no WhatsApp (SQUAD1-143, regra 20 da S4.1).

O POST /whatsapp (SQUAD1-102) responde à Evolution na hora e entrega cada mensagem aqui:

1. mensagem repetida (mesmo id) ou antiga (mais de 2 minutos, como no reenvio em massa quando a
   Evolution reconecta) é ignorada;
2. depois de cada mensagem, o bot espera WHATSAPP_ESPERA_SEGUNDOS. Se chegar outra do mesmo
   celular nesse tempo, a espera recomeça;
3. quando a pessoa para de escrever, o bot responde uma vez só, com todas as mensagens juntas;
4. cada resposta é uma mensagem só. O envio divide a vez com o alerta de urgente (SQUAD1-115):
   no mínimo 3 segundos entre mensagens do chip;
5. fora da prod (WHATSAPP_BOT_ENVIAR falso), a resposta fica só no log, como no alerta;
6. quando a resposta deixa um rascunho de chamado esperando a confirmação, o aviso de que o
   chamado não foi aberto sai AVISO_SEM_RESPOSTA_SEGUNDOS depois, se a pessoa não escrever
   nada nesse tempo (SQUAD1-167). Qualquer mensagem nova cancela o aviso.
7. enquanto a IA prepara a resposta (depois da espera do item 2), a pessoa vê "digitando…",
   renovado em blocos de DIGITANDO_BLOCO_SEGUNDOS até a resposta sair (SQUAD1-163).

Quem escreve a resposta é o agente do bot (SQUAD1-141, app/bot_agente.py). O que ele precisa
fazer depois que a resposta sai (gravar a mensagem de saída, registrar a emergência) vem junto,
em Resposta.depois_de_enviar.

Regras em docs/decisoes/2026-12-08-squad1-143-ritmo-do-bot.md.
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app import alerta
from app import bot_travas as travas
from app.config import settings

logger = logging.getLogger(__name__)

# Mensagem com mais tempo que isso é ignorada (reenvio quando a Evolution reconecta).
IDADE_MAXIMA_SEGUNDOS = 120
# Quantos ids de mensagem ficam guardados para reconhecer a repetida. Ficam só na memória: se o
# serviço reiniciar, a trava da mensagem antiga cobre o reenvio.
IDS_GUARDADOS = 1000
# SQUAD1-167: 10 minutos, antes de o Render grátis dormir (15 minutos sem receber nada).
AVISO_SEM_RESPOSTA_SEGUNDOS = 10 * 60
# "Digitando…" (SQUAD1-163): cada pedido à Evolution dura um bloco; o último bloco termina
# sozinho no máximo esse tempo depois da resposta, ou de a trava calar o bot. Para de renovar
# depois de DIGITANDO_BLOCOS_MAXIMOS (64 s), para nunca ficar pendurado se a resposta travar.
DIGITANDO_BLOCO_SEGUNDOS = 8.0
DIGITANDO_BLOCOS_MAXIMOS = 8


@dataclass(frozen=True)
class Resposta:
    """Texto da resposta e o que fazer logo depois de ela sair (ou de ficar só no log)."""

    texto: str
    depois_de_enviar: Callable[[], Awaitable[None]] | None = None
    # SQUAD1-167: chamado se a pessoa não escrever nada em AVISO_SEM_RESPOSTA_SEGUNDOS. Devolve
    # o aviso a mandar, ou None se não há mais o que avisar.
    aviso_sem_resposta: Callable[[], Awaitable["Resposta | None"]] | None = None


# Recebe o celular e as mensagens juntas; devolve a resposta, o texto dela ou None (sem resposta).
Responder = Callable[[str, list[str]], Awaitable[Resposta | str | None]]
# Manda uma mensagem para o celular. Síncrono, como o envio do alerta.
Enviar = Callable[[str, str], object]
# Mostra "digitando…" para o celular por alguns segundos. Síncrono, segura até o fim do tempo.
Digitando = Callable[[str, float], object]


async def sem_resposta(celular: str, mensagens: list[str]) -> str | None:
    """Nada é respondido. Usado nos testes do ritmo."""
    return None


async def responder_com_o_agente(celular: str, mensagens: list[str]) -> Resposta:
    """O agente do bot (SQUAD1-141). Importado aqui para o bot_agente poder usar a Resposta."""
    from app import bot_agente

    return await bot_agente.responder(celular, mensagens)


def enviar_com_intervalo(para: str, texto: str) -> None:
    """Uma mensagem pela Evolution, na mesma fila do alerta: no mínimo 3 s entre envios."""
    with alerta._envio:
        alerta._esperar_intervalo(time.monotonic, time.sleep)
        alerta.enviar_pela_evolution(para, texto)


@dataclass
class _Conversa:
    pendentes: list[str] = field(default_factory=list)
    tarefa: asyncio.Task[None] | None = None


class Ritmo:
    """Junta as mensagens de cada celular e responde uma vez quando a pessoa para de escrever."""

    def __init__(
        self,
        *,
        espera: Callable[[], float] = lambda: settings.whatsapp_espera_segundos,
        responder: Responder = responder_com_o_agente,
        enviar: Enviar = enviar_com_intervalo,
        digitando: Digitando = alerta.mostrar_digitando,
        envio_ligado: Callable[[], bool] = lambda: settings.whatsapp_bot_enviar,
        agora: Callable[[], float] = time.time,
        espera_do_aviso: Callable[[], float] = lambda: AVISO_SEM_RESPOSTA_SEGUNDOS,
    ) -> None:
        self._espera = espera
        self._responder = responder
        self._enviar = enviar
        self._digitando = digitando
        self._envio_ligado = envio_ligado
        self._agora = agora
        self._espera_do_aviso = espera_do_aviso
        # Aviso de chamado não aberto agendado por celular (SQUAD1-167).
        self._avisos: dict[str, asyncio.Task[None]] = {}
        self._conversas: dict[str, _Conversa] = {}
        self._tarefas: set[asyncio.Task[None]] = set()
        self._ids_vistos: deque[str] = deque(maxlen=IDS_GUARDADOS)

    def repetida(self, message_id: str) -> bool:
        """True se o id já chegou antes. Guarda o id na primeira vez."""
        if not message_id:
            return False
        if message_id in self._ids_vistos:
            return True
        self._ids_vistos.append(message_id)
        return False

    def antiga(self, enviada_em: float | None) -> bool:
        """True se a mensagem foi enviada há mais de 2 minutos. Sem horário, não é antiga."""
        if not enviada_em:
            return False
        return self._agora() - enviada_em > IDADE_MAXIMA_SEGUNDOS

    def receber(self, celular: str, texto: str, message_id: str, enviada_em: float | None) -> bool:
        """Entrega a mensagem ao ritmo. Devolve False se ela foi ignorada (repetida ou antiga)."""
        if self.repetida(message_id):
            logger.info("Mensagem WhatsApp repetida ignorada: id=%s", message_id)
            return False
        if self.antiga(enviada_em):
            logger.info("Mensagem WhatsApp antiga ignorada: id=%s", message_id or "sem-id")
            return False

        # A pessoa escreveu: o aviso de chamado não aberto não vale mais.
        self._cancelar_aviso(celular)
        conversa = self._conversas.setdefault(celular, _Conversa())
        # SQUAD1-148: cada mensagem vale até 1.000 caracteres e um lote guarda as 20 últimas,
        # para mensagens gigantes não encherem a memória enquanto a pessoa ainda escreve. As
        # últimas, e não as primeiras: a mais nova pode ser a emergência.
        conversa.pendentes.append(texto[: travas.TAMANHO_MAXIMO])
        del conversa.pendentes[: -travas.MENSAGENS_POR_LOTE]
        # Chegou outra mensagem: a espera recomeça.
        if conversa.tarefa and not conversa.tarefa.done():
            conversa.tarefa.cancel()
        tarefa = asyncio.create_task(self._esperar(celular))
        conversa.tarefa = tarefa
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)
        return True

    async def _esperar(self, celular: str) -> None:
        try:
            await asyncio.sleep(self._espera())
        except asyncio.CancelledError:
            return
        conversa = self._conversas.pop(celular, None)
        if conversa is None or not conversa.pendentes:
            return
        try:
            await self._responder_uma_vez(celular, conversa.pendentes)
        except Exception:
            # Uma falha não pode derrubar as próximas conversas. Sem o celular no log.
            logger.exception("Falha ao responder no WhatsApp")

    async def _manter_digitando(self, celular: str) -> None:
        """Renova o "digitando…" até ser cancelado ou chegar ao máximo. Falha só vai ao log."""
        for _ in range(DIGITANDO_BLOCOS_MAXIMOS):
            try:
                await asyncio.to_thread(self._digitando, celular, DIGITANDO_BLOCO_SEGUNDOS)
            except asyncio.CancelledError:
                raise
            except Exception as erro:
                # Sem o "digitando…" a resposta sai do mesmo jeito. Sem o celular no log.
                logger.warning("WhatsApp: digitando não enviado (%s)", alerta._descrever(erro))
                return

    async def _responder_uma_vez(self, celular: str, mensagens: list[str]) -> None:
        inicio = time.monotonic()
        digitando = (
            asyncio.create_task(self._manter_digitando(celular)) if self._envio_ligado() else None
        )
        try:
            resposta = await self._responder(celular, mensagens)
        finally:
            # A resposta está pronta (ou a trava calou o bot): para de renovar. O bloco em
            # andamento termina sozinho na Evolution; a mensagem que chega também o tira.
            if digitando is not None:
                digitando.cancel()
        if isinstance(resposta, str):
            resposta = Resposta(resposta)
        if resposta is None or not resposta.texto:
            logger.info("WhatsApp: %d mensagem(ns) juntas, sem resposta", len(mensagens))
            return
        texto = resposta.texto
        try:
            if not self._envio_ligado():
                logger.info(
                    "WhatsApp: resposta simulada (WHATSAPP_BOT_ENVIAR falso), %d caracteres",
                    len(texto),
                )
            else:
                await asyncio.to_thread(self._enviar, celular, texto)
                logger.info(
                    "WhatsApp: resposta enviada, %d caracteres, %.1f s depois da espera",
                    len(texto),
                    time.monotonic() - inicio,
                )
        finally:
            # Depois do envio (ou da simulação): a emergência só é gravada depois da orientação.
            # Se o envio falhar, ela é gravada mesmo assim, para o síndico receber o alerta.
            if resposta.depois_de_enviar is not None:
                await resposta.depois_de_enviar()
        if resposta.aviso_sem_resposta is not None:
            self._agendar_aviso(celular, resposta.aviso_sem_resposta)

    def _cancelar_aviso(self, celular: str) -> None:
        tarefa = self._avisos.pop(celular, None)
        if tarefa is not None and not tarefa.done():
            tarefa.cancel()

    def _agendar_aviso(
        self, celular: str, avisar: Callable[[], Awaitable[Resposta | None]]
    ) -> None:
        self._cancelar_aviso(celular)
        tarefa = asyncio.create_task(self._avisar_depois(celular, avisar))
        self._avisos[celular] = tarefa

    async def _avisar_depois(
        self, celular: str, avisar: Callable[[], Awaitable[Resposta | None]]
    ) -> None:
        try:
            await asyncio.sleep(self._espera_do_aviso())
        except asyncio.CancelledError:
            return
        if self._avisos.get(celular) is asyncio.current_task():
            del self._avisos[celular]
        try:
            aviso = await avisar()
            if aviso is None or not aviso.texto:
                return
            try:
                if not self._envio_ligado():
                    logger.info(
                        "WhatsApp: aviso de chamado não aberto simulado, %d caracteres",
                        len(aviso.texto),
                    )
                else:
                    await asyncio.to_thread(self._enviar, celular, aviso.texto)
                    logger.info("WhatsApp: aviso de chamado não aberto enviado")
            finally:
                if aviso.depois_de_enviar is not None:
                    await aviso.depois_de_enviar()
        except Exception:
            # Sem o celular no log.
            logger.exception("Falha ao mandar o aviso de chamado não aberto")

    async def aguardar(self) -> None:
        """Para os testes: espera as respostas em andamento terminarem."""
        while self._tarefas:
            await asyncio.gather(*self._tarefas, return_exceptions=True)

    async def aguardar_avisos(self) -> None:
        """Para os testes: espera os avisos agendados saírem (ou serem cancelados)."""
        while self._avisos:
            await asyncio.gather(*list(self._avisos.values()), return_exceptions=True)


ritmo = Ritmo()
