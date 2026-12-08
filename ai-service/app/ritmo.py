"""Ritmo do bot no WhatsApp (SQUAD1-143, regra 20 da S4.1).

O POST /whatsapp (SQUAD1-102) responde à Evolution na hora e entrega cada mensagem aqui:

1. mensagem repetida (mesmo id) ou antiga (mais de 2 minutos, como no reenvio em massa quando a
   Evolution reconecta) é ignorada;
2. depois de cada mensagem, o bot espera WHATSAPP_ESPERA_SEGUNDOS. Se chegar outra do mesmo
   celular nesse tempo, a espera recomeça;
3. quando a pessoa para de escrever, o bot responde uma vez só, com todas as mensagens juntas;
4. cada resposta é uma mensagem só. O envio divide a vez com o alerta de urgente (SQUAD1-115):
   no mínimo 3 segundos entre mensagens do chip;
5. fora da prod (WHATSAPP_BOT_ENVIAR falso), a resposta fica só no log, como no alerta.

Quem escreve a resposta é o agente do bot (SQUAD1-141). Até ele existir, não há resposta: o
ritmo junta as mensagens e registra no log, sem mandar nada.

Regras em docs/decisoes/2026-12-08-squad1-143-ritmo-do-bot.md.
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app import alerta
from app.config import settings

logger = logging.getLogger(__name__)

# Mensagem com mais tempo que isso é ignorada (reenvio quando a Evolution reconecta).
IDADE_MAXIMA_SEGUNDOS = 120
# Quantos ids de mensagem ficam guardados para reconhecer a repetida. Ficam só na memória: se o
# serviço reiniciar, a trava da mensagem antiga cobre o reenvio.
IDS_GUARDADOS = 1000

# Recebe o celular e as mensagens juntas; devolve o texto da resposta ou None (sem resposta).
Responder = Callable[[str, list[str]], Awaitable[str | None]]
# Manda uma mensagem para o celular. Síncrono, como o envio do alerta.
Enviar = Callable[[str, str], object]


async def sem_resposta(celular: str, mensagens: list[str]) -> str | None:
    """Enquanto o agente do bot (SQUAD1-141) não existe, nada é respondido."""
    return None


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
        responder: Responder = sem_resposta,
        enviar: Enviar = enviar_com_intervalo,
        envio_ligado: Callable[[], bool] = lambda: settings.whatsapp_bot_enviar,
        agora: Callable[[], float] = time.time,
    ) -> None:
        self._espera = espera
        self._responder = responder
        self._enviar = enviar
        self._envio_ligado = envio_ligado
        self._agora = agora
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

        conversa = self._conversas.setdefault(celular, _Conversa())
        conversa.pendentes.append(texto)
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

    async def _responder_uma_vez(self, celular: str, mensagens: list[str]) -> None:
        texto = await self._responder(celular, mensagens)
        if not texto:
            logger.info("WhatsApp: %d mensagem(ns) juntas, sem resposta", len(mensagens))
            return
        if not self._envio_ligado():
            logger.info(
                "WhatsApp: resposta simulada (WHATSAPP_BOT_ENVIAR falso), %d caracteres",
                len(texto),
            )
            return
        await asyncio.to_thread(self._enviar, celular, texto)
        logger.info("WhatsApp: resposta enviada, %d caracteres", len(texto))

    async def aguardar(self) -> None:
        """Para os testes: espera as respostas em andamento terminarem."""
        while self._tarefas:
            await asyncio.gather(*self._tarefas, return_exceptions=True)


ritmo = Ritmo()
