"""Coletor público multicanal (Instagram, Facebook e X) — Sem login automatizado nem contorno de bloqueios."""
import argparse
import csv
import hashlib
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

INSTAGRAM_POST_PATH = re.compile(r'^/(?:p|reel|tv)/([A-Za-z0-9_-]+)/?$')
X_STATUS_PATH = re.compile(r'^/([A-Za-z0-9_]+)/status/([0-9]+)/?$')


def normalize_url(raw):
    raw = raw.strip()
    if not raw.startswith(('https://', 'http://')):
        raise ValueError('Informe uma URL completa iniciada por https://')
    u = urlparse(raw)
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or u.port is not None:
        raise ValueError('Somente URLs HTTPS padrão são aceitas')

    if host in ('instagram.com', 'www.instagram.com'):
        m = INSTAGRAM_POST_PATH.fullmatch(u.path)
        if not m:
            raise ValueError('Para Instagram, informe URL pública de post/reel (/p/... ou /reel/...)')
        kind = u.path.strip('/').split('/')[0]
        return f'https://www.instagram.com/{kind}/{m.group(1)}/', 'Instagram'

    if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com'):
        m = X_STATUS_PATH.fullmatch(u.path)
        if not m:
            raise ValueError('Para X, informe URL pública de publicação (/perfil/status/ID)')
        return f'https://x.com/{m.group(1)}/status/{m.group(2)}', 'X'

    if host in ('facebook.com', 'www.facebook.com'):
        if len(u.path.strip('/')) < 3:
            raise ValueError('Para Facebook, informe URL pública específica da publicação')
        return f'https://www.facebook.com{u.path}', 'Facebook'

    raise ValueError('Domínio não suportado (use instagram.com, facebook.com ou x.com): ' + raw)


def pick(item, *keys):
    for k in keys:
        value = item.get(k)
        if value is not None and value != '':
            return value
    return None


def normalize_item(item, default_url, default_platform='Instagram'):
    if not isinstance(item, dict):
        return None
    body = pick(item, 'text', 'commentText', 'comment', 'content')
    if isinstance(body, dict):
        body = pick(body, 'text', 'content')
    if not isinstance(body, str) or not body.strip():
        return None

    url = pick(item, 'postUrl', 'post_url', 'url', 'inputUrl', 'postLink') or default_url
    platform = default_platform
    try:
        url, platform = normalize_url(str(url))
    except ValueError:
        url = default_url if default_url else ''

    timestamp = pick(item, 'timestamp', 'createdAt', 'created_at', 'date', 'publishedAt', 'published_at')
    if isinstance(timestamp, (int, float)):
        timestamp = datetime.fromtimestamp(timestamp / (1000 if timestamp > 1e11 else 1), timezone.utc).isoformat()

    comment_id = pick(item, 'id', 'commentId', 'comment_id', 'pk')
    raw_id = str(comment_id) if comment_id is not None else ''
    content = body.strip()
    ident = hashlib.sha256(f'{raw_id}|{url}|{content}'.encode('utf-8')).hexdigest()
    return {
        'id': ident,
        'plataforma': platform,
        'comentario': content,
        'post_url': url,
        'data': str(timestamp or ''),
        'source': f'{platform.lower()}_public',
        'external_comment_id': raw_id,
    }


def collect_apify(url_entries, limit, token):
    if not token:
        raise RuntimeError('APIFY_TOKEN não configurado')
    ig_urls = [u for u, plat in url_entries if plat == 'Instagram']
    if not ig_urls:
        raise ValueError('O provedor Apify configurado suporta apenas URLs públicas de posts/reels do Instagram')
    endpoint = 'https://api.apify.com/v2/acts/apify~instagram-comment-scraper/run-sync-get-dataset-items'
    response = requests.post(
        endpoint,
        headers={'Authorization': f'Bearer {token}'},
        params={'timeout': 240},
        json={'directUrls': ig_urls, 'resultsLimit': limit},
        timeout=270,
    )
    response.raise_for_status()
    items = response.json()
    if not isinstance(items, list):
        raise RuntimeError('Resposta inesperada do provedor; verifique status e limite de execução')
    default_u = ig_urls[0] if len(ig_urls) == 1 else ''
    return [r for item in items if (r := normalize_item(item, default_u, 'Instagram'))]


def collect_browser(url_entries, limit):
    """Extrai somente elementos públicos visíveis sem login e sem contornar controles da plataforma."""
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale='pt-BR', viewport={'width': 1280, 'height': 900})
            for url, platform in url_entries:
                page.goto(url, wait_until='domcontentloaded', timeout=30000)
                page.wait_for_timeout(1500)
                if page.locator('input[name="username"], input[name="email"], input[autocomplete="username"]').count():
                    print(f'AVISO: autenticação exigida pela plataforma ({platform}); pulando {url}', file=sys.stderr)
                    continue
                selectors = ['article ul li', 'article [role="listitem"]', '[data-testid="tweetText"]']
                seen = set()
                for selector in selectors:
                    for el in page.locator(selector).all()[:limit]:
                        if not el.is_visible():
                            continue
                        texts = [x.strip() for x in el.locator('span').all_text_contents() if x.strip()]
                        if not texts:
                            raw_txt = el.inner_text().strip()
                            texts = [raw_txt] if raw_txt else []
                        if not texts:
                            continue
                        content = max(texts, key=len)
                        if len(content) < 3 or content in seen:
                            continue
                        seen.add(content)
                        record = normalize_item({'text': content}, url, platform)
                        if record:
                            results.append(record)
                        if len(seen) >= limit:
                            break
                    if seen:
                        break
                if not seen:
                    print(f'AVISO: nenhum comentário público visível sem login em {url}', file=sys.stderr)
        finally:
            browser.close()
    return results


def save_csv(rows, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ['id', 'plataforma', 'comentario', 'post_url', 'data', 'source', 'external_comment_id']
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def save_db(rows):
    import psycopg2
    from psycopg2.extras import execute_values

    if not rows:
        return 0
    dsn = os.environ.get('DATABASE_URL', '')
    if not dsn:
        raise RuntimeError('DATABASE_URL não configurado')
    dsn = dsn.replace('postgresql+psycopg2://', 'postgresql://', 1)

    def parsed_date(value):
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).replace(tzinfo=None)
        except ValueError:
            return None

    values = [
        (
            r['id'],
            r.get('external_comment_id', ''),
            r.get('plataforma', 'Instagram'),
            r['post_url'],
            parsed_date(r['data']),
            r['comentario'],
            r.get('source', 'public_collector'),
        )
        for r in rows
    ]
    with psycopg2.connect(dsn) as con:
        with con.cursor() as cur:
            execute_values(
                cur,
                """INSERT INTO comments(id, external_id, platform, post_url, published_at, content, source)
                   VALUES %s ON CONFLICT (id) DO NOTHING""",
                values,
            )
            return cur.rowcount


def main():
    parser = argparse.ArgumentParser(description='Coletor público multicanal (Instagram, Facebook e X)')
    parser.add_argument('--provider', choices=['browser', 'apify'], default='browser')
    parser.add_argument('--url', action='append', required=True, help='URL pública da postagem; repetir para múltiplas URLs')
    parser.add_argument('--limit', type=int, default=30, help='Limite por publicação (1-200)')
    parser.add_argument('--output', default='/output/comentarios.csv')
    parser.add_argument('--db', action='store_true', help='Inserir também na tabela comments do PostgreSQL')
    args = parser.parse_args()
    if not 1 <= args.limit <= 200:
        parser.error('--limit deve estar entre 1 e 200')
    try:
        entries = []
        seen_urls = set()
        for raw_u in args.url:
            norm_u, plat = normalize_url(raw_u)
            if norm_u not in seen_urls:
                seen_urls.add(norm_u)
                entries.append((norm_u, plat))
        if args.provider == 'apify':
            rows = collect_apify(entries, args.limit, os.getenv('APIFY_TOKEN'))
        else:
            rows = collect_browser(entries, args.limit)
        rows = list({r['id']: r for r in rows}.values())
        save_csv(rows, args.output)
        print(f'Coletados {len(rows)} comentários; arquivo local salvo em: {args.output}')
        if args.db:
            print(f'Novos registros inseridos no PostgreSQL: {save_db(rows)}')
    except Exception as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
