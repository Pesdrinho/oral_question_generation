-- O bundle deixou de eleger uma âncora e de seguir uma política de evidência:
-- todas as fontes confiáveis entram no material com o mesmo peso.
--
-- As colunas ficam por compatibilidade com bundles antigos; só deixam de ser
-- obrigatórias para os novos.

ALTER TABLE evidence_bundles ALTER COLUMN anchor_evidence_id DROP NOT NULL;
ALTER TABLE evidence_bundles ALTER COLUMN policy DROP NOT NULL;
ALTER TABLE evidence_bundles DROP CONSTRAINT IF EXISTS bundle_policy_valida;
