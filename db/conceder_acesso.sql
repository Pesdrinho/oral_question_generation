-- Torna as tabelas visíveis à API do Supabase.
--
-- CAUSA CONFIRMADA
--
-- A chave configurada em `SUPABASE_SERVICE_KEY` não é uma service key: o JWT
-- traz `"role": "anon"`. O PostgREST só expõe tabela sobre a qual o papel da
-- requisição tem privilégio — sem GRANT a tabela é invisível, e o erro
-- (PGRST205) é idêntico ao de "não existe".
--
-- As tabelas antigas (`documents`, `legal_documents`) respondem porque foram
-- criadas com acesso ao papel `anon`. As dez novas não, e a primeira versão
-- deste script concedeu apenas ao `service_role`, de propósito.
--
-- Há dois caminhos. O primeiro é o correto.

-- ============================================================================
-- CAMINHO 1 (recomendado) — usar a chave certa
-- ============================================================================
--
-- Nenhum SQL é necessário: os GRANTs ao `service_role` já foram aplicados.
-- Basta trocar o valor de `SUPABASE_SERVICE_KEY` no `.env` pela service key
-- real da instância.
--
-- Numa instância auto-hospedada, ela é o JWT assinado com o mesmo segredo e
-- `"role": "service_role"` — normalmente na variável SERVICE_ROLE_KEY do
-- docker-compose ou do .env do próprio Supabase.
--
-- Por que este é o caminho certo: hoje o pipeline inteiro roda com a chave
-- pública. Isso significa que quem tiver essa chave lê a base vetorial. As
-- tabelas novas guardam material probatório, anotação humana e resultado de
-- avaliação — dados que não deveriam estar ao alcance de uma chave pública.
--
-- Confira depois com:
--     .venv/bin/python db/migrate.py status

-- ============================================================================
-- CAMINHO 2 — conceder ao papel anon
-- ============================================================================
--
-- Use só se a instância for privada (atrás do seu domínio, sem exposição
-- externa) e você aceitar que a chave pública leia estas tabelas. É o mesmo
-- nível de acesso que `documents` já tem hoje.
--
-- Descomente o bloco abaixo para aplicar.

-- GRANT USAGE ON SCHEMA public TO anon;
--
-- GRANT SELECT, INSERT, UPDATE, DELETE ON
--     oqg_schema_migrations,
--     evidence_items,
--     evidence_bundles,
--     reference_questions,
--     reference_question_embeddings,
--     human_quality_annotations,
--     quality_evaluation_runs,
--     quality_dimension_scores,
--     quality_gate_results,
--     benchmark_versions
-- TO anon;
--
-- NOTIFY pgrst, 'reload schema';

-- ============================================================================
-- Já aplicado: privilégios do service_role
-- ============================================================================

GRANT USAGE ON SCHEMA public TO service_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    oqg_schema_migrations,
    evidence_items,
    evidence_bundles,
    reference_questions,
    reference_question_embeddings,
    human_quality_annotations,
    quality_evaluation_runs,
    quality_dimension_scores,
    quality_gate_results,
    benchmark_versions
TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO service_role;

NOTIFY pgrst, 'reload schema';

-- Conferência: qual papel enxerga a tabela?
SELECT grantee, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND table_name = 'reference_questions'
  AND grantee IN ('anon', 'authenticated', 'service_role')
ORDER BY grantee, privilege_type;
