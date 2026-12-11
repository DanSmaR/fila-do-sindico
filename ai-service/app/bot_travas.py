"""Travas do bot do WhatsApp (SQUAD1-148).

As travas que já existiam ficam onde estão (o celular vem da Evolution, o segredo do webhook, o
próprio chip e os grupos, mensagem repetida ou antiga, a concordância, a emergência depois da
orientação e o aviso de falha). Aqui ficam as novas, decididas pela Riane em 08/12:

- fora da prod, só os números de WHATSAPP_NUMEROS_PERMITIDOS falam com o bot;
- cada mensagem vale só até TAMANHO_MAXIMO caracteres, e um lote junta no máximo
  MENSAGENS_POR_LOTE mensagens;
- 10 mensagens por minuto e 100 por dia por número; acima disso, um aviso e depois silêncio;
- texto fixo (acima do limite ou com o bot desligado): no máximo 1 a cada 10 minutos por número;
- número sem cadastro: no máximo 1 texto fixo por hora e, à parte, 1 orientação de emergência
  por hora;
- teto geral do bot: 10 respostas por minuto e 300 por dia, somando todos os números, para o
  alerta de urgente não ficar preso na fila do chip. A vaga é reservada antes de responder;
- emergência nova (a primeira da hora) de morador aprovado fura os tetos: orientação fixa e
  registro;
- teto de 12 chamadas da Gemini por minuto para o bot, para sobrar cota para a classificação. Antes
  de cada resposta, são reservadas as chamadas que ela pode usar (o limite de uso);
- 1 emergência registrada por número por hora, reservada no momento da decisão;
- o filtro da resposta tira links de fora e frases sobre prioridade, urgência ou prazo.

As contagens ficam em memória: se o serviço reiniciar, elas zeram.
"""

import re
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.config import settings

TAMANHO_MAXIMO = 1000
MENSAGENS_POR_LOTE = 20
POR_MINUTO = 10
POR_DIA = 100
TEXTO_FIXO_INTERVALO_SEGUNDOS = 10 * 60
SEM_CADASTRO_INTERVALO_SEGUNDOS = 60 * 60
RESPOSTAS_POR_MINUTO = 10
RESPOSTAS_POR_DIA = 300
CHAMADAS_DA_IA_POR_MINUTO = 12
EMERGENCIA_INTERVALO_SEGUNDOS = 60 * 60
# Teto de números acompanhados, para muitos números não derrubarem o serviço.
NUMEROS_MAXIMOS = 2000

_MINUTO = 60.0
_DIA = 24 * 60 * 60.0


# --- Números permitidos fora da prod ------------------------------------------


def _so_digitos(celular: str) -> str:
    return re.sub(r"\D", "", celular)


def numero_permitido(celular: str) -> bool:
    """Na prod (WHATSAPP_BOT_ENVIAR verdadeiro) todos passam. Fora dela, só os da lista."""
    if settings.whatsapp_bot_enviar:
        return True
    permitidos = {
        _so_digitos(numero)
        for numero in settings.whatsapp_numeros_permitidos.split(",")
        if _so_digitos(numero)
    }
    return _so_digitos(celular) in permitidos


# --- Tamanho -------------------------------------------------------------------


def cortar_mensagens(mensagens: list[str]) -> list[str]:
    """Cada mensagem vale só até TAMANHO_MAXIMO caracteres, para a IA e para o banco."""
    return [mensagem[:TAMANHO_MAXIMO] for mensagem in mensagens]


# --- Limites por número ----------------------------------------------------------


@dataclass
class _Numero:
    # Guarda no máximo POR_DIA + 1 horários: a conta do limite dá o mesmo resultado.
    mensagens: deque[float] = field(default_factory=lambda: deque(maxlen=POR_DIA + 1))
    avisado: bool = False
    ultima_emergencia: float | None = None
    ultimo_texto_fixo: float | None = None
    ultimo_sem_cadastro: float | None = None
    ultima_orientacao_sem_cadastro: float | None = None
    ultima_consulta_de_emergencia: float | None = None
    ultima: float = 0.0


def _devolver(momentos: deque[float], agora: float, quantidade: int) -> None:
    for _ in range(max(0, quantidade)):
        try:
            momentos.remove(agora)
        except ValueError:
            return


def _contar_janela(momentos: deque[float], agora: float, janela: float) -> int:
    while momentos and agora - momentos[0] > janela:
        momentos.popleft()
    return len(momentos)


class Limites:
    """Contagens por número e do bot inteiro, em memória."""

    def __init__(self) -> None:
        self._numeros: dict[str, _Numero] = {}
        self._respostas_minuto: deque[float] = deque()
        self._respostas_dia: deque[float] = deque()
        self._chamadas_da_ia: deque[float] = deque()

    def _numero(self, celular: str, agora: float) -> _Numero:
        numero = self._numeros.get(celular)
        if numero is None:
            if len(self._numeros) >= NUMEROS_MAXIMOS:
                self._limpar(agora)
            if len(self._numeros) >= NUMEROS_MAXIMOS:
                # Cheio: sai o número parado há mais tempo.
                del self._numeros[min(self._numeros, key=lambda c: self._numeros[c].ultima)]
            numero = self._numeros[celular] = _Numero()
        numero.ultima = agora
        return numero

    def _limpar(self, agora: float) -> None:
        for celular in [c for c, n in self._numeros.items() if agora - n.ultima > _DIA]:
            del self._numeros[celular]

    # Mensagens por número ----------------------------------------------------------

    def contar(self, celular: str, quantidade: int, agora: float) -> str:
        """Conta as mensagens e diz o que fazer: "ok", "avisar" (a primeira vez acima do
        limite) ou "calar" (as seguintes, até o limite liberar).
        """
        numero = self._numero(celular, agora)
        while numero.mensagens and agora - numero.mensagens[0] > _DIA:
            numero.mensagens.popleft()
        numero.mensagens.extend([agora] * min(quantidade, POR_DIA + 1))
        no_minuto = sum(1 for momento in numero.mensagens if agora - momento <= _MINUTO)
        if no_minuto <= POR_MINUTO and len(numero.mensagens) <= POR_DIA:
            numero.avisado = False
            return "ok"
        if numero.avisado:
            return "calar"
        numero.avisado = True
        return "avisar"

    # Texto fixo: 1 a cada 10 minutos por número --------------------------------------

    def pode_texto_fixo(self, celular: str, agora: float) -> bool:
        numero = self._numeros.get(celular)
        return (
            numero is None
            or numero.ultimo_texto_fixo is None
            or agora - numero.ultimo_texto_fixo >= TEXTO_FIXO_INTERVALO_SEGUNDOS
        )

    def marcar_texto_fixo(self, celular: str, agora: float) -> None:
        self._numero(celular, agora).ultimo_texto_fixo = agora

    # Número sem cadastro: 1 texto fixo por hora e 1 orientação de emergência por hora ----

    def pode_texto_sem_cadastro(self, celular: str, agora: float, *, emergencia: bool) -> bool:
        numero = self._numeros.get(celular)
        if numero is None:
            return True
        ultimo = numero.ultima_orientacao_sem_cadastro if emergencia else numero.ultimo_sem_cadastro
        return ultimo is None or agora - ultimo >= SEM_CADASTRO_INTERVALO_SEGUNDOS

    def marcar_texto_sem_cadastro(self, celular: str, agora: float, *, emergencia: bool) -> None:
        numero = self._numero(celular, agora)
        if emergencia:
            numero.ultima_orientacao_sem_cadastro = agora
        else:
            numero.ultimo_sem_cadastro = agora

    # Consulta ao banco por emergência acima dos limites: 1 a cada 10 minutos por número ----

    def consultar_emergencia(self, celular: str, agora: float) -> bool:
        """Acima do limite ou com o teto geral atingido, "fogo" a cada 5 s não vira uma
        consulta ao banco a cada lote. Confere e marca de uma vez.
        """
        numero = self._numero(celular, agora)
        ultima = numero.ultima_consulta_de_emergencia
        if ultima is not None and agora - ultima < TEXTO_FIXO_INTERVALO_SEGUNDOS:
            return False
        numero.ultima_consulta_de_emergencia = agora
        return True

    # Teto geral de respostas do bot ---------------------------------------------------

    def reservar_resposta(self, agora: float) -> bool:
        """Reserva a vaga antes de responder, sem await no meio: uma rajada de lotes ao
        mesmo tempo não passa do teto. Devolva com devolver_resposta se não houver resposta.
        """
        if (
            _contar_janela(self._respostas_minuto, agora, _MINUTO) >= RESPOSTAS_POR_MINUTO
            or _contar_janela(self._respostas_dia, agora, _DIA) >= RESPOSTAS_POR_DIA
        ):
            return False
        self._respostas_minuto.append(agora)
        self._respostas_dia.append(agora)
        return True

    def devolver_resposta(self, agora: float) -> None:
        _devolver(self._respostas_minuto, agora, 1)
        _devolver(self._respostas_dia, agora, 1)

    # Teto de chamadas da Gemini --------------------------------------------------------

    def reservar_chamadas_da_ia(self, agora: float, quantidade: int) -> bool:
        """Reserva as chamadas que a resposta pode usar, antes de chamar a Gemini."""
        usadas = _contar_janela(self._chamadas_da_ia, agora, _MINUTO)
        if usadas + quantidade > CHAMADAS_DA_IA_POR_MINUTO:
            return False
        self._chamadas_da_ia.extend([agora] * quantidade)
        return True

    def devolver_chamadas_da_ia(self, agora: float, quantidade: int) -> None:
        """Devolve as chamadas reservadas que a resposta não usou."""
        _devolver(self._chamadas_da_ia, agora, quantidade)

    def contar_chamadas_da_ia(self, agora: float, quantidade: int) -> None:
        self._chamadas_da_ia.extend([agora] * max(1, quantidade))

    # 1 emergência por hora --------------------------------------------------------------

    def reservar_emergencia(self, celular: str, agora: float) -> bool:
        """Reserva a emergência da hora no momento da decisão. False se já houve uma.

        Duas respostas ao mesmo tempo do mesmo número não registram duas emergências.
        """
        numero = self._numero(celular, agora)
        if (
            numero.ultima_emergencia is not None
            and agora - numero.ultima_emergencia < EMERGENCIA_INTERVALO_SEGUNDOS
        ):
            return False
        numero.ultima_emergencia = agora
        return True

    def liberar_emergencia(self, celular: str) -> None:
        """A emergência reservada não foi gravada: a próxima pode ser registrada."""
        numero = self._numeros.get(celular)
        if numero is not None:
            numero.ultima_emergencia = None

    def esquecer(self) -> None:
        """Para os testes."""
        self.__init__()


limites = Limites()


# --- Filtro: links de fora, prioridade, urgência e prazo (regras 10 e 11) ------------

_LINK = re.compile(r"(?:https?://|www\.)[^\s<>()]+", re.IGNORECASE)
# Domínio sem http nem www, que o WhatsApp também transforma em link (ex.: bit.ly/abc).
_DOMINIO = re.compile(
    # Não começa no meio de uma palavra, de um e-mail ou de um caminho.
    r"(?<![0-9A-Za-zÀ-ÿ.@/-])"
    # O ponto só faz parte do domínio se vier outro pedaço depois: "evil.com." termina em
    # "com". Possessivo, sem retrocesso, para não ficar lento.
    r"(?:[a-z0-9-]+\.(?=[a-z0-9-]))++"
    r"(?:(?:com|net|org|app|info|xyz|link|site|online|shop|top|click|vip|biz|dev|store|pro"
    r"|live|page|fun|space|website|life|world|digital|one|cloud|tech|zip|mov|bio|lat|icu)"
    # Terminação de 2 letras só em minúsculas: "Combinado.Me avise" é texto, não link.
    r"|(?-i:br|io|ly|me|co|gl|tk|ml|cc|us|tv|to|sh|gg|ai|ru|cn|pt|es|ar))"
    r"(?![0-9A-Za-zÀ-ÿ-])"
    r"(?:/[^\s<>()]*)?",
    re.IGNORECASE,
)
_FRASE = re.compile(r"[^.!?\n]+[.!?]*")
_URGENCIA = re.compile(r"\burg[eê]n", re.IGNORECASE)
_PRIORIDADE_OU_PRAZO = re.compile(
    r"\bprioridade|\bpriorit[aá]ri|\bprazo|\bser[aá] resolvid|\bvai ser resolvid"
    r"|\bresolv\w*\s+(?:at[eé]|hoje|amanh[aã]|logo|em\s+\d)"
    r"|\bat[eé] (?:amanh[aã]|hoje|o fim do dia|a noite|segunda|ter[cç]a|quarta|quinta|sexta"
    r"|s[aá]bado|domingo)"
    r"|\bem (?:\d+|um|uma|dois|duas|tr[eê]s|poucos|poucas|algumas|alguns) "
    r"(?:minutos?|horas?|dias?|semanas?)\b"
    r"|\bhoje mesmo\b|\bainda hoje\b|\blogo logo\b|\brapidinho\b",
    re.IGNORECASE,
)


def _link_do_app(link: str) -> bool:
    """Mesmo esquema e mesmo endereço do APP_URL, e o caminho dentro dele. APP_URL vazio:
    nenhum link é do app.
    """
    base = settings.app_url.strip().rstrip("/")
    if not base:
        return False
    try:
        app = urlsplit(base)
        achado = urlsplit(link.rstrip(".,;:!?"))
    except ValueError:
        return False  # link malformado (ex.: "https://[abc") é tratado como de fora
    if (achado.scheme.lower(), achado.netloc.lower()) != (app.scheme.lower(), app.netloc.lower()):
        return False
    return achado.path == app.path or achado.path.startswith(app.path + "/")


def tirar_links_de_fora(texto: str) -> str:
    texto = _LINK.sub(
        lambda achado: achado.group(0) if _link_do_app(achado.group(0)) else "", texto
    )
    # O que sobrou sem http é domínio de fora: os links do app têm sempre o http.
    partes = re.split(r"(https?://[^\s<>()]+)", texto)
    return "".join(
        parte if parte.lower().startswith(("http://", "https://")) else _DOMINIO.sub("", parte)
        for parte in partes
    )


def tirar_prioridade_e_prazo(texto: str) -> str:
    """Tira a frase inteira que fala de prioridade, urgência ou prazo. A frase com o 193 fica:
    é a orientação de emergência (regra 15). Numa resposta de emergência (com o 193), "com
    urgência" não tira a frase, para não apagar parte da orientação ("saia com urgência").
    """
    emergencia = "193" in texto
    linhas = []
    for linha in texto.split("\n"):
        frases = _FRASE.findall(linha)
        mantidas = [frase for frase in frases if not _deve_sair(frase, emergencia)]
        if frases and not mantidas:
            continue  # a linha inteira saiu
        linhas.append("".join(mantidas).strip() if len(mantidas) < len(frases) else linha)
    return "\n".join(linhas)


def _deve_sair(frase: str, emergencia: bool) -> bool:
    if "193" in frase:
        return False
    if _PRIORIDADE_OU_PRAZO.search(frase):
        return True
    return not emergencia and bool(_URGENCIA.search(frase))
