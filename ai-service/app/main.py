import logging

from fastapi import Depends, FastAPI

from app.alerta import router as alerta_router
from app.aviso_morador import router as aviso_morador_router
from app.classifier import classificar
from app.pendentes import router as pendentes_router
from app.schemas import Classificacao, OcorrenciaEntrada
from app.simulacao import router as simulacao_router
from app.webhook import conferir_segredo
from app.webhook import router as webhook_router
from app.whatsapp import router as whatsapp_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")

app = FastAPI(title="Fila do Síndico — Serviço de IA", version="0.1.0")
app.include_router(webhook_router)
app.include_router(whatsapp_router)
app.include_router(pendentes_router)
app.include_router(alerta_router)
app.include_router(aviso_morador_router)
app.include_router(simulacao_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Mesmo segredo do webhook (SQUAD1-125): sem ele, qualquer pessoa gastaria a cota da Gemini.
# Nenhuma parte do sistema chama esta rota; ela serve para testar à mão.
@app.post(
    "/classificar",
    response_model=Classificacao,
    dependencies=[Depends(conferir_segredo)],
)
def classificar_ocorrencia(ocorrencia: OcorrenciaEntrada) -> Classificacao:
    return classificar(ocorrencia).classificacao
