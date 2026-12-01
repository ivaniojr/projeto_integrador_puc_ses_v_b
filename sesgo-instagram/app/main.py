import hashlib
import os
import shutil
import unicodedata
from pathlib import Path
from uuid import uuid4

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title='SES-GO | Percepção pública', layout='wide')
engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)


def norm(value):
    value = unicodedata.normalize('NFKD', str(value).lower())
    return ''.join(char for char in value if not unicodedata.combining(char))


def classify(value):
    t = norm(value)
    negatives = ['demora', 'falta', 'ruim', 'pessimo', 'reclam', 'espera', 'atraso', 'sem medico', 'nao atende', 'problema']
    positives = ['obrigad', 'parabens', 'excelente', 'otimo', 'bom atendimento', 'agradeco', 'eficiente']
    neg = sum(x in t for x in negatives)
    pos = sum(x in t for x in positives)
    sentiment = 'negativo' if neg > pos else 'positivo' if pos > neg else 'neutro'
    topics = {
        'medicamentos': ['medicamento', 'remedio', 'farmacia'],
        'atendimento': ['atendimento', 'medico', 'enfermeiro', 'hospital'],
        'regulacao': ['regulacao', 'vaga', 'leito'],
        'exames': ['exame', 'consulta'],
        'infraestrutura': ['estrutura', 'equipamento', 'obra'],
    }
    topic = next((key for key, words in topics.items() if any(w in t for w in words)), 'outros')
    return sentiment, topic


MODEL_ID = 'cardiffnlp/twitter-xlm-roberta-base-sentiment'
MODEL_PATH = Path(os.getenv('SENTIMENT_MODEL_PATH', '/models/sentiment'))


def modelo_local_disponivel():
    """Confere os arquivos mínimos; a integridade é validada no carregamento."""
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
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, pipeline

    def carregar_local():
        tokenizer = AutoTokenizer.from_pretrained(str(MODEL_PATH), use_fast=False, local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(str(MODEL_PATH), local_files_only=True)
        return pipeline('text-classification', model=model, tokenizer=tokenizer, device=-1)

    # Primeiro tenta carregar exclusivamente os arquivos existentes.
    # Isso evita downloads desnecessários mesmo quando o cache do Hugging Face está vazio.
    if modelo_local_disponivel():
        try:
            return carregar_local()
        except Exception as exc:
            st.warning(f'Modelo local incompleto ou inválido: {exc}. Tentando baixar uma cópia íntegra.')

    # O download é feito em pasta temporária para não deixar um modelo parcial
    # no caminho definitivo em caso de falha de rede ou falta de espaço.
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

                # Valida os arquivos salvos antes de substituir o destino.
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
            f'Falha ao obter o modelo {MODEL_ID}. Confira a internet e a permissão de escrita em {MODEL_PATH}: {exc}'
        ) from exc

    st.success(f'Modelo baixado e salvo em {MODEL_PATH}. Próximas execuções usarão os arquivos locais.')
    return carregar_local()


def classify_nlp(value, model):
    result = model(str(value)[:1200], truncation=True, max_length=512)[0]
    label = str(result['label']).lower()
    mapping = {
        'negative': 'negativo', 'neutral': 'neutro', 'positive': 'positivo',
        'label_0': 'negativo', 'label_1': 'neutro', 'label_2': 'positivo',
    }
    sentiment = mapping.get(label)
    if sentiment is None:
        raise ValueError(f'Rótulo inesperado do modelo: {label}')
    return sentiment, classify(value)[1]


def terms_df():
    return pd.read_sql('SELECT id,term,kind,active FROM terms ORDER BY id', engine)


def comments_df():
    return pd.read_sql('''
        SELECT c.id, c.published_at, c.imported_at, c.content, c.post_url,
               a.sentiment, a.topic, a.matched_terms, a.processed_at
        FROM comments c LEFT JOIN analysis a ON a.comment_id = c.id
        ORDER BY c.imported_at DESC, c.id
    ''', engine)


st.title('Monitoramento de percepção pública — SES-GO')
st.caption('Protótipo local: análise exploratória, não representa pesquisa populacional. Sem coleta automática do Instagram.')
t1, t2, t3, t4 = st.tabs(['Dashboard', 'Importação', 'Termos de pesquisa', 'Comparação IA x Regras'])

with t3:
    with st.form('add_term'):
        term = st.text_input('Hashtag ou expressão')
        kind = st.selectbox('Tipo', ['hashtag', 'expressao'])
        if st.form_submit_button('Cadastrar') and term.strip():
            with engine.begin() as con:
                con.execute(text('INSERT INTO terms(term,kind) VALUES (:t,:k) ON CONFLICT DO NOTHING'), {'t': term.strip(), 'k': kind})
            st.rerun()
    df_terms = terms_df()
    st.dataframe(df_terms, hide_index=True, use_container_width=True)
    selected = st.selectbox('Selecione um termo', df_terms['id'].tolist() if len(df_terms) else [])
    c1, c2 = st.columns(2)
    if c1.button('Ativar/desativar', disabled=selected is None):
        with engine.begin() as con:
            con.execute(text('UPDATE terms SET active=NOT active WHERE id=:i'), {'i': int(selected)})
        st.rerun()
    if c2.button('Excluir', disabled=selected is None):
        with engine.begin() as con:
            con.execute(text('DELETE FROM terms WHERE id=:i'), {'i': int(selected)})
        st.rerun()
    upload_terms = st.file_uploader('Importar termos CSV (colunas: term,kind)', type=['csv'], key='terms')
    if upload_terms and st.button('Importar lista de termos'):
        incoming = pd.read_csv(upload_terms)
        if not {'term', 'kind'}.issubset(incoming.columns):
            st.error('Colunas obrigatórias: term,kind')
        else:
            with engine.begin() as con:
                for _, r in incoming.iterrows():
                    if str(r['kind']) in ('hashtag', 'expressao') and str(r['term']).strip():
                        con.execute(text('INSERT INTO terms(term,kind) VALUES (:t,:k) ON CONFLICT DO NOTHING'), {'t': str(r['term']).strip(), 'k': str(r['kind'])})
            st.success('Lista importada.')
            st.rerun()

with t2:
    st.write('Importe somente dados obtidos legalmente. Não inclua nomes, perfis, telefones ou informações clínicas.')
    f = st.file_uploader('CSV ou Excel com coluna comentario; opcionais: id, post_url, data', type=['csv', 'xlsx'])
    if f and st.button('Importar comentários'):
        incoming = pd.read_excel(f) if f.name.endswith('.xlsx') else pd.read_csv(f)
        if 'comentario' not in incoming.columns:
            st.error('A coluna comentario é obrigatória.')
        else:
            count = 0
            with engine.begin() as con:
                for _, r in incoming.iterrows():
                    content = str(r['comentario']).strip()
                    if not content or content.lower() == 'nan':
                        continue
                    post_url = str(r.get('post_url', ''))
                    published = pd.to_datetime(r.get('data'), errors='coerce')
                    date_value = None if pd.isna(published) else published.to_pydatetime()
                    raw_id = str(r.get('id', ''))
                    ident = hashlib.sha256((raw_id + '|' + post_url + '|' + content).encode()).hexdigest()
                    result = con.execute(text('''
                        INSERT INTO comments(id,post_url,published_at,content)
                        VALUES (:id,:url,:date,:content) ON CONFLICT DO NOTHING
                    '''), {'id': ident, 'url': post_url, 'date': date_value, 'content': content})
                    count += result.rowcount
            st.success(f'{count} comentários novos importados; duplicidades ignoradas.')
    method = st.radio('Método de classificação', ['IA multilíngue (modelo local)', 'Regras demonstrativas'], horizontal=True)
    st.caption(f'Modelo de IA: {"disponível na pasta local" if modelo_local_disponivel() else "não encontrado na pasta; será baixado quando necessário"} ({MODEL_PATH}). Resultados precisam de validação humana.')
    with engine.connect() as con:
        stats = con.execute(text("""
            SELECT COUNT(*) AS total,
                   COUNT(a.comment_id) AS classificados
            FROM comments c
            LEFT JOIN analysis a ON a.comment_id = c.id
        """)).one()
    total_comments, already_classified = int(stats[0]), int(stats[1])
    pending_count = total_comments - already_classified
    sc1, sc2, sc3 = st.columns(3)
    sc1.metric('Comentários no banco', f'{total_comments:,}'.replace(',', '.'))
    sc2.metric('Classificados', f'{already_classified:,}'.replace(',', '.'))
    sc3.metric('Pendentes', f'{pending_count:,}'.replace(',', '.'))
    batch_size = st.selectbox('Comentários por lote', [16, 32, 64], index=1,
                              help='32 é uma opção inicial para classificação por CPU. Reduza para 16 se faltar memória.')
    max_batches = st.number_input('Limite de lotes nesta execução (0 = todos os pendentes)',
                                  min_value=0, max_value=100000, value=0, step=1,
                                  help='Defina, por exemplo, 10 para processar 320 comentários e continuar depois.')
    st.caption('Somente comentários sem registro na tabela analysis serão processados. '
               'Cada lote é salvo separadamente no PostgreSQL, permitindo retomar após interrupções.')
    if st.button('Classificar comentários', disabled=pending_count == 0):
        active = terms_df().query('active == True')['term'].tolist()
        model = None
        if method.startswith('IA'):
            try:
                with st.spinner('Verificando pasta local e carregando modelo de IA (CPU)...'):
                    model = get_nlp_model()
            except Exception as exc:
                st.error(f'Não foi possível carregar o modelo: {exc}')
                st.stop()

        # Apenas os pendentes; a ordem estável permite retomar sem reprocessar.
        with engine.connect() as con:
            pending_rows = con.execute(text("""
                SELECT c.id, c.content
                FROM comments c
                WHERE NOT EXISTS (
                    SELECT 1 FROM analysis a WHERE a.comment_id = c.id
                )
                ORDER BY c.id
            """)).fetchall()
        selected_count = len(pending_rows)
        if max_batches:
            pending_rows = pending_rows[:int(max_batches) * int(batch_size)]
        to_process = len(pending_rows)
        progress = st.progress(0, text=f'Preparando classificação: 0/{to_process}')
        status = st.empty()
        processed = 0
        try:
            for offset in range(0, to_process, int(batch_size)):
                chunk = pending_rows[offset:offset + int(batch_size)]
                contents = [str(row.content) for row in chunk]
                if model is not None:
                    # O pipeline aceita listas e executa inferência em lotes.
                    predictions = model(
                        [value[:1200] for value in contents],
                        truncation=True,
                        max_length=512,
                        batch_size=int(batch_size),
                    )
                    mapping = {
                        'negative': 'negativo', 'neutral': 'neutro', 'positive': 'positivo',
                        'label_0': 'negativo', 'label_1': 'neutro', 'label_2': 'positivo',
                    }
                    sentiments = []
                    for prediction in predictions:
                        label = str(prediction['label']).lower()
                        if label not in mapping:
                            raise ValueError(f'Rótulo inesperado do modelo: {label}')
                        sentiments.append(mapping[label])
                else:
                    sentiments = [classify(value)[0] for value in contents]

                records = []
                for row, content, sentiment in zip(chunk, contents, sentiments):
                    normalized = norm(content)
                    records.append({
                        'i': row.id,
                        's': sentiment,
                        't': classify(content)[1],
                        'm': ', '.join(term for term in active if norm(term) in normalized),
                    })
                # Transação por lote: se uma execução falhar, lotes anteriores ficam gravados.
                with engine.begin() as con:
                    con.execute(text("""
                        INSERT INTO analysis(comment_id, sentiment, topic, matched_terms)
                        VALUES (:i, :s, :t, :m)
                        ON CONFLICT(comment_id) DO NOTHING
                    """), records)
                processed += len(chunk)
                progress.progress(processed / to_process,
                                  text=f'Classificados nesta execução: {processed}/{to_process}')
                status.caption(f'Lotes gravados: {(offset // int(batch_size)) + 1}. '
                               f'Pendentes estimados após esta execução: {selected_count - processed}')
        except Exception as exc:
            st.error(f'Processamento interrompido após {processed} comentários: {exc}')
            st.info('Os lotes concluídos estão salvos. Clique novamente em Classificar comentários para retomar os pendentes.')
        else:
            st.success(f'{processed} comentários classificados e gravados em lotes.')
            if selected_count > processed:
                st.info(f'Restam {selected_count - processed} comentários. Execute novamente para continuar.')
            st.caption('Para atualizar o Hive/HDFS, execute novamente o lote Spark no terminal.')

with t1:
    data = comments_df()
    if data.empty:
        st.info('Importe comentários para visualizar indicadores.')
    else:
        data['published_at'] = pd.to_datetime(data['published_at'], errors='coerce')
        data['imported_at'] = pd.to_datetime(data['imported_at'], errors='coerce')
        data['processed_at'] = pd.to_datetime(data['processed_at'], errors='coerce')
        data['sentiment'] = data['sentiment'].fillna('não classificado')
        data['topic'] = data['topic'].fillna('não classificado')
        st.subheader('Filtros')
        fc1, fc2, fc3 = st.columns(3)
        sentiment_options = sorted(data['sentiment'].unique().tolist())
        topic_options = sorted(data['topic'].unique().tolist())
        sentiments = fc1.multiselect('Sentimento', sentiment_options, default=sentiment_options)
        topics = fc2.multiselect('Assunto', topic_options, default=topic_options)
        date_basis = fc3.selectbox('Data de referência', ['Publicação', 'Importação'])
        date_col = 'published_at' if date_basis == 'Publicação' else 'imported_at'
        valid_dates = data[date_col].dropna()
        period = None
        if not valid_dates.empty:
            start_date, end_date = valid_dates.min().date(), valid_dates.max().date()
            period = st.date_input('Período', value=(start_date, end_date), min_value=start_date, max_value=end_date)
        else:
            st.info('Não há datas disponíveis para filtrar pelo critério selecionado.')
        filtered = data[data['sentiment'].isin(sentiments) & data['topic'].isin(topics)].copy()
        if period is not None and len(period) == 2:
            start_date, end_date = period
            if start_date > end_date:
                st.warning('A data inicial não pode ser posterior à final.')
                filtered = filtered.iloc[0:0]
            else:
                dates = filtered[date_col].dt.date
                filtered = filtered[(dates >= start_date) & (dates <= end_date)]
        st.caption('Indicadores calculados sobre os registros que atendem aos filtros selecionados.')
        total = len(filtered)
        classified = int((filtered['sentiment'] != 'não classificado').sum())
        positive = int((filtered['sentiment'] == 'positivo').sum())
        negative = int((filtered['sentiment'] == 'negativo').sum())
        neutral = int((filtered['sentiment'] == 'neutro').sum())
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric('Comentários', total)
        m2.metric('Classificados', classified)
        m3.metric('Positivos', f'{positive} ({positive/classified:.0%})' if classified else '0')
        m4.metric('Negativos', f'{negative} ({negative/classified:.0%})' if classified else '0')
        m5.metric('Neutros', f'{neutral} ({neutral/classified:.0%})' if classified else '0')
        if total == 0:
            st.warning('Nenhum comentário corresponde aos filtros.')
        else:
            c1, c2 = st.columns(2)
            with c1:
                st.subheader('Distribuição de sentimentos')
                st.bar_chart(filtered['sentiment'].value_counts().rename_axis('sentimento'))
            with c2:
                st.subheader('Distribuição por assunto')
                st.bar_chart(filtered['topic'].value_counts().rename_axis('assunto'))
            st.subheader('Sentimentos por assunto')
            cross = pd.crosstab(filtered['topic'], filtered['sentiment'])
            st.bar_chart(cross)
            st.dataframe(cross.reset_index().rename(columns={'topic': 'assunto'}), hide_index=True, use_container_width=True)
            dated = filtered.dropna(subset=['published_at']).copy()
            if not dated.empty:
                dated['mes'] = dated['published_at'].dt.to_period('M').astype(str)
                st.subheader('Evolução mensal por data de publicação')
                st.line_chart(dated.groupby(['mes', 'sentiment']).size().unstack(fill_value=0))
            else:
                st.info('Evolução temporal indisponível: comentários sem data de publicação.')
            st.subheader('Comentários detalhados')
            st.caption('A tabela pode conter texto original. Revise possíveis dados pessoais antes de compartilhar ou exportar.')
            display_columns = ['published_at', 'content', 'sentiment', 'topic', 'matched_terms', 'processed_at', 'post_url']
            st.dataframe(filtered[display_columns], hide_index=True, use_container_width=True)
            st.download_button(
                'Exportar resultados filtrados (CSV)',
                filtered[display_columns].to_csv(index=False).encode('utf-8-sig'),
                'sesgo_analise_filtrada.csv', 'text/csv',
            )
    if st.button('Atualizar indicadores'):
        st.rerun()


with t4:
    st.subheader('Comparação: IA multilíngue x regras demonstrativas')
    st.caption('Executa os dois métodos sobre os mesmos comentários, sem alterar a tabela analysis. Concordância entre métodos não equivale a acurácia; para medir acurácia é necessária rotulagem humana de referência.')
    source = pd.read_sql('SELECT id, content, published_at FROM comments ORDER BY id', engine)
    if source.empty:
        st.info('Importe comentários antes de comparar os métodos.')
    else:
        st.write(f'Comentários disponíveis: {len(source)}')
        max_rows = st.number_input('Quantidade máxima de comentários para comparar', min_value=1, max_value=len(source), value=min(len(source), 100), step=1)
        st.caption(f'A IA utiliza CPU e pode demorar. Modelo: {"disponível localmente" if modelo_local_disponivel() else "será baixado na primeira utilização"} ({MODEL_PATH}).')
        if st.button('Executar comparação', type='primary'):
            try:
                with st.spinner('Carregando modelo de IA...'):
                    model = get_nlp_model()
                selected = source.head(int(max_rows))
                results = []
                progress = st.progress(0, text='Comparando comentários...')
                for index, row in enumerate(selected.itertuples(index=False), start=1):
                    rules_sentiment, rules_topic = classify(row.content)
                    ai_sentiment, ai_topic = classify_nlp(row.content, model)
                    results.append({
                        'id': row.id,
                        'comentario': row.content,
                        'data_publicacao': row.published_at,
                        'regras': rules_sentiment,
                        'ia': ai_sentiment,
                        'assunto': rules_topic,
                        'concordam': rules_sentiment == ai_sentiment,
                    })
                    progress.progress(index / len(selected), text=f'Comparados: {index}/{len(selected)}')
                st.session_state['sesgo_comparison'] = pd.DataFrame(results)
                progress.empty()
            except Exception as exc:
                st.error(f'Falha na comparação: {exc}')
        comparison = st.session_state.get('sesgo_comparison')
        if comparison is not None and not comparison.empty:
            total_compared = len(comparison)
            agreed = int(comparison['concordam'].sum())
            disagreed = total_compared - agreed
            m1, m2, m3, m4 = st.columns(4)
            m1.metric('Comparados', total_compared)
            m2.metric('Concordância', f'{agreed / total_compared:.1%}')
            m3.metric('Concordâncias', agreed)
            m4.metric('Divergências', disagreed)
            c1, c2 = st.columns(2)
            with c1:
                st.subheader('Distribuição por método')
                counts = pd.DataFrame({
                    'Regras': comparison['regras'].value_counts(),
                    'IA': comparison['ia'].value_counts(),
                }).fillna(0).astype(int)
                st.bar_chart(counts)
            with c2:
                st.subheader('Matriz de concordância')
                matrix = pd.crosstab(comparison['regras'], comparison['ia'], rownames=['Regras'], colnames=['IA'])
                st.dataframe(matrix, use_container_width=True)
            st.subheader('Comentários com divergência')
            divergent = comparison.loc[~comparison['concordam'], ['comentario', 'regras', 'ia', 'assunto']]
            if divergent.empty:
                st.success('Os métodos concordaram em todos os comentários comparados.')
            else:
                st.dataframe(divergent, hide_index=True, use_container_width=True)
            st.subheader('Resultado completo')
            st.dataframe(comparison, hide_index=True, use_container_width=True)
            st.caption('A exportação contém o texto original dos comentários. Revise dados pessoais antes de compartilhar.')
            st.download_button(
                'Exportar comparação (CSV)',
                comparison.to_csv(index=False).encode('utf-8-sig'),
                'sesgo_comparacao_ia_regras.csv',
                mime='text/csv',
            )
            st.info('Para calcular precisão, recall, F1 e matriz de confusão contra a verdade, será necessário um conjunto de comentários rotulados manualmente.')
