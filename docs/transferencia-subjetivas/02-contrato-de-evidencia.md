# 02 — Contrato de evidência e orquestração

O que impede que "encontrei um snippet" vire "citei um acórdão".

Arquivos de referência:

```
src/oral_question_generation/models/evidence.py         # EvidenceItem, EvidenceBundle
src/oral_question_generation/research/evidence_builder.py  # escolha de âncora
src/oral_question_generation/research/source_verifier.py   # verificação em lote
src/oral_question_generation/research/orchestrator.py      # encadeamento das fontes
```

Nenhum deles importa CrewAI. **Todos podem ser copiados literalmente** para o
repo subjetivo (ajustando os imports relativos e o logger).

---

## 1. As três dimensões que não podem se confundir

Antes, "fonte" era uma coisa só. Agora são três eixos ortogonais:

### `source_type` — o que o documento é

```python
"judgment"           # decisão/julgado; o escopo do texto é declarado à parte
"statute"            # norma
"process_metadata"   # andamento/metadado processual — NUNCA é fundamento
"official_news"      # notícia de portal oficial
"corpus_chunk"       # trecho da base vetorial própria
"secondary"          # qualquer fonte não oficial
```

### `authority_level` — quanto ele vale como fundamento

```python
"official_primary"   # inteiro teor obtido de fonte oficial
"official_metadata"  # dado oficial, mas não é fundamento jurídico
"secondary"          # material derivado
```

### `verification_status` — o que efetivamente conferimos

```python
"discovered"          # só sabemos que existe
"retrieved"           # temos o texto e o hash
"identity_verified"   # processo/tribunal/data conferem
"content_verified"    # inteiro teor presente e conferido
"rejected"            # descartado
```

Onde cada fonte cai:

| Fonte | `source_type` | `authority_level` | `verification_status` |
|---|---|---|---|
| STJ Dados Abertos | `judgment` | `official_primary` | `content_verified` |
| jurisprudencias.ai | `judgment` | `secondary` | `retrieved` |
| Senado Legis | `statute` | `official_metadata` | `identity_verified` |
| corpus vetorial | `corpus_chunk` | `secondary` | `retrieved` |
| DataJud | `process_metadata` | `official_metadata` | `identity_verified` |

`source_type="judgment"` não significa “inteiro teor”. Para fontes que entregam
ementa ou recorte, grave `metadata.content_scope="summary_or_excerpt"`. O
verificador precisa consultar esse campo antes de considerar volume de palavras:

```python
if item.metadata.get("content_scope") in {"excerpt", "summary", "summary_or_excerpt"}:
    return False, "resumo/trecho não equivale ao inteiro teor"
```

---

## 2. Invariantes que rodam no validador, não em quem consome

```python
@model_validator(mode="after")
def _preencher_e_validar(self) -> EvidenceItem:
    if self.full_text and not self.sha256:
        self.sha256 = sha256_de(self.full_text)

    # Metadado processual não é fundamento jurídico.
    if self.source_type == "process_metadata" and self.authority_level == "official_primary":
        raise ValueError(...)

    # Sem texto não há o que verificar: snippet não vira fonte verificada.
    if self.verification_status in ("content_verified", "identity_verified") and not self.full_text:
        raise ValueError(...)

    # Fonte primária oficial precisa apontar para onde foi obtida.
    if self.authority_level == "official_primary" and not self.official_url:
        raise ValueError(...)
    return self
```

E no bundle:

- há pelo menos um item;
- `evidence_id` é único;
- `anchor_evidence_id` aponta para um item existente;
- a âncora satisfaz a política vigente;
- a âncora tem `full_text` não-vazio.

**Um `EvidenceBundle` inválido é irrepresentável.** Isso importa porque o
consumidor (o prompt) não tem como checar nada — ele recebe texto formatado.

### Aderência material também é um invariante de entrada

Antes de construir o bundle, todo `judgment` precisa passar por uma avaliação
determinística baseada em `title + full_text`:

- sinais da disciplina presentes no texto;
- termos temáticos da consulta presentes no texto;
- cobertura mínima do tema;
- sinal de disciplina concorrente;
- motivo legível de aprovação ou rejeição.

O resultado vai para `metadata.subject_coherence`. Tags de disciplina e tipo
ficam fora desse cálculo. Se o julgado falhar, ele não entra no bundle e aparece
em `ToolResult.rejected_items` com a razão.

---

## 3. Política de evidência em dois níveis (ADR-1)

```python
EvidencePolicy = Literal["corpus_anchored", "strict"]
```

- **`strict`** — a âncora precisa ser `official_primary` + `content_verified`.
  É o destino.
- **`corpus_anchored`** — aceita um chunk da base vetorial como âncora, porque é
  o que existe hoje: os chunks não têm URL oficial nem hash de origem.

Aplicar `strict` antes de os clientes oficiais existirem faria o pipeline não
produzir nada. Controlado por `EVIDENCE_POLICY` no ambiente.

> **Recomendação para o subjetivo:** nascer em `corpus_anchored` e só migrar
> para `strict` quando a taxa de bundles com âncora oficial passar de ~80% em
> execução real. Migrar cedo transforma indisponibilidade de fonte em falha
> total de geração.

### Escolha da âncora

Ordena por autoridade e desempata por volume de texto:

```python
def _forca_da_ancora(item):
    if item.e_fonte_primaria_verificada:            nivel = 3
    elif item.authority_level == "official_primary": nivel = 2
    elif item.authority_level == "official_metadata": nivel = 0  # nunca ancora
    else:                                            nivel = 1
    return (nivel, item.palavras)
```

O desempate por volume não é estético: **um item sem lastro suficiente força o
gerador a preencher a lacuna com conhecimento pré-treinado**. Metadado fica em
nível 0 (abaixo de `secondary`) porque descreve o processo, não o julgado.

### Lastro suficiente

Checagem separada dos invariantes, porque é juízo de *suficiência*, não de
validade — um bundle pode ser perfeitamente válido e ainda assim fino demais:

```python
def bundle_tem_lastro_suficiente(bundle) -> tuple[bool, str]:
    if bundle.palavras_totais < MINIMO_PALAVRAS_CONTEUDO:
        return False, "o gerador precisaria completar a partir de conhecimento pré-treinado"
```

Bundle magro **não é erro** — a geração segue, mas quem consome (o gate, o log,
o JSON final) precisa saber.

> **Nuance do subjetivo:** o padrão de resposta de lá é bem mais longo que o do
> oral (peça processual completa, parecer). O mínimo de palavras de lastro deve
> ser calibrado por `tipo_questao`, não fixo. Sugestão inicial: 400 para
> `padrao`, 600 para `parecer`, 800 para `peca`.

---

## 4. O orquestrador

`research/orchestrator.py` encadeia descoberta → recuperação → verificação →
bundle, consultando as fontes **em ordem de autoridade decrescente**:

```
corpus vetorial      → já recuperado, não custa rede
STJ Dados Abertos    → inteiro teor oficial
jurisprudencias.ai   → o índice de busca que falta ao STJ (STF, depois STJ)
Senado Legis         → identidade e vigência das normas citadas
DataJud              → só identidade processual; pulado sem chave
```

### Degradação explícita

```python
@dataclass
class RelatorioPesquisa:
    itens: list[EvidenceItem]
    fontes_consultadas: list[str]
    fontes_com_falha: dict[str, str]   # nome → motivo
    fontes_vazias: list[str]
```

Três estados distintos, nunca colapsados: **consultada e produziu**, **consultada
e vazia**, **falhou**. Mais o quarto, registrado explicitamente: **pulada** (sem
chave configurada).

O que **não** acontece é a falha virar silêncio. Se ao final não houver material
utilizável, o orquestrador levanta `EvidenceBuilderError` com o detalhe de cada
fonte — em vez de devolver um bundle vazio que o prompt trataria como "nada
relevante encontrado".

### Uma decisão por questão

A varredura de tribunais na jurisprudencias.ai para no primeiro acórdão:

```python
for tribunal in self.jurisprudencias.tribunais:      # ("stf", "stj")
    ...
    if len(relatorio.itens) > antes:
        return                      # achou: para
    if nome in relatorio.fontes_com_falha:
        return                      # cota estourada: insistir só queima o resto
```

Duas razões: **a questão é construída sobre uma decisão** — trazer três convida o
gerador a misturar fundamentos de casos distintos, que é o defeito que o gate
`mixed_judgments` sinaliza; e cada tribunal a mais custa uma requisição da cota
diária de cinco.

### A query é formulada pelo modelo; a decisão de buscar é do fluxo

Divisão deliberada de responsabilidade:

```python
def _formular_consulta_jurisprudencia(self, disciplina: str) -> str:
    instrucao = (
        "Escreva UMA consulta de busca para um acervo de acórdãos brasileiros.\n"
        "- 3 a 7 palavras, na linguagem do acórdão (termos do instituto jurídico);\n"
        "- escolha um ponto controvertido concreto e atual da disciplina;\n"
        "- sem nomes de tribunal, sem datas, sem operadores, sem aspas;\n"
        "- responda APENAS com a consulta, sem explicação."
    )
    # ... valida: 3 <= len(consulta.split()) <= 14, senão cai para a disciplina
```

O modelo conhece o recorte temático e produz termos melhores que o nome cru da
disciplina (que casa com quase todo acórdão do acervo). Mas deixar a **decisão
de buscar** com ele foi o que produziu execuções sem nenhuma consulta a fonte
oficial.

A validação de formato importa: um modelo que devolve um parágrafo não formulou
uma consulta, e mandar o parágrafo para uma busca conjuntiva devolve zero
resultados.

> **Nuance do subjetivo:** a consulta deve incorporar `tipo_questao` e
> `tipo_peca`. Para `peca`, o recorte útil é processual ("cabimento agravo de
> instrumento tutela provisória"); para `parecer`, é material. Ver
> [03-integracao-langgraph.md](03-integracao-langgraph.md).

---

## 5. Como o material chega ao prompt

**Esta seção é a mais importante do documento.** Tudo acima — invariantes,
política, escolha de âncora — não produz efeito nenhum se o material não entrar
no pedido feito ao modelo, e foi exatamente isso que aconteceu no serviço oral
por semanas: bundle perfeito, âncora escolhida, auditoria completa, e o gerador
escolhendo o tema por conta própria na base vetorial.

A âncora tem que chegar ao prompt **como o tema**, não como contexto adicional.
A diferença é de redação e é decisiva: "material de apoio" o modelo trata como
opcional; "o tema vem daqui" ele obedece.

Nunca como JSON cru. Sempre renderizado com a identificação verificável em
primeiro plano, e com a instrução de escopo explícita:

```python
def formatar_julgados(itens, consulta) -> str:
    linhas = [
        f"JURISPRUDÊNCIA RECUPERADA — consulta: '{consulta}'",
        f"{len(itens)} julgado(s). Cite apenas o que está abaixo.",
    ]
    for i, item in enumerate(itens, 1):
        linhas.append(f"[{i}] {item.title}")
        linhas.append("    tribunal: ... | órgão: ... | relator: ... | julgamento: ...")
        linhas.append(f"    fonte: {item.official_url}")
        linhas.append(f"    {item.full_text.strip()}")
```

E quando a fonte falha, o retorno **não é vazio** — é instrução:

```python
def _aviso_fonte(ferramenta, alvo, motivo) -> str:
    return (
        f"⚠️ {ferramenta} não retornou material para '{alvo}'.\n"
        f"MOTIVO: {motivo}\n\n"
        "INSTRUÇÕES:\n"
        "1. NÃO cite julgados, súmulas ou dispositivos específicos sobre este ponto.\n"
        "2. Use apenas o material já disponível no contexto desta geração.\n"
        "3. NÃO invente número de processo, de artigo ou de lei."
    )
```

Esta é a diferença prática entre um sistema que degrada e um que alucina. Vazio
é lido pelo modelo como licença para completar de memória.

Antes do conteúdo, renderize também o atestado de aderência e eventuais
ressalvas de identidade:

```text
ATESTADO DE ADERÊNCIA DOS JULGADOS À MATÉRIA E AO TEMA
(metadados/tags não usados como prova)
- JURISAI:STF:Rcl 81227: CONFIRMADA; base=texto recuperado;
  matéria=[repercussão geral]; tema=[recusa, transfusão, sangue, paciente];
  cobertura=66,7%; ressalva=decisão cita o tema, não é atestada como paradigma.
```
