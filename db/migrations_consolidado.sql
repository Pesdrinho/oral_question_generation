-- Migrations consolidadas — aplicar no SQL Editor do Supabase.
-- Gerado por db/migrate.py sql. Inclui o registro em schema_migrations,
-- então `python db/migrate.py status` reconhecerá o que foi aplicado.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     text PRIMARY KEY,
    name        text NOT NULL,
    checksum    text NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
);


-- ====================================================================
-- 0001_evidence
-- ====================================================================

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

INSERT INTO schema_migrations (version, name, checksum)
VALUES ('0001', 'evidence', '623c94eb1c2e6bcb')
ON CONFLICT (version) DO NOTHING;

-- ====================================================================
-- 0002_reference_corpus
-- ====================================================================

-- Corpus histórico de questões e anotação humana.
--
-- Duas origens com papéis opostos: provas reais (nível A) definem o alvo;
-- saídas reprovadas do próprio sistema (nível C) são exemplar negativo. A
-- calibração primária mede se o score separa A de C.

CREATE TABLE IF NOT EXISTS reference_questions (
    reference_id        text        PRIMARY KEY,
    discipline          text        NOT NULL,
    support_text        text        NOT NULL DEFAULT '',
    questions           jsonb       NOT NULL DEFAULT '[]'::jsonb,
    expected_answer     text,
    criteria            jsonb       NOT NULL DEFAULT '[]'::jsonb,

    human_quality_level text,
    origin              text        NOT NULL DEFAULT 'outro',
    difficulty          text,
    source              text,
    year                integer,
    tags                jsonb       NOT NULL DEFAULT '[]'::jsonb,

    fingerprint         text        NOT NULL,
    is_holdout          boolean     NOT NULL DEFAULT false,
    imported_at         timestamptz NOT NULL DEFAULT now(),
    metadata            jsonb       NOT NULL DEFAULT '{}'::jsonb,

    CONSTRAINT refq_nivel_valido
        CHECK (human_quality_level IS NULL OR human_quality_level IN ('A', 'B', 'C')),
    CONSTRAINT refq_origem_valida
        CHECK (origin IN ('prova_real', 'output_gerado', 'outro')),
    CONSTRAINT refq_ano_plausivel
        CHECK (year IS NULL OR (year BETWEEN 1900 AND 2100)),

    -- Saída reprovada do sistema não pode virar exemplar positivo.
    CONSTRAINT refq_output_gerado_nao_e_gold
        CHECK (NOT (origin = 'output_gerado' AND human_quality_level = 'A'))
);

-- Sustenta a importação idempotente: reimportar o mesmo material não duplica.
CREATE UNIQUE INDEX IF NOT EXISTS uq_reference_questions_fingerprint
    ON reference_questions (fingerprint);

CREATE INDEX IF NOT EXISTS idx_refq_discipline ON reference_questions (discipline);
CREATE INDEX IF NOT EXISTS idx_refq_level      ON reference_questions (human_quality_level);
CREATE INDEX IF NOT EXISTS idx_refq_holdout    ON reference_questions (is_holdout);
CREATE INDEX IF NOT EXISTS idx_refq_calibracao ON reference_questions (discipline, human_quality_level)
    WHERE is_holdout = false;

CREATE TABLE IF NOT EXISTS reference_question_embeddings (
    reference_id    text        NOT NULL REFERENCES reference_questions (reference_id) ON DELETE CASCADE,
    embedding_model text        NOT NULL,
    embedding       jsonb       NOT NULL,
    dimensions      integer     NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),

    -- Um embedding por questão e por modelo: permite trocar de modelo sem
    -- perder o anterior nem misturar espaços vetoriais na comparação.
    PRIMARY KEY (reference_id, embedding_model)
);

CREATE INDEX IF NOT EXISTS idx_refq_emb_model ON reference_question_embeddings (embedding_model);

CREATE TABLE IF NOT EXISTS human_quality_annotations (
    annotation_id   text        PRIMARY KEY,
    reference_id    text        REFERENCES reference_questions (reference_id) ON DELETE CASCADE,
    question_id     text,
    annotator       text        NOT NULL,

    -- Nota absoluta (0-100) e/ou preferência pareada. A calibração com pouco
    -- tempo de jurista usa preferência: é mais rápida e mais confiável.
    absolute_score  numeric(5,2),
    compared_to     text,
    preferred       text,

    notes           text,
    annotated_at    timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT hqa_alvo_definido
        CHECK (reference_id IS NOT NULL OR question_id IS NOT NULL),
    CONSTRAINT hqa_score_na_faixa
        CHECK (absolute_score IS NULL OR (absolute_score BETWEEN 0 AND 100)),
    CONSTRAINT hqa_preferencia_valida
        CHECK (preferred IS NULL OR preferred IN ('self', 'compared_to', 'tie'))
);

CREATE INDEX IF NOT EXISTS idx_hqa_reference ON human_quality_annotations (reference_id);
CREATE INDEX IF NOT EXISTS idx_hqa_annotator ON human_quality_annotations (annotator);

INSERT INTO schema_migrations (version, name, checksum)
VALUES ('0002', 'reference_corpus', '44a65ae553f6670e')
ON CONFLICT (version) DO NOTHING;

-- ====================================================================
-- 0003_quality_runs
-- ====================================================================

-- Resultados de avaliação de qualidade.
--
-- Cada execução de scoring vira uma linha em quality_evaluation_runs, com as
-- notas por dimensão e os gates em tabelas filhas. Guardar as versões
-- (score_version, benchmark_version) é o que torna um resultado reproduzível:
-- sem elas, não dá para saber com que régua a nota foi dada.

CREATE TABLE IF NOT EXISTS benchmark_versions (
    benchmark_version   text        PRIMARY KEY,
    description         text        NOT NULL DEFAULT '',
    calibration_count   integer     NOT NULL DEFAULT 0,
    holdout_count       integer     NOT NULL DEFAULT 0,
    frozen_at           timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    metrics             jsonb       NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS quality_evaluation_runs (
    run_id              text        PRIMARY KEY,
    question_id         text        NOT NULL,
    bundle_id           text,
    request_id          text,

    score_version       text        NOT NULL,
    benchmark_version   text,
    score_mode          text        NOT NULL DEFAULT 'shadow',

    quality_score       integer     NOT NULL,
    raw_quality_score   numeric(6,2) NOT NULL,
    confidence_score    numeric(4,3) NOT NULL,
    verdict             text        NOT NULL,

    evaluator_models    jsonb       NOT NULL DEFAULT '[]'::jsonb,
    recommendations     jsonb       NOT NULL DEFAULT '[]'::jsonb,
    unsupported_claims  jsonb       NOT NULL DEFAULT '[]'::jsonb,
    nearest_references  jsonb       NOT NULL DEFAULT '[]'::jsonb,

    regeneration_count  integer     NOT NULL DEFAULT 0,
    tokens_used         integer,
    estimated_cost_usd  numeric(10,6),
    duration_seconds    numeric(10,3),
    created_at          timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT qer_score_na_faixa      CHECK (quality_score BETWEEN 0 AND 100),
    CONSTRAINT qer_confianca_na_faixa  CHECK (confidence_score BETWEEN 0 AND 1),
    CONSTRAINT qer_veredicto_valido    CHECK (verdict IN ('apta', 'revisar', 'inaceitavel')),
    CONSTRAINT qer_modo_valido         CHECK (score_mode IN ('shadow', 'enforcing')),
    -- Limite de duas regenerações automáticas (§12.1 do plano).
    CONSTRAINT qer_regeneracao_limitada CHECK (regeneration_count BETWEEN 0 AND 2)
);

CREATE TABLE IF NOT EXISTS quality_dimension_scores (
    run_id          text        NOT NULL REFERENCES quality_evaluation_runs (run_id) ON DELETE CASCADE,
    dimension       text        NOT NULL,
    score           numeric(6,2) NOT NULL,
    weight          numeric(4,3) NOT NULL DEFAULT 0,
    confidence      numeric(4,3) NOT NULL DEFAULT 1,
    evaluator       text        NOT NULL DEFAULT 'deterministic',
    findings        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    recommendations jsonb       NOT NULL DEFAULT '[]'::jsonb,

    PRIMARY KEY (run_id, dimension),
    CONSTRAINT qds_score_na_faixa CHECK (score BETWEEN 0 AND 100),
    CONSTRAINT qds_peso_na_faixa  CHECK (weight BETWEEN 0 AND 1)
);

CREATE TABLE IF NOT EXISTS quality_gate_results (
    run_id      text        NOT NULL REFERENCES quality_evaluation_runs (run_id) ON DELETE CASCADE,
    gate_id     text        NOT NULL,
    passed      boolean     NOT NULL,
    blocking    boolean     NOT NULL DEFAULT true,
    reason      text,
    evidence    jsonb       NOT NULL DEFAULT '[]'::jsonb,

    PRIMARY KEY (run_id, gate_id),
    -- Gate reprovado sem motivo é inauditável.
    CONSTRAINT qgr_reprovacao_exige_motivo CHECK (passed OR reason IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_qer_question   ON quality_evaluation_runs (question_id);
CREATE INDEX IF NOT EXISTS idx_qer_bundle     ON quality_evaluation_runs (bundle_id)
    WHERE bundle_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_qer_verdict    ON quality_evaluation_runs (verdict);
CREATE INDEX IF NOT EXISTS idx_qer_version    ON quality_evaluation_runs (score_version);
CREATE INDEX IF NOT EXISTS idx_qer_created    ON quality_evaluation_runs (created_at DESC);

-- Gates reprovados são o que mais se consulta ao investigar um bloqueio.
CREATE INDEX IF NOT EXISTS idx_qgr_reprovados ON quality_gate_results (gate_id)
    WHERE passed = false;

INSERT INTO schema_migrations (version, name, checksum)
VALUES ('0003', 'quality_runs', 'b3b53ccc796c5097')
ON CONFLICT (version) DO NOTHING;
