import logging
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.whatsapp import (
    calcular_assinatura_twilio,
    mascarar_celular,
    normalizar_celular,
)

TOKEN_TWILIO = "token-twilio-de-teste"

client = TestClient(app)


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN_TWILIO)


def enviar_whatsapp(
    parametros: list[tuple[str, str]],
    *,
    assinatura: str | None = None,
    assinar_com_url: str = "http://testserver/whatsapp",
    cabecalhos_extras: dict[str, str] | None = None,
):
    cabecalhos = {"Content-Type": "application/x-www-form-urlencoded"}
    if cabecalhos_extras:
        cabecalhos.update(cabecalhos_extras)
    if assinatura is not None:
        cabecalhos["X-Twilio-Signature"] = assinatura
    elif TOKEN_TWILIO:
        cabecalhos["X-Twilio-Signature"] = calcular_assinatura_twilio(
            assinar_com_url, parametros, settings.twilio_auth_token
        )
    return client.post("/whatsapp", content=urlencode(parametros), headers=cabecalhos)


# --- Normalização e máscara de celular ---------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("whatsapp:+5511999998888", "+5511999998888"),
        ("whatsapp:+551199998888", "+5511999998888"),
        ("whatsapp:+555599998888", "+5555999998888"),
        ("5588887777", "+5555988887777"),
        ("(61) 99688-5215", "+5561996885215"),
    ],
)
def test_normalizar_celular_formatos_validos(entrada: str, esperado: str):
    assert normalizar_celular(entrada) == esperado


@pytest.mark.parametrize(
    "entrada",
    [
        None,
        "",
        "whatsapp:+551133334444",
        "whatsapp:+5501999998888",
        "abc",
    ],
)
def test_normalizar_celular_invalidos_retornam_none(entrada: str | None):
    assert normalizar_celular(entrada) is None


def test_mascarar_celular():
    assert mascarar_celular("+5511999998888") == "+55119****8888"
    assert mascarar_celular(None) == "invalido"


# --- Autenticação Twilio (X-Twilio-Signature) --------------------------------


def test_token_vazio_recusa_com_401(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    parametros = [("MessageSid", "SM001"), ("From", "whatsapp:+5511999998888"), ("Body", "Oi")]
    resposta = client.post(
        "/whatsapp",
        content=urlencode(parametros),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": "qualquer",
        },
    )
    assert resposta.status_code == 401


def test_sem_assinatura_recusa_com_401():
    parametros = [("MessageSid", "SM002"), ("From", "whatsapp:+5511999998888"), ("Body", "Oi")]
    resposta = client.post(
        "/whatsapp",
        content=urlencode(parametros),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resposta.status_code == 401


def test_assinatura_invalida_recusa_com_401():
    parametros = [("MessageSid", "SM003"), ("From", "whatsapp:+5511999998888"), ("Body", "Oi")]
    resposta = enviar_whatsapp(parametros, assinatura="assinatura-errada==")
    assert resposta.status_code == 401


def test_assinatura_valida_retorna_200_twiml_vazio():
    parametros = [
        ("MessageSid", "SM004"),
        ("From", "whatsapp:+5511999998888"),
        ("Body", "Portão da garagem quebrou"),
    ]
    resposta = enviar_whatsapp(parametros)
    assert resposta.status_code == 200
    assert "application/xml" in resposta.headers["content-type"]
    assert resposta.text == "<Response></Response>"


def test_assinatura_valida_atras_de_proxy_https():
    parametros = [
        ("MessageSid", "SM005"),
        ("From", "whatsapp:+5511999998888"),
        ("Body", "Cheiro de gás no 3º andar"),
    ]
    resposta = enviar_whatsapp(
        parametros,
        assinar_com_url="https://fila-do-sindico-r38q.onrender.com/whatsapp",
        cabecalhos_extras={
            "X-Forwarded-Proto": "HTTPS",
            "X-Forwarded-Host": "fila-do-sindico-r38q.onrender.com",
        },
    )
    assert resposta.status_code == 200
    assert resposta.text == "<Response></Response>"


# --- Registro em log sem expor PII e casos de borda --------------------------


def test_registra_recebimento_sem_vazar_numero_texto_ou_token(caplog):
    parametros = [
        ("MessageSid", "SM123456"),
        ("From", "whatsapp:+551188887777"),
        ("Body", "Vazamento na garagem"),
        ("NumMedia", "1"),
        ("MediaContentType0", "image/jpeg"),
    ]
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_whatsapp(parametros)

    assert resposta.status_code == 200
    logs = caplog.text
    assert "SM123456" in logs
    assert "+55119****7777" in logs
    assert "tamanho_texto=20" in logs
    assert "midias=1" in logs
    assert "88887777" not in logs
    assert "Vazamento na garagem" not in logs
    assert TOKEN_TWILIO not in logs


def test_corpo_minimo_e_campos_invalidos_nao_quebram(caplog):
    parametros = [
        ("From", "invalido"),
        ("NumMedia", "abc"),
    ]
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_whatsapp(parametros)

    assert resposta.status_code == 200
    assert resposta.text == "<Response></Response>"
    assert "celular=invalido" in caplog.text
    assert "midias=0" in caplog.text


def test_health_continua_ok():
    assert client.get("/health").json() == {"status": "ok"}
