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
