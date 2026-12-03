import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

SEGREDO = "segredo-de-teste"

client = TestClient(app, headers={"X-Webhook-Secret": SEGREDO})


@pytest.fixture(autouse=True)
def segredo(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", SEGREDO)


def test_health():
    resposta = client.get("/health")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_classifica_vazamento_como_alta():
    resposta = client.post("/classificar", json={"descricao": "Cano vazando na garagem"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["urgencia"] == "alta"
    assert corpo["categoria"] == "hidraulica"
    assert corpo["justificativa"]


def test_descricao_vazia_e_rejeitada():
    resposta = client.post("/classificar", json={"descricao": ""})
    assert resposta.status_code == 422


def test_classifica_palavra_de_risco_sem_acento_como_urgente():
    resposta = client.post("/classificar", json={"descricao": "Cheiro forte de gas na cozinha"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["urgencia"] == "urgente"
    assert corpo["categoria"] == "seguranca"
    assert corpo["justificativa"] == "Trava de risco: a descrição menciona 'gás'."


def test_classifica_vazamento_grave_como_urgente():
    resposta = client.post("/classificar", json={"descricao": "Vazamento grave na garagem"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["urgencia"] == "urgente"
    assert corpo["categoria"] == "hidraulica"
    assert corpo["justificativa"] == "Trava de risco: a descrição menciona 'vazamento grave'."


def test_classifica_lampada_como_normal():
    resposta = client.post("/classificar", json={"descricao": "Lâmpada queimada no 2º andar"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["urgencia"] == "normal"
    assert corpo["categoria"] == "eletrica"


def test_classifica_sem_palavra_chave_como_normal():
    resposta = client.post("/classificar", json={"descricao": "Pintura descascando na recepção"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["urgencia"] == "normal"
    assert corpo["categoria"] == "outros"


def test_pessoa_presa_no_elevador_e_urgente():
    resposta = client.post(
        "/classificar",
        json={"descricao": "Elevador parou com uma pessoa presa", "local": "Bloco A"},
    )
    assert resposta.status_code == 200
    assert resposta.json()["urgencia"] == "urgente"
    assert resposta.json()["categoria"] == "elevador"


def test_sem_palavra_chave_e_normal():
    resposta = client.post("/classificar", json={"descricao": "Pedido de segunda via do boleto"})
    assert resposta.json() == {
        "urgencia": "normal",
        "categoria": "outros",
        "justificativa": "Regra provisória: nenhuma palavra-chave reconhecida.",
    }


# --- Segredo (SQUAD1-125) -----------------------------------------------------------


@pytest.mark.parametrize(
    "cabecalhos", [{}, {"X-Webhook-Secret": "outro"}, {"X-Webhook-Secret": ""}]
)
def test_classificar_sem_o_segredo_da_401(cabecalhos):
    resposta = TestClient(app).post(
        "/classificar", json={"descricao": "Cano vazando"}, headers=cabecalhos
    )
    assert resposta.status_code == 401


def test_servidor_sem_segredo_recusa_o_classificar(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", "")
    assert client.post("/classificar", json={"descricao": "Cano vazando"}).status_code == 401


def test_health_continua_sem_segredo():
    assert TestClient(app).get("/health").status_code == 200
