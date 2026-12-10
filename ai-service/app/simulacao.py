"""Simulação do bot do WhatsApp (SQUAD1-144): POST /bot/simular.

Recebe o celular e as mensagens que a pessoa mandaria e devolve o que o bot responderia e as
ferramentas que o agente chamou, sem mandar nada pelo WhatsApp. Serve para rodar as conversas
de teste da S4.1 (T01 a T21) sem gastar o chip.

- Só existe com BOT_SIMULACAO verdadeiro (só no local) e WHATSAPP_BOT_ENVIAR falso (nunca na
  prod). Desligada, responde 404, antes de conferir o segredo.
- Pede o mesmo X-Webhook-Secret do POST /whatsapp.
- As mensagens de uma chamada são as que o ritmo juntaria (SQUAD1-143): o bot responde uma vez.
  A conversa continua na chamada seguinte do mesmo celular, como no WhatsApp; nova_conversa
  começa do zero.
- O resto é igual ao WhatsApp com WHATSAPP_BOT_ENVIAR falso: a resposta não sai, mas a conversa
  é gravada e a emergência é registrada depois da resposta, pelas funções reais do banco.
"""

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from pydantic_ai import capture_run_messages
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from app import bot_agente
from app import bot_ferramentas as ferramentas
from app.config import settings
from app.whatsapp import (
    MensagemWhatsApp,
    conferir_segredo_evolution,
    mascarar_celular,
    normalizar_celular,
    texto_para_o_bot_de,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# Mensagens que o ritmo juntaria numa resposta. Mais que isso não é uma pessoa escrevendo.
MENSAGENS_POR_CHAMADA = 10

Midia = Literal["nenhuma", "imagem", "video", "audio", "documento", "figurinha"]


class MensagemSimulada(BaseModel):
    texto: str = Field(default="", max_length=ferramentas.LIMITE_MENSAGEM)
    # Foto, áudio etc. chegam ao agente com a mesma marca do WhatsApp; o texto vale como legenda.
    midia: Midia = "nenhuma"


class PedidoSimulacao(BaseModel):
    celular: str = Field(max_length=30)
    mensagens: list[MensagemSimulada] = Field(min_length=1, max_length=MENSAGENS_POR_CHAMADA)
    nova_conversa: bool = False


class ChamadaDeFerramenta(BaseModel):
    nome: str
    argumentos: dict[str, Any]
    resultado: str | None


class RespostaSimulacao(BaseModel):
    # None quando nenhuma mensagem chegaria ao bot (ex.: só mensagem vazia) ou quando uma
    # trava do bot (SQUAD1-148) o deixa calado.
    resposta: str | None
    # As ferramentas que o agente chamou nesta resposta, na ordem. O registro da emergência que o
    # código garante (quando a IA orienta e não chama a ferramenta) não aparece aqui: confira no
    # banco.
    ferramentas: list[ChamadaDeFerramenta]


def conferir_simulacao_ligada() -> None:
    """Desligada, a rota não existe para quem chama. Com o envio do bot ligado (o sinal de
    prod), também não, mesmo que BOT_SIMULACAO tenha ficado verdadeiro por engano.
    """
    if not settings.bot_simulacao or settings.whatsapp_bot_enviar:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not Found")


def ferramentas_desta_resposta(mensagens: list[ModelMessage]) -> list[ChamadaDeFerramenta]:
    """As chamadas de ferramenta depois da última mensagem da pessoa, com o retorno de cada uma.

    O que vem antes é o histórico das respostas anteriores.
    """
    inicio = 0
    for indice, mensagem in enumerate(mensagens):
        if isinstance(mensagem, ModelRequest) and any(
            isinstance(parte, UserPromptPart) for parte in mensagem.parts
        ):
            inicio = indice
    retornos: dict[str, str] = {}
    chamadas: list[ToolCallPart] = []
    for mensagem in mensagens[inicio:]:
        if isinstance(mensagem, ModelResponse):
            chamadas.extend(p for p in mensagem.parts if isinstance(p, ToolCallPart))
        elif isinstance(mensagem, ModelRequest):
            for parte in mensagem.parts:
                if isinstance(parte, ToolReturnPart):
                    retornos[parte.tool_call_id] = str(parte.content)
    return [
        ChamadaDeFerramenta(
            nome=chamada.tool_name,
            argumentos=chamada.args_as_dict(),
            resultado=retornos.get(chamada.tool_call_id),
        )
        for chamada in chamadas
    ]


@router.post(
    "/bot/simular",
    response_model=RespostaSimulacao,
    dependencies=[Depends(conferir_simulacao_ligada), Depends(conferir_segredo_evolution)],
)
async def simular_conversa(pedido: PedidoSimulacao) -> RespostaSimulacao:
    celular = normalizar_celular(pedido.celular)
    if celular is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Celular inválido.")
    if pedido.nova_conversa:
        bot_agente.esquecer_conversa(celular)

    textos = []
    for mensagem in pedido.mensagens:
        texto = texto_para_o_bot_de(
            MensagemWhatsApp(
                message_id="",
                instancia="simulacao",
                celular=celular,
                texto=mensagem.texto,
                midia=mensagem.midia,
            )
        )
        if texto:
            textos.append(texto)
    if not textos:
        return RespostaSimulacao(resposta=None, ferramentas=[])

    # Sem o texto da pessoa nem o celular inteiro no log, como no WhatsApp.
    logger.info(
        "Simulação do bot: celular=%s, %d mensagem(ns)", mascarar_celular(celular), len(textos)
    )
    with capture_run_messages() as mensagens_da_ia:
        resposta = await bot_agente.responder(celular, textos)
    # Como no ritmo com WHATSAPP_BOT_ENVIAR falso: nada sai, e o que vem depois do envio
    # (gravar a resposta, registrar a emergência) acontece.
    if resposta is None or not resposta.texto:
        # Travas do bot (SQUAD1-148): acima de um limite, o bot fica calado. Como no ritmo, sem
        # texto nada vem depois do envio.
        return RespostaSimulacao(
            resposta=None, ferramentas=ferramentas_desta_resposta(mensagens_da_ia)
        )
    if resposta.depois_de_enviar is not None:
        await resposta.depois_de_enviar()
    return RespostaSimulacao(
        resposta=resposta.texto or None,
        ferramentas=ferramentas_desta_resposta(mensagens_da_ia),
    )
