"""Configuração do Exyo individual.

Decisões que este arquivo materializa, todas registradas em docs/perguntas.md:

- P4  usuário próprio, `contas.Psicologo`, login por e-mail
- P8  Neon com pooling: sem conexão persistente, sem cursor no servidor
- P9  estáticos por WhiteNoise
- P22 tudo em UTC no banco, São Paulo na apresentação
"""

import os
import sys
import tempfile
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


def _booleano(nome: str, padrao: str = 'False') -> bool:
    return os.getenv(nome, padrao).strip().lower() in ('1', 'true', 'sim')


DEBUG = _booleano('DEBUG')

# Precisa vir antes de tudo que a consulta — a validação do endpoint do Neon
# (abaixo) e a escolha do storage de estáticos. O runner do Django força
# DEBUG=False, então checar DEBUG sozinho não distingue "produção" de "teste".
RODANDO_TESTES = 'test' in sys.argv

# Em produção a chave é obrigatória; em desenvolvimento cai numa chave local
# para não travar quem acabou de clonar o repositório.
SECRET_KEY = os.getenv('SECRET_KEY') or (
    'chave-insegura-apenas-para-desenvolvimento' if DEBUG
    else os.environ['SECRET_KEY']
)

ALLOWED_HOSTS = [
    h.strip() for h in os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if h.strip()
]

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',  # habilita o lookup __unaccent

    # Ordem de dependência:
    # auditoria ← contas ← pacientes ← prontuario ← agenda ← financeiro ← lembretes ← painel
    'core',
    'auditoria',
    'contas',
    'assinaturas',
    'pacientes',
    'prontuario',
    'agenda',
    'financeiro',
    'documentos',
    'lembretes',
    'painel',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Depois da autenticação: o papel do banco deriva de quem está logado.
    'core.middleware.PapelDoBancoMiddleware',
    # Depois do papel do banco: lê a assinatura sob o papel da aplicação.
    # Antes do quiz: escolher entre testar e assinar vem primeiro.
    'assinaturas.middleware.AssinaturaMiddleware',
    # Conta com o quiz de cadastro pela metade volta a ele antes de qualquer tela.
    'contas.middleware.CadastroCompletoMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.contexto.navegacao',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# ── Banco ───────────────────────────────────────────────────────────────────
# P8: o Neon derruba conexão ociosa. Com pooling em modo transação,
# `CONN_MAX_AGE = 0` evita reaproveitar conexão morta e
# `DISABLE_SERVER_SIDE_CURSORS` é obrigatório — cursor nomeado não sobrevive à
# troca de conexão que o PgBouncer faz entre transações.
#
# Dois papéis, de propósito (ver `core/rls.py`). A aplicação web conecta com a
# `DATABASE_URL`, que aponta para `exyo_web` — sem permissão em tabela de
# domínio e incapaz de ignorar o isolamento por linha. Migrações, a suíte e os
# comandos agendados são operação: usam o papel dono, da `DATABASE_URL_MIGRACAO`.
SERVINDO_WEB = not (Path(sys.argv[0]).name == 'manage.py' and sys.argv[1:2] != ['runserver'])

DATABASES = {
    'default': dj_database_url.parse(
        (not SERVINDO_WEB and os.getenv('DATABASE_URL_MIGRACAO'))
        or os.getenv('DATABASE_URL', 'postgres://postgres@localhost:5432/exyo_dev'),
        # Sem conexão persistente: o Neon derruba conexão ociosa, e reaproveitar
        # uma conexão morta produz falha intermitente que só aparece em produção.
        conn_max_age=0,
        conn_health_checks=True,
    )
}
# Obrigatório com PgBouncer em modo transação: cursor nomeado não sobrevive à
# troca de conexão que o pooler faz entre transações.
DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True

if not DEBUG and not RODANDO_TESTES:
    url = DATABASES['default'].get('HOST', '')
    if url and 'neon.tech' in url and '-pooler' not in url:
        import warnings
        warnings.warn(
            'DATABASE_URL aponta para o Neon sem o endpoint "-pooler". '
            'Sem pooling, o app esgota conexões sob carga.',
            RuntimeWarning,
        )

AUTH_USER_MODEL = 'contas.Psicologo'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'painel'
LOGOUT_REDIRECT_URL = 'login'

# ── Localização ─────────────────────────────────────────────────────────────
LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True

# ── Estáticos ───────────────────────────────────────────────────────────────
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# O manifesto do WhiteNoise dá cache busting em produção, mas exige que
# `collectstatic` tenha rodado — qualquer arquivo ausente vira erro. Em
# desenvolvimento e nos testes isso só atrapalha.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if DEBUG or RODANDO_TESTES
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}

MEDIA_URL = 'media/'
# Em teste vai para um diretório descartável: os testes de emissão salvam XML e
# PDF de verdade, e sem isto eles iam acumulando em `media/fiscal/` a cada
# execução da suíte.
MEDIA_ROOT = (
    Path(tempfile.gettempdir()) / 'exyo-media-teste' if RODANDO_TESTES
    else BASE_DIR / 'media'
)

# ── E-mail ──────────────────────────────────────────────────────────────────
# Em desenvolvimento o e-mail vai para o terminal: nada de configurar SMTP para
# testar a recuperação de senha.
if DEBUG or RODANDO_TESTES:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = os.getenv('EMAIL_HOST', '')
    EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
    EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
    EMAIL_USE_TLS = True

DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'nao-responda@allos.com.br')
CONTATO_EMAIL = os.getenv('CONTATO_EMAIL', '')

# ── Google Agenda (P31, P32) ────────────────────────────────────────────────
# Nós somos donos do calendário: uma conta Workspace nossa cria um calendário
# por psicólogo e compartilha com ele. Ele não nos autoriza nada, então não há
# escopo sensível nem verificação de app.
#
# Desligado por padrão, e sempre desligado em teste: esquecer de configurar não
# pode fazer a suíte escrever na conta de produção.
GOOGLE_AGENDA_ATIVO = _booleano('GOOGLE_AGENDA_ATIVO') and not RODANDO_TESTES
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET', '')
GOOGLE_REFRESH_TOKEN = os.getenv('GOOGLE_REFRESH_TOKEN', '')
GOOGLE_AGENDA_NOME = os.getenv('GOOGLE_AGENDA_NOME', 'Exyo')

# ── Emissão fiscal (P24, P26) ───────────────────────────────────────────────
# NFE.io na largada; Focus NFe acima de ~2.000 notas/mês. O critério é CNPJ
# ilimitado — cobrar por CNPJ inviabiliza o SaaS (F1).
#
# Desligado por padrão e sempre desligado em teste: nota fiscal emitida por
# engano em nome de um psicólogo é problema fiscal dele.
FISCAL_ATIVO = _booleano('FISCAL_ATIVO') and not RODANDO_TESTES
FISCAL_TOKEN = os.getenv('FISCAL_TOKEN', '')
FISCAL_AMBIENTE = os.getenv('FISCAL_AMBIENTE', 'homologacao')

# ── Prontuário por áudio: OpenAI (P41, P42) ─────────────────────────────────
# A chave vem SÓ do ambiente — nunca por profissional. Sem chave, o recurso cai
# no cliente falso (modo demonstrativo), e a suíte nunca fala com a OpenAI.
# Transcrição pela API da OpenAI (PRO-01 b): o áudio é descartado após transcrever.
# Modelo da síntese, trocável pelo .env (F-v). Default num modelo que existe de
# fato na conta: o `gpt-5.6-high-luna` do protótipo do Exyo não existe na OpenAI
# (404 model_not_found). Troque OPENAI_MODEL se a conta tiver outro.
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', '')
OPENAI_MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o')
# gpt-4o-transcribe: muito mais preciso e menos alucinador que o whisper-1,
# sobretudo em áudio curto. Trocável pelo .env.
OPENAI_MODELO_TRANSCRICAO = os.getenv('OPENAI_MODELO_TRANSCRICAO', 'gpt-4o-transcribe')
OPENAI_BASE_URL = os.getenv('OPENAI_BASE_URL', '')
OPENAI_ATIVO = bool(OPENAI_API_KEY) and not RODANDO_TESTES
# Teto mensal de sínteses por conta. A chave é uma só e quem paga é quem
# hospeda: sem teto, um laço acidental vira fatura no fim do mês. 0 = sem limite.
IA_SINTESES_POR_MES = int(os.getenv('IA_SINTESES_POR_MES', '40'))

# Limite do áudio recebido por pergunta, validado no servidor (PRO-03).
PRONTUARIO_AUDIO_MAX_BYTES = int(os.getenv('PRONTUARIO_AUDIO_MAX_BYTES', str(25 * 1024 * 1024)))

# ── Lembretes por WhatsApp: Meta Cloud API ──────────────────────────────────
# Desligado por padrão e sempre desligado em teste: o número e as credenciais
# são os mesmos de um sistema em produção, e mensagem enviada por engano chega
# ao celular de um paciente de verdade. Desligado, `lembretes.meta` roda em
# modo simulado: anota o que enviaria e não abre conexão nenhuma.
WHATSAPP_ATIVO = _booleano('WHATSAPP_ATIVO') and not RODANDO_TESTES
WHATSAPP_TOKEN = os.getenv('WHATSAPP_TOKEN', '')
WHATSAPP_PHONE_NUMBER_ID = os.getenv('WHATSAPP_PHONE_NUMBER_ID', '')
WHATSAPP_WABA_ID = os.getenv('WHATSAPP_WABA_ID', '')
WHATSAPP_API_VERSION = os.getenv('WHATSAPP_API_VERSION', 'v26.0')
# Valida a assinatura do que a Meta manda ao webhook. Vazio: o webhook recusa tudo.
WHATSAPP_APP_SECRET = os.getenv('WHATSAPP_APP_SECRET', '')
WHATSAPP_WEBHOOK_VERIFY_TOKEN = os.getenv('WHATSAPP_WEBHOOK_VERIFY_TOKEN', '')
# O cron externo chama `/lembretes/disparar/` com este segredo no cabeçalho
# `X-Cron-Segredo`. Vazio: a rota recusa tudo.
WHATSAPP_CRON_SEGREDO = os.getenv('WHATSAPP_CRON_SEGREDO', '')
WHATSAPP_SIMULADO = not (WHATSAPP_ATIVO and WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID)
# ── Assinatura ──────────────────────────────────────────────────────────────
# A cobrança é do Asaas. Sem chave, não há cobrança; o pagamento simulado só
# existe com DEBUG e sem chave — não há `.env` que ligue em produção um botão
# que ativa a assinatura sem cobrar. O preço não mora aqui: é a tabela
# `preco_da_assinatura`, editada pelo `/admin/`.
ASAAS_API_KEY = os.getenv('ASAAS_API_KEY', '')
ASAAS_URL = os.getenv('ASAAS_URL', 'https://api-sandbox.asaas.com/v3')
# O Asaas manda este token no cabeçalho `asaas-access-token` de cada aviso.
# Vazio: o webhook recusa tudo.
ASAAS_WEBHOOK_TOKEN = os.getenv('ASAAS_WEBHOOK_TOKEN', '')
ASSINATURA_SIMULADA = DEBUG and not ASAAS_API_KEY
# Rodada aberta de testes: ligado, o sistema não exige assinatura nem tranca no
# fim dos 7 dias. Nasce desligado; ligá-lo é ação explícita no ambiente.
ACESSO_LIBERADO = _booleano('ACESSO_LIBERADO')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── Segurança em produção ───────────────────────────────────────────────────
# `RODANDO_TESTES` entra na condição pelo mesmo motivo do storage e do e-mail
# acima: o CI roda a suíte com DEBUG=False, e com `SECURE_SSL_REDIRECT` ligado
# o cliente de teste recebe 301 em toda rota — o que reprova a suíte inteira
# por um motivo que não existe em produção. Redirecionar para HTTPS dentro do
# `test client` não protege nada.
if not DEBUG and not RODANDO_TESTES:
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Só faz sentido junto com os dois acima: declara que o domínio pode entrar
    # na lista de pré-carregamento dos navegadores. Sem ele o `check --deploy`
    # emite W021, e o CI roda com `--fail-level WARNING`.
    SECURE_HSTS_PRELOAD = True
