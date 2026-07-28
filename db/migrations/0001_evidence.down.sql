DROP INDEX IF EXISTS idx_evidence_bundles_question;
DROP INDEX IF EXISTS idx_evidence_bundles_discipline;
DROP INDEX IF EXISTS idx_evidence_items_authority;
DROP INDEX IF EXISTS idx_evidence_items_sha256;
DROP INDEX IF EXISTS idx_evidence_items_process;
DROP INDEX IF EXISTS idx_evidence_items_discipline;
DROP INDEX IF EXISTS idx_evidence_items_bundle;

DROP TABLE IF EXISTS evidence_bundles;
DROP TABLE IF EXISTS evidence_items;
