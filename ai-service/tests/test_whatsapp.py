import logging

import pytest
from fastapi.testclient import TestClient

from app import whatsapp
from app.config import settings
from app.main import app
from app.whatsapp import (
    eh_grupo_ou_broadcast,
    mascarar_celular,
    normalizar_celular,
)

SEGREDO_EVOLUTION = "segredo-evolution-teste"

client = TestClient(app)


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "evolution_webhook_secret", SEGREDO_EVOLUTION)
    # Fora da prod, só os números permitidos falam com o bot (SQUAD1-148).
    monkeypatch.setattr(settings, "whatsapp_numeros_permitidos", "+5511999998888")


class RitmoFalso:
    """Guarda o que a rota entregaria ao ritmo do bot (SQUAD1-143), sem esperar nem responder."""

    def __init__(self) -> None:
        self.recebidas: list[tuple[str, str, str, float | None]] = []

    def receber(self, celular: str, texto: str, message_id: str, enviada_em: float | None) -> bool:
        self.recebidas.append((celular, texto, message_id, enviada_em))
        return True


@pytest.fixture(autouse=True)
def ritmo_falso(monkeypatch) -> RitmoFalso:
    falso = RitmoFalso()
    monkeypatch.setattr(whatsapp, "ritmo", falso)
    return falso


def evento_evolution(
    *,
    event: str = "messages.upsert",
    remote_jid: str = "5511999998888@s.whatsapp.net",
    remote_jid_alt: str | None = None,
    sender_pn: str | None = None,
    data_sender_pn: str | None = None,
    from_me: bool = False,
    message_id: str = "MSG_001",
    message: dict | None = None,
    push_name: str = "Morador Teste",
) -> dict:
    chave: dict[str, object] = {
        "remoteJid": remote_jid,
        "fromMe": from_me,
        "id": message_id,
    }
    if remote_jid_alt is not None:
        chave["remoteJidAlt"] = remote_jid_alt
    if sender_pn is not None:
        chave["senderPn"] = sender_pn
    dados: dict[str, object] = {
        "key": chave,
        "pushName": push_name,
        "message": {"conversation": "Portão da garagem quebrou"} if message is None else message,
    }
    if data_sender_pn is not None:
        dados["senderPn"] = data_sender_pn
    return {
        "event": event,
        "instance": "sindicondo-stage",
        "data": dados,
    }


def enviar_evolution(payload: dict, *, segredo: str | None = SEGREDO_EVOLUTION):
    cabecalhos = {} if segredo is None else {"X-Webhook-Secret": segredo}
    return client.post("/whatsapp", json=payload, headers=cabecalhos)


# --- Normalização, máscara e grupos ------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("5511999998888", "+5511999998888"),
        ("551188887777", "+5511988887777"),
        ("555599998888", "+5555999998888"),
        ("5588887777", "+5555988887777"),
        ("(61) 9688-5215", "+5561996885215"),
        (None, None),
        ("", None),
        ("551133334444", None),
        ("5501999998888", None),
        ("abc", None),
    ],
)
def test_normalizar_celular(entrada: str | None, esperado: str | None):
    assert normalizar_celular(entrada) == esperado


def test_mascarar_celular():
    assert mascarar_celular("+5511999998888") == "+55119****8888"
    assert mascarar_celular(None) == "invalido"


def test_eh_grupo_ou_broadcast():
    assert eh_grupo_ou_broadcast("120363000123456@g.us") is True
    assert eh_grupo_ou_broadcast("status@broadcast") is True
    assert eh_grupo_ou_broadcast("5511999998888@s.whatsapp.net") is False


# --- Segredo e JSON ----------------------------------------------------------


def test_segredo_vazio_recusa_com_401(monkeypatch):
    monkeypatch.setattr(settings, "evolution_webhook_secret", "")
    resposta = enviar_evolution(evento_evolution(), segredo="")
    assert resposta.status_code == 401


def test_sem_cabecalho_recusa_com_401():
    resposta = enviar_evolution(evento_evolution(), segredo=None)
    assert resposta.status_code == 401


def test_segredo_errado_recusa_com_401():
    resposta = enviar_evolution(evento_evolution(), segredo="errado")
    assert resposta.status_code == 401


def test_json_invalido_da_400():
    resposta = client.post(
        "/whatsapp",
        content=b"{nao-e-json",
        headers={"Content-Type": "application/json", "X-Webhook-Secret": SEGREDO_EVOLUTION},
    )
    assert resposta.status_code == 400


# --- Filtros (outros eventos, próprio chip, grupos) --------------------------


@pytest.mark.parametrize(
    "payload",
    [
        evento_evolution(event="connection.update"),
        evento_evolution(event="messages.update"),
        evento_evolution(from_me=True),
        evento_evolution(remote_jid="120363000123456@g.us"),
        evento_evolution(remote_jid="status@broadcast"),
    ],
)
def test_ignora_outros_eventos_proprio_chip_e_grupos(caplog, payload: dict):
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_evolution(payload)
    assert resposta.status_code == 202
    assert resposta.content == b""
    assert "Mensagem WhatsApp recebida" not in caplog.text


# --- Formatos de remetente e mídias sem vazar PII ----------------------------


def test_tradicional_sem_9_digito_normaliza_e_mascara_sem_vazar_pii(caplog):
    payload = evento_evolution(
        remote_jid="551188887777@s.whatsapp.net",
        message_id="MSG_TRAD_1",
        push_name="Carlos Lima",
        message={"conversation": "Cheiro forte de gás no hall"},
    )
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_evolution(payload)

    assert resposta.status_code == 202
    assert resposta.content == b""
    logs = caplog.text
    assert "id=MSG_TRAD_1" in logs
    assert "celular=+55119****7777" in logs
    assert "tamanho_texto=27" in logs
    assert "midia=nenhuma" in logs
    assert "88887777" not in logs
    assert "Cheiro forte de gás" not in logs
    assert "Carlos Lima" not in logs
    assert SEGREDO_EVOLUTION not in logs


def test_jid_com_sufixo_de_dispositivo(caplog):
    payload = evento_evolution(remote_jid="5511999998888:12@s.whatsapp.net", message_id="MSG_DEV")
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_evolution(payload)
    assert resposta.status_code == 202
    assert "celular=+55119****8888" in caplog.text


def test_formato_novo_lid_usa_remote_jid_alt_ou_sender_pn(caplog):
    payload_alt = evento_evolution(
        remote_jid="987654321098765@lid",
        remote_jid_alt="556196885215@s.whatsapp.net",
        message_id="MSG_LID_1",
    )
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        assert enviar_evolution(payload_alt).status_code == 202
    assert "celular=+55619****5215" in caplog.text

    caplog.clear()
    payload_pn = evento_evolution(
        remote_jid="987654321098765@lid",
        data_sender_pn="555599998888@s.whatsapp.net",
        message_id="MSG_LID_2",
    )
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        assert enviar_evolution(payload_pn).status_code == 202
    assert "celular=+55559****8888" in caplog.text


def test_lid_sem_numero_alternativo_nao_confunde_lid_com_celular(caplog):
    payload = evento_evolution(
        remote_jid="5511999998888@lid",
        message_id="MSG_LID_SEM_PN",
    )
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_evolution(payload)
    assert resposta.status_code == 202
    assert "celular=invalido" in caplog.text


@pytest.mark.parametrize(
    ("mensagem", "texto_len", "midia"),
    [
        ({"extendedTextMessage": {"text": "Elevador parado"}}, 15, "nenhuma"),
        (
            {"ephemeralMessage": {"message": {"conversation": "Vazamento"}}},
            9,
            "nenhuma",
        ),
        (
            {"imageMessage": {"caption": "Foto do portão", "mimetype": "image/jpeg"}},
            14,
            "imagem",
        ),
        ({"audioMessage": {"mimetype": "audio/ogg", "seconds": 4}}, 0, "audio"),
        ({"stickerMessage": {"mimetype": "image/webp"}}, 0, "figurinha"),
    ],
)
def test_extrai_tipos_de_mensagem_evolution(caplog, mensagem: dict, texto_len: int, midia: str):
    payload = evento_evolution(message=mensagem, message_id="MSG_TIPO")
    with caplog.at_level(logging.INFO, logger="app.whatsapp"):
        resposta = enviar_evolution(payload)
    assert resposta.status_code == 202
    assert f"tamanho_texto={texto_len}" in caplog.text
    assert f"midia={midia}" in caplog.text


def test_health_continua_ok():
    assert client.get("/health").json() == {"status": "ok"}


# --- Entrega ao ritmo do bot (SQUAD1-143) -------------------------------------


def test_mensagem_com_texto_vai_para_o_ritmo_com_id_e_horario(ritmo_falso):
    payload = evento_evolution(message_id="MSG_RITMO")
    payload["data"]["messageTimestamp"] = 1765170000

    assert enviar_evolution(payload).status_code == 202
    assert ritmo_falso.recebidas == [
        ("+5511999998888", "Portão da garagem quebrou", "MSG_RITMO", 1765170000.0)
    ]


def test_sem_horario_vai_para_o_ritmo_com_none(ritmo_falso):
    assert enviar_evolution(evento_evolution()).status_code == 202
    assert ritmo_falso.recebidas[0][3] is None


@pytest.mark.parametrize(
    "payload",
    [
        evento_evolution(from_me=True),
        evento_evolution(remote_jid="120363000000000000@g.us"),
        evento_evolution(message={}),
        evento_evolution(message={"conversation": "   "}),
        evento_evolution(remote_jid="123456789012345@lid"),
    ],
)
def test_sem_celular_sem_texto_proprio_chip_ou_grupo_nao_vao_para_o_ritmo(ritmo_falso, payload):
    assert enviar_evolution(payload).status_code == 202
    assert ritmo_falso.recebidas == []


# --- Mídia para o agente (SQUAD1-141, regra 7) --------------------------------


@pytest.mark.parametrize(
    ("mensagem", "esperado"),
    [
        ({"audioMessage": {"mimetype": "audio/ogg", "seconds": 4}}, "[audio sem legenda]"),
        ({"imageMessage": {"mimetype": "image/jpeg"}}, "[imagem sem legenda]"),
        (
            {"imageMessage": {"caption": "Portão quebrado", "mimetype": "image/jpeg"}},
            "[imagem com legenda] Portão quebrado",
        ),
        ({"stickerMessage": {"mimetype": "image/webp"}}, "[figurinha sem legenda]"),
    ],
)
def test_midia_vai_para_o_ritmo_com_a_marca(ritmo_falso, mensagem: dict, esperado: str):
    assert enviar_evolution(evento_evolution(message=mensagem)).status_code == 202
    assert [r[1] for r in ritmo_falso.recebidas] == [esperado]


@pytest.mark.parametrize(
    "mensagem",
    [
        {"reactionMessage": {"text": "👍", "key": {"id": "X"}}},
        {"protocolMessage": {"type": 0, "key": {"id": "X"}}},
    ],
)
def test_reacao_e_mensagem_apagada_nao_vao_para_o_ritmo(ritmo_falso, mensagem: dict):
    assert enviar_evolution(evento_evolution(message=mensagem)).status_code == 202
    assert ritmo_falso.recebidas == []


# --- Números permitidos fora da prod (SQUAD1-148) -----------------------------


def test_fora_da_prod_numero_fora_da_lista_nao_vai_para_o_ritmo(ritmo_falso, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_numeros_permitidos", "+5511988887777")
    resposta = enviar_evolution(evento_evolution())
    assert resposta.status_code == 202
    assert ritmo_falso.recebidas == []


def test_lista_vazia_fora_da_prod_ninguem_fala_com_o_bot(ritmo_falso, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_numeros_permitidos", "")
    enviar_evolution(evento_evolution())
    assert ritmo_falso.recebidas == []


def test_na_prod_a_lista_nao_vale(ritmo_falso, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_numeros_permitidos", "")
    monkeypatch.setattr(settings, "whatsapp_bot_enviar", True)
    enviar_evolution(evento_evolution())
    assert len(ritmo_falso.recebidas) == 1


def test_lista_aceita_numero_com_espacos_e_tracos(ritmo_falso, monkeypatch):
    monkeypatch.setattr(
        settings, "whatsapp_numeros_permitidos", "+55 11 98888-7777, +55 (11) 99999-8888"
    )
    enviar_evolution(evento_evolution())
    assert len(ritmo_falso.recebidas) == 1


# --- Fotos (SQUAD1-162) -------------------------------------------------------


@pytest.fixture
def sem_fotos():
    from app import fotos

    fotos.esquecer()
    yield fotos
    fotos.esquecer()


def test_foto_tem_a_referencia_guardada(sem_fotos):
    imagem = {"imageMessage": {"mimetype": "image/jpeg", "fileLength": "48213"}}
    enviar_evolution(evento_evolution(message_id="FOTO_1", message=imagem))
    guardadas = sem_fotos.retirar("+5511999998888")
    assert guardadas == [sem_fotos.FotoRecebida("FOTO_1", 48213)]


def test_texto_audio_e_foto_repetida_nao_guardam_foto(sem_fotos, ritmo_falso, monkeypatch):
    enviar_evolution(evento_evolution(message_id="T1"))
    enviar_evolution(evento_evolution(message_id="A1", message={"audioMessage": {}}))
    monkeypatch.setattr(ritmo_falso, "receber", lambda *a: False)
    enviar_evolution(evento_evolution(message_id="F1", message={"imageMessage": {}}))
    assert sem_fotos.retirar("+5511999998888") == []


def test_foto_de_numero_fora_da_lista_nao_e_guardada(sem_fotos, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_numeros_permitidos", "+5511900000001")
    enviar_evolution(evento_evolution(message_id="F1", message={"imageMessage": {}}))
    assert sem_fotos.retirar("+5511999998888") == []


# --- Áudio e foto para o bot entender (S4.2) ----------------------------------


@pytest.fixture
def sem_midias():
    from app import midias

    midias.esquecer()
    yield midias
    midias.esquecer()


def test_audio_e_foto_tem_a_referencia_guardada_para_o_bot_entender(sem_midias):
    audio = {"audioMessage": {"seconds": 14, "fileLength": "20480", "ptt": True}}
    enviar_evolution(evento_evolution(message_id="AUD_1", message=audio))
    enviar_evolution(evento_evolution(message_id="IMG_1", message={"imageMessage": {}}))
    enviar_evolution(evento_evolution(message_id="VID_1", message={"videoMessage": {}}))
    assert sem_midias.retirar("+5511999998888") == [
        sem_midias.MidiaRecebida("audio", "AUD_1", 20480, 14),
        sem_midias.MidiaRecebida("imagem", "IMG_1", None, None),
    ]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("[audio sem legenda]", "(audio sem legenda)"),
        ("[Imagem com legenda] oi", "(Imagem com legenda) oi"),
        ("[ áudio ] teste", "( áudio ) teste"),
        ("[obs] vazamento", "[obs] vazamento"),
    ],
)
def test_texto_que_imita_a_marca_de_midia_perde_os_colchetes(ritmo_falso, texto, esperado):
    enviar_evolution(evento_evolution(message={"conversation": texto}))
    assert ritmo_falso.recebidas[0][1] == esperado
