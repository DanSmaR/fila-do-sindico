"""Ritmo do bot no WhatsApp (SQUAD1-143): espera, junta, responde uma vez e ignora repetidas."""

import asyncio
import logging
import re
import threading
import time

import pytest

from app import ritmo as modulo_ritmo
from app.ritmo import IDADE_MAXIMA_SEGUNDOS, Resposta, Ritmo

CELULAR = "+5511999998888"
OUTRO = "+5511977776666"
AGORA = 1_765_170_000.0


class Bot:
    """Responde com as mensagens juntas e guarda cada chamada e cada envio."""

    def __init__(self, resposta: str | None = "Oi! Já anotei.") -> None:
        self.resposta = resposta
        self.chamadas: list[tuple[str, list[str]]] = []
        self.enviadas: list[tuple[str, str]] = []

    async def responder(self, celular: str, mensagens: list[str]) -> str | None:
        self.chamadas.append((celular, list(mensagens)))
        return self.resposta

    def enviar(self, para: str, texto: str) -> None:
        self.enviadas.append((para, texto))


def novo_ritmo(bot: Bot, *, espera: float = 0.05, envio_ligado: bool = True) -> Ritmo:
    return Ritmo(
        espera=lambda: espera,
        responder=bot.responder,
        enviar=bot.enviar,
        digitando=lambda para, segundos: None,
        envio_ligado=lambda: envio_ligado,
        agora=lambda: AGORA,
    )


def test_tres_mensagens_seguidas_recebem_uma_resposta_so():
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await asyncio.sleep(0.02)
        ritmo.receber(CELULAR, "vazamento na garagem", "M2", AGORA)
        await asyncio.sleep(0.02)
        ritmo.receber(CELULAR, "perto da vaga 14", "M3", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.chamadas == [(CELULAR, ["oi", "vazamento na garagem", "perto da vaga 14"])]
    assert bot.enviadas == [(CELULAR, "Oi! Já anotei.")]


def test_mensagem_unica_e_respondida_logo_depois_da_espera():
    bot = Bot()

    async def cenario() -> float:
        ritmo = novo_ritmo(bot, espera=0.05)
        inicio = asyncio.get_running_loop().time()
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()
        return asyncio.get_running_loop().time() - inicio

    duracao = asyncio.run(cenario())
    assert bot.enviadas == [(CELULAR, "Oi! Já anotei.")]
    assert duracao < 1


def test_cada_celular_tem_a_propria_espera():
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        ritmo.receber(OUTRO, "bom dia", "M2", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert sorted(bot.chamadas) == sorted([(CELULAR, ["oi"]), (OUTRO, ["bom dia"])])
    assert len(bot.enviadas) == 2


def test_mensagem_repetida_e_ignorada():
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        assert ritmo.receber(CELULAR, "oi", "M1", AGORA)
        assert not ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.chamadas == [(CELULAR, ["oi"])]


def test_mensagem_antiga_e_ignorada_e_a_do_limite_passa():
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        assert not ritmo.receber(CELULAR, "velha", "M1", AGORA - IDADE_MAXIMA_SEGUNDOS - 1)
        assert ritmo.receber(CELULAR, "no limite", "M2", AGORA - IDADE_MAXIMA_SEGUNDOS)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.chamadas == [(CELULAR, ["no limite"])]


def test_sem_id_e_sem_horario_nao_sao_ignoradas():
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        assert ritmo.receber(CELULAR, "um", "", None)
        assert ritmo.receber(CELULAR, "dois", "", None)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.chamadas == [(CELULAR, ["um", "dois"])]


def test_fora_da_prod_a_resposta_fica_no_log_e_nao_sai(caplog):
    bot = Bot()
    caplog.set_level(logging.INFO, logger="app.ritmo")

    async def cenario():
        ritmo = novo_ritmo(bot, envio_ligado=False)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.chamadas == [(CELULAR, ["oi"])]
    assert bot.enviadas == []
    assert "resposta simulada" in caplog.text
    assert "99998888" not in caplog.text


def test_sem_resposta_nada_e_enviado():
    bot = Bot(resposta=None)

    async def cenario():
        ritmo = novo_ritmo(bot)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.enviadas == []


def test_aguardar_inclui_resposta_ja_iniciada():
    async def cenario() -> None:
        iniciou = asyncio.Event()
        liberar = asyncio.Event()

        async def responder(celular: str, mensagens: list[str]) -> None:
            iniciou.set()
            await liberar.wait()

        ritmo = Ritmo(espera=lambda: 0, responder=responder, agora=lambda: AGORA)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await iniciou.wait()
        espera = asyncio.create_task(ritmo.aguardar())
        await asyncio.sleep(0)
        assert not espera.done()
        liberar.set()
        await espera

    asyncio.run(cenario())


def test_falha_ao_responder_nao_derruba_a_proxima_conversa(caplog):
    bot = Bot()
    falhou = {"vez": False}

    async def responder(celular: str, mensagens: list[str]) -> str | None:
        if not falhou["vez"]:
            falhou["vez"] = True
            raise RuntimeError("falha da IA")
        return await bot.responder(celular, mensagens)

    async def cenario():
        ritmo = Ritmo(
            espera=lambda: 0.01,
            responder=responder,
            enviar=bot.enviar,
            envio_ligado=lambda: True,
            agora=lambda: AGORA,
        )
        ritmo.receber(CELULAR, "primeira", "M1", AGORA)
        await ritmo.aguardar()
        ritmo.receber(CELULAR, "segunda", "M2", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert bot.enviadas == [(CELULAR, "Oi! Já anotei.")]
    assert "Falha ao responder no WhatsApp" in caplog.text
    assert "99998888" not in caplog.text


def test_envio_divide_a_vez_com_o_alerta(monkeypatch):
    """Duas respostas seguidas respeitam os 3 s do chip, pelo mesmo controle do alerta."""
    from app import alerta, ritmo

    momentos: list[float] = []
    relogio = {"agora": 1000.0}

    def dormir(segundos: float) -> None:
        relogio["agora"] += segundos

    monkeypatch.setattr(alerta, "_ultimo_envio", 0.0)
    monkeypatch.setattr(ritmo.time, "monotonic", lambda: relogio["agora"])
    monkeypatch.setattr(ritmo.time, "sleep", dormir)
    monkeypatch.setattr(
        alerta, "enviar_pela_evolution", lambda para, texto: momentos.append(relogio["agora"])
    )

    ritmo.enviar_com_intervalo(CELULAR, "primeira")
    ritmo.enviar_com_intervalo(OUTRO, "segunda")

    assert momentos[1] - momentos[0] >= alerta.INTERVALO_SEGUNDOS


# --- Resposta do agente (SQUAD1-141) ------------------------------------------


def _ritmo_com_resposta(eventos: list[str], *, envio_ligado: bool = True, enviar=None) -> Ritmo:
    async def depois() -> None:
        eventos.append("depois")

    async def responder(celular: str, mensagens: list[str]) -> Resposta:
        return Resposta("Bombeiros 193.", depois)

    def enviar_padrao(para: str, texto: str) -> None:
        eventos.append("enviou")

    return Ritmo(
        espera=lambda: 0,
        responder=responder,
        enviar=enviar or enviar_padrao,
        digitando=lambda para, segundos: None,
        envio_ligado=lambda: envio_ligado,
        agora=lambda: AGORA,
    )


def test_depois_de_enviar_roda_depois_do_envio():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_resposta(eventos)
        ritmo.receber(CELULAR, "gás", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert eventos == ["enviou", "depois"]


def test_depois_de_enviar_roda_tambem_fora_da_prod():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_resposta(eventos, envio_ligado=False)
        ritmo.receber(CELULAR, "gás", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert eventos == ["depois"]


def test_depois_de_enviar_roda_mesmo_se_o_envio_falhar(caplog):
    """A emergência é gravada mesmo que a Evolution recuse: o síndico recebe o alerta."""
    eventos: list[str] = []

    def enviar_com_erro(para: str, texto: str) -> None:
        raise RuntimeError("Evolution fora do ar")

    async def cenario():
        ritmo = _ritmo_com_resposta(eventos, enviar=enviar_com_erro)
        ritmo.receber(CELULAR, "gás", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert eventos == ["depois"]
    assert "Falha ao responder no WhatsApp" in caplog.text


def test_ritmo_corta_cada_mensagem_e_guarda_as_20_ultimas():
    """SQUAD1-148: mensagens gigantes não enchem a memória enquanto a pessoa escreve. Ficam as
    últimas: a mais nova pode ser a emergência.
    """
    bot = Bot()

    async def cenario():
        ritmo = novo_ritmo(bot)
        for i in range(30):
            ritmo.receber(CELULAR, "x" * 60_000, f"G{i}", AGORA)
        ritmo.receber(CELULAR, "agora tem fumaça", "G30", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    mensagens = bot.chamadas[0][1]
    assert len(mensagens) == 20
    assert all(len(m) <= 1000 for m in mensagens)
    assert mensagens[-1] == "agora tem fumaça"


# --- Aviso de chamado não aberto (SQUAD1-167) ---------------------------------------------


def _ritmo_com_aviso(
    eventos: list[str], *, aviso: str | None = "Não abri o chamado.", envio_ligado: bool = True
) -> Ritmo:
    async def avisar() -> Resposta | None:
        eventos.append("avisar")
        if aviso is None:
            return None

        async def depois() -> None:
            eventos.append("gravou aviso")

        return Resposta(aviso, depois)

    async def responder(celular: str, mensagens: list[str]) -> Resposta:
        return Resposta("Posso abrir o chamado?", aviso_sem_resposta=avisar)

    def enviar(para: str, texto: str) -> None:
        eventos.append(f"enviou: {texto}")

    return Ritmo(
        espera=lambda: 0,
        responder=responder,
        enviar=enviar,
        envio_ligado=lambda: envio_ligado,
        agora=lambda: AGORA,
        espera_do_aviso=lambda: 0.05,
    )


def test_aviso_sai_depois_do_tempo_sem_resposta():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_aviso(eventos)
        ritmo.receber(CELULAR, "vazamento na garagem", "M1", AGORA)
        await ritmo.aguardar()
        assert eventos == ["enviou: Posso abrir o chamado?"]
        await ritmo.aguardar_avisos()

    asyncio.run(cenario())
    assert eventos == [
        "enviou: Posso abrir o chamado?",
        "avisar",
        "enviou: Não abri o chamado.",
        "gravou aviso",
    ]


def test_mensagem_nova_cancela_o_aviso():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_aviso(eventos)
        ritmo.receber(CELULAR, "vazamento na garagem", "M1", AGORA)
        await ritmo.aguardar()
        await asyncio.sleep(0.02)
        ritmo._responder = sem_resposta_async
        ritmo.receber(CELULAR, "pode", "M2", AGORA)
        await ritmo.aguardar()
        await asyncio.sleep(0.08)
        await ritmo.aguardar_avisos()

    asyncio.run(cenario())
    assert "avisar" not in eventos


async def sem_resposta_async(celular: str, mensagens: list[str]) -> None:
    return None


def test_mensagem_de_outro_celular_nao_cancela_o_aviso():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_aviso(eventos)
        ritmo.receber(CELULAR, "vazamento na garagem", "M1", AGORA)
        await ritmo.aguardar()
        ritmo._responder = sem_resposta_async
        ritmo.receber(OUTRO, "oi", "M2", AGORA)
        await ritmo.aguardar()
        await ritmo.aguardar_avisos()

    asyncio.run(cenario())
    assert "enviou: Não abri o chamado." in eventos


def test_sem_aviso_a_mandar_nada_sai():
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_aviso(eventos, aviso=None)
        ritmo.receber(CELULAR, "vazamento", "M1", AGORA)
        await ritmo.aguardar()
        await ritmo.aguardar_avisos()

    asyncio.run(cenario())
    assert eventos == ["enviou: Posso abrir o chamado?", "avisar"]


def test_aviso_fora_da_prod_fica_no_log(caplog):
    eventos: list[str] = []

    async def cenario():
        ritmo = _ritmo_com_aviso(eventos, envio_ligado=False)
        ritmo.receber(CELULAR, "vazamento", "M1", AGORA)
        await ritmo.aguardar()
        await ritmo.aguardar_avisos()

    with caplog.at_level(logging.INFO):
        asyncio.run(cenario())
    assert eventos == ["avisar", "gravou aviso"]
    assert "aviso de chamado não aberto simulado" in caplog.text
    assert "99998888" not in caplog.text


# --- "Digitando…" enquanto a IA responde (SQUAD1-163) ---------------------------------------


class Digitando:
    """Faz o papel da Evolution: segura cada pedido pelo tempo pedido, como ela faz."""

    def __init__(self, erro: Exception | None = None) -> None:
        self.erro = erro
        self.pedidos: list[tuple[str, float, float]] = []
        self._trava = threading.Lock()

    def __call__(self, para: str, segundos: float) -> None:
        with self._trava:
            self.pedidos.append((para, segundos, time.monotonic()))
        if self.erro is not None:
            raise self.erro
        time.sleep(segundos)


def ritmo_digitando(
    digitando: Digitando,
    eventos: list[tuple[str, float]],
    *,
    demora: float = 0.07,
    resposta: str | None = "Oi! Já anotei.",
    espera: float = 0.05,
    envio_ligado: bool = True,
) -> Ritmo:
    async def responder(celular: str, mensagens: list[str]) -> str | None:
        eventos.append(("ia começou", time.monotonic()))
        await asyncio.sleep(demora)
        return resposta

    def enviar(para: str, texto: str) -> None:
        eventos.append(("enviou", time.monotonic()))

    return Ritmo(
        espera=lambda: espera,
        responder=responder,
        enviar=enviar,
        digitando=digitando,
        envio_ligado=lambda: envio_ligado,
        agora=lambda: AGORA,
    )


@pytest.fixture
def blocos_curtos(monkeypatch):
    monkeypatch.setattr(modulo_ritmo, "DIGITANDO_BLOCO_SEGUNDOS", 0.02)
    monkeypatch.setattr(modulo_ritmo, "DIGITANDO_BLOCOS_MAXIMOS", 10)


def test_digitando_aparece_depois_da_espera_e_e_renovado_ate_a_resposta(blocos_curtos):
    digitando = Digitando()
    eventos: list[tuple[str, float]] = []

    async def cenario() -> int:
        ritmo = ritmo_digitando(digitando, eventos, espera=0.05, demora=0.07)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await asyncio.sleep(0.03)
        # Ainda na espera: a pessoa pode estar escrevendo, sem "digitando…" do bot.
        assert digitando.pedidos == []
        await ritmo.aguardar()
        depois_da_resposta = len(digitando.pedidos)
        await asyncio.sleep(0.08)
        return depois_da_resposta

    depois_da_resposta = asyncio.run(cenario())
    assert digitando.pedidos[0][0] == CELULAR
    assert digitando.pedidos[0][1] == 0.02
    inicio_ia = eventos[0][1]
    assert abs(digitando.pedidos[0][2] - inicio_ia) < 0.02
    # A IA demorou 0,07 s em blocos de 0,02 s: foi renovado.
    assert len(digitando.pedidos) >= 3
    # Depois da resposta, ninguém renova mais.
    assert len(digitando.pedidos) == depois_da_resposta
    assert all(momento <= eventos[-1][1] for _, _, momento in digitando.pedidos)


def test_digitando_para_quando_a_trava_cala_o_bot(blocos_curtos):
    digitando = Digitando()
    eventos: list[tuple[str, float]] = []

    async def cenario() -> int:
        ritmo = ritmo_digitando(digitando, eventos, resposta=None, demora=0.05)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()
        antes = len(digitando.pedidos)
        await asyncio.sleep(0.08)
        return antes

    antes = asyncio.run(cenario())
    assert antes >= 1
    assert len(digitando.pedidos) == antes
    assert [nome for nome, _ in eventos] == ["ia começou"]


def test_digitando_nao_passa_do_maximo(blocos_curtos):
    digitando = Digitando()

    async def cenario():
        ritmo = ritmo_digitando(digitando, [], demora=0.35)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    # No máximo 10 blocos (0,2 s), mesmo com a IA lenta (0,35 s).
    assert len(digitando.pedidos) == 10


def test_fora_da_prod_nao_mostra_digitando(blocos_curtos):
    digitando = Digitando()

    async def cenario():
        ritmo = ritmo_digitando(digitando, [], envio_ligado=False)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    asyncio.run(cenario())
    assert digitando.pedidos == []


def test_falha_no_digitando_nao_impede_a_resposta(blocos_curtos, caplog):
    digitando = Digitando(erro=RuntimeError("Evolution fora do ar"))
    eventos: list[tuple[str, float]] = []

    async def cenario():
        ritmo = ritmo_digitando(digitando, eventos)
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    with caplog.at_level(logging.INFO):
        asyncio.run(cenario())
    assert [nome for nome, _ in eventos] == ["ia começou", "enviou"]
    # Tentou uma vez só e foi ao log, sem o celular.
    assert len(digitando.pedidos) == 1
    assert "digitando não enviado (RuntimeError)" in caplog.text
    assert "99998888" not in caplog.text


def test_log_da_resposta_traz_o_tempo_sem_o_numero(blocos_curtos, caplog):
    async def cenario():
        ritmo = ritmo_digitando(Digitando(), [])
        ritmo.receber(CELULAR, "oi", "M1", AGORA)
        await ritmo.aguardar()

    with caplog.at_level(logging.INFO):
        asyncio.run(cenario())
    assert re.search(r"resposta enviada, \d+ caracteres, \d+\.\d s depois da espera", caplog.text)
    assert "99998888" not in caplog.text
