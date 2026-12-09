"""POST /aviso-morador: aviso no WhatsApp quando o chamado anda (SQUAD1-130).

O banco cria um registro em avisos_morador (máximo 1 encaminhada e 1 concluída por ocorrência)
e chama esta rota com o id do aviso. Responde 202 na hora e, em segundo plano, reaproveita o
envio pela Evolution API e o intervalo/cota compartilhada de app.alerta.
"""

import logging
import time
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel

from app import alerta, banco
from app.alerta import Enviador
from app.banco import DadosDoAvisoMorador
from app.config import settings
from app.webhook import conferir_segredo

logger = logging.getLogger(__name__)

router = APIRouter()

TITULO_PADRAO = "Seu chamado no condomínio"

_MENSAGEM_POR_TIPO: dict[str, str] = {
    "encaminhada": "Seu chamado foi encaminhado para a equipe do condomínio.",
    "concluida": "Seu chamado foi concluído. Se o problema continuar, abra um novo chamado.",
}


def link_minhas_ocorrencias() -> str:
    """URL pública da página Minhas ocorrências configurada via APP_URL."""
    return f"{settings.app_url.rstrip('/')}/minhas-ocorrencias"


def montar_mensagem(dados: DadosDoAvisoMorador) -> str:
    """Formata o aviso sem expor prioridade, número, relato livre, funcionário ou comentário."""
    corpo = _MENSAGEM_POR_TIPO.get(dados.tipo)
    if corpo is None:
        raise ValueError(f"Tipo de aviso desconhecido: {dados.tipo}")
    condominio = alerta.texto_seguro(dados.nome_condominio, 80)
    titulo = alerta.texto_seguro(dados.titulo, 80) or TITULO_PADRAO
    return "\n".join(
        [
            f"*Sindicondo · {condominio}*",
            titulo,
            corpo,
            f"Ver em Minhas ocorrências: {link_minhas_ocorrencias()}",
        ]
    )


def processar_aviso_morador(
    aviso_id: UUID,
    *,
    enviar: Enviador = alerta.enviar_pela_evolution,
    relogio: Callable[[], float] = time.monotonic,
    dormir: Callable[[float], None] = time.sleep,
) -> None:
    """Envia ou simula o aviso ao morador e grava o resultado sem propagar falha de envio."""
    dados = banco.buscar_dados_do_aviso_morador(aviso_id)
    if dados is None:
        logger.warning("Aviso ao morador %s não encontrado.", aviso_id)
        return
    if dados.situacao != "pendente":
        logger.info("Aviso ao morador %s já foi tratado (%s).", aviso_id, dados.situacao)
        return
    if dados.tipo not in _MENSAGEM_POR_TIPO:
        banco.registrar_aviso_morador(aviso_id, "falha", "Tipo de aviso inválido.", 0)
        return

    destino = alerta.normalizar_celular(dados.celular)
    if not destino:
        banco.registrar_aviso_morador(aviso_id, "falha", "Morador sem celular válido.", 0)
        return

    if not settings.alerta_enviar:
        banco.registrar_aviso_morador(
            aviso_id, "simulado", "Simulado fora da prod: 1 destinatário.", 0
        )
        return

    if not alerta._envio.acquire(timeout=alerta.ESPERA_MAXIMA_DA_VEZ_SEGUNDOS):
        logger.warning("Aviso ao morador %s esperou demais pela vez: fica pendente.", aviso_id)
        return
    enviada = False
    detalhe_erro = ""
    try:
        reserva = banco.reservar_aviso_morador(aviso_id, 1, alerta.LIMITE_POR_DIA)
        if reserva == "ocupado":
            logger.info("Aviso ao morador %s já está sendo tratado.", aviso_id)
            return
        if reserva == "limite":
            logger.warning("Aviso ao morador %s barrado pelo limite diário.", aviso_id)
            return

        texto = montar_mensagem(dados)
        alerta._esperar_intervalo(relogio, dormir)
        try:
            enviar(destino, texto)
            enviada = True
        except Exception as erro:
            detalhe_erro = f"Envio falhou: {alerta._descrever(erro)}."
    finally:
        alerta._envio.release()

    if enviada:
        situacao, detalhe, mensagens = "enviado", "Enviado para 1 destinatário.", 1
    else:
        situacao, detalhe, mensagens = "falha", detalhe_erro, 0

    try:
        banco.registrar_aviso_morador(aviso_id, situacao, detalhe, mensagens)
    except Exception as erro:
        logger.error(
            "Aviso ao morador %s: envio=%s, mas o registro falhou (%s).",
            aviso_id,
            situacao,
            alerta._descrever(erro),
        )
        return
    logger.info("Aviso ao morador %s finalizado (%s).", aviso_id, situacao)


def processar_sem_derrubar(aviso_id: UUID) -> None:
    """Segundo plano: falha do banco fica no log e o aviso continua pendente."""
    try:
        processar_aviso_morador(aviso_id)
    except Exception as erro:
        logger.warning(
            "Falha ao processar o aviso ao morador %s (%s).",
            aviso_id,
            alerta._descrever(erro),
        )


class PedidoAvisoMorador(BaseModel):
    id: UUID


@router.post(
    "/aviso-morador",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    dependencies=[Depends(conferir_segredo)],
)
def receber_aviso_morador(pedido: PedidoAvisoMorador, tarefas: BackgroundTasks) -> Response:
    """Recebe o id do registro em avisos_morador e processa o envio em segundo plano."""
    tarefas.add_task(processar_sem_derrubar, pedido.id)
    return Response(status_code=status.HTTP_202_ACCEPTED)
