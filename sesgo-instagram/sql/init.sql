CREATE TABLE IF NOT EXISTS social_accounts (
    id SERIAL PRIMARY KEY,
    platform TEXT NOT NULL CHECK (platform IN ('Instagram', 'Facebook', 'X')),
    profile_handle TEXT NOT NULL,
    profile_url TEXT NOT NULL DEFAULT '',
    admin_username TEXT NOT NULL DEFAULT '',
    admin_password_hash TEXT NOT NULL DEFAULT '',
    admin_password_masked TEXT NOT NULL DEFAULT 'Não informado (Acesso restrito à Gerência de Comunicação)',
    access_scope TEXT NOT NULL DEFAULT 'Gerência de Comunicação — SES-GO',
    connection_status TEXT NOT NULL DEFAULT 'homologacao_sintetica',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (platform, profile_handle)
);

CREATE TABLE IF NOT EXISTS terms (
    id SERIAL PRIMARY KEY,
    term TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('hashtag', 'expressao')),
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    external_id TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT 'Instagram',
    post_url TEXT,
    published_at TIMESTAMP,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'synthetic',
    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS analysis (
    comment_id TEXT PRIMARY KEY REFERENCES comments(id) ON DELETE CASCADE,
    sentiment TEXT NOT NULL,
    topic TEXT NOT NULL,
    matched_terms TEXT NOT NULL DEFAULT '',
    method TEXT NOT NULL DEFAULT 'regras',
    confidence REAL,
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO terms(term, kind) VALUES
    ('#saudegoias', 'hashtag'),
    ('#SUS', 'hashtag'),
    ('falta de medicamentos', 'expressao'),
    ('demora no atendimento', 'expressao'),
    ('fila de vagas', 'expressao'),
    ('campanha de vacinas', 'expressao')
ON CONFLICT DO NOTHING;

INSERT INTO social_accounts(platform, profile_handle, profile_url, admin_username, admin_password_masked, access_scope, connection_status, active) VALUES
    ('Instagram', '@saudegoias', 'https://www.instagram.com/saudegoias/', 'comunicacao.ig@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE),
    ('Facebook', '/saudegoias', 'https://www.facebook.com/saudegoias', 'comunicacao.fb@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE),
    ('X', '@saudegoias', 'https://x.com/saudegoias', 'comunicacao.x@saude.go.gov.br', 'Restrito à Gerência de Comunicação (Modo Sintético)', 'Gerência de Comunicação — SES-GO', 'homologacao_sintetica', TRUE)
ON CONFLICT DO NOTHING;
