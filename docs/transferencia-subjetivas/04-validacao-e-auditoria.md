# 04 — Validação, gates e auditoria

O que prova que a questão gerada está lastreada — e o que fazer quando não está.

---

## 1. Verificação determinística de citações

`utils/citation_validator.py` (oral). **Copiar; adaptar a origem do lastro.**

Confere se cada citação que aparece no texto tem **substring correspondente** em
ao menos um dos conteúdos recuperados. Citação sem lastro = provável invenção.

Padrões cobertos:

| Tipo | Exemplo |
|---|---|
| artigo | `art. 927`, `arts. 5º e 6º` |
| súmula | `Súmula 473`, `Súmula Vinculante 13` |
| tema | `Tema 1.199` |
| informativo | `Informativo 750` |
| RE / REsp / AREsp | `REsp 1.234.567/SP` |
| ADI / ADC / ADPF / ADO | `ADI 5.501` |
| emenda constitucional | `EC 45/2004` |
| HC / MS | `HC 123.456` |
| lei | `Lei 14.133/2021` |

Duas verificações distintas:

1. **Anti-alucinação** — a citação existe no material recuperado?
2. **Anti-mistura** — a resposta cita conteúdo de mais de um documento-âncora?
   (compara o `titulo_caso` das referências efetivamente usadas)

**O validador não bloqueia o fluxo.** Registra flags de inaceitabilidade
(`InaceitabilidadeColecao`, com código e severidade) para o revisor humano
avaliar. Essa escolha é deliberada e vale repetir no subjetivo: um validador que
bloqueia no primeiro dia, sem série histórica, reprova em massa por erro de
apuração — e ensina a equipe a desligá-lo.

### As três correções que a validação real exigiu

Medidas no serviço oral em 10/08/2026, todas transferíveis sem adaptação.

**1. Normalizar as variantes da citação.** `Informativo nº 1155` foi reprovado
como invenção porque o documento que o sustenta escreve `Info 1155`. A
comparação literal reprova citação legítima — e falso positivo é o que ensina a
ignorar o gate. A normalização precisa, dos **dois lados** da comparação:

```python
_SINONIMOS = ((r"\binfo\b", "informativo"), (r"\bsv\b", "sumula vinculante"), ...)
_MARCADOR_NUMERO = re.compile(r"\bn[oº°]?\.?\s*(?=\d)")   # 'Súmula nº 473' ≡ 'Súmula 473'
# + remover acento (NFKD) e pontuação do número: 'REsp 1.234.567' ≡ 'REsp 1234567'
```

**2. Aceitar a jurisprudência recuperada como lastro.** Sem isso, a citação do
acórdão que **originou** a questão é marcada como invenção — ele não está no
corpus vetorial. O parâmetro espelha o `legislacao_verificada` que já existe.

O casamento é por **número de processo**, não por substring: o inteiro teor
raramente repete a própria autuação no formato em que a resposta a cita. E
precisa de duas travas, aprendidas na revisão:

- só tipos de citação que designam processo (`REsp`, `RE`, `ADI`, `HC`, `MS`) —
  senão `art. 5` casa com o processo `202502444356`, que contém "5";
- contenção só a partir de 6 dígitos; abaixo disso, igualdade exata.

**3. O lastro é a união de todas as fontes**, não só o corpus: chunks do RAG,
`full_text` dos julgados e `texto` dos dispositivos conferidos. Vale para este
validador **e** para o de escopo documental.

**4. O identificador também compõe o corpus de suporte.** Título, número do
processo, tribunal e URL verificável podem sustentar a identidade de uma
citação mesmo quando o recorte começa diretamente no fundamento. Isso não
autoriza usar tags semânticas como prova; apenas evita rejeitar `STF`, `RE
1.212.272` ou `art. 5º` que constem na identificação do documento.

**5. Preserve números decimais de temas e informativos.** A regex deve extrair
`Tema 1.069`, não `Tema 1`. Normalize a pontuação apenas na comparação, depois
de preservar o texto completo para auditoria.

> **Onde isso quase se perdeu:** os gates de publicação **refazem a verificação
> por conta própria**, chamando `validar_citacoes` de novo. Propagar o parâmetro
> só no fluxo não basta — sem passá-lo também no gate, a correção não chega ao
> veredicto e a questão continua reprovada. Procure toda chamada, não só a
> primeira.

---

## 2. Gates de publicação

`validation/publication_gate.py` (oral): 20 verificações, cada uma uma função
pura `(contexto, política) → GateResult`, avaliadas em ordem de importância.

Os relevantes para o subjetivo, na ordem em que valem a pena:

### Bloqueantes (relacionados a fonte)

| Gate | Reprova quando |
|---|---|
| `evidence_bundle_missing` | não há bundle congelado |
| `official_primary_source_missing` | nenhum item de fonte oficial primária |
| `anchor_missing` / `anchor_not_verified` | âncora ausente ou não satisfaz a política |
| `unsupported_legal_citation` | citação sem lastro no material recuperado |
| `unsupported_material_claim` | afirmação material sem respaldo na evidência |
| `mixed_judgments` | a resposta mistura fundamentos de julgados distintos |
| `evidence_contradiction` | o texto contradiz a evidência que o ancora |
| `simulated_web_result` | resultado de busca fabricado |

### Não bloqueantes (observação)

| Gate | Sinaliza |
|---|---|
| `revoked_law_use` | dispositivo revogado usado como fundamento |
| `off_topic_discipline` | a questão não pertence à disciplina pedida |
| `probable_duplicate` | similaridade ≥ 0,93 com questão já gerada |
| `personal_data_not_anonymized` | dado pessoal no enunciado |

### O validador de escopo documental precisa de duas correções antes de ligar

Ele procura termos jurídicos de alto risco no output e confere se aparecem no
material recuperado. A ideia é certa — "cobrança ampla com fonte estreita" é
defeito real —, mas duas escolhas o tornavam uma máquina de falso positivo:

**Termo narrativo não é regime jurídico.** A palavra "procuradoria" estava na
lista de "responsabilidade estatal" e, sozinha, gerou duas reprovações
**bloqueantes** numa questão sem defeito: o caso hipotético mencionava a
Procuradoria-Geral do Estado como personagem. Institution é nome, não regime.

**O texto de apoio não pode bloquear.** Ele narra um caso inventado — precisa de
personagens, órgãos, prazos e valores que não estão em acórdão nenhum. Inventar
o caso *é a tarefa*. Só as **perguntas** devem bloquear: cobrar do candidato um
regime que a fonte não sustenta é exatamente o defeito visado.

```python
def _section_severity(section: str) -> str:
    if section.startswith("pergunta_"):
        return "bloqueante"
    return "warning"
```

Depois das duas correções, as issues bloqueantes de escopo caíram de 2 por
questão para **zero em cinco execuções**, sem perder nenhum caso real.

Uma terceira correção veio no teste final: o padrão de resposta mencionava STF,
mas o `full_text` do trecho não repetia a sigla; ela estava no campo `tribunal`.
O suporte do validador de escopo agora soma texto, título, tribunal, número e
`evidence_id` de cada julgado.

O gate de spoiler também não deve bloquear conectivos isolados. “Portanto”,
“conforme” e “em conformidade” só são estilo narrativo. Continue bloqueando
conclusões jurídicas concretas (`resta configurada`, `aplica-se`), dispositivos,
tribunais e precedentes expostos no enunciado.

### O gate de norma revogada, em detalhe

É o que a integração com o Senado tornou possível — antes ele aprovava tudo por
falta de dado.

```python
def gate_revoked_law_use(ctx, politica) -> GateResult:
    if not ctx.legislacao_consultada:
        # Sem consulta não há o que apurar. NÃO é aprovação por mérito, e o
        # motivo fica registrado para não parecer que foi.
        return _passou(gid, "nenhuma consulta de vigência nesta geração", blocking=False)

    revogados = [
        f"{d['norma']} art. {d['artigo']}"
        for d in ctx.legislacao_consultada if d.get("revogado")
    ]
    if revogados:
        return _reprovou(gid, f"dispositivo revogado usado como fundamento: {...}", blocking=False)
    return _passou(gid, f"{len(ctx.legislacao_consultada)} dispositivo(s) vigentes", blocking=False)
```

Três decisões que o subjetivo deve herdar:

1. **Não bloqueante de propósito.** Primeiro se observa a taxa real de citação
   de dispositivo revogado sobre execuções reais, depois se decide barrar.
2. **Aprovação por ausência de dado é registrada como tal.** "Nenhuma consulta
   de vigência nesta geração" aparece no relatório. Um gate que aprova em
   silêncio quando não sabe é indistinguível de um gate que funciona.
3. **Só a revogação total do artigo reprova.** Revogação de inciso ou parágrafo
   não invalida o caput — ver a discussão do art. 8º da Lei 8.112 em
   [01-fontes-juridicas.md](01-fontes-juridicas.md).

---

## 3. Log de pesquisa

`log_utils/research_logger.py` (267 linhas, stdlib pura — trocar `logging` por
`loguru` e copiar).

O problema que ele resolve: as fontes eram consultadas sem deixar rastro
legível. O flow imprimia um resumo agregado que **não distingue** *"a fonte
respondeu 4 normas em 400 ms"* de *"a fonte nem foi chamada"* — e o segundo caso
era o que estava acontecendo.

Cada consulta vira um registro com **status, contagem, latência e origem**:

```python
StatusFonte = Literal["ok", "vazio", "falha", "pulado"]   # ✓ ∅ ✗ ⊘
OrigemDado  = Literal["rede", "cache", "—"]
```

Duas superfícies, um só registro:

- `bloco()` — a pré-busca determinística, várias fontes de uma vez;
- `chamada()` — uma consulta pontual no meio da geração.

A mesma estrutura serializa para `dict`, que é o que entra no rastro de execução
e vira JSON auditável.

No contrato novo, cada `ToolResult` também contém `query`, `filters`,
`raw_count`, `accepted_count`, `accepted_ids`, `rejected_items`, `duration_ms`,
`source` e `error`. Use estados distintos para `ok`, `empty`, `failed`,
`skipped` e `not_used`; “não usada” não pode aparecer como “funcionou”.

**O que não se loga:** corpo de resposta e URL com token. O log prova o *uso* da
fonte; o conteúdo já está no bundle.

---

## 4. Auditoria no JSON final

O `formatador_deterministico` do oral projeta um bloco de fontes na saída. Vale
o mesmo no subjetivo, em `utils/formatador_deterministico.py`:

```json
{
  "fontes_juridicas": {
    "consulta_jurisprudencia": "improbidade administrativa dolo",
    "jurisprudencia": [
      {
        "id": "JURISAI:STJ:2078159",
        "titulo": "REsp 2078159",
        "tribunal": "STJ",
        "orgao": "PRIMEIRA TURMA",
        "relator": "Ministro ...",
        "processo": "2078159",
        "url": "https://...",
        "palavras": 412,
        "aderencia_materia_tema": {
          "coherent": true,
          "basis": "retrieved_title_and_full_text",
          "query_coverage": 0.83,
          "discipline_terms_matched": ["repercussao geral"],
          "query_terms_matched": ["recusa", "transfusao", "sangue"]
        }
      }
    ],
    "legislacao": [
      {
        "norma": "Lei nº 8.429, de 2 de junho de 1992",
        "artigo": "11",
        "situacao": "VIGENTE (com alterações de redação)",
        "revogado": false,
        "urn": "urn:lex:br:federal:lei:1992-06-02;8429",
        "url_texto": "https://www.planalto.gov.br/ccivil_03/leis/l8429.htm",
        "texto_obtido": true
      }
    ],
    "dispositivos_revogados": []
  },
  "evidencia": {
    "bundle_id": "bundle-a3f9c1e20b44",
    "politica": "corpus_anchored",
    "ancora": {"id": "...", "autoridade": "official_primary", "palavras": 412},
    "itens": 6,
    "palavras_totais": 1412,
    "lastro_suficiente": true
  },
  "degradacao": {
    "fontes_com_falha": {"DataJud": "sem chave, pulado"}
  }
}
```

Guarda-se a **identificação verificável**, não o texto: o inteiro teor já está no
bundle, e duplicá-lo aqui infla o output sem acrescentar rastreabilidade.

Este bloco é o que permite responder, meses depois, *"de onde veio esta
afirmação?"* — e é ele que a plataforma do cliente deve exibir ao revisor.

---

## 5. Métrica que justifica o trabalho

Antes de ligar as fontes, meça em ~10 gerações do estado atual:

| Métrica | Como medir |
|---|---|
| **Citações sem lastro** | `citation_validator` sobre o `padrao_resposta`, contra o RAG atual |
| **Jurisprudência recuperada usada** | `fontes_jurisprudenciais_usadas` vazio ou não |
| **Dispositivos revogados citados** | nó `verificar_legislacao_citada` em modo observação |
| **Issues bloqueantes de escopo** | `escopo_documental.issues` com severidade bloqueante |
| **Execuções bem-sucedidas** | taxa de sucesso do lote |

A segunda linha é a que mede se a integração está de fato acontecendo — foi ela
que revelou, no serviço oral, que a pesquisa era paga e ignorada. **Se ela
continuar vazia depois de ligar as fontes, o resto das métricas não significa
nada.**

Depois de ligar, repita. A diferença nessas linhas é o relatório de resultado do
projeto — e é o que o cliente entende sem precisar ler código. Referência do
serviço oral, medida em 10/08/2026:

| Medida | Antes | Depois |
|---|---|---|
| Execuções bem-sucedidas | 3/6 | 5/5 |
| Jurisprudência usada na questão | 0/2 | 4/5 |
| Citações sem lastro | 1 em 4 | 1 em 15 |
| Issues bloqueantes de escopo | 2 por questão | 0 |
| Score de qualidade | 68, 75 | 69, 82, 97, 98 |

Uma ressalva de método que vale copiar: a única citação que restou sem lastro é
**legítima** — um artigo de código citado pelo nome ("art. 5º do CPP"), que o
cliente do Senado não resolve, porque ele trata `Lei N/AAAA` e a Constituição.
Não force a métrica a zero escondendo lacuna real; registre-a.
