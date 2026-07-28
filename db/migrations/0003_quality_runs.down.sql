DROP INDEX IF EXISTS idx_qgr_reprovados;
DROP INDEX IF EXISTS idx_qer_created;
DROP INDEX IF EXISTS idx_qer_version;
DROP INDEX IF EXISTS idx_qer_verdict;
DROP INDEX IF EXISTS idx_qer_bundle;
DROP INDEX IF EXISTS idx_qer_question;

DROP TABLE IF EXISTS quality_gate_results;
DROP TABLE IF EXISTS quality_dimension_scores;
DROP TABLE IF EXISTS quality_evaluation_runs;
DROP TABLE IF EXISTS benchmark_versions;
