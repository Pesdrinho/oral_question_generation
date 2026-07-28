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
