-- Diagnóstico: as tabelas foram mesmo criadas?
--
-- A API devolve PGRST205 tanto quando a tabela não existe quanto quando ela
-- existe e o cache de schema do PostgREST está velho. Só uma consulta ao
-- catálogo distingue os dois casos. Cole isto no SQL Editor.

-- 1) Quais das dez tabelas existem de fato no schema public?
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN (
      'oqg_schema_migrations',
      'evidence_items',
      'evidence_bundles',
      'reference_questions',
      'reference_question_embeddings',
      'human_quality_annotations',
      'quality_evaluation_runs',
      'quality_dimension_scores',
      'quality_gate_results',
      'benchmark_versions'
  )
ORDER BY table_name;

-- Esperado: 10 linhas.
--
--   10 linhas  -> as tabelas existem; o problema é só cache. Rode o passo 2.
--    0 linhas  -> o script não chegou a criar nada. Reexecute
--                 db/migrations_consolidado.sql e observe se o editor
--                 reporta erro em alguma instrução.
--   entre 1 e 9 -> o script parou no meio. O erro aparece na primeira
--                 instrução após a última tabela listada acima.

-- 2) Recarregar o cache de schema do PostgREST.
NOTIFY pgrst, 'reload schema';
