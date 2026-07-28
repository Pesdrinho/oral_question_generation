DROP INDEX IF EXISTS idx_hqa_annotator;
DROP INDEX IF EXISTS idx_hqa_reference;
DROP TABLE IF EXISTS human_quality_annotations;

DROP INDEX IF EXISTS idx_refq_emb_model;
DROP TABLE IF EXISTS reference_question_embeddings;

DROP INDEX IF EXISTS idx_refq_calibracao;
DROP INDEX IF EXISTS idx_refq_holdout;
DROP INDEX IF EXISTS idx_refq_level;
DROP INDEX IF EXISTS idx_refq_discipline;
DROP INDEX IF EXISTS uq_reference_questions_fingerprint;
DROP TABLE IF EXISTS reference_questions;
