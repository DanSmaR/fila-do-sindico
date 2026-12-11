from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração lida de variáveis de ambiente ou de ai-service/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # URL do Supabase. Fora do Docker: http://127.0.0.1:54321.
    # Dentro do docker compose: http://host.docker.internal:54321 (o compose já define).
    supabase_url: str = "http://127.0.0.1:54321"
    # Chave secreta do Supabase (sb_secret_..., em Project Settings → API Keys). Ela entra no
    # banco com o papel service_role, o único que pode chamar gravar_classificacao. A chave
    # antiga em formato JWT (service_role) também funciona. Fica só aqui no servidor, nunca no
    # front (regra 1 do AGENTS.md).
    supabase_secret_key: str = ""
    # Segredo do gatilho do banco que chama o POST /webhook (o mesmo valor do Vault do
    # Supabase). Vazio, o webhook recusa toda chamada.
    webhook_secret: str = ""
    # Chave da API da Gemini (aistudio.google.com). Vazia, o classificar() nem chama o
    # Decision 1 e usa só as regras provisórias (origem "regra").
    llm_api_key: str = ""
    # Modelo do System 1 (Decisions API, v1beta) e o tempo limite da chamada.
    llm_modelo_decisao: str = "gemini-decision-1"
    llm_timeout_segundos: float = 3.0
    # Modelo do System 2 (a frase da justificativa) e o tempo limite da execução inteira,
    # contando a nova tentativa quando a resposta vem inválida. O 2.5 Flash não aceita mais contas
    # novas (404), e os Flash 3.x sem "lite" passaram de 8 s nos testes de 26/11 (SQUAD1-93).
    llm_modelo_justificativa: str = "gemini-3.5-flash-lite"
    llm_timeout_justificativa_segundos: float = 8.0
    # Modelo do embedding dos casos parecidos (SQUAD1-116). O tamanho do vetor (768) é fixo no
    # código porque precisa ser igual ao da coluna da SQUAD1-108.
    llm_modelo_embedding: str = "gemini-embedding-001"
    llm_timeout_embedding_segundos: float = 10.0
    # Segredo compartilhado do webhook da Evolution API (SQUAD1-102 / SQUAD1-107). Valida o
    # cabeçalho X-Webhook-Secret em POST /whatsapp; vazio, a rota recusa toda chamada.
    evolution_webhook_secret: str = ""
    # Ritmo do bot (SQUAD1-143): quantos segundos esperar depois da última mensagem antes de
    # responder, e se a resposta sai de verdade. Falso em local e stage, como o alerta: a
    # resposta fica só no log.
    whatsapp_espera_segundos: float = 4.0
    whatsapp_bot_enviar: bool = False
    # Agente do bot (SQUAD1-141): o modelo da Gemini que conversa com o morador e o tempo limite
    # de uma resposta inteira, contando as ferramentas. Passou disso, o bot manda o aviso de falha.
    # Resumo da ocorrência (SQUAD1-169): chamada separada da do título.
    llm_modelo_resumo: str = "gemini-3.5-flash-lite"
    llm_timeout_resumo_segundos: float = 20.0
    llm_modelo_bot: str = "gemini-3.5-flash-lite"
    llm_timeout_bot_segundos: float = 30.0
    # Rota de simulação do bot (SQUAD1-144): responde sem mandar pelo WhatsApp, para testar as
    # conversas. Falsa por padrão: a rota responde 404. Ligar só no local, numa stack de teste;
    # nunca na stage nem na prod.
    bot_simulacao: bool = False
    # Travas do bot (SQUAD1-148). Botão de desligar: falso, o bot não chama a Gemini nem o banco
    # e responde com um texto fixo (orientação de emergência e link do app). Números permitidos
    # fora da prod (WHATSAPP_BOT_ENVIAR falso), separados por vírgula; vazio, ninguém fala com o
    # bot. Os números ficam só no .env e no Render, nunca no repositório.
    whatsapp_bot_ligado: bool = True
    whatsapp_numeros_permitidos: str = ""

    # Alerta de urgente pelo WhatsApp (SQUAD1-115). Falso em local e stage: o alerta só fica
    # registrado como simulado. Só o Render da prod liga, para o chip mandar pouco.
    alerta_enviar: bool = False
    # Evolution API (SQUAD1-107 e SQUAD1-146): endereço público (sem barra no fim), a chave da
    # instância e o nome da instância. Ficam só nas variáveis do Render, nunca no código.
    evolution_url: str = ""
    evolution_api_key: str = ""
    evolution_instancia: str = ""
    # Endereço do front, para o link da ocorrência no alerta (sem barra no fim).
    app_url: str = "http://localhost:5173"


settings = Settings()
