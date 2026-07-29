-- Torna as tabelas visíveis à API do Supabase.
--
-- O `information_schema` confirma que as tabelas existem, mas a API continua
-- devolvendo PGRST205. Isso acontece porque o PostgREST só expõe tabela sobre
-- a qual o papel da requisição tem privilégio: sem GRANT, a tabela é invisível
-- e o erro é o mesmo de "não existe".
--
-- Cole no SQL Editor e execute.

-- 1) Conceder acesso ao papel que a service key usa.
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

-- 2) Garantir o mesmo para tabelas futuras deste schema.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO service_role;

-- 3) `anon` e `authenticated` NÃO recebem acesso.
--    Estas tabelas guardam material probatório e resultados de avaliação; não
--    há razão para uma chave pública lê-las. Se o RLS estiver ativo no projeto,
--    o silêncio aqui é proposital.

-- 4) Recarregar o cache de schema do PostgREST.
NOTIFY pgrst, 'reload schema';

-- 5) Conferir que o privilégio ficou aplicado.
SELECT table_name, privilege_type
FROM information_schema.role_table_grants
WHERE grantee = 'service_role'
  AND table_schema = 'public'
  AND table_name = 'reference_questions'
ORDER BY privilege_type;

-- Esperado: quatro linhas (DELETE, INSERT, SELECT, UPDATE).
