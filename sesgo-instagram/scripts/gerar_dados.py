#!/usr/bin/env python3
"""Gerador de dados sintéticos multicanal (Instagram, Facebook e X) — SES-GO.

Utilizado na fase de homologação acadêmica do Projeto Integrador V-B (PUC Goiás),
uma vez que o acesso administrativo às contas governamentais oficiais da SES-GO é
restrito à Gerência de Comunicação institucional.

Usa apenas a biblioteca padrão do Python e nunca publica datasets no repositório Git.
"""
import argparse
import csv
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

TOPICS = {
    'atendimento': [
        'atendimento hospitalar',
        'equipe de enfermagem',
        'acolhimento na recepcao',
        'consulta medica',
    ],
    'medicamentos': [
        'medicamentos de alto custo',
        'remedios na farmacia estadual',
        'farmacia da unidade',
        'distribuicao de medicamentos',
    ],
    'exames': [
        'exames de imagem',
        'agendamento de exames',
        'resultado de exames',
        'exame laboratorial',
    ],
    'regulacao': [
        'regulacao de vagas',
        'fila de vagas',
        'leitos de internacao',
        'encaminhamento pela regulacao',
    ],
    'infraestrutura': [
        'estrutura da unidade',
        'equipamentos hospitalares',
        'salas de espera climatizadas',
        'instalacoes do hospital',
    ],
    'vacinacao': [
        'vacinacao infantil',
        'campanha de vacinas',
        'posto de vacinacao',
        'calendario vacinal',
    ],
}

TEMPLATES = {
    'positivo': [
        'Parabens pelo cuidado com {item}, equipe muito atenciosa! #saudegoias #SUS',
        'Otimo trabalho na area de {item}. Obrigado pelo respeito ao cidadao.',
        'Excelente iniciativa sobre {item}; ajudou bastante minha familia hoje.',
        'Gostei muito de {item}, servico eficiente e bem organizado. #SUS',
        'Agradeco pelas orientacoes claras sobre {item} nos canais da #saudegoias.',
    ],
    'neutro': [
        'Quando sera divulgado o novo horario para {item}?',
        'Onde encontro informacoes atualizadas sobre {item} no portal? #saudegoias',
        'Gostaria de saber quais documentos levar para {item}.',
        'Qual o procedimento oficial para acompanhar {item} pelo #SUS?',
        'Existe algum cronograma regional previsto para {item} neste mes?',
    ],
    'negativo': [
        'Demora excessiva em {item}, estamos aguardando retorno ha semanas e precisa melhorar urgente. #saudegoias',
        'Falta transparencia e suporte em {item}, situacao muito ruim para os pacientes que dependem do servico.',
        'Problema recorrente com {item}: muita fila de espera e dificuldade de atendimento na unidade.',
        'Pessima experiencia com {item}, infelizmente ainda nao resolveram nossa solicitacao no sistema. #SUS',
        'Reclamacao: atraso constante e falta de previsao em {item}, prejudicando quem mais precisa.',
    ],
}

TERM_SNIPPETS = {
    'medicamentos': ' Relato sobre falta de medicamentos na retirada.',
    'atendimento': ' Relato sobre demora no atendimento presencial.',
    'regulacao': ' Relato sobre fila de vagas no complexo regulador.',
    'vacinacao': ' Duvida sobre campanha de vacinas no municipio.',
}

WEIGHTS = {
    'positivo': {'positivo': 0.62, 'neutro': 0.25, 'negativo': 0.13},
    'negativo': {'positivo': 0.13, 'neutro': 0.25, 'negativo': 0.62},
    'equilibrado': {'positivo': 1 / 3, 'neutro': 1 / 3, 'negativo': 1 / 3},
}

PLATFORM_WEIGHTS = {
    'Instagram': 0.50,
    'Facebook': 0.30,
    'X': 0.20,
}

PLATFORM_URL_PREFIX = {
    'Instagram': 'https://example.invalid/instagram/saudegoias/p/',
    'Facebook': 'https://example.invalid/facebook/saudegoias/posts/',
    'X': 'https://example.invalid/x/saudegoias/status/',
}


def generate_records(
    quantidade=2000,
    cenario='misto',
    seed=20261116,
    publicacoes=250,
    plataformas=('Instagram', 'Facebook', 'X'),
):
    """Gera listas de dicionários (comentários, gabarito e publicações) em memória."""
    rng = random.Random(seed)
    valid_platforms = [p for p in plataformas if p in PLATFORM_WEIGHTS] or ['Instagram', 'Facebook', 'X']
    p_weights = [PLATFORM_WEIGHTS[p] for p in valid_platforms]

    start = datetime(2026, 1, 1, 8, 0)
    end = datetime(2026, 11, 25, 22, 0)
    period_seconds = int((end - start).total_seconds())

    topics = list(TOPICS.keys())
    post_data = []
    for idx in range(publicacoes):
        date = start + timedelta(seconds=rng.randrange(period_seconds + 1))
        topic = topics[idx % len(topics)]
        platform = rng.choices(valid_platforms, weights=p_weights, k=1)[0]
        post_id = f'POST_SIM_{idx + 1:05d}'
        post_data.append({
            'post_id': post_id,
            'plataforma': platform,
            'post_url': f'{PLATFORM_URL_PREFIX[platform]}{post_id}',
            'data': date,
            'assunto': topic,
            'curtidas_publicacao': rng.randint(10, 3200),
            'visualizacoes_simuladas': rng.randint(250, 65000),
        })
    post_data.sort(key=lambda x: x['data'])

    comments = []
    gold = []
    for i in range(quantidade):
        post = rng.choice(post_data)
        remaining = max(1, int((end - post['data']).total_seconds()))
        date = post['data'] + timedelta(seconds=rng.randrange(remaining + 1))

        if cenario == 'misto':
            dist = (
                WEIGHTS['positivo'] if date.month <= 3 else
                WEIGHTS['negativo'] if 4 <= date.month <= 6 else
                WEIGHTS['equilibrado'] if 7 <= date.month <= 9 else
                {'positivo': 0.36, 'neutro': 0.24, 'negativo': 0.40}
            )
        else:
            dist = WEIGHTS[cenario]

        sentiment = rng.choices(list(dist.keys()), weights=list(dist.values()), k=1)[0]
        topic = post['assunto'] if rng.random() < 0.75 else rng.choice(topics)
        item = rng.choice(TOPICS[topic])
        phrase = rng.choice(TEMPLATES[sentiment]).format(item=item)
        if sentiment == 'negativo' and topic in TERM_SNIPPETS and rng.random() < 0.45:
            phrase += TERM_SNIPPETS[topic]

        synthetic_id = f'SIM_{i + 1:08d}'
        platform = post['plataforma']
        source_tag = f'synthetic_{platform.lower()}'
        published_str = date.strftime('%Y-%m-%d %H:%M:%S')

        comments.append({
            'id': synthetic_id,
            'plataforma': platform,
            'comentario': phrase,
            'post_url': post['post_url'],
            'data': published_str,
            'source': source_tag,
        })
        gold.append({
            'id': synthetic_id,
            'plataforma': platform,
            'sentimento_esperado': sentiment,
            'assunto_esperado': topic,
            'curtidas_comentario': rng.randint(0, 180),
            'post_id': post['post_id'],
            'origem': source_tag,
        })

    posts_formatted = [
        {
            'post_id': p['post_id'],
            'plataforma': p['plataforma'],
            'post_url': p['post_url'],
            'data': p['data'].strftime('%Y-%m-%d %H:%M:%S'),
            'assunto': p['assunto'],
            'curtidas_publicacao': p['curtidas_publicacao'],
            'visualizacoes_simuladas': p['visualizacoes_simuladas'],
            'origem': 'synthetic',
        }
        for p in post_data
    ]
    return comments, gold, posts_formatted


def main():
    parser = argparse.ArgumentParser(description='Gerador de comentários sintéticos multicanal SES-GO')
    parser.add_argument('--quantidade', type=int, default=5000)
    parser.add_argument('--cenario', choices=['misto', 'equilibrado', 'positivo', 'negativo'], default='misto')
    parser.add_argument('--seed', type=int, default=20261116)
    parser.add_argument('--saida', default='data/sintetico')
    parser.add_argument('--publicacoes', type=int, default=250)
    args = parser.parse_args()

    if not 1 <= args.quantidade <= 1000000 or not 1 <= args.publicacoes <= 100000:
        parser.error('quantidade deve estar entre 1 e 1000000; publicacoes entre 1 e 100000')

    comments, gold, posts = generate_records(
        quantidade=args.quantidade,
        cenario=args.cenario,
        seed=args.seed,
        publicacoes=args.publicacoes,
    )

    out = Path(args.saida)
    out.mkdir(parents=True, exist_ok=True)

    with (out / 'comentarios_importacao.csv').open('w', newline='', encoding='utf-8-sig') as f_in, \
         (out / 'gabarito.csv').open('w', newline='', encoding='utf-8-sig') as f_gold, \
         (out / 'publicacoes.csv').open('w', newline='', encoding='utf-8-sig') as f_posts:
        wi = csv.DictWriter(f_in, fieldnames=['id', 'plataforma', 'comentario', 'post_url', 'data', 'source'])
        wg = csv.DictWriter(f_gold, fieldnames=['id', 'plataforma', 'sentimento_esperado', 'assunto_esperado', 'curtidas_comentario', 'post_id', 'origem'])
        wp = csv.DictWriter(f_posts, fieldnames=['post_id', 'plataforma', 'post_url', 'data', 'assunto', 'curtidas_publicacao', 'visualizacoes_simuladas', 'origem'])
        wi.writeheader()
        wg.writeheader()
        wp.writeheader()
        wi.writerows(comments)
        wg.writerows(gold)
        wp.writerows(posts)

    by_sentiment = Counter(g['sentimento_esperado'] for g in gold)
    by_platform = Counter(c['plataforma'] for c in comments)
    print('Arquivos criados localmente em:', out.resolve())
    print('Total de comentários:', len(comments), '| Publicações:', len(posts))
    print('Por rede social:', dict(by_platform))
    print('Por sentimento:', dict(by_sentiment))
    print('NOTA: Base sintética local para homologação (não enviada ao Git).')


if __name__ == '__main__':
    main()
