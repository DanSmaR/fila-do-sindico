import json
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import banco, webhook
from app.banco import OcorrenciaParaClassificar
from app.config import settings
from app.main import app
from app.schemas import Classificacao, ResultadoClassificacao

SEGREDO = "segredo-de-teste"

client = TestClient(app)


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", SEGREDO)
    monkeypatch.setattr(settings, "supabase_url", "http://banco.teste")
    monkeypatch.setattr(settings, "supabase_secret_key", "sb_secret_chave-de-teste")


class BancoFalso:
    """Substitui o app.banco nos testes do webhook."""

    def __init__(self, ocorrencia: OcorrenciaParaClassificar | None):
        self.ocorrencia = ocorrencia
        self.gravadas: list[tuple[UUID, Classificacao, str, str, str]] = []
        # Ocorrências que passaram para a sugestão de funcionário (SQUAD1-119).
        self.sugeridas: list[UUID] = []

    def buscar_ocorrencia(self, ocorrencia_id: UUID) -> OcorrenciaParaClassificar | None:
        return self.ocorrencia

    def gravar_classificacao(
        self, ocorrencia_id, classificacao, origem, modelo_versao, titulo
    ) -> None:
        self.gravadas.append((ocorrencia_id, classificacao, origem, modelo_versao, titulo))


def instalar_banco(monkeypatch, ocorrencia: OcorrenciaParaClassificar | None) -> BancoFalso:
    falso = BancoFalso(ocorrencia)
    monkeypatch.setattr(webhook.banco, "buscar_ocorrencia", falso.buscar_ocorrencia)
    monkeypatch.setattr(webhook.banco, "gravar_classificacao", falso.gravar_classificacao)
    monkeypatch.setattr(webhook, "sugerir_e_gravar", falso.sugeridas.append)
    return falso


def ocorrencia(descricao: str, ja_classificada: bool = False) -> OcorrenciaParaClassificar:
    return OcorrenciaParaClassificar(
        id=uuid4(), descricao=descricao, local="Bloco A", ja_classificada=ja_classificada
    )


def avisar(ocorrencia_id: UUID, segredo: str | None = SEGREDO, **corpo_extra):
    cabecalhos = {} if segredo is None else {"X-Webhook-Secret": segredo}
    corpo = {"id": str(ocorrencia_id), "descricao": "texto", "local": None, **corpo_extra}
    return client.post("/webhook", json=corpo, headers=cabecalhos)


# --- Segredo -----------------------------------------------------------------


def test_segredo_errado_da_401_e_nao_classifica(monkeypatch):
    falso = instalar_banco(monkeypatch, ocorrencia("Cheiro de gás"))
    resposta = avisar(uuid4(), segredo="outro")
    assert resposta.status_code == 401
    assert falso.gravadas == []


def test_sem_cabecalho_da_401(monkeypatch):
    instalar_banco(monkeypatch, ocorrencia("Cheiro de gás"))
    assert avisar(uuid4(), segredo=None).status_code == 401


def test_servidor_sem_segredo_recusa_tudo(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", "")
    falso = instalar_banco(monkeypatch, ocorrencia("Cheiro de gás"))
    assert avisar(uuid4(), segredo="").status_code == 401
    assert falso.gravadas == []


def test_segredo_errado_da_401_mesmo_com_corpo_invalido():
    resposta = client.post("/webhook", json={"id": "nao-e-uuid"}, headers={"X-Webhook-Secret": "x"})
    assert resposta.status_code == 401


# --- Sucesso -----------------------------------------------------------------


def test_sucesso_responde_202_sem_corpo_e_grava(monkeypatch):
    alvo = ocorrencia("Cheiro forte de gás no corredor")
    falso = instalar_banco(monkeypatch, alvo)

    resposta = avisar(alvo.id)

    assert resposta.status_code == 202
    assert resposta.content == b""
    assert len(falso.gravadas) == 1
    ocorrencia_id, classificacao, origem, modelo_versao, titulo = falso.gravadas[0]
    assert ocorrencia_id == alvo.id
    assert classificacao.urgencia == "urgente"
    assert classificacao.categoria == "seguranca"
    # Sem LLM_API_KEY nos testes, as regras decidem; "gás" aciona a trava.
    assert origem == "regra+trava"
    assert modelo_versao == "regras-provisorias"
    assert titulo == "Cheiro forte de gás no corredor"


def test_grava_a_origem_o_modelo_e_o_titulo_que_o_classificar_devolve(monkeypatch):
    alvo = ocorrencia("Infiltração no teto do salão")
    falso = instalar_banco(monkeypatch, alvo)
    vindo_da_ia = ResultadoClassificacao(
        classificacao=Classificacao(
            urgencia="alta", categoria="hidraulica", justificativa="Classificada como Alta pela IA."
        ),
        origem="ia",
        modelo_versao="gemini-decision-1",
        confianca=0.93,
        titulo="Infiltração no teto do salão",
    )
    monkeypatch.setattr(webhook, "classificar", lambda _ocorrencia: vindo_da_ia)

    assert avisar(alvo.id).status_code == 202

    assert falso.gravadas == [
        (alvo.id, vindo_da_ia.classificacao, "ia", "gemini-decision-1", vindo_da_ia.titulo),
    ]


def test_classifica_pelo_texto_do_banco_e_nao_pelo_do_corpo(monkeypatch):
    alvo = ocorrencia("Lâmpada da garagem queimada")
    falso = instalar_banco(monkeypatch, alvo)

    avisar(alvo.id, descricao="Cheiro de gás e fumaça")

    assert falso.gravadas[0][1].urgencia == "normal"


# --- Sugestão de funcionário depois da classificação (SQUAD1-119) ---------------


def test_depois_de_gravar_a_classificacao_sugere_o_funcionario(monkeypatch):
    alvo = ocorrencia("Lâmpada da garagem queimada")
    falso = instalar_banco(monkeypatch, alvo)

    avisar(alvo.id)

    assert len(falso.gravadas) == 1
    assert falso.sugeridas == [alvo.id]


def test_falha_na_sugestao_nao_desfaz_a_classificacao(monkeypatch):
    alvo = ocorrencia("Lâmpada da garagem queimada")
    falso = instalar_banco(monkeypatch, alvo)

    def falhar(_):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(webhook, "sugerir_e_gravar", falhar)

    assert avisar(alvo.id).status_code == 202
    assert len(falso.gravadas) == 1
    assert client.get("/health").status_code == 200


def test_sem_classificacao_nao_sugere(monkeypatch):
    alvo = ocorrencia("Lâmpada da garagem queimada")
    falso = instalar_banco(monkeypatch, alvo)

    def falhar(*_):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(webhook.banco, "gravar_classificacao", falhar)

    avisar(alvo.id)

    assert falso.sugeridas == []


def test_ocorrencia_ja_classificada_segue_para_sugestao_e_embedding(monkeypatch):
    alvo = ocorrencia("Cano vazando", ja_classificada=True)
    falso = instalar_banco(monkeypatch, alvo)
    embeddings: list[UUID] = []
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", embeddings.append)

    resposta = avisar(alvo.id)

    assert resposta.status_code == 202
    assert falso.gravadas == []
    assert falso.sugeridas == [alvo.id]
    assert embeddings == [alvo.id]


# --- Ocorrência repetida ou inexistente ----------------------------------------


def test_ocorrencia_ja_classificada_nao_grava_de_novo(monkeypatch):
    alvo = ocorrencia("Cano vazando", ja_classificada=True)
    falso = instalar_banco(monkeypatch, alvo)

    resposta = avisar(alvo.id)

    assert resposta.status_code == 202
    assert falso.gravadas == []


def test_ocorrencia_inexistente_nao_grava(monkeypatch):
    falso = instalar_banco(monkeypatch, None)
    assert avisar(uuid4()).status_code == 202
    assert falso.gravadas == []


def test_erro_no_banco_nao_derruba_o_servico(monkeypatch):
    def falhar(_):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(webhook.banco, "buscar_ocorrencia", falhar)
    assert avisar(uuid4()).status_code == 202
    assert client.get("/health").status_code == 200


# --- Cliente do banco (app.banco) ---------------------------------------------


def cliente_falso(monkeypatch, responder):
    pedidos: list[httpx.Request] = []

    def transporte(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return responder(pedido)

    monkeypatch.setattr(banco, "_transporte", httpx.MockTransport(transporte))
    return pedidos


def test_buscar_ocorrencia_usa_a_chave_secreta_e_ve_se_ja_foi_classificada(monkeypatch):
    alvo = uuid4()
    linha = {"id": str(alvo), "descricao": "Vazamento", "local": None, "classificacoes_ia": []}
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=[linha]))

    resultado = banco.buscar_ocorrencia(alvo)

    assert resultado == OcorrenciaParaClassificar(alvo, "Vazamento", None, False)
    pedido = pedidos[0]
    assert pedido.url.path == "/rest/v1/ocorrencias"
    assert pedido.url.params["id"] == f"eq.{alvo}"
    assert pedido.url.params["classificacoes_ia.status_processamento"] == "eq.sucesso"
    assert pedido.headers["apikey"] == "sb_secret_chave-de-teste"
    # A chave nova não é JWT: o Supabase pede que ela não vá no Authorization.
    assert "authorization" not in pedido.headers


def test_chave_antiga_em_jwt_vai_tambem_no_authorization(monkeypatch):
    monkeypatch.setattr(settings, "supabase_secret_key", "eyJ.chave.antiga")
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=[]))

    banco.buscar_ocorrencia(uuid4())

    assert pedidos[0].headers["apikey"] == "eyJ.chave.antiga"
    assert pedidos[0].headers["authorization"] == "Bearer eyJ.chave.antiga"


def test_buscar_ocorrencia_classificada(monkeypatch):
    alvo = uuid4()
    linha = {"id": str(alvo), "descricao": "x", "local": "y", "classificacoes_ia": [{"id": "c"}]}
    cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=[linha]))
    assert banco.buscar_ocorrencia(alvo).ja_classificada is True


def test_buscar_ocorrencia_inexistente(monkeypatch):
    cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=[]))
    assert banco.buscar_ocorrencia(uuid4()) is None


def test_gravar_classificacao_chama_a_funcao_do_banco(monkeypatch):
    alvo = uuid4()
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=str(uuid4())))
    classificacao = Classificacao(urgencia="alta", categoria="hidraulica", justificativa="Vaza.")

    banco.gravar_classificacao(alvo, classificacao, "regra", "regras-provisorias", "Vazamento")

    pedido = pedidos[0]
    assert pedido.url.path == "/rest/v1/rpc/gravar_classificacao"
    assert json.loads(pedido.content) == {
        "p_ocorrencia_id": str(alvo),
        "p_urgencia": "alta",
        "p_categoria": "hidraulica",
        "p_justificativa": "Vaza.",
        "p_origem": "regra",
        "p_modelo_versao": "regras-provisorias",
        "p_titulo_curto": "Vazamento",
    }


def test_gravar_classificacao_com_erro_do_banco_levanta(monkeypatch):
    cliente_falso(
        monkeypatch, lambda _: httpx.Response(400, json={"message": "Urgência inválida."})
    )
    classificacao = Classificacao(urgencia="alta", categoria="outros", justificativa="y")
    with pytest.raises(httpx.HTTPStatusError):
        banco.gravar_classificacao(
            uuid4(), classificacao, "regra", "regras-provisorias", "Vazamento"
        )


def test_sem_service_role_nao_chama_o_banco(monkeypatch):
    monkeypatch.setattr(settings, "supabase_secret_key", "")
    with pytest.raises(banco.BancoNaoConfigurado, match="SUPABASE_SECRET_KEY"):
        banco.buscar_ocorrencia(uuid4())


def test_sem_url_do_supabase_nao_chama_o_banco(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "")
    with pytest.raises(banco.BancoNaoConfigurado, match="SUPABASE_URL"):
        banco.buscar_ocorrencia(uuid4())


# --- Resumo da ocorrência (SQUAD1-169) ---------------------------------------


def test_pedido_de_resumo_exige_o_segredo(monkeypatch):
    pedidos = []
    monkeypatch.setattr(webhook, "resumir_sem_derrubar", pedidos.append)
    resposta = client.post("/resumo", json={"id": str(uuid4())}, headers={"X-Webhook-Secret": "x"})
    assert resposta.status_code == 401
    assert pedidos == []


def test_pedido_de_resumo_responde_202_e_refaz(monkeypatch):
    pedidos = []
    monkeypatch.setattr(webhook, "resumir_sem_derrubar", pedidos.append)
    ocorrencia_id = uuid4()
    resposta = client.post(
        "/resumo", json={"id": str(ocorrencia_id)}, headers={"X-Webhook-Secret": SEGREDO}
    )
    assert resposta.status_code == 202
    assert pedidos == [ocorrencia_id]


def test_depois_da_classificacao_escreve_o_resumo(monkeypatch):
    instalar_banco(monkeypatch, ocorrencia("Cheiro de gás no corredor"))
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", lambda _id: None)
    pedidos = []
    monkeypatch.setattr(webhook, "resumir_sem_derrubar", pedidos.append)
    ocorrencia_id = uuid4()
    avisar(ocorrencia_id)
    assert pedidos == [ocorrencia_id]
