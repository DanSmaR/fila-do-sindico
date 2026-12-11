"""Testes do CI com Supabase local e respostas do Gemini simuladas."""

import os
from functools import partial
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import webhook
from app.classifier import classificar
from app.config import settings
from app.decisao import Decisao, DecisaoIndisponivel
from app.justificativa import TextosDaIA
from app.main import app

URL = os.environ.get("CI_SUPABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requer Supabase local com seed de teste")


@pytest.fixture
def api():
    with httpx.Client(
        base_url=URL,
        headers={"apikey": os.environ["CI_SUPABASE_ANON_KEY"]},
        timeout=15,
    ) as cliente:
        yield cliente


def sessao(api, email):
    resposta = api.post(
        "/auth/v1/token",
        params={"grant_type": "password"},
        json={"email": email, "password": "senha123"},
    ).raise_for_status()
    dados = resposta.json()
    return dados["user"]["id"], {"Authorization": f"Bearer {dados['access_token']}"}


def rpc(api, nome, sessao_usuario, **argumentos):
    return (
        api.post(f"/rest/v1/rpc/{nome}", headers=sessao_usuario, json=argumentos)
        .raise_for_status()
        .json()
    )


@pytest.mark.parametrize(
    ("indisponivel", "origem", "urgencia", "descricao", "titulo"),
    [
        (
            False,
            "ia",
            "normal",
            "Há um vazamento na tubulação da garagem desde ontem à noite, perto da entrada.",
            "Vazamento na tubulação da garagem",
        ),
        (
            True,
            "regra",
            "alta",
            "Há um vazamento na tubulação da garagem.",
            "Há um vazamento na tubulação da garagem",
        ),
    ],
)
def test_classificacao_refletida_na_fila(
    api, monkeypatch, indisponivel, origem, urgencia, descricao, titulo
):
    _, morador = sessao(api, "morador.ana@teste.local")
    _, gestor = sessao(api, "gestor.aurora@teste.local")

    monkeypatch.setattr(settings, "supabase_url", URL)
    monkeypatch.setattr(settings, "supabase_secret_key", os.environ["CI_SUPABASE_SERVICE_ROLE_KEY"])
    monkeypatch.setattr(settings, "webhook_secret", uuid4().hex)
    monkeypatch.setattr(settings, "llm_api_key", "gemini-simulado")
    monkeypatch.setattr(webhook, "sugerir_e_gravar", lambda _: None)
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", lambda _: None)

    def decisor(_descricao, _local):
        if indisponivel:
            raise DecisaoIndisponivel("Gemini indisponível no teste")
        return Decisao(urgencia="normal", categoria="hidraulica", confianca=0.9)

    monkeypatch.setattr(
        webhook,
        "classificar",
        partial(
            classificar,
            decisor=decisor,
            justificar=lambda *_: TextosDaIA(
                "Vazamento precisa de reparo.", "Vazamento na tubulação da garagem"
            ),
        ),
    )
    id_ocorrencia = rpc(
        api,
        "registrar_ocorrencia",
        morador,
        p_descricao=descricao,
    )
    fila = rpc(api, "listar_ocorrencias_gestor", gestor)
    assert next(item for item in fila if item["id"] == id_ocorrencia)["urgencia_atual"] is None

    with TestClient(app) as cliente:
        resposta = cliente.post(
            "/webhook",
            headers={"X-Webhook-Secret": settings.webhook_secret},
            json={"id": id_ocorrencia},
        )
    assert resposta.status_code == 202

    fila = rpc(api, "listar_ocorrencias_gestor", gestor)
    item = next(item for item in fila if item["id"] == id_ocorrencia)
    assert item["urgencia_atual"] == urgencia
    assert item["titulo_curto"] == titulo
    historico = (
        api.get(
            "/rest/v1/classificacoes_ia",
            headers=gestor,
            params={
                "ocorrencia_id": f"eq.{id_ocorrencia}",
                "select": "origem,categoria_sugerida,titulo_sugerido",
            },
        )
        .raise_for_status()
        .json()
    )
    assert historico == [
        {"origem": origem, "categoria_sugerida": "hidraulica", "titulo_sugerido": titulo}
    ]


def test_isolamento_de_ocorrencias_por_morador_e_condominio(api):
    id_morador, morador = sessao(api, "morador.ana@teste.local")
    _, aurora = sessao(api, "gestor.aurora@teste.local")
    _, bosque = sessao(api, "gestor.bosque@teste.local")
    id_proprio = rpc(api, "registrar_ocorrencia", morador, p_descricao="Ocorrência feita pela Ana")

    def visiveis(usuario):
        return (
            api.get(
                "/rest/v1/ocorrencias",
                headers=usuario,
                params={"select": "id,condominio_id,registrado_por"},
            )
            .raise_for_status()
            .json()
        )

    relatos_aurora = visiveis(aurora)
    proprio = next(item for item in relatos_aurora if item["id"] == id_proprio)
    condominio = proprio["condominio_id"]
    id_outro_autor = rpc(
        api,
        "registrar_ocorrencia_gestor",
        aurora,
        p_condominio_id=condominio,
        p_descricao="Ocorrência do gestor do Aurora",
        p_origem="vistoria",
    )
    id_outro_condominio = rpc(
        api,
        "registrar_ocorrencia_gestor",
        bosque,
        p_condominio_id="00000000-0000-0000-0000-00000000c002",
        p_descricao="Ocorrência do gestor do Bosque",
        p_origem="vistoria",
    )
    assert id_outro_autor in {item["id"] for item in visiveis(aurora)}
    relatos_morador = visiveis(morador)
    assert proprio in relatos_morador
    assert all(item["registrado_por"] == id_morador for item in relatos_morador)
    ids_bosque = {item["id"] for item in visiveis(bosque)}
    assert id_outro_condominio in ids_bosque
    assert not {id_proprio, id_outro_autor} & ids_bosque
    assert all(
        item["condominio_id"] != condominio
        for item in rpc(api, "listar_ocorrencias_gestor", bosque)
    )


def test_resumo_so_o_gestor_do_condominio_le(api, monkeypatch):
    """S4.3 (SQUAD1-169): o ai-service grava pela chave de serviço; só o gestor lê."""
    from uuid import UUID

    from app import resumo

    monkeypatch.setattr(settings, "supabase_url", URL)
    monkeypatch.setattr(settings, "supabase_secret_key", os.environ["CI_SUPABASE_SERVICE_ROLE_KEY"])
    monkeypatch.setattr(settings, "llm_api_key", "chave-de-teste")
    monkeypatch.setattr(resumo, "_gerar", lambda entrada: "Lâmpada queimada na escada do bloco A.")
    resumo.esquecer()

    _, morador = sessao(api, "morador.ana@teste.local")
    _, aurora = sessao(api, "gestor.aurora@teste.local")
    _, bosque = sessao(api, "gestor.bosque@teste.local")
    ocorrencia_id = rpc(
        api, "registrar_ocorrencia", morador, p_descricao="Lâmpada queimada na escada"
    )
    assert resumo.gerar_e_gravar(UUID(ocorrencia_id))

    def ler(usuario):
        return (
            api.get(
                "/rest/v1/resumos_ocorrencia",
                headers=usuario,
                params={"select": "texto", "ocorrencia_id": f"eq.{ocorrencia_id}"},
            )
            .raise_for_status()
            .json()
        )

    assert ler(aurora) == [{"texto": "Lâmpada queimada na escada do bloco A."}]
    assert ler(bosque) == []
    assert ler(morador) == []
    resumo.esquecer()


def test_foto_do_whatsapp_so_o_gestor_do_condominio_abre(api, monkeypatch):
    """SQUAD1-162: o bot abre o chamado da Ana (Aurora), anexa a foto pelo Storage de verdade
    e só quem pode ver o chamado consegue o link da foto."""
    from app import bot_ferramentas as ferramentas
    from app import fotos

    monkeypatch.setattr(settings, "supabase_url", URL)
    monkeypatch.setattr(settings, "supabase_secret_key", os.environ["CI_SUPABASE_SERVICE_ROLE_KEY"])
    jpeg = b"\xff\xd8\xff\xe0" + os.urandom(2000)
    # Só a Evolution é simulada: banco e Storage são os do Supabase local.
    monkeypatch.setattr(fotos, "baixar", lambda foto: jpeg)

    chamado = ferramentas.abrir_chamado(
        "5511900000301", "Infiltração na parede do hall", local="Hall do bloco 1"
    )
    anexadas = fotos.anexar(
        "5511900000301", chamado.ocorrencia_id, [fotos.FotoRecebida("FOTO_INTEGRACAO")]
    )
    assert anexadas == 1

    _, aurora = sessao(api, "gestor.aurora@teste.local")
    _, bosque = sessao(api, "gestor.bosque@teste.local")
    anexos = (
        api.get(
            "/rest/v1/anexos",
            headers=aurora,
            params={
                "select": "storage_path,tipo_mime",
                "ocorrencia_id": f"eq.{chamado.ocorrencia_id}",
            },
        )
        .raise_for_status()
        .json()
    )
    assert len(anexos) == 1 and anexos[0]["tipo_mime"] == "image/jpeg"
    caminho = anexos[0]["storage_path"]

    assinado = api.post(
        f"/storage/v1/object/sign/fotos_chamados/{caminho}", headers=aurora, json={"expiresIn": 60}
    ).raise_for_status()
    arquivo = api.get(f"/storage/v1{assinado.json()['signedURL']}").raise_for_status()
    assert arquivo.content == jpeg

    negado = api.post(
        f"/storage/v1/object/sign/fotos_chamados/{caminho}", headers=bosque, json={"expiresIn": 60}
    )
    assert negado.status_code in (400, 403, 404)
    sem_linha = api.get(
        "/rest/v1/anexos",
        headers=bosque,
        params={"select": "id", "ocorrencia_id": f"eq.{chamado.ocorrencia_id}"},
    ).raise_for_status()
    assert sem_linha.json() == []
