-- Single observability table. Applied automatically on app startup (idempotent).
CREATE TABLE IF NOT EXISTS requests (
    id                BIGSERIAL PRIMARY KEY,
    api_key           TEXT,
    provider          TEXT,          -- 'openai' | 'anthropic' | 'gemini' | 'mock'
    model             TEXT,
    prompt_tokens     INT  DEFAULT 0,
    completion_tokens INT  DEFAULT 0,
    total_tokens      INT  DEFAULT 0,
    latency_ms        INT,
    cost_usd          NUMERIC(12,6) DEFAULT 0,
    status            INT,           -- HTTP status code
    cached            BOOLEAN DEFAULT FALSE,
    is_mock           BOOLEAN DEFAULT FALSE,
    error_message     TEXT,
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_requests_created  ON requests (created_at);
CREATE INDEX IF NOT EXISTS idx_requests_provider ON requests (provider);
