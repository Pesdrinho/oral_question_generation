-- Evidências congeladas antes da geração.
--
-- Um bundle é o pacote probatório de uma execução: os itens recuperados e qual
-- deles é a âncora. Guardar isso permite reproduzir uma questão e auditar de
-- onde cada afirmação veio.

CREATE TABLE IF NOT EXISTS evidence_items (
    evidence_id         text        NOT NULL,
    bundle_id           text        NOT NULL,

    source_type         text        NOT NULL,
    authority_level     text        NOT NULL,
    verification_status text        NOT NULL,

    title               text        NOT NULL DEFAULT '',
    full_text           text        NOT NULL DEFAULT '',
    sha256              text        NOT NULL DEFAULT '',
    official_url        text,

    tribunal            text,
    process_number      text,
    decision_date       date,
    publication_date    date,
    judging_body        text,
    rapporteur          text,

    discipline          text,
    retrieved_at        timestamptz NOT NULL DEFAULT now(),
    supported_claims    jsonb       NOT NULL DEFAULT '[]'::jsonb,
    metadata            jsonb       NOT NULL DEFAULT '{}'::jsonb,
    rejected            boolean     NOT NULL DEFAULT false,

    PRIMARY KEY (bundle_id, evidence_id),

    -- Metadado processual não é fundamento jurídico: a regra vale no banco,
    -- não só no Pydantic, para que nenhuma outra via de escrita a contorne.
    CONSTRAINT evidence_metadata_nao_e_primaria
        CHECK (NOT (source_type = 'process_metadata' AND authority_level = 'official_primary')),

    -- Snippet de busca não pode ser promovido a fonte verificada.
    CONSTRAINT evidence_verificacao_exige_texto
        CHECK (verification_status NOT IN ('identity_verified', 'content_verified')
               OR length(full_text) > 0),

    CONSTRAINT evidence_primaria_exige_url
        CHECK (authority_level <> 'official_primary' OR official_url IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS evidence_bundles (
    bundle_id           text        PRIMARY KEY,
    discipline          text        NOT NULL,
    research_query      text        NOT NULL DEFAULT '',
    anchor_evidence_id  text        NOT NULL,
    generated_at        timestamptz NOT NULL DEFAULT now(),
    research_model      text        NOT NULL DEFAULT '',
    policy              text        NOT NULL DEFAULT 'corpus_anchored',
    policy_version      text        NOT NULL DEFAULT '1.0',
    question_id         text,

    CONSTRAINT bundle_policy_valida CHECK (policy IN ('corpus_anchored', 'strict'))
);

CREATE INDEX IF NOT EXISTS idx_evidence_items_bundle      ON evidence_items (bundle_id);
CREATE INDEX IF NOT EXISTS idx_evidence_items_discipline  ON evidence_items (discipline);
CREATE INDEX IF NOT EXISTS idx_evidence_items_process     ON evidence_items (process_number)
    WHERE process_number IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_evidence_items_sha256      ON evidence_items (sha256)
    WHERE sha256 <> '';
CREATE INDEX IF NOT EXISTS idx_evidence_items_authority   ON evidence_items (authority_level);

CREATE INDEX IF NOT EXISTS idx_evidence_bundles_discipline ON evidence_bundles (discipline);
CREATE INDEX IF NOT EXISTS idx_evidence_bundles_question   ON evidence_bundles (question_id)
    WHERE question_id IS NOT NULL;
