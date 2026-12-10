"""Ritmo do bot no WhatsApp (SQUAD1-143): espera, junta, responde uma vez e ignora repetidas."""

import asyncio
import logging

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
