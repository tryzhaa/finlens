CREATE EXTENSION IF NOT EXISTS vector SCHEMA public;

-- One row per distinct file content.
CREATE TABLE IF NOT EXISTS documents (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_hash      text NOT NULL UNIQUE,
    pages          int NOT NULL,
    status         text NOT NULL CHECK (status IN ('extracted', 'failed')),
    model          text NOT NULL,
    prompt_version text NOT NULL
);

-- One row per arrival. The same file received twice is what duplicate detection looks for.
CREATE TABLE IF NOT EXISTS receipts (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    filename    text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, filename)
);

CREATE TABLE IF NOT EXISTS invoices (
    document_id  bigint PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    number       text NOT NULL,
    vendor       text NOT NULL,
    vendor_gstin text,
    issue_date   date NOT NULL,
    due_date     date NOT NULL,
    currency     text NOT NULL,
    subtotal     numeric(14, 2) NOT NULL,
    cgst         numeric(14, 2) NOT NULL,
    sgst         numeric(14, 2) NOT NULL,
    igst         numeric(14, 2) NOT NULL,
    total        numeric(14, 2) NOT NULL,
    bank_account text,
    po_number    text
);

-- Originals behind the placeholders. The read-only role for questions must not be granted this table.
CREATE TABLE IF NOT EXISTS pii (
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    token       text NOT NULL,
    kind        text NOT NULL,
    value       text NOT NULL,
    PRIMARY KEY (document_id, token)
);

-- One chunk per page, masked, for search.
CREATE TABLE IF NOT EXISTS pages (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page        int NOT NULL,
    text        text NOT NULL,
    embedding   vector(768) NOT NULL,
    UNIQUE (document_id, page)
);
