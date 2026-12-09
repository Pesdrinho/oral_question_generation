UPDATE evidence_bundles SET policy = 'corpus_anchored' WHERE policy IS NULL;
UPDATE evidence_bundles b
   SET anchor_evidence_id = (
       SELECT i.evidence_id FROM evidence_items i
        WHERE i.bundle_id = b.bundle_id AND NOT i.rejected
        ORDER BY i.evidence_id LIMIT 1
   )
 WHERE anchor_evidence_id IS NULL;

ALTER TABLE evidence_bundles
    ADD CONSTRAINT bundle_policy_valida CHECK (policy IN ('corpus_anchored', 'strict'));
ALTER TABLE evidence_bundles ALTER COLUMN policy SET NOT NULL;
ALTER TABLE evidence_bundles ALTER COLUMN anchor_evidence_id SET NOT NULL;
