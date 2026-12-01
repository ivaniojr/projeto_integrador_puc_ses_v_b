#!/usr/bin/env python3
"""Gera dados totalmente sinteticos para testes do projeto SES-GO.
Somente biblioteca padrao; nao acessa Instagram nem banco de dados.
"""
import argparse
import csv
import hashlib
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

TOPICS = {
    'atendimento': ['atendimento', 'equipe de enfermagem', 'acolhimento', 'consulta medica'],
    'medicamentos': ['medicamentos', 'remedios', 'farmacia da unidade', 'distribuicao de medicamentos'],
    'exames': ['exames', 'agendamento de exames', 'resultado de exames', 'exame laboratorial'],
    'regulacao': ['regulacao de vagas', 'fila de vagas', 'leitos', 'encaminhamento'],
    'infraestrutura': ['estrutura da unidade', 'equipamentos', 'salas de espera', 'instalacoes'],
    'vacinacao': ['vacinacao', 'campanha de vacinas', 'posto de vacinacao', 'calendario vacinal'],
}
TEMPLATES = {
    'positivo': [
        'Parabens pelo {item}, equipe muito atenciosa!',
        'Otimo trabalho com {item}. Obrigado pelo cuidado.',
        'Excelente iniciativa sobre {item}; ajudou bastante.',
        'Gostei do {item}, atendimento eficiente e organizado.',
        'Agradeco pelas orientacoes sobre {item}.',
    ],
    'neutro': [
        'Quando sera divulgado o horario de {item}?',
        'Onde encontro informacoes sobre {item}?',
        'Gostaria de saber como funciona {item}.',
        'Qual o procedimento para consultar {item}?',
        'Existe algum calendario atualizado de {item}?',
    ],
    'negativo': [
        'Demora demais em {item}, precisa melhorar.',
        'Falta informacao sobre {item}, muito ruim.',
        'Problema recorrente com {item}; estou esperando resposta.',
        'Pessimo suporte em {item}, nao resolveu a situacao.',
        'Reclamacao: atraso e falta de organizacao em {item}.',
    ],
}
WEIGHTS = {
    'positivo': {'positivo': 0.62, 'neutro': 0.25, 'negativo': 0.13},
    'negativo': {'positivo': 0.13, 'neutro': 0.25, 'negativo': 0.62},
    'equilibrado': {'positivo': 1/3, 'neutro': 1/3, 'negativo': 1/3},
}

def main():
    parser = argparse.ArgumentParser(description='Gerador de comentarios sinteticos SES-GO')
    parser.add_argument('--quantidade', type=int, default=10000)
    parser.add_argument('--cenario', choices=['misto', 'equilibrado', 'positivo', 'negativo'], default='misto')
    parser.add_argument('--seed', type=int, default=20261116)
    parser.add_argument('--saida', default='dados_sinteticos')
    parser.add_argument('--publicacoes', type=int, default=250)
    args = parser.parse_args()
    if not 1 <= args.quantidade <= 1000000 or not 1 <= args.publicacoes <= 100000:
        parser.error('quantidade deve estar entre 1 e 1000000; publicacoes entre 1 e 100000')
    rng = random.Random(args.seed)
    out = Path(args.saida)
    out.mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 1, 1, 8, 0)
    end = datetime(2026, 11, 15, 23, 0)
    period_seconds = int((end-start).total_seconds())
    post_data = []
    topics = list(TOPICS)
    for p in range(args.publicacoes):
        date = start + timedelta(seconds=rng.randrange(period_seconds + 1))
        topic = topics[p % len(topics)]
        post_data.append({'post_id': f'POST_SIM_{p+1:05d}', 'data': date, 'assunto': topic,
                          'curtidas_publicacao': rng.randint(5, 2500),
                          'visualizacoes_simuladas': rng.randint(200, 50000)})
    post_data.sort(key=lambda x: x['data'])
    counts = Counter()
    with (out/'comentarios_importacao.csv').open('w', newline='', encoding='utf-8-sig') as f_in, \
         (out/'gabarito.csv').open('w', newline='', encoding='utf-8-sig') as f_gold, \
         (out/'publicacoes.csv').open('w', newline='', encoding='utf-8-sig') as f_posts:
        wi = csv.DictWriter(f_in, fieldnames=['id','comentario','post_url','data'])
        wg = csv.DictWriter(f_gold, fieldnames=['id','sentimento_esperado','assunto_esperado','curtidas_comentario','post_id','origem'])
        wp = csv.DictWriter(f_posts, fieldnames=['post_id','data','assunto','curtidas_publicacao','visualizacoes_simuladas','origem'])
        wi.writeheader(); wg.writeheader(); wp.writeheader()
        for p in post_data:
            wp.writerow({**{k:(v.isoformat(sep=' ') if isinstance(v,datetime) else v) for k,v in p.items()}, 'origem':'synthetic'})
        for i in range(args.quantidade):
            post = rng.choice(post_data)
            date = post['data'] + timedelta(seconds=rng.randrange(max(1,int((end-post['data']).total_seconds())+1)))
            if args.cenario == 'misto':
                # Muda a distribuicao conforme o trimestre, apenas para demonstracao.
                dist = (WEIGHTS['positivo'] if date.month <= 3 else
                        WEIGHTS['negativo'] if 4 <= date.month <= 6 else
                        WEIGHTS['equilibrado'] if 7 <= date.month <= 9 else
                        {'positivo':0.40,'neutro':0.30,'negativo':0.30})
            else:
                dist = WEIGHTS[args.cenario]
            sentiment = rng.choices(list(dist), weights=list(dist.values()), k=1)[0]
            topic = post['assunto'] if rng.random() < 0.7 else rng.choice(topics)
            item = rng.choice(TOPICS[topic])
            phrase = rng.choice(TEMPLATES[sentiment]).format(item=item)
            # Identificador sintetico unico; NAO e o ID do comentario armazenado no app.
            synthetic_id = f'SIM_{i+1:08d}'
            # URL ficticia, propositalmente nao e uma URL instagram.com real.
            post_url = f'https://example.invalid/synthetic/{post["post_id"]}'
            wi.writerow({'id':synthetic_id,'comentario':phrase,'post_url':post_url,'data':date.strftime('%Y-%m-%d %H:%M:%S')})
            wg.writerow({'id':synthetic_id,'sentimento_esperado':sentiment,'assunto_esperado':topic,
                         'curtidas_comentario':rng.randint(0,180), 'post_id':post['post_id'],'origem':'synthetic'})
            counts[sentiment] += 1
    print('Arquivos criados em:',out.resolve())
    print('Comentarios:',args.quantidade, 'Publicacoes:',args.publicacoes)
    print('Distribuicao:',dict(counts))
    print('ATENCAO: todos os dados sao sinteticos, nao representam comentarios reais.')

if __name__ == '__main__':
    main()
