CREATE TABLE IF NOT EXISTS terms (id SERIAL PRIMARY KEY, term TEXT NOT NULL UNIQUE, kind TEXT NOT NULL CHECK (kind IN ('hashtag','expressao')), active BOOLEAN NOT NULL DEFAULT TRUE);
CREATE TABLE IF NOT EXISTS comments (id TEXT PRIMARY KEY, post_url TEXT, published_at TIMESTAMP, content TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'csv', imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS analysis (comment_id TEXT PRIMARY KEY REFERENCES comments(id) ON DELETE CASCADE, sentiment TEXT NOT NULL, topic TEXT NOT NULL, matched_terms TEXT NOT NULL DEFAULT '', processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
INSERT INTO terms(term,kind) VALUES ('#saudegoias','hashtag'),('falta de medicamentos','expressao'),('demora no atendimento','expressao') ON CONFLICT DO NOTHING;
