"""Embedding da ocorrência para os casos parecidos (SQUAD1-116, história SQUAD1-98).

Gera o vetor do texto da ocorrência com o gemini-embedding-001 (768 dimensões) e grava pela
função gravar_embedding_ocorrencia (SQUAD1-108). Acontece em três momentos:

1. ao registrar, logo depois da classificação (app/webhook.py);
2. ao concluir, pelo POST /embedding (app/webhook.py), que o gatilho embedding_ao_concluir
   chama; o texto passa a ter o comentário de conclusão;
3. no "classificar pendentes" (app/pendentes.py), para o que ficou sem embedding.

Regras em docs/decisoes/2026-12-02-squad1-116-embeddings.md.
"""

import logging
import math
import re
from collections.abc import Callable, Sequence
from functools import lru_cache
from uuid import UUID

import httpx
from google import genai
from google.genai import types

from app import banco
from app.config import settings

logger = logging.getLogger(__name__)

# Precisa ser igual ao tamanho da coluna da SQUAD1-108.
DIMENSOES = 768

# (texto) -> vetor. Os testes passam um dublê.
Gerador = Callable[[str], list[float]]


class EmbeddingSemChave(RuntimeError):
    """LLM_API_KEY vazia: não há como gerar o embedding."""


# Dados pessoais que o código reconhece no comentário do funcionário, que é texto livre de quem
# não tem conta. Mesmos padrões do título curto (SQUAD1-113) e da página da tarefa (SQUAD1-118).
# Nomes de pessoas não são reconhecidos.
_DADOS_PESSOAIS = [
    re.compile(r"\S+@\S+"),
    re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    re.compile(r"\+?\(?\d[\d\s().-]{6,}\d"),
    re.compile(
        r"\b(?:apto|apt|ap|apartamento|unid|unidade|casa|sala|loja|cobertura)\.?\s*"
        r"(?:n\.?\s*[º°o]?\.?\s*)?\d+(?:-?[a-z])?\b",
        re.IGNORECASE,
    ),
]


def mascarar(texto: str) -> str:
    """Troca e-mail, CPF, telefone e número de unidade por [removido]."""
    for padrao in _DADOS_PESSOAIS:
        texto = padrao.sub("[removido]", texto)
    return texto


def montar_texto(descricao: str, local: str | None, comentario: str | None) -> str:
    """Local, relato e, depois da conclusão, o que foi feito (sem dados pessoais reconhecíveis).
    Nada de quem relatou. Relato e local são os mesmos que a classificação já manda."""
    partes = []
    if local:
        partes.append(f"Local: {local}")
    partes.append(f"Problema: {descricao}")
    if comentario:
        partes.append(f"O que foi feito: {mascarar(comentario)}")
    return "\n".join(partes)


def descrever_erro(erro: Exception) -> str:
    """Tipo do erro e, se veio do banco, o código HTTP. Nunca a chave nem o texto."""
    if isinstance(erro, httpx.HTTPStatusError):
        return f"{type(erro).__name__} {erro.response.status_code}"
    return type(erro).__name__


@lru_cache(maxsize=1)
def _cliente(chave: str) -> genai.Client:
    return genai.Client(
        api_key=chave,
        http_options=types.HttpOptions(
            timeout=int(settings.llm_timeout_embedding_segundos * 1000),  # em milissegundos
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def normalizar(vetor: Sequence[float]) -> list[float]:
    """Comprimento 1: com menos de 3072 dimensões, o Google pede para normalizar."""
    norma = math.sqrt(sum(valor * valor for valor in vetor))
    if norma == 0:
        raise ValueError("Embedding vazio.")
    return [valor / norma for valor in vetor]


def gerar_com_gemini(texto: str) -> list[float]:
    """Levanta exceção se a Gemini falhar, demorar ou devolver o tamanho errado."""
    if not settings.llm_api_key:
        raise EmbeddingSemChave("LLM_API_KEY vazia.")
    resposta = _cliente(settings.llm_api_key).models.embed_content(
        model=settings.llm_modelo_embedding,
        contents=texto,
        config=types.EmbedContentConfig(
            task_type="SEMANTIC_SIMILARITY", output_dimensionality=DIMENSOES
        ),
    )
    valores = list(resposta.embeddings[0].values or [])
    if len(valores) != DIMENSOES:
        raise ValueError(f"Embedding com {len(valores)} dimensões; esperado {DIMENSOES}.")
    return normalizar(valores)


def atualizar_embedding(ocorrencia_id: UUID, gerar: Gerador = gerar_com_gemini) -> bool:
    """Gera e grava o embedding do texto atual da ocorrência. Devolve False se não havia o
    que gravar. Levanta exceção se a geração ou a gravação falhar: quem chama registra."""
    dados = banco.buscar_dados_do_embedding(ocorrencia_id)
    if dados is None:
        logger.warning("Ocorrência %s não encontrada para o embedding.", ocorrencia_id)
        return False
    com_conclusao = dados.status == "concluido"
    texto = montar_texto(dados.descricao, dados.local, dados.comentario if com_conclusao else None)
    vetor = gerar(texto)
    banco.gravar_embedding(ocorrencia_id, vetor, settings.llm_modelo_embedding, com_conclusao)
    logger.info(
        "Embedding gravado para a ocorrência %s (%s).",
        ocorrencia_id,
        "com a conclusão" if com_conclusao else "ao registrar",
    )
    return True


def atualizar_sem_derrubar(ocorrencia_id: UUID) -> None:
    """Para o segundo plano: a falha fica no log, e o "classificar pendentes" tenta depois."""
    if not settings.llm_api_key:
        logger.info("Sem LLM_API_KEY: embedding da ocorrência %s fica para depois.", ocorrencia_id)
        return
    try:
        atualizar_embedding(ocorrencia_id)
    except Exception as erro:
        logger.warning(
            "Falha no embedding da ocorrência %s (%s).", ocorrencia_id, descrever_erro(erro)
        )
