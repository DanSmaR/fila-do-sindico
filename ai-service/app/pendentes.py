"""POST /classificar-pendentes: rede de segurança do webhook (SQUAD1-80).

O banco chama esta rota quando o gestor abre o painel (função classificar_pendentes). Classifica
as ocorrências que ficaram sem prioridade porque o aviso do gatilho se perdeu (ai-service fora
do ar, reinício no meio da classificação, Vault sem configuração).

Depois, gera os embeddings que faltam (SQUAD1-116): ocorrências sem embedding e concluídas cujo
embedding ainda não tem a conclusão. Pega também os casos da demo, que já nascem concluídos.
"""

import logging
import threading

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status

from app import banco
from app.config import settings
from app.embedding import atualizar_embedding, descrever_erro
from app.webhook import classificar_e_gravar, conferir_segredo

logger = logging.getLogger(__name__)

router = APIRouter()

# Para não estourar a cota grátis da Gemini numa chamada só. As demais ficam para a próxima.
LIMITE_POR_CHAMADA = 20

# Dois gestores abrindo o painel juntos não classificam a mesma ocorrência duas vezes.
_rodando = threading.Lock()


def classificar_pendentes() -> None:
    """Segundo plano. Falhas ficam no log; as pendentes continuam para a próxima chamada."""
    if not _rodando.acquire(blocking=False):
        logger.info("Classificação das pendentes já em andamento: nada a fazer.")
        return
    try:
        try:
            ids = banco.listar_pendentes(LIMITE_POR_CHAMADA)
        except Exception:
            # Segue para os embeddings: uma falha aqui não pode travar os dois.
            logger.exception("Falha ao listar as ocorrências pendentes.")
            ids = []
        logger.info("%d ocorrência(s) pendente(s) para classificar.", len(ids))
        for ocorrencia_id in ids:
            classificar_e_gravar(ocorrencia_id)
        gerar_embeddings_pendentes()
    finally:
        _rodando.release()


def gerar_embeddings_pendentes() -> None:
    """Até LIMITE_POR_CHAMADA embeddings que faltam. Uma falha não para as outras."""
    if not settings.llm_api_key:
        return
    try:
        ids = banco.listar_sem_embedding(LIMITE_POR_CHAMADA)
    except Exception:
        logger.exception("Falha ao listar as ocorrências sem embedding.")
        return
    logger.info("%d ocorrência(s) sem embedding.", len(ids))
    for ocorrencia_id in ids:
        try:
            atualizar_embedding(ocorrencia_id)
        except Exception as erro:
            logger.warning(
                "Falha no embedding da ocorrência %s (%s).", ocorrencia_id, descrever_erro(erro)
            )


@router.post(
    "/classificar-pendentes",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    dependencies=[Depends(conferir_segredo)],
)
def receber_pedido(tarefas: BackgroundTasks) -> Response:
    tarefas.add_task(classificar_pendentes)
    return Response(status_code=status.HTTP_202_ACCEPTED)
