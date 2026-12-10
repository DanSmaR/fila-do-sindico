"""Rota de simulação do bot (SQUAD1-144): responde sem mandar pelo WhatsApp.

O agente e o banco são os dublês dos testes da SQUAD1-141. O que vale aqui é a rota: desligada
na prod, com o segredo, nada sai pelo WhatsApp, as ferramentas de cada resposta voltam e a
conversa continua entre as chamadas.
"""

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelRequest, UserPromptPart

from app import alerta, bot_agente
from app import bot_ferramentas as ferramentas
from app import bot_travas as travas
from app.config import settings
from app.main import app
from tests.test_bot_agente import CONFIRMAR, EMERGENCIA, PROPOR, Banco, Roteiro

SEGREDO = "segredo-da-simulacao"
CELULAR = "+5511999998888"


@pytest.fixture
def banco(monkeypatch) -> Banco:
    falso = Banco()
    for nome in (
        "identificar_morador",
        "registrar_mensagem_conversa",
        "abrir_chamado",
        "registrar_emergencia",
        "atualizar_chamado",
        "consultar_chamados",
    ):
        monkeypatch.setattr(ferramentas, nome, getattr(falso, nome))
    return falso


@pytest.fixture(autouse=True)
def sem_conversas(monkeypatch):
    monkeypatch.setattr(settings, "app_url", "http://app.teste")
    bot_agente.esquecer_conversas()
    travas.limites.esquecer()
    yield
    bot_agente.esquecer_conversas()
    travas.limites.esquecer()


@pytest.fixture
def cliente(monkeypatch, banco) -> TestClient:
    monkeypatch.setattr(settings, "bot_simulacao", True)
    monkeypatch.setattr(settings, "evolution_webhook_secret", SEGREDO)
    monkeypatch.setattr(settings, "llm_api_key", "gemini-simulado")
    monkeypatch.setattr(settings, "whatsapp_bot_enviar", False)

    def nao_envia(*_args, **_kwargs):
        raise AssertionError("a simulação mandou mensagem pelo WhatsApp")

    monkeypatch.setattr(alerta, "enviar_pela_evolution", nao_envia)
    return TestClient(app)


def usar(monkeypatch, roteiro: Roteiro) -> None:
    monkeypatch.setattr(bot_agente, "criar_modelo", roteiro.modelo)


def simular(cliente: TestClient, *textos: str, **extra):
    corpo = {"celular": CELULAR, "mensagens": [{"texto": t} for t in textos], **extra}
    return cliente.post("/bot/simular", json=corpo, headers={"X-Webhook-Secret": SEGREDO})


def ultima_mensagem_da_pessoa(roteiro: Roteiro) -> str:
    pedido = roteiro.vistos[-1][-1]
    assert isinstance(pedido, ModelRequest)
    return next(str(p.content) for p in pedido.parts if isinstance(p, UserPromptPart))


# --- Acesso ---------------------------------------------------------------------------------


@pytest.mark.parametrize("cabecalhos", [{}, {"X-Webhook-Secret": SEGREDO}])
def test_desligada_responde_404_mesmo_com_o_segredo(cliente, monkeypatch, cabecalhos):
    monkeypatch.setattr(settings, "bot_simulacao", False)
    resposta = cliente.post(
        "/bot/simular",
        json={"celular": CELULAR, "mensagens": [{"texto": "oi"}]},
        headers=cabecalhos,
    )
    assert resposta.status_code == 404


@pytest.mark.parametrize("cabecalhos", [{}, {"X-Webhook-Secret": SEGREDO}])
def test_com_o_envio_do_bot_ligado_responde_404(cliente, monkeypatch, cabecalhos):
    """Revisão de segurança (09/12): BOT_SIMULACAO esquecido na prod não abre a rota."""
    monkeypatch.setattr(settings, "whatsapp_bot_enviar", True)
    resposta = cliente.post(
        "/bot/simular",
        json={"celular": CELULAR, "mensagens": [{"texto": "oi"}]},
        headers=cabecalhos,
    )
    assert resposta.status_code == 404


@pytest.mark.parametrize("cabecalhos", [{}, {"X-Webhook-Secret": "errado"}])
def test_ligada_sem_o_segredo_certo_responde_401(cliente, cabecalhos):
    resposta = cliente.post(
        "/bot/simular",
        json={"celular": CELULAR, "mensagens": [{"texto": "oi"}]},
        headers=cabecalhos,
    )
    assert resposta.status_code == 401


def test_celular_invalido_responde_422(cliente):
    resposta = cliente.post(
        "/bot/simular",
        json={"celular": "abc", "mensagens": [{"texto": "oi"}]},
        headers={"X-Webhook-Secret": SEGREDO},
    )
    assert resposta.status_code == 422


def test_mais_mensagens_que_o_limite_responde_422(cliente):
    resposta = simular(cliente, *["oi"] * 11)
    assert resposta.status_code == 422


# --- Resposta e ferramentas -----------------------------------------------------------------


def test_devolve_a_resposta_e_as_ferramentas_de_cada_resposta(cliente, banco, monkeypatch):
    # A confirmação fica para a resposta seguinte: com a SQUAD1-164 (#107), a IA nem tem o
    # confirmar_chamado à mão na resposta em que o rascunho nasce.
    roteiro = Roteiro(
        ([PROPOR], "Quer que eu avise o síndico do vazamento na garagem?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto."),
    )
    usar(monkeypatch, roteiro)

    primeira = simular(cliente, "tá caindo água do teto da garagem", "perto da vaga 12")
    assert primeira.status_code == 200
    dados = primeira.json()
    assert dados["resposta"] == "Quer que eu avise o síndico do vazamento na garagem?"
    assert [f["nome"] for f in dados["ferramentas"]] == ["propor_chamado"]
    assert dados["ferramentas"][0]["argumentos"]["local"] == "garagem, perto da vaga 12"
    assert banco.chamados == []
    # As duas mensagens chegaram juntas ao agente, como no ritmo.
    assert ultima_mensagem_da_pessoa(roteiro) == (
        "tá caindo água do teto da garagem\nperto da vaga 12"
    )

    segunda = simular(cliente, "pode sim, obrigada").json()
    # Só as ferramentas desta resposta, sem as do histórico.
    assert [f["nome"] for f in segunda["ferramentas"]] == ["confirmar_chamado"]
    assert "Número 128" in segunda["ferramentas"][0]["resultado"]
    assert len(banco.chamados) == 1


def test_emergencia_e_registrada_depois_da_resposta(cliente, banco, monkeypatch):
    usar(monkeypatch, Roteiro(([EMERGENCIA], "Saia do prédio sem usar o elevador. Bombeiros 193.")))

    dados = simular(cliente, "cheiro forte de gás no corredor").json()

    assert [f["nome"] for f in dados["ferramentas"]] == ["registrar_emergencia"]
    assert len(banco.emergencias) == 1
    # A resposta do bot fica gravada na conversa, como depois do envio no WhatsApp.
    assert ("saida", dados["resposta"], banco.conversa_id) in banco.mensagens


def test_midia_chega_ao_agente_com_a_marca_do_whatsapp(cliente, monkeypatch):
    roteiro = Roteiro(([], "Não consigo ouvir áudio. Pode escrever?"))
    usar(monkeypatch, roteiro)

    resposta = cliente.post(
        "/bot/simular",
        json={"celular": CELULAR, "mensagens": [{"midia": "audio"}]},
        headers={"X-Webhook-Secret": SEGREDO},
    )

    assert resposta.status_code == 200
    assert ultima_mensagem_da_pessoa(roteiro) == "[audio sem legenda]"


def test_sem_texto_para_o_bot_nao_chama_o_agente(cliente, banco, monkeypatch):
    roteiro = Roteiro()
    usar(monkeypatch, roteiro)

    dados = simular(cliente, "   ").json()

    assert dados == {"resposta": None, "ferramentas": []}
    assert roteiro.vistos == []
    assert banco.mensagens == []


def test_nova_conversa_comeca_sem_o_historico(cliente, monkeypatch):
    roteiro = Roteiro(([], "Oi, Juliana! O que houve?"), ([], "Oi de novo! O que houve?"))
    usar(monkeypatch, roteiro)

    simular(cliente, "oi")
    simular(cliente, "oi", nova_conversa=True)

    # Na segunda resposta, o agente só viu a mensagem nova.
    assert len(roteiro.vistos[-1]) == 1


def test_sem_nova_conversa_o_historico_continua(cliente, monkeypatch):
    roteiro = Roteiro(([], "Oi, Juliana! O que houve?"), ([], "Entendi. Onde?"))
    usar(monkeypatch, roteiro)

    simular(cliente, "oi")
    simular(cliente, "tá vazando água aqui")

    assert len(roteiro.vistos[-1]) > 1


def test_bot_calado_por_uma_trava_devolve_resposta_vazia(cliente, monkeypatch):
    """SQUAD1-148: com o teto geral atingido, o bot fica calado; a rota não quebra."""
    monkeypatch.setattr(travas, "RESPOSTAS_POR_MINUTO", 0)
    resposta = simular(cliente, "oi")
    assert resposta.status_code == 200
    assert resposta.json() == {"resposta": None, "ferramentas": []}
