"""Public Instagram comment collector. No login, bypass, or private endpoints."""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

POST_PATH = re.compile(r"^/(?:p|reel|tv)/([A-Za-z0-9_-]+)/?$")
PROFILE_PATH = re.compile(r"^/([A-Za-z0-9._]+)/?$")


def normalize_url(raw, allow_profile=False):
    raw = raw.strip()
    if raw.startswith('@'):
        raw = 'https://www.instagram.com/' + raw[1:] + '/'
    if not raw.startswith(('https://', 'http://')):
        raise ValueError('Use URL https://www.instagram.com/... ou @perfil')
    u = urlparse(raw)
    if u.scheme != 'https' or u.hostname not in ('instagram.com', 'www.instagram.com') or u.port is not None:
        raise ValueError('Somente URLs HTTPS de instagram.com são aceitas')
    m = POST_PATH.fullmatch(u.path)
    if m:
        kind = u.path.strip('/').split('/')[0]
        return f'https://www.instagram.com/{kind}/{m.group(1)}/', 'post'
    m = PROFILE_PATH.fullmatch(u.path)
    if allow_profile and m and m.group(1).lower() not in ('explore', 'accounts', 'stories', 'reels', 'direct'):
        return f'https://www.instagram.com/{m.group(1)}/', 'profile'
    raise ValueError('URL não suportada: ' + raw)


def pick(item, *keys):
    for k in keys:
        value = item.get(k)
        if value is not None and value != '':
            return value
    return None


def normalize_item(item, default_url):
    if not isinstance(item, dict):
        return None
    body = pick(item, 'text', 'commentText', 'comment', 'content')
    if isinstance(body, dict):
        body = pick(body, 'text', 'content')
    if not isinstance(body, str) or not body.strip():
        return None
    url = pick(item, 'postUrl', 'post_url', 'url', 'inputUrl', 'postLink') or default_url
    try:
        url, kind = normalize_url(str(url))
    except ValueError:
        url = default_url if default_url else ''
    timestamp = pick(item, 'timestamp', 'createdAt', 'created_at', 'date', 'publishedAt', 'published_at')
    if isinstance(timestamp, (int, float)):
        timestamp = datetime.fromtimestamp(timestamp / (1000 if timestamp > 1e11 else 1), timezone.utc).isoformat()
    comment_id = pick(item, 'id', 'commentId', 'comment_id', 'pk')
    # Preserve existing Streamlit import hash semantics: raw id | post URL | content.
    raw_id = str(comment_id) if comment_id is not None else ''
    content = body.strip()
    ident = hashlib.sha256((raw_id + '|' + url + '|' + content).encode('utf-8')).hexdigest()
    return {'id': ident, 'comentario': content, 'post_url': url, 'data': str(timestamp or ''), 'source': 'instagram_public', 'external_comment_id': raw_id}


def collect_apify(urls, limit, token):
    if not token:
        raise RuntimeError('APIFY_TOKEN não configurado')
    # Official Apify-maintained actor supports direct post/reel URLs, not profile handles.
    for u in urls:
        _, kind = normalize_url(u)
        if kind != 'post':
            raise ValueError('O ator Apify selecionado exige URLs de posts/reels')
    endpoint = 'https://api.apify.com/v2/acts/apify~instagram-comment-scraper/run-sync-get-dataset-items'
    response = requests.post(endpoint, headers={'Authorization': f'Bearer {token}'},
                             params={'timeout': 240}, json={'directUrls': urls, 'resultsLimit': limit}, timeout=270)
    response.raise_for_status()
    items = response.json()
    if not isinstance(items, list):
        raise RuntimeError('Resposta inesperada do provedor; verifique status e limite de execução')
    return [r for item in items if (r := normalize_item(item, urls[0] if len(urls) == 1 else ''))]


def collect_browser(urls, limit):
    """Best effort: only text visible on public page, no login or hidden APIs."""
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale='pt-BR', viewport={'width': 1280, 'height': 900})
            for url in urls:
                page.goto(url, wait_until='domcontentloaded', timeout=30000)
                page.wait_for_timeout(1500)
                # Public UI only; avoid login prompts, scrolling loops and private requests.
                if page.locator('input[name="username"]').count():
                    print('AVISO: login exigido; pulando ' + url, file=sys.stderr)
                    continue
                # Instagram markup changes often. Extract only clearly visible comment-like elements.
                selectors = ['article ul li', 'article [role="listitem"]']
                seen = set()
                for selector in selectors:
                    for el in page.locator(selector).all()[:limit]:
                        if not el.is_visible():
                            continue
                        spans = el.locator('span')
                        texts = [x.strip() for x in spans.all_text_contents() if x.strip()]
                        if not texts:
                            continue
                        content = max(texts, key=len)
                        if len(content) < 3 or content in seen:
                            continue
                        seen.add(content)
                        record = normalize_item({'text': content}, url)
                        if record:
                            results.append(record)
                        if len(seen) >= limit:
                            break
                    if seen:
                        break
                if not seen:
                    print('AVISO: nenhum comentário público identificável em ' + url, file=sys.stderr)
        finally:
            browser.close()
    return results


def save_csv(rows, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ['id', 'comentario', 'post_url', 'data', 'source', 'external_comment_id']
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
    # SQLAlchemy URL can use postgresql+psycopg2; libpq expects postgresql.
    dsn = dsn.replace('postgresql+psycopg2://', 'postgresql://', 1)
    from urllib.parse import urlsplit, unquote
    from datetime import datetime
    def parsed_date(value):
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).replace(tzinfo=None)
        except ValueError:
            return None
    values = [(r['id'], r['post_url'], parsed_date(r['data']), r['comentario'], 'instagram_public') for r in rows]
    with psycopg2.connect(dsn) as con:
        with con.cursor() as cur:
            execute_values(cur, '''INSERT INTO comments(id,post_url,published_at,content,source)
                VALUES %s ON CONFLICT (id) DO NOTHING''', values)
            return cur.rowcount


def main():
    parser = argparse.ArgumentParser(description='Coletor híbrido de comentários públicos do Instagram')
    parser.add_argument('--provider', choices=['browser', 'apify'], default='browser')
    parser.add_argument('--url', action='append', required=True, help='URL de publicação; repetir para múltiplas URLs')
    parser.add_argument('--limit', type=int, default=30, help='Limite por publicação (1-200)')
    parser.add_argument('--output', default='/output/comentarios.csv')
    parser.add_argument('--db', action='store_true', help='Gravar também na tabela comments do PostgreSQL')
    args = parser.parse_args()
    if not 1 <= args.limit <= 200:
        parser.error('--limit deve estar entre 1 e 200')
    try:
        urls = list(dict.fromkeys(normalize_url(x)[0] for x in args.url))
        if args.provider == 'apify':
            rows = collect_apify(urls, args.limit, os.getenv('APIFY_TOKEN'))
        else:
            rows = collect_browser(urls, args.limit)
        rows = list({r['id']: r for r in rows}.values())
        save_csv(rows, args.output)
        print(f'Coletados {len(rows)} comentários; CSV: {args.output}')
        if args.db:
            print(f'Novos registros inseridos no PostgreSQL: {save_db(rows)}')
    except Exception as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
