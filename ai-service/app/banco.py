"""Acesso ao banco pela API REST do Supabase, com a chave secreta (papel service_role).

Só o que o webhook, o "classificar pendentes" e o alerta precisam: ler e listar as ocorrências,
gravar a classificação pela função gravar_classificacao (migração
20261124035604_classificacao_ia.sql), a sugestão de funcionário pelas funções dados_da_sugestao
e gravar_sugestao_funcionario, o embedding pelas funções dados_do_embedding,
gravar_embedding_ocorrencia e ocorrencias_sem_embedding (SQUAD1-116 e SQUAD1-108), e ler e
registrar o alerta de urgente (SQUAD1-115 e 106).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx

from app.config import settings
from app.schemas import Classificacao

TEMPO_LIMITE_SEGUNDOS = 10.0
# O aviso do gatilho espera até 90 s: antes de 2 minutos, a ocorrência ainda pode estar a caminho.
IDADE_MINIMA_PENDENTE = timedelta(minutes=2)


# Os testes trocam por um httpx.MockTransport; em produção fica None (rede de verdade).
_transporte: httpx.BaseTransport | None = None


class BancoNaoConfigurado(RuntimeError):
    """Falta SUPABASE_URL ou SUPABASE_SECRET_KEY no ambiente."""


@dataclass(frozen=True)
class OcorrenciaParaClassificar:
    id: UUID
    descricao: str
    local: str | None
    ja_classificada: bool


def _cabecalhos(chave: str) -> dict[str, str]:
    """A chave nova (sb_secret_...) não é JWT: vai só no apikey, como pede a documentação do
    Supabase. A chave antiga (JWT service_role) precisa também do Authorization."""
    if chave.startswith("sb_secret_"):
        return {"apikey": chave}
    return {"apikey": chave, "Authorization": f"Bearer {chave}"}


def _cliente() -> httpx.Client:
    chave = settings.supabase_secret_key
    if not settings.supabase_url:
        raise BancoNaoConfigurado("SUPABASE_URL não configurada.")
    if not chave:
        raise BancoNaoConfigurado("SUPABASE_SECRET_KEY não configurada.")
    return httpx.Client(
        base_url=f"{settings.supabase_url.rstrip('/')}/rest/v1",
        headers=_cabecalhos(chave),
        timeout=TEMPO_LIMITE_SEGUNDOS,
        transport=_transporte,
    )


def buscar_ocorrencia(ocorrencia_id: UUID) -> OcorrenciaParaClassificar | None:
    """Lê a descrição e o local no banco e diz se a IA já classificou a ocorrência."""
    with _cliente() as cliente:
        resposta = cliente.get(
            "/ocorrencias",
            params={
                "id": f"eq.{ocorrencia_id}",
                "select": "id,descricao,local,classificacoes_ia(id)",
                "classificacoes_ia.status_processamento": "eq.sucesso",
            },
        )
        resposta.raise_for_status()
        linhas = resposta.json()
    if not linhas:
        return None
    linha = linhas[0]
    return OcorrenciaParaClassificar(
        id=UUID(linha["id"]),
        descricao=linha["descricao"],
        local=linha["local"],
        ja_classificada=bool(linha["classificacoes_ia"]),
    )


def gravar_classificacao(
    ocorrencia_id: UUID,
    classificacao: Classificacao,
    origem: str,
    modelo_versao: str,
    titulo: str,
) -> None:
    """Grava pela função do banco. Repetir não duplica, e a escolha do gestor fica."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/gravar_classificacao",
            json={
                "p_ocorrencia_id": str(ocorrencia_id),
                "p_urgencia": classificacao.urgencia,
                "p_categoria": classificacao.categoria,
                "p_justificativa": classificacao.justificativa,
                "p_origem": origem,
                "p_modelo_versao": modelo_versao,
                "p_titulo_curto": titulo,
            },
        )
        resposta.raise_for_status()


@dataclass(frozen=True)
class DadosDaSugestao:
    status: str
    categoria: str | None
    # Só os ativos do condomínio da ocorrência: id, nome, funcao e tarefas_abertas.
    funcionarios: list[dict]


def buscar_dados_da_sugestao(ocorrencia_id: UUID) -> DadosDaSugestao | None:
    """Status, categoria e funcionários pela função dados_da_sugestao (SQUAD1-119)."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/dados_da_sugestao", json={"p_ocorrencia_id": str(ocorrencia_id)}
        )
        resposta.raise_for_status()
        dados = resposta.json()
    if not dados:
        return None
    return DadosDaSugestao(
        status=dados["status"],
        categoria=dados["categoria"],
        funcionarios=dados["funcionarios"],
    )


def gravar_sugestao(ocorrencia_id: UUID, funcionario_id: UUID | None, motivo: str) -> None:
    """Grava pela função do banco (SQUAD1-110), que só aceita a ocorrência em Novo."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/gravar_sugestao_funcionario",
            json={
                "p_ocorrencia_id": str(ocorrencia_id),
                "p_funcionario_id": None if funcionario_id is None else str(funcionario_id),
                "p_motivo": motivo,
            },
        )
        resposta.raise_for_status()


def listar_pendentes(limite: int) -> list[UUID]:
    """Ocorrências sem prioridade, das mais antigas para as mais novas.

    urgencia_atual nula já pula as que o gestor classificou à mão (SQUAD1-80). As de menos de 2
    minutos ficam de fora: o webhook ainda pode estar classificando, e pegá-las agora
    classificaria a mesma ocorrência duas vezes (mesma regra de classificar_pendentes no banco).
    """
    limite_de_idade = datetime.now(UTC) - IDADE_MINIMA_PENDENTE
    with _cliente() as cliente:
        resposta = cliente.get(
            "/ocorrencias",
            params={
                "select": "id",
                "urgencia_atual": "is.null",
                "created_at": f"lt.{limite_de_idade.isoformat()}",
                "order": "created_at.asc",
                "limit": limite,
            },
        )
        resposta.raise_for_status()
        return [UUID(linha["id"]) for linha in resposta.json()]


@dataclass(frozen=True)
class DadosDoEmbedding:
    status: str
    descricao: str
    local: str | None
    # Comentário da última delegação concluída; nulo se não houve.
    comentario: str | None


def buscar_dados_do_embedding(ocorrencia_id: UUID) -> DadosDoEmbedding | None:
    """Texto da ocorrência pela função dados_do_embedding (SQUAD1-116)."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/dados_do_embedding", json={"p_ocorrencia_id": str(ocorrencia_id)}
        )
        resposta.raise_for_status()
        dados = resposta.json()
    if not dados:
        return None
    return DadosDoEmbedding(
        status=dados["status"],
        descricao=dados["descricao"],
        local=dados["local"],
        comentario=dados["comentario"],
    )


def gravar_embedding(
    ocorrencia_id: UUID, vetor: list[float], modelo: str, com_conclusao: bool
) -> None:
    """Grava pela função gravar_embedding_ocorrencia (SQUAD1-108). Repetir substitui."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/gravar_embedding_ocorrencia",
            json={
                "p_ocorrencia_id": str(ocorrencia_id),
                "p_embedding": vetor,
                "p_modelo": modelo,
                "p_com_conclusao": com_conclusao,
            },
        )
        resposta.raise_for_status()


def listar_sem_embedding(limite: int) -> list[UUID]:
    """Ocorrências sem embedding ou concluídas com o embedding sem a conclusão (SQUAD1-108)."""
    with _cliente() as cliente:
        resposta = cliente.post("/rpc/ocorrencias_sem_embedding", json={"p_limite": limite})
        resposta.raise_for_status()
        return [UUID(valor) for valor in resposta.json()]


@dataclass(frozen=True)
class DadosDoAlerta:
    situacao: str
    ocorrencia_id: UUID
    nome_condominio: str
    # Título curto (SQUAD1-105/113). Nulo sem ele: o alerta usa um texto fixo, nunca o relato.
    titulo: str | None
    # Só o nome de quem relatou; nulo se não houver.
    relatado_por: str | None
    registrado_em: datetime
    # Celular dos síndicos ativos do condomínio (SQUAD1-104).
    celulares: list[str]
    # Mensagens enviadas hoje por todos os alertas, para o limite diário do sandbox.
    mensagens_hoje: int
    # SQUAD1-174. Categoria e local aparecem no alerta; a descrição serve só para detectar o tipo
    # de emergência quando não há título, e nunca entra no texto.
    categoria: str | None = None
    local: str | None = None
    descricao: str | None = None


def buscar_dados_do_alerta(alerta_id: UUID) -> DadosDoAlerta | None:
    """Dados do alerta pela função dados_do_alerta (SQUAD1-106)."""
    with _cliente() as cliente:
        resposta = cliente.post("/rpc/dados_do_alerta", json={"p_alerta_id": str(alerta_id)})
        resposta.raise_for_status()
        dados = resposta.json()
    if not dados:
        return None
    return DadosDoAlerta(
        situacao=dados["situacao"],
        ocorrencia_id=UUID(dados["ocorrencia_id"]),
        nome_condominio=dados["nome_condominio"],
        titulo=dados.get("titulo"),
        relatado_por=dados["relatado_por"],
        registrado_em=datetime.fromisoformat(dados["registrado_em"]),
        celulares=list(dados["celulares"] or []),
        mensagens_hoje=int(dados["mensagens_hoje"]),
        categoria=dados.get("categoria"),
        local=dados.get("local"),
        descricao=dados.get("descricao"),
    )


def registrar_alerta(alerta_id: UUID, situacao: str, detalhe: str, mensagens: int) -> None:
    """Grava enviado, simulado ou falha pela função registrar_alerta (SQUAD1-106)."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/registrar_alerta",
            json={
                "p_alerta_id": str(alerta_id),
                "p_situacao": situacao,
                "p_detalhe": detalhe,
                "p_mensagens": mensagens,
            },
        )
        resposta.raise_for_status()


def reservar_alerta(alerta_id: UUID, mensagens: int, limite_do_dia: int) -> str:
    """Pela função reservar_alerta (SQUAD1-106): "ok", "ocupado" (já não estava pendente) ou
    "limite" (as mensagens passariam do limite do dia). Atômica no banco."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/reservar_alerta",
            json={
                "p_alerta_id": str(alerta_id),
                "p_mensagens": mensagens,
                "p_limite_do_dia": limite_do_dia,
            },
        )
        resposta.raise_for_status()
        return str(resposta.json())


@dataclass(frozen=True)
class DadosDoAvisoMorador:
    situacao: str
    tipo: str
    ocorrencia_id: UUID
    nome_condominio: str
    titulo: str | None
    celular: str | None
    mensagens_hoje: int


def buscar_dados_do_aviso_morador(aviso_id: UUID) -> DadosDoAvisoMorador | None:
    """Dados do aviso ao morador pela função dados_do_aviso_morador (SQUAD1-130)."""
    with _cliente() as cliente:
        resposta = cliente.post("/rpc/dados_do_aviso_morador", json={"p_aviso_id": str(aviso_id)})
        resposta.raise_for_status()
        dados = resposta.json()
    if not dados:
        return None
    return DadosDoAvisoMorador(
        situacao=dados["situacao"],
        tipo=dados["tipo"],
        ocorrencia_id=UUID(dados["ocorrencia_id"]),
        nome_condominio=dados["nome_condominio"],
        titulo=dados.get("titulo"),
        celular=dados.get("celular"),
        mensagens_hoje=int(dados["mensagens_hoje"]),
    )


def reservar_aviso_morador(aviso_id: UUID, mensagens: int, limite_do_dia: int) -> str:
    """Pela função reservar_aviso_morador (SQUAD1-130): "ok", "ocupado" ou "limite"."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/reservar_aviso_morador",
            json={
                "p_aviso_id": str(aviso_id),
                "p_mensagens": mensagens,
                "p_limite_do_dia": limite_do_dia,
            },
        )
        resposta.raise_for_status()
        return str(resposta.json())


def registrar_aviso_morador(aviso_id: UUID, situacao: str, detalhe: str, mensagens: int) -> None:
    """Grava enviado, simulado ou falha pela função registrar_aviso_morador (SQUAD1-130)."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/registrar_aviso_morador",
            json={
                "p_aviso_id": str(aviso_id),
                "p_situacao": situacao,
                "p_detalhe": detalhe,
                "p_mensagens": mensagens,
            },
        )
        resposta.raise_for_status()


# --- Resumo da ocorrência (S4.3, SQUAD1-169) ----------------------------------


def buscar_dados_do_resumo(ocorrencia_id: UUID) -> dict | None:
    """Relatos e conversas da ocorrência, ou do grupo dela, pela função dados_do_resumo."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/rpc/dados_do_resumo", json={"p_ocorrencia_id": str(ocorrencia_id)}
        )
        resposta.raise_for_status()
        dados = resposta.json()
    return dados or None


def gravar_resumo(ocorrencia_id: UUID, condominio_id: UUID, texto: str, modelo_versao: str) -> None:
    """Grava ou substitui o resumo. Só a chave de serviço escreve em resumos_ocorrencia."""
    with _cliente() as cliente:
        resposta = cliente.post(
            "/resumos_ocorrencia",
            params={"on_conflict": "ocorrencia_id"},
            headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            json={
                "ocorrencia_id": str(ocorrencia_id),
                "condominio_id": str(condominio_id),
                "texto": texto,
                "modelo_versao": modelo_versao,
                "gerado_em": datetime.now(UTC).isoformat(),
            },
        )
        resposta.raise_for_status()
