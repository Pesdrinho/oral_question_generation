# Corpus histórico de questões

Material de calibração do score. Duas origens com papéis opostos:

- **Nível A** — questões reais de prova, com padrão de resposta e quesitos.
  Definem o alvo de estilo, dificuldade e estrutura.
- **Nível C** — saídas do próprio sistema reprovadas na revisão. Exemplar
  negativo. A calibração primária mede se o score separa A de C.

## Onde colocar o quê

```
data/corpus/
├── bruto/           <- PDFs e DOCX originais       (fora do git)
├── intermediario/   <- .jsonl revisável do parser  (fora do git)
└── README.md
```

`bruto/` e `intermediario/` estão no `.gitignore`: são arquivos grandes e
contêm material de prova que não deve ir para o repositório.

## Fluxo de importação

O importador não escreve direto no banco. Ele gera um `.jsonl` intermediário
para revisão — a segmentação de um PDF de centenas de páginas erra, e corrigir
antes de gravar é mais barato do que depois.

```bash
# 1. Extrair e segmentar (não toca o banco)
python scripts/import_reference_questions.py \
    --file data/corpus/bruto/<arquivo>.pdf \
    --out  data/corpus/intermediario/questoes.jsonl \
    --dry-run

# 2. Revisar o .jsonl gerado e corrigir o que a segmentação errou

# 3. Gravar no banco (idempotente por fingerprint)
python scripts/import_reference_questions.py \
    --from-jsonl data/corpus/intermediario/questoes.jsonl

# 4. Importar as saídas reprovadas como nível C
python scripts/import_rejected_outputs.py --dir outputs/
```

Reimportar o mesmo material não duplica: o índice único sobre `fingerprint`
(hash do texto normalizado) resolve o conflito por atualização.

## Pré-requisito

As tabelas `reference_questions` e `reference_question_embeddings` vêm da
migration `0002_reference_corpus.sql`. Aplique as migrations antes de importar:

```bash
python db/migrate.py status
python db/migrate.py up
```
