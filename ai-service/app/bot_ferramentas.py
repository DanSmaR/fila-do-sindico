"""Ferramentas usadas pelo agente do bot de WhatsApp para consultar e gravar no banco (SQUAD1-142).

Todas as operações passam pelas funções `bot_*` no Supabase (via `service_role`), garantindo no
banco e no código que cadastros pendentes ou celulares sem cadastro nunca abram, registrem
emergência nem atualizem chamados.
"""

import re
from dataclasses import dataclass
from uuid import UUID

import httpx

from app.banco import _cliente
from app.config import settings

# Mesmo vocabulário exibido para o morador em web/src/pages/MinhasOcorrencias.tsx.
# Para o morador, ocorrência delegada aparece como "Em análise" (sem expor detalhes internos).
ROTULO_STATUS_MORADOR: dict[str, str] = {
    "novo": "Pendente",
    "em_andamento": "Em análise",
    "delegado": "Em análise",
    "concluido": "Resolvido",
}

LIMITE_DESCRICAO = 800
# Mesmo limite da coluna ocorrencias.local e do formulário do app (SQUAD1-172).
LIMITE_LOCAL = 200
LIMITE_MENSAGEM = 4000


class ErroFerramentaBot(RuntimeError):
    """Erro de validação ou negócio devolvido pelas ferramentas do bot."""


class MoradorNaoAutorizado(ErroFerramentaBot):
    """Cadastro pendente, inexistente ou sem permissão sobre o condomínio/ocorrência."""


@dataclass(frozen=True)
class UnidadeMorador:
    imovel_id: UUID
    bloco: str
    unidade: str


@dataclass(frozen=True)
class CondominioMorador:
    condominio_id: UUID
    condominio_nome: str
    unidades: tuple[UnidadeMorador, ...]


@dataclass(frozen=True)
class ChamadoMorador:
    ocorrencia_id: UUID
    numero: int
    condominio_nome: str
    local: str | None
    descricao: str
    status: str
    link: str


@dataclass(frozen=True)
class IdentificacaoMorador:
    situacao: str
    celular: str | None
    morador_id: UUID | None
    nome: str | None
    condominios: tuple[CondominioMorador, ...]
    chamados_abertos: tuple[ChamadoMorador, ...]


@dataclass(frozen=True)
class ChamadoRegistrado:
    ocorrencia_id: UUID
    numero: int
    condominio_id: UUID
    imovel_id: UUID | None
    status: str
    link: str


@dataclass(frozen=True)
class ChamadoAtualizado:
    ocorrencia_id: UUID
    numero: int
    local: str | None
    descricao: str
    status: str


@dataclass(frozen=True)
class MensagemRegistrada:
    conversa_id: UUID
    mensagem_id: UUID


@dataclass(frozen=True)
class ConversaRecente:
    """Conversa em andamento lida do banco (SQUAD1-164): (direção, texto), da mais antiga."""

    conversa_id: UUID | None
    mensagens: tuple[tuple[str, str], ...]


def normalizar_celular_banco(numero: str | None) -> str | None:
    """Normaliza para o padrão do banco (`55` + DDD + `9` + 8 dígitos), preservando DDD `55`."""
    texto = re.sub(r"^whatsapp:", "", (numero or "").strip(), flags=re.IGNORECASE)
    if not texto or re.search(r"[^0-9\s()+.-]", texto):
        return None
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = digitos[:2] + "9" + digitos[2:]
    if len(digitos) != 11 or digitos[0] == "0" or digitos[1] == "0" or digitos[2] != "9":
        return None
    return f"55{digitos}"


def link_minhas_ocorrencias(app_url: str | None = None) -> str:
    """Monta a URL pública de Minhas ocorrências usando APP_URL configurada em Settings."""
    base = (app_url or settings.app_url or "http://localhost:5173").strip().rstrip("/")
    return f"{base}/minhas-ocorrencias"


def _rotulo_status(status: str) -> str:
    return ROTULO_STATUS_MORADOR.get(status, status)


def _chamar_rpc(funcao: str, payload: dict) -> object:
    try:
        with _cliente() as cliente:
            resposta = cliente.post(f"/rpc/{funcao}", json=payload)
            resposta.raise_for_status()
            return resposta.json()
    except httpx.HTTPStatusError as erro:
        codigo = ""
        mensagem = "Não foi possível concluir a operação no banco."
        try:
            corpo = erro.response.json()
            if isinstance(corpo, dict):
                codigo = str(corpo.get("code") or "")
                mensagem = str(corpo.get("message") or mensagem)
        except ValueError:
            pass
        if codigo == "42501" or erro.response.status_code in (401, 403):
            raise MoradorNaoAutorizado(mensagem) from erro
        if codigo in ("22023", "P0002"):
            raise ErroFerramentaBot(mensagem) from erro
        raise


def _parse_chamado(item: dict, link: str) -> ChamadoMorador:
    return ChamadoMorador(
        ocorrencia_id=UUID(item["ocorrencia_id"]),
        numero=int(item["numero"]),
        condominio_nome=str(item["condominio_nome"]),
        local=item.get("local"),
        descricao=str(item["descricao"]),
        status=_rotulo_status(str(item["status"])),
        link=link,
    )


def identificar_morador(celular: str, *, app_url: str | None = None) -> IdentificacaoMorador:
    """Identifica o morador pelo celular (S3.1/S3.3), condomínios, unidades e chamados."""
    celular_norm = normalizar_celular_banco(celular)
    if celular_norm is None:
        return IdentificacaoMorador(
            situacao="nao_cadastrado",
            celular=None,
            morador_id=None,
            nome=None,
            condominios=(),
            chamados_abertos=(),
        )
    dados = _chamar_rpc("bot_identificar_morador", {"p_celular": celular_norm})
    if not isinstance(dados, dict):
        raise ErroFerramentaBot("Resposta inesperada ao identificar morador.")

    link = link_minhas_ocorrencias(app_url)
    condominios = tuple(
        CondominioMorador(
            condominio_id=UUID(c["condominio_id"]),
            condominio_nome=str(c["condominio_nome"]),
            unidades=tuple(
                UnidadeMorador(
                    imovel_id=UUID(u["imovel_id"]),
                    bloco=str(u.get("bloco") or ""),
                    unidade=str(u["unidade"]),
                )
                for u in c.get("unidades") or []
            ),
        )
        for c in dados.get("condominios") or []
    )
    chamados = tuple(_parse_chamado(ch, link) for ch in dados.get("chamados_abertos") or [])
    morador_id = dados.get("morador_id")
    return IdentificacaoMorador(
        situacao=str(dados["situacao"]),
        celular=dados.get("celular"),
        morador_id=UUID(morador_id) if morador_id else None,
        nome=dados.get("nome"),
        condominios=condominios,
        chamados_abertos=chamados,
    )


def _validar_celular_autorizado(celular: str) -> str:
    celular_norm = normalizar_celular_banco(celular)
    if celular_norm is None:
        raise MoradorNaoAutorizado("Celular inválido ou sem cadastro aprovado.")
    return celular_norm


def _validar_descricao(descricao: str) -> str:
    texto = (descricao or "").strip()
    if not texto:
        raise ErroFerramentaBot("Descreva o problema.")
    if len(texto) > LIMITE_DESCRICAO:
        raise ErroFerramentaBot(f"A descrição pode ter no máximo {LIMITE_DESCRICAO} caracteres.")
    return texto


def validar_local(local: str | None) -> str | None:
    """Local sem espaços sobrando, ou None. Recusa o que passa do limite (SQUAD1-172)."""
    texto = " ".join((local or "").split()) or None
    if texto is not None and len(texto) > LIMITE_LOCAL:
        raise ErroFerramentaBot(f"O local pode ter no máximo {LIMITE_LOCAL} caracteres.")
    return texto


def abrir_chamado(
    celular: str,
    descricao: str,
    *,
    local: str | None = None,
    condominio_id: UUID | None = None,
    imovel_id: UUID | None = None,
    conversa_id: UUID | None = None,
    app_url: str | None = None,
) -> ChamadoRegistrado:
    """Abre ocorrência comum (origem whatsapp). Recusa pendentes e não cadastrados."""
    celular_norm = _validar_celular_autorizado(celular)
    texto = _validar_descricao(descricao)
    local_limpo = validar_local(local)
    dados = _chamar_rpc(
        "bot_abrir_chamado",
        {
            "p_celular": celular_norm,
            "p_descricao": texto,
            "p_local": local_limpo,
            "p_condominio_id": None if condominio_id is None else str(condominio_id),
            "p_imovel_id": None if imovel_id is None else str(imovel_id),
            "p_conversa_id": None if conversa_id is None else str(conversa_id),
        },
    )
    if not isinstance(dados, dict):
        raise ErroFerramentaBot("Resposta inesperada ao abrir chamado.")
    imovel = dados.get("imovel_id")
    return ChamadoRegistrado(
        ocorrencia_id=UUID(dados["ocorrencia_id"]),
        numero=int(dados["numero"]),
        condominio_id=UUID(dados["condominio_id"]),
        imovel_id=UUID(imovel) if imovel else None,
        status=_rotulo_status(str(dados["status"])),
        link=link_minhas_ocorrencias(app_url),
    )


def registrar_emergencia(
    celular: str,
    descricao: str,
    *,
    local: str | None = None,
    condominio_id: UUID | None = None,
    imovel_id: UUID | None = None,
    conversa_id: UUID | None = None,
    app_url: str | None = None,
) -> ChamadoRegistrado:
    """Registra emergência imediata como Urgente (dispara S3.3). Só morador aprovado."""
    celular_norm = _validar_celular_autorizado(celular)
    texto = _validar_descricao(descricao)
    local_limpo = validar_local(local)
    dados = _chamar_rpc(
        "bot_registrar_emergencia",
        {
            "p_celular": celular_norm,
            "p_descricao": texto,
            "p_local": local_limpo,
            "p_condominio_id": None if condominio_id is None else str(condominio_id),
            "p_imovel_id": None if imovel_id is None else str(imovel_id),
            "p_conversa_id": None if conversa_id is None else str(conversa_id),
        },
    )
    if not isinstance(dados, dict):
        raise ErroFerramentaBot("Resposta inesperada ao registrar emergência.")
    imovel = dados.get("imovel_id")
    return ChamadoRegistrado(
        ocorrencia_id=UUID(dados["ocorrencia_id"]),
        numero=int(dados["numero"]),
        condominio_id=UUID(dados["condominio_id"]),
        imovel_id=UUID(imovel) if imovel else None,
        status=_rotulo_status(str(dados["status"])),
        link=link_minhas_ocorrencias(app_url),
    )


def atualizar_chamado(
    celular: str,
    ocorrencia_id: UUID,
    *,
    descricao_complemento: str | None = None,
    local: str | None = None,
) -> ChamadoAtualizado:
    """Complementa chamado de emergência aberto pelo WhatsApp com o que faltava."""
    celular_norm = _validar_celular_autorizado(celular)
    complemento = (descricao_complemento or "").strip() or None
    local_limpo = validar_local(local)
    if complemento is None and local_limpo is None:
        raise ErroFerramentaBot("Informe o complemento ou o local da ocorrência.")
    dados = _chamar_rpc(
        "bot_atualizar_chamado",
        {
            "p_celular": celular_norm,
            "p_ocorrencia_id": str(ocorrencia_id),
            "p_descricao_complemento": complemento,
            "p_local": local_limpo,
        },
    )
    if not isinstance(dados, dict):
        raise ErroFerramentaBot("Resposta inesperada ao atualizar chamado.")
    return ChamadoAtualizado(
        ocorrencia_id=UUID(dados["ocorrencia_id"]),
        numero=int(dados["numero"]),
        local=dados.get("local"),
        descricao=str(dados["descricao"]),
        status=_rotulo_status(str(dados["status"])),
    )


def consultar_chamados(
    celular: str,
    *,
    apenas_abertos: bool = True,
    app_url: str | None = None,
) -> list[ChamadoMorador]:
    """Consulta chamados do morador com número, status de Minhas ocorrências e link."""
    celular_norm = normalizar_celular_banco(celular)
    if celular_norm is None:
        return []
    dados = _chamar_rpc(
        "bot_consultar_chamados",
        {"p_celular": celular_norm, "p_apenas_abertos": apenas_abertos},
    )
    if not isinstance(dados, list):
        raise ErroFerramentaBot("Resposta inesperada ao consultar chamados.")
    link = link_minhas_ocorrencias(app_url)
    return [_parse_chamado(item, link) for item in dados]


def registrar_mensagem_conversa(
    celular: str,
    direcao: str,
    conteudo: str,
    *,
    conversa_id: UUID | None = None,
    message_sid: str | None = None,
) -> MensagemRegistrada:
    """Grava cada mensagem da conversa do WhatsApp, inclusive de não cadastrados."""
    celular_norm = normalizar_celular_banco(celular)
    if celular_norm is None:
        raise ErroFerramentaBot("Celular inválido.")
    if direcao not in ("entrada", "saida"):
        raise ErroFerramentaBot("Direção da mensagem inválida.")
    texto = (conteudo or "").strip()
    if not texto:
        raise ErroFerramentaBot("Informe o conteúdo da mensagem.")
    if len(texto) > LIMITE_MENSAGEM:
        raise ErroFerramentaBot(f"A mensagem pode ter no máximo {LIMITE_MENSAGEM} caracteres.")
    dados = _chamar_rpc(
        "bot_registrar_mensagem_conversa",
        {
            "p_celular": celular_norm,
            "p_direcao": direcao,
            "p_conteudo": texto,
            "p_conversa_id": None if conversa_id is None else str(conversa_id),
            "p_message_sid": (message_sid or "").strip() or None,
        },
    )
    if not isinstance(dados, dict):
        raise ErroFerramentaBot("Resposta inesperada ao gravar mensagem.")
    return MensagemRegistrada(
        conversa_id=UUID(dados["conversa_id"]),
        mensagem_id=UUID(dados["mensagem_id"]),
    )


def anexar_foto(
    celular: str, ocorrencia_id: UUID, caminho: str, tipo_mime: str, tamanho_bytes: int
) -> UUID:
    """Liga ao chamado a foto já enviada ao Storage (SQUAD1-162). O banco confere que o chamado
    é do bot, deste celular e da última hora, o tipo, o tamanho, o caminho e o limite de 3."""
    celular_norm = _validar_celular_autorizado(celular)
    dados = _chamar_rpc(
        "bot_anexar_foto",
        {
            "p_celular": celular_norm,
            "p_ocorrencia_id": str(ocorrencia_id),
            "p_storage_path": caminho,
            "p_tipo_mime": tipo_mime,
            "p_tamanho_bytes": tamanho_bytes,
        },
    )
    if not isinstance(dados, str):
        raise ErroFerramentaBot("Resposta inesperada ao anexar foto.")
    return UUID(dados)


def ler_conversa_recente(celular: str) -> ConversaRecente:
    """As 10 últimas mensagens (até 3 horas) da conversa aberta e sem chamado do celular.

    Serve para o bot refazer o histórico depois de um reinício (SQUAD1-164).
    """
    celular_norm = normalizar_celular_banco(celular)
    if celular_norm is None:
        raise ErroFerramentaBot("Celular inválido.")
    dados = _chamar_rpc("bot_ler_conversa_recente", {"p_celular": celular_norm})
    if not isinstance(dados, dict) or not isinstance(dados.get("mensagens"), list):
        raise ErroFerramentaBot("Resposta inesperada ao ler a conversa.")
    mensagens = tuple(
        (item["direcao"], item["conteudo"])
        for item in dados["mensagens"]
        if isinstance(item, dict)
        and item.get("direcao") in ("entrada", "saida")
        and isinstance(item.get("conteudo"), str)
        and item["conteudo"].strip()
    )
    conversa_id = dados.get("conversa_id")
    return ConversaRecente(
        conversa_id=UUID(conversa_id) if conversa_id else None,
        mensagens=mensagens,
    )
