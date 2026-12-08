CREATE TABLE IF NOT EXISTS deliveries (
    codigo_rastreio VARCHAR(32) PRIMARY KEY,
    nota_fiscal VARCHAR(64),
    pedido_cliente VARCHAR(64),
    destinatario_nome VARCHAR(255),
    destinatario_cidade VARCHAR(128),
    destinatario_uf CHAR(2),
    origem_cidade VARCHAR(128),
    origem_uf CHAR(2),
    peso_kg NUMERIC(12, 2),
    volumes INTEGER,
    valor_mercadoria NUMERIC(14, 2),
    valor_frete NUMERIC(14, 2),
    status VARCHAR(64) NOT NULL,
    previsao_entrega DATE,
    entregue_em TIMESTAMPTZ,
    criado_em TIMESTAMPTZ NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL,
    extra_data JSONB DEFAULT '{}'::jsonb,
    synced_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS occurrences (
    id SERIAL PRIMARY KEY,
    codigo_rastreio VARCHAR(32) NOT NULL REFERENCES deliveries(codigo_rastreio) ON DELETE CASCADE,
    tipo VARCHAR(64) NOT NULL,
    descricao TEXT NOT NULL,
    local VARCHAR(255),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_occurrence UNIQUE (codigo_rastreio, tipo, ocorrido_em, descricao)
);

CREATE INDEX IF NOT EXISTS idx_deliveries_status ON deliveries(status);
CREATE INDEX IF NOT EXISTS idx_deliveries_atualizado_em ON deliveries(atualizado_em DESC);
CREATE INDEX IF NOT EXISTS idx_occurrences_rastreio ON occurrences(codigo_rastreio, ocorrido_em ASC);