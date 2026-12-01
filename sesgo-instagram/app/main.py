import hashlib
import importlib.util
import os
import secrets
import shutil
import socket
import unicodedata
from pathlib import Path
from uuid import uuid4

import pandas as pd
import requests
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title='SES-GO | Inteligência em Mídias Sociais', layout='wide')
engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)

PLATFORMS = ['Instagram', 'Facebook', 'X']
DEFAULT_PLATFORM_URLS = {
    'Instagram': 'https://www.instagram.com/saudegoias/',
    'Facebook': 'https://www.facebook.com/saudegoias',
    'X': 'https://x.com/saudegoias',
}

TOPIC_RECOMMENDATIONS = {
    'regulacao': (
        'Complexo Regulador Estadual',
        'Ampliar transparência ativa sobre critérios de fila e previsão de leitos/encaminhamentos nos canais digitais e reforçar mutirões regionais de regulação.',
    ),
    'medicamentos': (
        'Assistência Farmacêutica / CEMAC',
        'Publicar boletins semanais de estoque e fluxo de retirada de medicamentos de alto custo, orientando documentação prévia para reduzir viagens perdidas.',
    ),
    'atendimento': (
        'Superintendência de Gestão Hospitalar e Ouvidoria',
        'Reforçar protocolos de acolhimento e classificação de risco nas recepções hospitalares e acionar a Ouvidoria nas unidades com maior volume de relatos.',
    ),
    'exames': (
        'Central de Agendamento e Apoio Diagnóstico',
        'Descentralizar cotas de exames laboratoriais e de imagem e divulgar passo a passo digital para consulta de resultados e reagendamentos.',
    ),
    'vacinacao': (
        'Superintendência de Vigilância em Saúde',
        'Intensificar cards informativos no Instagram, Facebook e X com calendário vacinal, faixa etária e endereços atualizados dos postos de vacinação.',
    ),
    'infraestrutura': (
        'Engenharia Clínica e Infraestrutura',
        'Priorizar manutenção preventiva de climatização, salas de espera e equipamentos críticos nas unidades citadas recorrentemente.',
    ),
    'outros': (
        'Gerência de Comunicação e Ouvidoria SUS',
        'Revisar manualmente os relatos gerais para identificar novas demandas emergentes e direcionar respostas institucionais padronizadas.',
    ),
}

MODEL_ID = 'cardiffnlp/twitter-xlm-roberta-base-sentiment'
MODEL_PATH = Path(os.getenv('SENTIMENT_MODEL_PATH', '/models/sentiment'))
HDFS_URL = os.getenv('HDFS_URL', 'http://namenode:9870').rstrip('/')
HIVE_HOST = os.getenv('HIVE_HOST', 'hive')
HIVE_PORT = int(os.getenv('HIVE_PORT', '10000'))


@st.cache_resource(show_spinner=False)
def ensure_schema():
    """Garante compatibilidade automática do schema mesmo em volumes PostgreSQL antigos."""
    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS social_accounts (
            id SERIAL PRIMARY KEY,
            platform TEXT NOT NULL CHECK (platform IN ('Instagram', 'Facebook', 'X')),
            profile_handle TEXT NOT NULL,
            profile_url TEXT NOT NULL DEFAULT '',
            admin_username TEXT NOT NULL DEFAULT '',
            admin_password_hash TEXT NOT NULL DEFAULT '',
            admin_password_masked TEXT NOT NULL DEFAULT 'Restrito à Gerência de Comunicação (Modo Sintético)',
            access_scope TEXT NOT NULL DEFAULT 'Gerência de Comunicação — SES-GO',
            connection_status TEXT NOT NULL DEFAULT 'homologacao_sintetica',
            active BOOLEAN NOT NULL DEFAULT TRUE,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (platform, profile_handle)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS terms (
            id SERIAL PRIMARY KEY,
            term TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL CHECK (kind IN ('hashtag', 'expressao')),
            active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS comments (
            id TEXT PRIMARY KEY,
            external_id TEXT NOT NULL DEFAULT '',
            platform TEXT NOT NULL DEFAULT 'Instagram',
            post_url TEXT,
            published_at TIMESTAMP,
            content TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'synthetic',
            imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS analysis (
            comment_id TEXT PRIMARY KEY REFERENCES comments(id) ON DELETE CASCADE,
            sentiment TEXT NOT NULL,
            topic TEXT NOT NULL,
            matched_terms TEXT NOT NULL DEFAULT '',
            method TEXT NOT NULL DEFAULT 'regras',
            confidence REAL,
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "ALTER TABLE comments ADD COLUMN IF NOT EXISTS external_id TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE comments ADD COLUMN IF NOT EXISTS platform TEXT NOT NULL DEFAULT 'Instagram'",
        "ALTER TABLE analysis ADD COLUMN IF NOT EXISTS method TEXT NOT NULL DEFAULT 'regras'",
        "ALTER TABLE analysis ADD COLUMN IF NOT EXISTS confidence REAL",
        """
        INSERT INTO terms(term, kind) VALUES
            ('#saudegoias', 'hashtag'),
            ('#SUS', 'hashtag'),
            ('falta de medicamentos', 'expressao'),
            ('demora no atendimento', 'expressao'),
            ('fila de vagas', 'expressao'),
            ('campanha de vacinas', 'expressao')
        ON CONFLICT DO NOTHING
        """,
        """
        INSERT INTO social_accounts(platform, profile_handle, profile_url, admin_username, admin_password_masked, access_scope, connection_status, active) VALUES
            ('Instagram', '@saudegoias', 'https://www.instagram.com/saudegoias/', 'comunicacao.ig@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE),
            ('Facebook', '/saudegoias', 'https://www.facebook.com/saudegoias', 'comunicacao.fb@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE),
            ('X', '@saudegoias', 'https://x.com/saudegoias', 'comunicacao.x@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE)
        ON CONFLICT DO NOTHING
        """,
    ]
    with engine.begin() as con:
        for stmt in ddl_statements:
            con.execute(text(stmt))
    return True


ensure_schema()


def norm(value):
    value = unicodedata.normalize('NFKD', str(value).lower())
    return ''.join(char for char in value if not unicodedata.combining(char))


def classify(value):
    t = norm(value)
    t_sentiment = t.replace('salas de espera', 'salas_infra').replace('sala de espera', 'sala_infra')

    negatives = [
        'demora', 'falta', 'ruim', 'pessim', 'reclam', 'esperando', 'espera',
        'atraso', 'sem medic', 'nao atende', 'nao resolv', 'problema',
        'descaso', 'caos', 'superlot', 'precari',
    ]
    positives = [
        'obrigad', 'parabens', 'excelente', 'otimo', 'bom atendimento',
        'atencios', 'agradec', 'eficiente', 'gostei', 'elogio', 'organizado',
    ]
    neg = sum(x in t_sentiment for x in negatives)
    pos = sum(x in t_sentiment for x in positives)
    sentiment = 'negativo' if neg > pos else 'positivo' if pos > neg else 'neutro'

    topics = {
        'vacinacao': ['vacin', 'imuniz', 'calendario vacinal', 'gotinha', 'dose'],
        'medicamentos': ['medicamento', 'remedio', 'farmacia', 'insumo', 'alto custo'],
        'regulacao': ['regulac', 'vaga', 'leito', 'encaminhamento', 'uti', 'internac'],
        'exames': ['exame', 'laboratori', 'agendamento', 'resultado de exames', 'raio-x', 'tomografia'],
        'infraestrutura': ['estrutura', 'equipamento', 'obra', 'reforma', 'sala de espera', 'salas de espera', 'instalac'],
        'atendimento': ['atendimento', 'consulta medic', 'medico', 'medica', 'enfermag', 'enfermeir', 'acolhimento', 'hospital', 'upa'],
    }
    topic = next((key for key, words in topics.items() if any(w in t for w in words)), 'outros')
    return sentiment, topic


def hash_secret(secret_value):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', secret_value.encode('utf-8'), salt.encode('utf-8'), 120000).hex()
    return f'pbkdf2_sha256${salt}${digest}'


def infer_platform(raw_platform, post_url=''):
    val = str(raw_platform or '').strip().lower()
    if val in ('x', 'twitter', 'x (twitter)'):
        return 'X'
    if val in ('facebook', 'fb'):
        return 'Facebook'
    if val in ('instagram', 'ig', 'insta'):
        return 'Instagram'
    u = str(post_url or '').lower()
    if 'facebook.com' in u or '/facebook/' in u:
        return 'Facebook'
    if 'x.com' in u or 'twitter.com' in u or '/x/' in u:
        return 'X'
    return 'Instagram'


def load_synthetic_module():
    candidates = [
        Path('/workspace/scripts/gerar_dados.py'),
        Path(__file__).resolve().parent.parent / 'scripts' / 'gerar_dados.py',
    ]
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location('gerar_dados', str(path))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def modelo_local_disponivel():
    return (
        (MODEL_PATH / 'config.json').is_file()
        and (MODEL_PATH / 'tokenizer_config.json').is_file()
        and (
            (MODEL_PATH / 'model.safetensors').is_file()
            or (MODEL_PATH / 'pytorch_model.bin').is_file()
        )
    )


@st.cache_resource(show_spinner=False)
def get_nlp_model():
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline

    def carregar_local():
        tokenizer = AutoTokenizer.from_pretrained(str(MODEL_PATH), use_fast=False, local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(str(MODEL_PATH), local_files_only=True)
        return pipeline('text-classification', model=model, tokenizer=tokenizer, device=-1)

    if modelo_local_disponivel():
        try:
            return carregar_local()
        except Exception as exc:
            st.warning(f'Modelo local incompleto ou inválido: {exc}. Baixando nova cópia íntegra.')

    try:
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp_path = MODEL_PATH.parent / f'.sentiment-download-{uuid4().hex}'
        try:
            with st.spinner('Modelo não disponível localmente. Baixando do Hugging Face (primeira execução)...'):
                tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, use_fast=False)
                model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID)
                temp_path.mkdir(parents=True, exist_ok=False)
                tokenizer.save_pretrained(str(temp_path))
                model.save_pretrained(str(temp_path))
                AutoTokenizer.from_pretrained(str(temp_path), use_fast=False, local_files_only=True)
                AutoModelForSequenceClassification.from_pretrained(str(temp_path), local_files_only=True)
                if MODEL_PATH.exists():
                    shutil.rmtree(MODEL_PATH)
                temp_path.rename(MODEL_PATH)
        finally:
            if temp_path.exists():
                shutil.rmtree(temp_path, ignore_errors=True)
    except Exception as exc:
        raise RuntimeError(
            f'Falha ao obter o modelo {MODEL_ID}. Verifique internet e permissão em {MODEL_PATH}: {exc}'
        ) from exc

    return carregar_local()


def map_ai_label(label):
    mapping = {
        'negative': 'negativo', 'neutral': 'neutro', 'positive': 'positivo',
        'label_0': 'negativo', 'label_1': 'neutro', 'label_2': 'positivo',
    }
    mapped = mapping.get(str(label).lower())
    if mapped is None:
        raise ValueError(f'Rótulo inesperado do modelo: {label}')
    return mapped


def terms_df():
    return pd.read_sql('SELECT id, term, kind, active FROM terms ORDER BY id', engine)


def accounts_df():
    return pd.read_sql(
        """
        SELECT id, platform, profile_handle, profile_url, admin_username,
               admin_password_masked, access_scope, connection_status, active, updated_at
        FROM social_accounts
        ORDER BY CASE platform WHEN 'Instagram' THEN 1 WHEN 'Facebook' THEN 2 ELSE 3 END, id
        """,
        engine,
    )


def comments_df():
    return pd.read_sql(
        """
        SELECT c.id, c.external_id, COALESCE(c.platform, 'Instagram') AS platform,
               c.published_at, c.imported_at, c.content, c.post_url, c.source,
               a.sentiment, a.topic, a.matched_terms, a.method, a.confidence, a.processed_at
        FROM comments c
        LEFT JOIN analysis a ON a.comment_id = c.id
        ORDER BY c.imported_at DESC, c.id
        """,
        engine,
    )


def batch_insert_comments(records, chunk_size=1000):
    if not records:
        return 0
    inserted = 0
    sql = text("""
        INSERT INTO comments(id, external_id, platform, post_url, published_at, content, source)
        VALUES (:id, :external_id, :platform, :url, :date, :content, :source)
        ON CONFLICT (id) DO NOTHING
    """)
    with engine.begin() as con:
        for i in range(0, len(records), chunk_size):
            batch = records[i:i + chunk_size]
            res = con.execute(sql, batch)
            if res.rowcount and res.rowcount > 0:
                inserted += res.rowcount
    return inserted


def check_hdfs_status():
    info = {'online': False, 'live_nodes': 0, 'raw_files': [], 'processed_files': [], 'error': ''}
    try:
        jmx = requests.get(
            f'{HDFS_URL}/jmx?qry=Hadoop:service=NameNode,name=FSNamesystemState',
            timeout=3,
        )
        jmx.raise_for_status()
        beans = jmx.json().get('beans', [])
        info['online'] = True
        if beans:
            info['live_nodes'] = int(beans[0].get('NumLiveDataNodes', 0))
            info['capacity_total'] = int(beans[0].get('CapacityTotal', 0))
            info['capacity_used'] = int(beans[0].get('CapacityUsed', 0))

        for key, hdfs_dir in [('raw_files', '/sesgo/raw/comments'), ('processed_files', '/sesgo/processed/comments')]:
            resp = requests.get(f'{HDFS_URL}/webhdfs/v1{hdfs_dir}?op=LISTSTATUS', timeout=3)
            if resp.status_code == 200:
                statuses = resp.json().get('FileStatuses', {}).get('FileStatus', [])
                info[key] = [
                    {
                        'arquivo': s.get('pathSuffix', ''),
                        'tipo': s.get('type', ''),
                        'tamanho_kb': round(int(s.get('length', 0)) / 1024, 2),
                    }
                    for s in statuses
                    if s.get('pathSuffix') and not str(s.get('pathSuffix')).startswith('_')
                ]
    except Exception as exc:
        info['error'] = str(exc)
    return info


def check_hive_port():
    try:
        with socket.create_connection((HIVE_HOST, HIVE_PORT), timeout=1.5):
            return True
    except OSError:
        return False


def macro_f1(y_true, y_pred, labels):
    scores = []
    for lbl in labels:
        tp = sum((yt == lbl and yp == lbl) for yt, yp in zip(y_true, y_pred))
        fp = sum((yt != lbl and yp == lbl) for yt, yp in zip(y_true, y_pred))
        fn = sum((yt == lbl and yp != lbl) for yt, yp in zip(y_true, y_pred))
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        scores.append(f1)
    return sum(scores) / len(labels) if labels else 0.0


st.title('Inteligência em Mídias Sociais — SES-GO (Big Data & IA)')
st.info(
    '**Nota Metodológica e de Governança:** Nesta fase do projeto são utilizados **dados sintéticos multicanal**, '
    'pois as contas oficiais da **SES-GO** no **Instagram, Facebook e X** são contas governamentais cujo acesso '
    'administrativo é restrito à **Gerência de Comunicação institucional**. A interface administrativa de integração '
    'das redes já se encontra implementada abaixo para futura homologação junto à pasta.'
)

t1, t2, t3, t4, t5, t6 = st.tabs([
    'Dashboard & Recomendações',
    'Redes Sociais (X, Instagram, Facebook)',
    'Dados Sintéticos, Importação & IA',
    'Data Lake HDFS & HiveQL',
    'Termos Monitorados',
    'Comparação IA x Regras',
])

# =============================================================================
# ABA 1 — DASHBOARD ANALÍTICO E RECOMENDAÇÕES FUNDAMENTADAS
# =============================================================================
with t1:
    data = comments_df()
    if data.empty:
        st.warning(
            'Nenhum comentário carregado ainda. Acesse a aba **Dados Sintéticos, Importação & IA** '
            'para gerar a base sintética multicanal (Instagram, Facebook e X) em 1 clique e classificar.'
        )
    else:
        data['published_at'] = pd.to_datetime(data['published_at'], errors='coerce')
        data['imported_at'] = pd.to_datetime(data['imported_at'], errors='coerce')
        data['processed_at'] = pd.to_datetime(data['processed_at'], errors='coerce')
        data['sentiment'] = data['sentiment'].fillna('não classificado')
        data['topic'] = data['topic'].fillna('não classificado')
        data['platform'] = data['platform'].fillna('Instagram')

        st.subheader('Filtros Analíticos')
        fc0, fc1, fc2, fc3 = st.columns(4)
        platform_options = sorted(data['platform'].unique().tolist())
        sentiment_options = sorted(data['sentiment'].unique().tolist())
        topic_options = sorted(data['topic'].unique().tolist())

        sel_platforms = fc0.multiselect('Rede Social', platform_options, default=platform_options)
        sel_sentiments = fc1.multiselect('Sentimento', sentiment_options, default=sentiment_options)
        sel_topics = fc2.multiselect('Assunto de Saúde', topic_options, default=topic_options)
        date_basis = fc3.selectbox('Data de referência', ['Publicação', 'Importação'])
        date_col = 'published_at' if date_basis == 'Publicação' else 'imported_at'

        valid_dates = data[date_col].dropna()
        period = None
        if not valid_dates.empty:
            min_d, max_d = valid_dates.min().date(), valid_dates.max().date()
            period = st.date_input('Período analisado', value=(min_d, max_d), min_value=min_d, max_value=max_d)

        filtered = data[
            data['platform'].isin(sel_platforms)
            & data['sentiment'].isin(sel_sentiments)
            & data['topic'].isin(sel_topics)
        ].copy()

        if period is not None and len(period) == 2:
            start_date, end_date = period
            if start_date <= end_date:
                dates = filtered[date_col].dt.date
                filtered = filtered[(dates >= start_date) & (dates <= end_date)]
            else:
                st.warning('A data inicial não pode ser posterior à final.')
                filtered = filtered.iloc[0:0]

        total = len(filtered)
        classified = int((filtered['sentiment'] != 'não classificado').sum())
        positive = int((filtered['sentiment'] == 'positivo').sum())
        negative = int((filtered['sentiment'] == 'negativo').sum())
        neutral = int((filtered['sentiment'] == 'neutro').sum())
        nss = ((positive - negative) / classified * 100.0) if classified else 0.0

        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric('Comentários', f'{total:,}'.replace(',', '.'))
        k2.metric('Classificados', f'{classified:,}'.replace(',', '.'))
        k3.metric('Positivos', f'{positive} ({positive / classified:.0%})' if classified else '0')
        k4.metric('Negativos', f'{negative} ({negative / classified:.0%})' if classified else '0')
        k5.metric('Neutros', f'{neutral} ({neutral / classified:.0%})' if classified else '0')
        k6.metric('Net Sentiment', f'{nss:+.1f} pts' if classified else '0.0')

        if total == 0:
            st.warning('Nenhum registro atende aos filtros selecionados.')
        else:
            g1, g2 = st.columns(2)
            with g1:
                st.subheader('Sentimento por Rede Social (Instagram, Facebook e X)')
                plat_cross = pd.crosstab(filtered['platform'], filtered['sentiment'])
                st.bar_chart(plat_cross)
            with g2:
                st.subheader('Distribuição por Área Temática do SUS')
                st.bar_chart(filtered['topic'].value_counts().rename_axis('assunto'))

            st.subheader('Matriz de Sentimentos por Área Temática')
            cross = pd.crosstab(filtered['topic'], filtered['sentiment'])
            st.bar_chart(cross)
            st.dataframe(cross.reset_index().rename(columns={'topic': 'assunto'}), hide_index=True, use_container_width=True)

            dated = filtered.dropna(subset=['published_at']).copy()
            if not dated.empty:
                dated['mes'] = dated['published_at'].dt.to_period('M').astype(str)
                st.subheader('Tendência Mensal de Manifestações')
                st.line_chart(dated.groupby(['mes', 'sentiment']).size().unstack(fill_value=0))

            # Recomendações Fundamentadas nos Dados (Etapa 5 do Edital)
            st.divider()
            st.subheader('Diagnóstico e Recomendações Fundamentadas para a SES-GO')
            classified_df = filtered[filtered['sentiment'] != 'não classificado']
            if classified_df.empty:
                st.info('Classifique os comentários na aba de Importação & IA para habilitar as recomendações automáticas.')
            else:
                topic_stats = (
                    classified_df.groupby('topic')
                    .agg(
                        total=('id', 'count'),
                        negativos=('sentiment', lambda s: int((s == 'negativo').sum())),
                        positivos=('sentiment', lambda s: int((s == 'positivo').sum())),
                    )
                    .reset_index()
                )
                topic_stats['taxa_negativa_pct'] = (100.0 * topic_stats['negativos'] / topic_stats['total']).round(1)
                topic_stats = topic_stats.sort_values(['taxa_negativa_pct', 'negativos'], ascending=False)

                plat_stats = (
                    classified_df.groupby('platform')
                    .agg(
                        total=('id', 'count'),
                        negativos=('sentiment', lambda s: int((s == 'negativo').sum())),
                    )
                    .reset_index()
                )
                plat_stats['taxa_negativa_pct'] = (100.0 * plat_stats['negativos'] / plat_stats['total']).round(1)
                top_plat = plat_stats.sort_values(['taxa_negativa_pct', 'negativos'], ascending=False).iloc[0]

                st.markdown(
                    f'- **Canal prioritário de resposta:** A rede **{top_plat["platform"]}** apresenta '
                    f'**{top_plat["taxa_negativa_pct"]:.1f}%** de manifestações negativas '
                    f'({int(top_plat["negativos"])} de {int(top_plat["total"])} interações classificadas no recorte).'
                )

                for _, row_t in topic_stats.head(3).iterrows():
                    t_name = str(row_t['topic'])
                    sector, action_text = TOPIC_RECOMMENDATIONS.get(t_name, TOPIC_RECOMMENDATIONS['outros'])
                    severity = 'CRÍTICO' if row_t['taxa_negativa_pct'] >= 40 else 'ATENÇÃO' if row_t['taxa_negativa_pct'] >= 25 else 'MONITORAMENTO'
                    st.markdown(
                        f'- **[{severity}] Área `{t_name}` ({row_t["taxa_negativa_pct"]:.1f}% negativo — {int(row_t["negativos"])} críticas):** '
                        f'Encaminhar à *{sector}*. **Ação recomendada:** {action_text}'
                    )

            st.divider()
            st.subheader('Detalhamento dos Comentários')
            display_cols = ['platform', 'published_at', 'content', 'sentiment', 'topic', 'method', 'matched_terms', 'post_url']
            st.dataframe(filtered[display_cols], hide_index=True, use_container_width=True)
            st.download_button(
                'Exportar recorte filtrado (CSV)',
                filtered[display_cols].to_csv(index=False).encode('utf-8-sig'),
                'sesgo_analise_filtrada.csv',
                'text/csv',
            )

# =============================================================================
# ABA 2 — INTERFACE ADMINISTRATIVA DE REDES SOCIAIS (X, INSTAGRAM, FACEBOOK)
# =============================================================================
with t2:
    st.subheader('Integração de Contas Oficiais — Instagram, Facebook e X')
    st.caption(
        'Interface de credenciamento institucional para as redes sociais monitoradas. '
        'Por se tratar de contas governamentais oficiais da SES-GO, o acesso produtivo é exclusivo '
        'da Gerência de Comunicação. As senhas administrativas informadas são protegidas com hash PBKDF2-SHA256.'
    )

    df_acc = accounts_df()
    cols_acc = st.columns(3)
    for idx, net in enumerate(PLATFORMS):
        subset = df_acc[df_acc['platform'] == net]
        with cols_acc[idx]:
            st.markdown(f'#### {net}')
            if subset.empty:
                st.warning('Nenhum perfil configurado.')
            else:
                row_a = subset.iloc[0]
                status_lbl = (
                    'Credenciado (Pronto para coleta)'
                    if row_a['connection_status'] == 'credenciado_gerencia'
                    else 'Modo Sintético (Restrito à Gerência)'
                )
                st.write(f'**Perfil:** `{row_a["profile_handle"]}`')
                st.write(f'**Usuário Admin:** `{row_a["admin_username"] or "Não informado"}`')
                st.write(f'**Senha Admin:** `{row_a["admin_password_masked"]}`')
                st.write(f'**Unidade:** {row_a["access_scope"]}')
                st.caption(f'Status: {status_lbl} | Ativo: {"Sim" if row_a["active"] else "Não"}')

    st.divider()
    st.subheader('Cadastrar ou Atualizar Acesso Administrativo da Rede')
    with st.form('social_account_form'):
        f1, f2, f3 = st.columns(3)
        sel_net = f1.selectbox('Rede Social', PLATFORMS)
        handle = f2.text_input('Perfil da Rede (ex.: @saudegoias ou /saudegoias)', value='@saudegoias')
        profile_url = f3.text_input('URL Oficial do Perfil', value=DEFAULT_PLATFORM_URLS[sel_net])

        f4, f5, f6 = st.columns(3)
        admin_user = f4.text_input('Usuário / E-mail de Acesso Administrativo', placeholder='comunicacao@saude.go.gov.br')
        admin_pass = f5.text_input('Senha de Acesso Administrativo', type='password', placeholder='Senha administrativa da conta')
        scope = f6.text_input('Setor Responsável pelo Acesso', value='Gerência de Comunicação — SES-GO')

        f7, f8 = st.columns(2)
        conn_mode = f7.selectbox(
            'Modo de Operação da Conta',
            [
                'homologacao_sintetica — Dados Sintéticos (Acesso restrito à Gerência de Comunicação)',
                'credenciado_gerencia — Credenciais Administrativas Informadas',
            ],
        )
        is_active = f8.checkbox('Conta ativa para monitoramento', value=True)

        submitted_acc = st.form_submit_button('Salvar Configuração da Conta', type='primary')
        if submitted_acc:
            clean_handle = handle.strip()
            clean_user = admin_user.strip()
            if not clean_handle or not clean_user:
                st.error('Informe pelo menos o Perfil da Rede e o Usuário de Acesso Administrativo.')
            else:
                status_code = conn_mode.split(' — ')[0]
                if admin_pass:
                    pwd_hash = hash_secret(admin_pass)
                    pwd_masked = '•••••••• (Cadastrada com hash PBKDF2-SHA256)'
                else:
                    pwd_hash = ''
                    pwd_masked = 'Restrito à Gerência de Comunicação (Modo Sintético)'

                with engine.begin() as con:
                    con.execute(
                        text("""
                            INSERT INTO social_accounts(
                                platform, profile_handle, profile_url, admin_username,
                                admin_password_hash, admin_password_masked, access_scope,
                                connection_status, active, updated_at
                            )
                            VALUES (
                                :p, :h, :u, :au, :ph, :pm, :sc, :cs, :ac, CURRENT_TIMESTAMP
                            )
                            ON CONFLICT (platform, profile_handle) DO UPDATE SET
                                profile_url = EXCLUDED.profile_url,
                                admin_username = EXCLUDED.admin_username,
                                admin_password_hash = CASE
                                    WHEN EXCLUDED.admin_password_hash <> '' THEN EXCLUDED.admin_password_hash
                                    ELSE social_accounts.admin_password_hash
                                END,
                                admin_password_masked = CASE
                                    WHEN EXCLUDED.admin_password_hash <> '' THEN EXCLUDED.admin_password_masked
                                    ELSE social_accounts.admin_password_masked
                                END,
                                access_scope = EXCLUDED.access_scope,
                                connection_status = EXCLUDED.connection_status,
                                active = EXCLUDED.active,
                                updated_at = CURRENT_TIMESTAMP
                        """),
                        {
                            'p': sel_net,
                            'h': clean_handle,
                            'u': profile_url.strip() or DEFAULT_PLATFORM_URLS[sel_net],
                            'au': clean_user,
                            'ph': pwd_hash,
                            'pm': pwd_masked,
                            'sc': scope.strip() or 'Gerência de Comunicação — SES-GO',
                            'cs': status_code,
                            'ac': bool(is_active),
                        },
                    )
                st.success(f'Configuração administrativa de {sel_net} ({clean_handle}) salva com sucesso.')
                st.rerun()

    st.subheader('Contas Monitoradas Cadastradas')
    st.dataframe(df_acc, hide_index=True, use_container_width=True)

# =============================================================================
# ABA 3 — GERAÇÃO SINTÉTICA MULTICANAL, IMPORTAÇÃO E CLASSIFICAÇÃO (IA / REGRAS)
# =============================================================================
with t3:
    st.subheader('1. Geração de Base Sintética Multicanal (Homologação sem Datasets no Git)')
    st.caption(
        'Gera comentários sintéticos simulando interações públicas nas páginas da SES-GO no Instagram, Facebook e X, '
        'respeitando a diretriz acadêmica de não versionar datasets no repositório Git.'
    )
    gs1, gs2, gs3 = st.columns(3)
    synth_qty = gs1.selectbox('Quantidade de comentários a gerar', [500, 2000, 5000, 10000], index=1)
    synth_scenario = gs2.selectbox('Cenário comportamental', ['misto', 'equilibrado', 'negativo', 'positivo'])
    synth_nets = gs3.multiselect('Redes sociais simuladas', PLATFORMS, default=PLATFORMS)

    if st.button('Gerar e Importar Base Sintética no PostgreSQL', type='primary', disabled=len(synth_nets) == 0):
        synth_mod = load_synthetic_module()
        if synth_mod is None:
            st.error('Módulo scripts/gerar_dados.py não encontrado.')
        else:
            with st.spinner(f'Gerando {synth_qty} comentários sintéticos para {", ".join(synth_nets)}...'):
                gen_comments, gen_gold, _ = synth_mod.generate_records(
                    quantidade=int(synth_qty),
                    cenario=synth_scenario,
                    plataformas=tuple(synth_nets),
                )
                db_rows = []
                for r in gen_comments:
                    raw_id = str(r['id'])
                    url = str(r['post_url'])
                    content = str(r['comentario']).strip()
                    ident = hashlib.sha256(f'{raw_id}|{url}|{content}'.encode('utf-8')).hexdigest()
                    dt = pd.to_datetime(r['data'], errors='coerce')
                    db_rows.append({
                        'id': ident,
                        'external_id': raw_id,
                        'platform': infer_platform(r.get('plataforma'), url),
                        'url': url,
                        'date': None if pd.isna(dt) else dt.to_pydatetime(),
                        'content': content,
                        'source': str(r.get('source', 'synthetic')),
                    })
                inserted_count = batch_insert_comments(db_rows)
                st.session_state['sesgo_gold_df'] = pd.DataFrame(gen_gold)
            st.success(
                f'{inserted_count} novos comentários sintéticos importados (duplicidades ignoradas). '
                'O gabarito correspondente também ficou disponível em memória para avaliação na aba Comparação!'
            )

    if 'sesgo_gold_df' in st.session_state:
        st.download_button(
            'Baixar gabarito da base sintética gerada (CSV local)',
            st.session_state['sesgo_gold_df'].to_csv(index=False).encode('utf-8-sig'),
            'gabarito_sintetico_local.csv',
            'text/csv',
        )

    st.divider()
    st.subheader('2. Importação Manual de Arquivo CSV ou Excel')
    st.write('Coluna obrigatória: `comentario`. Opcionais: `id`, `plataforma` (`Instagram`, `Facebook`, `X`), `post_url`, `data`, `source`.')
    uploaded_file = st.file_uploader('Selecionar arquivo CSV ou XLSX local', type=['csv', 'xlsx'])
    if uploaded_file and st.button('Importar arquivo selecionado'):
        incoming = pd.read_excel(uploaded_file) if uploaded_file.name.endswith('.xlsx') else pd.read_csv(uploaded_file)
        if 'comentario' not in incoming.columns:
            st.error('A coluna `comentario` é obrigatória.')
        else:
            rows_to_insert = []
            for row in incoming.to_dict(orient='records'):
                content = str(row.get('comentario', '')).strip()
                if not content or content.lower() == 'nan':
                    continue
                post_url = '' if pd.isna(row.get('post_url')) else str(row.get('post_url', '')).strip()
                published = pd.to_datetime(row.get('data'), errors='coerce')
                raw_id = '' if pd.isna(row.get('id')) else str(row.get('id', '')).strip()
                platform = infer_platform(row.get('plataforma') or row.get('platform'), post_url)
                source_val = str(row.get('source', 'csv') or 'csv').strip()
                ident = hashlib.sha256(f'{raw_id}|{post_url}|{content}'.encode('utf-8')).hexdigest()
                rows_to_insert.append({
                    'id': ident,
                    'external_id': raw_id,
                    'platform': platform,
                    'url': post_url,
                    'date': None if pd.isna(published) else published.to_pydatetime(),
                    'content': content,
                    'source': source_val,
                })
            inserted = batch_insert_comments(rows_to_insert)
            st.success(f'{inserted} comentários novos importados em lote ({len(rows_to_insert) - inserted} duplicados ignorados).')

    st.divider()
    st.subheader('3. Classificação de Sentimentos e Temas em Lote')
    method = st.radio('Método de classificação', ['Regras demonstrativas (rápido para grandes volumes)', 'IA multilíngue (modelo local XLM-RoBERTa)'], horizontal=True)
    reprocess_all = st.checkbox('Reprocessar comentários já classificados (sobrescrever classificação anterior)', value=False)
    st.caption(
        f'Modelo Hugging Face (`{MODEL_ID}`): '
        f'{"disponível localmente" if modelo_local_disponivel() else "será baixado automaticamente no 1º uso"} (`{MODEL_PATH}`).'
    )

    with engine.connect() as con:
        stats = con.execute(text("""
            SELECT COUNT(*) AS total, COUNT(a.comment_id) AS classificados
            FROM comments c LEFT JOIN analysis a ON a.comment_id = c.id
        """)).one()
    total_comments, already_classified = int(stats[0]), int(stats[1])
    pending_count = total_comments - already_classified

    sc1, sc2, sc3 = st.columns(3)
    sc1.metric('Total no PostgreSQL', f'{total_comments:,}'.replace(',', '.'))
    sc2.metric('Classificados', f'{already_classified:,}'.replace(',', '.'))
    sc3.metric('Pendentes', f'{pending_count:,}'.replace(',', '.'))

    c_opt1, c_opt2 = st.columns(2)
    batch_size = c_opt1.selectbox('Tamanho do lote', [32, 64, 128], index=1)
    max_batches = c_opt2.number_input('Limite de lotes nesta execução (0 = todos)', min_value=0, max_value=100000, value=0, step=1)

    target_available = total_comments if reprocess_all else pending_count
    if st.button('Executar Classificação', type='primary', disabled=target_available == 0):
        active_terms = terms_df().query('active == True')['term'].tolist()
        use_ai = method.startswith('IA')
        model = None
        if use_ai:
            try:
                with st.spinner('Carregando modelo XLM-RoBERTa em CPU...'):
                    model = get_nlp_model()
            except Exception as exc:
                st.error(f'Falha ao carregar modelo de IA: {exc}')
                st.stop()

        query_sql = (
            'SELECT c.id, c.content FROM comments c ORDER BY c.id'
            if reprocess_all else
            'SELECT c.id, c.content FROM comments c WHERE NOT EXISTS (SELECT 1 FROM analysis a WHERE a.comment_id = c.id) ORDER BY c.id'
        )
        with engine.connect() as con:
            rows_target = con.execute(text(query_sql)).fetchall()

        if max_batches:
            rows_target = rows_target[:int(max_batches) * int(batch_size)]
        to_process = len(rows_target)
        progress = st.progress(0, text=f'Classificando 0/{to_process}...')
        processed = 0

        upsert_sql = text("""
            INSERT INTO analysis(comment_id, sentiment, topic, matched_terms, method, confidence, processed_at)
            VALUES (:i, :s, :t, :m, :method, :conf, CURRENT_TIMESTAMP)
            ON CONFLICT (comment_id) DO UPDATE SET
                sentiment = EXCLUDED.sentiment,
                topic = EXCLUDED.topic,
                matched_terms = EXCLUDED.matched_terms,
                method = EXCLUDED.method,
                confidence = EXCLUDED.confidence,
                processed_at = CURRENT_TIMESTAMP
        """)

        for offset in range(0, to_process, int(batch_size)):
            chunk = rows_target[offset:offset + int(batch_size)]
            contents = [str(r.content) for r in chunk]
            if use_ai:
                preds = model([v[:1200] for v in contents], truncation=True, max_length=512, batch_size=int(batch_size))
                sentiments = [map_ai_label(p['label']) for p in preds]
                confidences = [float(p.get('score', 0.0)) for p in preds]
                method_tag = 'ia'
            else:
                sentiments = [classify(v)[0] for v in contents]
                confidences = [None for _ in contents]
                method_tag = 'regras'

            records = []
            for r, content, sent, conf in zip(chunk, contents, sentiments, confidences):
                normalized = norm(content)
                records.append({
                    'i': r.id,
                    's': sent,
                    't': classify(content)[1],
                    'm': ', '.join(term for term in active_terms if norm(term) in normalized),
                    'method': method_tag,
                    'conf': conf,
                })
            with engine.begin() as con:
                con.execute(upsert_sql, records)
            processed += len(chunk)
            progress.progress(processed / to_process, text=f'Classificados: {processed}/{to_process}')

        st.success(
            f'{processed} comentários classificados via `{method_tag}`. '
            'Agora execute o job Spark para sincronizar as camadas `/sesgo/raw` e `/sesgo/processed` no Hadoop HDFS e consultar no Apache Hive!'
        )

# =============================================================================
# ABA 4 — DATA LAKE HADOOP (HDFS) & CONSULTAS ANALÍTICAS APACHE HIVE (HIVEQL)
# =============================================================================
with t4:
    st.subheader('Monitoramento do Ecossistema Big Data (Apache Hadoop HDFS & Apache Hive)')
    hdfs_info = check_hdfs_status()
    hive_online = check_hive_port()

    b1, b2, b3, b4 = st.columns(4)
    b1.metric('Hadoop NameNode (HDFS)', 'Online' if hdfs_info['online'] else 'Indisponível')
    b2.metric('DataNodes Ativos', str(hdfs_info.get('live_nodes', 0)))
    b3.metric('Arquivos Parquet (Processed)', str(len(hdfs_info.get('processed_files', []))))
    b4.metric('Apache HiveServer2 (10000)', 'Online' if hive_online else 'Inicializando / Offline')

    if st.button('Atualizar status do cluster Big Data'):
        st.rerun()

    col_h1, col_h2 = st.columns(2)
    with col_h1:
        st.markdown('#### Camada Bruta HDFS (`/sesgo/raw/comments`)')
        if hdfs_info['raw_files']:
            st.dataframe(pd.DataFrame(hdfs_info['raw_files']), hide_index=True, use_container_width=True)
        else:
            st.info('Camada `/sesgo/raw/comments` ainda vazia. Execute o job PySpark abaixo após importar dados.')

    with col_h2:
        st.markdown('#### Camada Tratada HDFS (`/sesgo/processed/comments`)')
        if hdfs_info['processed_files']:
            st.dataframe(pd.DataFrame(hdfs_info['processed_files']), hide_index=True, use_container_width=True)
        else:
            st.info('Camada `/sesgo/processed/comments` ainda vazia. Execute o job PySpark abaixo após classificar os dados.')

    st.divider()
    st.markdown('#### Comandos de Sincronização ETL (PySpark → HDFS) e Execução Analítica (Apache Hive)')
    st.code(
        '# 1. Na pasta sesgo-instagram, processar dados e gravar Parquet em /sesgo/raw e /sesgo/processed no HDFS:\n'
        'docker compose --profile processing build spark\n'
        'docker compose --profile processing run --rm spark\n\n'
        '# 2. Verificar arquivos organizados no Hadoop HDFS:\n'
        'docker compose exec -T namenode hdfs dfs -ls /sesgo/raw/comments /sesgo/processed/comments\n\n'
        '# 3. Executar as 7 Consultas Analíticas HiveQL no Apache Hive via Beeline:\n'
        'docker compose exec -T hive beeline -u "jdbc:hive2://localhost:10000/default" -n hive -f /opt/sesgo-sql/hive.sql',
        language='bash',
    )

    hive_sql_candidates = [
        Path('/workspace/sql/hive.sql'),
        Path(__file__).resolve().parent.parent / 'sql' / 'hive.sql',
    ]
    for sql_path in hive_sql_candidates:
        if sql_path.is_file():
            with st.expander('Visualizar Script Completo com as 7 Consultas Analíticas HiveQL (sql/hive.sql)', expanded=True):
                st.code(sql_path.read_text(encoding='utf-8'), language='sql')
            break

# =============================================================================
# ABA 5 — TERMOS MONITORADOS
# =============================================================================
with t5:
    st.subheader('Gestão de Hashtags e Expressões Monitoradas')
    with st.form('add_term'):
        tc1, tc2 = st.columns([3, 1])
        term = tc1.text_input('Hashtag ou expressão crítica (ex.: #saudegoias, falta de insulina)')
        kind = tc2.selectbox('Tipo', ['hashtag', 'expressao'])
        if st.form_submit_button('Cadastrar termo') and term.strip():
            with engine.begin() as con:
                con.execute(text('INSERT INTO terms(term, kind) VALUES (:t, :k) ON CONFLICT DO NOTHING'), {'t': term.strip(), 'k': kind})
            st.rerun()

    df_terms = terms_df()
    st.dataframe(df_terms, hide_index=True, use_container_width=True)
    selected = st.selectbox('Selecionar ID do termo', df_terms['id'].tolist() if len(df_terms) else [])
    bt1, bt2 = st.columns(2)
    if bt1.button('Ativar / Desativar', disabled=selected is None):
        with engine.begin() as con:
            con.execute(text('UPDATE terms SET active = NOT active WHERE id = :i'), {'i': int(selected)})
        st.rerun()
    if bt2.button('Excluir termo', disabled=selected is None):
        with engine.begin() as con:
            con.execute(text('DELETE FROM terms WHERE id = :i'), {'i': int(selected)})
        st.rerun()

# =============================================================================
# ABA 6 — COMPARAÇÃO IA X REGRAS (+ AVALIAÇÃO COM GABARITO SINTÉTICO)
# =============================================================================
with t6:
    st.subheader('Comparação: IA Multilíngue (XLM-RoBERTa) × Regras Demonstrativas')
    st.caption('Executa inferência em lote sem sobrescrever a tabela `analysis` e permite aferir acurácia/F1 contra o gabarito sintético.')

    source = pd.read_sql(
        "SELECT id, external_id, COALESCE(platform, 'Instagram') AS platform, content, published_at FROM comments ORDER BY id",
        engine,
    )
    if source.empty:
        st.info('Importe ou gere comentários sintéticos antes de executar a comparação.')
    else:
        max_rows = st.number_input(
            'Quantidade de comentários na amostra de comparação',
            min_value=1,
            max_value=len(source),
            value=min(len(source), 200),
            step=25,
        )
        if st.button('Executar comparação em lote', type='primary'):
            try:
                with st.spinner('Carregando modelo XLM-RoBERTa e processando lotes...'):
                    model = get_nlp_model()
                    selected_df = source.head(int(max_rows)).copy()
                    texts = [str(c)[:1200] for c in selected_df['content'].tolist()]
                    preds = model(texts, truncation=True, max_length=512, batch_size=32)

                    results = []
                    for row, pred in zip(selected_df.itertuples(index=False), preds):
                        r_sent, r_topic = classify(row.content)
                        ai_sent = map_ai_label(pred['label'])
                        results.append({
                            'id': row.id,
                            'external_id': row.external_id,
                            'plataforma': row.platform,
                            'comentario': row.content,
                            'regras': r_sent,
                            'ia': ai_sent,
                            'assunto_regras': r_topic,
                            'confianca_ia': round(float(pred.get('score', 0.0)), 4),
                            'concordam': r_sent == ai_sent,
                        })
                    st.session_state['sesgo_comparison'] = pd.DataFrame(results)
            except Exception as exc:
                st.error(f'Falha na comparação: {exc}')

        comparison = st.session_state.get('sesgo_comparison')
        if comparison is not None and not comparison.empty:
            total_c = len(comparison)
            agreed = int(comparison['concordam'].sum())
            m1, m2, m3, m4 = st.columns(4)
            m1.metric('Amostra comparada', total_c)
            m2.metric('Taxa de concordância', f'{agreed / total_c:.1%}')
            m3.metric('Concordâncias', agreed)
            m4.metric('Divergências', total_c - agreed)

            cc1, cc2 = st.columns(2)
            with cc1:
                st.markdown('#### Distribuição por Método')
                counts = pd.DataFrame({
                    'Regras': comparison['regras'].value_counts(),
                    'IA': comparison['ia'].value_counts(),
                }).fillna(0).astype(int)
                st.bar_chart(counts)
            with cc2:
                st.markdown('#### Matriz de Concordância (Regras × IA)')
                st.dataframe(
                    pd.crosstab(comparison['regras'], comparison['ia'], rownames=['Regras'], colnames=['IA']),
                    use_container_width=True,
                )

            # Avaliação opcional contra gabarito sintético (memória ou upload local)
            st.divider()
            st.markdown('#### Validação de Acurácia e F1-Score contra Gabarito Sintético (Opcional)')
            gold_upload = st.file_uploader('Enviar `gabarito.csv` local (ou usar gabarito gerado nesta sessão)', type=['csv'], key='gold_up')
            gold_df = pd.read_csv(gold_upload) if gold_upload is not None else st.session_state.get('sesgo_gold_df')
            if gold_df is not None and {'id', 'sentimento_esperado', 'assunto_esperado'}.issubset(gold_df.columns):
                merged = comparison.merge(gold_df, left_on='external_id', right_on='id', suffixes=('', '_gold'))
                if not merged.empty:
                    labels_s = ['positivo', 'neutro', 'negativo']
                    acc_rules = (merged['regras'] == merged['sentimento_esperado']).mean()
                    acc_ai = (merged['ia'] == merged['sentimento_esperado']).mean()
                    f1_rules = macro_f1(merged['sentimento_esperado'].tolist(), merged['regras'].tolist(), labels_s)
                    f1_ai = macro_f1(merged['sentimento_esperado'].tolist(), merged['ia'].tolist(), labels_s)
                    acc_topic = (merged['assunto_regras'] == merged['assunto_esperado']).mean()

                    gm1, gm2, gm3, gm4, gm5 = st.columns(5)
                    gm1.metric('Pareados com Gabarito', len(merged))
                    gm2.metric('Acurácia Regras', f'{acc_rules:.1%}')
                    gm3.metric('F1-Macro Regras', f'{f1_rules:.3f}')
                    gm4.metric('Acurácia IA', f'{acc_ai:.1%}')
                    gm5.metric('Acurácia Assuntos', f'{acc_topic:.1%}')

            st.subheader('Resultado Completo da Comparação')
            st.dataframe(comparison, hide_index=True, use_container_width=True)
            st.download_button(
                'Exportar comparação (CSV)',
                comparison.to_csv(index=False).encode('utf-8-sig'),
                'sesgo_comparacao_ia_regras.csv',
                mime='text/csv',
            )
