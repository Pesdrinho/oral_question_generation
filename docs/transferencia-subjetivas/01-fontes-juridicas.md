# 01 — Fontes jurídicas: contratos reais e armadilhas

Tudo aqui foi verificado contra as APIs em produção entre 30/07 e 09/08/2026.
Onde a documentação oficial diverge do comportamento observado, o observado
manda — e está registrado.

Arquivos de referência no repo oral:

```
src/oral_question_generation/research/sources/
├── base.py                 # cliente HTTP: retry, circuit breaker, cache
├── jurisprudencias_ai.py   # busca de acórdãos por texto livre
├── senado_legis.py         # identidade e vigência de norma federal
├── planalto.py             # texto consolidado do dispositivo
├── stj_open_data.py        # espelhos de acórdão (dumps CKAN mensais)
└── datajud.py              # metadado processual (CNJ)
```

---

## 0. A classe base — o que todo cliente herda

`research/sources/base.py` (222 linhas). **Copiar literal**: é httpx puro, sem
nenhuma dependência do CrewAI.

Três garantias:

### Erros tipados

```python
class SourceError(Exception): ...
class SourceUnavailableError(SourceError):  # fonte fora, 4xx, circuito aberto
class SourceTimeoutError(SourceError):      # não respondeu no prazo
class SourceEmptyError(SourceError):        # respondeu, sem resultados
```

A distinção não é cosmética. `SourceEmptyError` é **fato apurado** ("não existe
acórdão dessa matéria com esses termos") e o fluxo segue; `SourceUnavailableError`
é falha de infraestrutura e vira flag de degradação. Tratar os dois como "erro"
faz o relatório mentir sobre a saúde do sistema.

### Circuit breaker

3 falhas consecutivas abrem o circuito por 60 s. Sem isso, uma API instável
multiplica o tempo de cada geração por timeouts sucessivos — com 5 fontes e 3
tentativas cada, uma geração de 60 s vira uma de 10 minutos.

**Detalhe que custou uma tarde:** o cliente do Planalto tenta várias URLs
candidatas para a mesma norma, e um 404 numa candidata é *esperado*. Sem
`self.breaker.reset()` no ramo do 404, três candidatas erradas abriam o circuito
e a quarta — a certa — nunca era tentada.

### Cache em disco

Chaveado por `sha256(chave)[:32]`, um arquivo JSON por requisição, em
`RESEARCH_CACHE_DIR` (padrão `.cache/research`).

> **Nuance para o subjetivo:** o serviço roda em container. Cache em disco sem
> volume montado é cache que morre a cada redeploy — e, no caso da
> jurisprudencias.ai, isso significa estourar a cota diária. Monte um volume,
> ou troque a implementação de `ler_cache`/`gravar_cache` por uma tabela do
> Supabase (`research_cache(chave text primary key, payload jsonb, criado_em timestamptz)`).
> A interface é de dois métodos; a troca é local.

O contador `self.chamadas_rede` existe para que o log saiba distinguir "veio da
rede" de "veio do disco". Sem ele, o log chama de "rede" um acerto de cache de
0,5 ms — e um log que mente sobre a origem é pior que nenhum log.

---

## 1. jurisprudencias.ai

**O que é:** agregador comercial de jurisprudência com busca por texto livre
sobre acervo de 16 tribunais. É exatamente o que falta às fontes oficiais: o STJ
Dados Abertos publica dumps mensais sem índice de busca, e o Senado não indexa
jurisprudência nenhuma.

### Contrato

```
Base: https://jurisprudencias.ai/api/v1
Auth: Authorization: Bearer <token>

GET /courts                              → tribunais e contagem de decisões
GET /courts/:court/decisions?q=&pub_from= → busca por texto livre
GET /courts/:court/decisions/lookup?n=   → consulta por número de processo
```

`:court` é a sigla minúscula: `stf`, `stj`, `tst`, `trf3`, `trf4`, `tjmg`,
`tjpr`, `tjrj`, `tjce`, `tjgo`, `tjma`, `tjmt`, entre outros.

Campos de cada decisão (`data[]`):

| Campo | Conteúdo |
|---|---|
| `process_number` | número do processo |
| `process_type` | classe processual (REsp, AgInt, ADI…) |
| `adjudicating_body` | órgão julgador |
| `rapporteur` | relator |
| `trial_date` / `publication_date` | `YYYY-MM-DD` |
| `summary` | **ementa** (vem no `lookup`) |
| `excerpt` | **trecho** com o termo destacado (vem na busca) |
| `url` | URL oficial da decisão |
| `court` | sigla do tribunal |

### Armadilha 1 — a busca é conjuntiva

Termos justapostos no `q` são **AND**. O agente formula em linguagem natural, e
o resultado, medido contra a API real, é este:

```
'liberdade de expressão discurso de ódio limites' → 0 resultados
'liberdade de expressão'                          → 3 resultados
```

A solução é `normalizar_consulta()`: remove stopwords e ruído jurídico genérico
("análise", "aspectos", "conceito", "limites", "natureza", "questão", "regime",
"tema", "teoria") e **corta em 3 termos de conteúdo**, preservando a ordem
original — quem escreve a consulta põe o tema primeiro e as qualificações
depois.

Operadores aceitos: `"frase exata"`, `termo1 OR termo2`, `-excluir`.

### Armadilha 2 — cota diária de 5 buscas no plano gratuito

Menor que o número de gerações de um dia de trabalho. Três consequências de
arquitetura:

1. **Cache com TTL longo (12 h) é obrigatório**, não otimização.
2. **A chave de cache é montada depois da normalização**, para que consultas
   longas diferentes que colapsam nos mesmos 3 termos compartilhem entrada.
3. **A varredura de tribunais para no primeiro que responde.** A questão é
   construída sobre *uma* decisão; cada tribunal a mais custa uma requisição.

A cota vem nos cabeçalhos `X-RateLimit-Limit`, `X-RateLimit-Remaining` e
`X-RateLimit-Reset`, e é lida a cada resposta para entrar no log. A cota de
`lookup` é muito mais generosa (10.000 contra 500 no plano base) — **confirmar
um precedente já conhecido é barato**, e é o caminho certo para validar citação
gerada.

### Armadilha 3 — a API não filtra por assunto e a tag não prova aderência

A busca devolve o que casar com os termos, de qualquer matéria. Um acórdão de
Direito Tributário numa questão de Direito Constitucional ancoraria a questão em
fundamento alheio — pior do que não ter jurisprudência alguma.

O filtro inicial é local, via vocabulário por disciplina, mas a aprovação final
é feita sobre **título + `summary`/`excerpt` recuperado**. `discipline`, `tipo`,
`area` e outras tags ajudam a buscar, porém não são aceitas como prova. O teste
de regressão obrigatório é simples: atribua a tag “Direito Constitucional” a um
julgado penal e confirme que ele é rejeitado pelo conteúdo.

```python
"Direito Administrativo": (
    "administrativ", "servidor publico", "licitac", "improbidade",
    "concurso publico", "poder de policia", ...
),
```

Duas decisões conscientes:

- **Filtrar a página inteira antes de cortar em `limite`.** Cortar primeiro
  descartaria o acórdão certo que veio em terceiro lugar — e a página já foi
  paga nesta requisição, então filtrar depois não custa nada da cota.
- **Vocabulário ausente = não filtrar.** Uma disciplina nova sem entrada
  continua recebendo acórdãos. Barrar tudo silenciosamente faria a fonte parecer
  fora do ar.

### Armadilha 4 — ordem dos tribunais

O parâmetro `tribunal` nunca era passado, então a fonte caía no padrão `stj` e
**duplicava o STJ Dados Abertos** — o STF, que é o que ela acrescenta, jamais
era consultado. A ordem padrão hoje é `("stf", "stj")`, configurável por
`JURISPRUDENCIA_AI_TRIBUNAIS=stf,stj,tst`, porque a ordem útil depende da
disciplina (constitucional pende para o STF, infraconstitucional para o STJ).

### Armadilha 5 — o resultado pode citar o precedente sem ser o paradigma

A busca por Tema 1.069 retornou a Rcl 81.227. O trecho era materialmente aderente
— reproduzia a tese sobre recusa livre e informada à transfusão —, mas a classe
processual era uma reclamação e o leading case oficial é o RE 1.212.272.

Quando um resultado que não é o recurso paradigma contém `Tema N`, registre:

```python
metadata["citation_caveat"] = (
    "A decisão recuperada cita o tema; não está atestado que seja o processo paradigma."
)
```

Essa ressalva entra no contexto antes da geração. O modelo pode usar a decisão
como material de apoio, mas não pode apresentá-la como o processo que fixou a
tese.

### Nível de autoridade e escopo do conteúdo

Os itens nascem `secondary` + `retrieved` e carregam
`content_scope=summary_or_excerpt`. É um **agregador, não a fonte**: há texto,
mas ele não veio do portal do tribunal e não há como conferir que corresponde
ao inteiro teor. Mesmo com mais de 100 palavras, o verificador não promove esse
conteúdo a `content_verified`; quando número/tribunal/URL conferem, o teto é
`identity_verified`. Assim o STJ Dados Abertos continua vencendo a disputa por
âncora quando os dois trazem material.

### Variáveis de ambiente

```bash
JURISPRUDENCIA_AI_API_KEY=...      # canônica
JURISPRUDENCIA_AI_TRIBUNAIS=stf,stj  # opcional
```

O cliente aceita quatro grafias da variável (`JURISPRUDENCIA(S)_AI_API_KEY`,
`..._TOKEN`) porque o nome do serviço oscila entre singular e plural e não vale
uma falha de configuração silenciosa por causa de um "s".

---

## 2. Senado Federal — Dados Abertos Legislativos

**Base:** `https://legis.senado.leg.br/dadosabertos/legislacao` · sem autenticação.

Spec OpenAPI 3.1 em `/dadosabertos/v3/api-docs` (157 endpoints).

### O que esta API NÃO entrega

- **Não serve texto normativo.** `GET /legislacao/LEI/8112/1990` devolve 738 KB
  sem um caractere de texto de lei. Dos 157 endpoints, os únicos `texto-integral`
  são de discursos parlamentares.
- **Não faz busca por texto livre.** `/legislacao/lista` aceita apenas
  `tipo/numero/ano/data`. É *lookup* estruturado, não pesquisa.

### O que ela entrega — e que é melhor para o nosso problema

| Campo | Conteúdo |
|---|---|
| `vides` | grafo de normas que alteraram ou revogaram esta |
| `disps` | **status por dispositivo** — 394 entradas para a Lei 8.112 |
| `ementa`, `apelido`, `indexacao`, `classes` | identificação e classificação |
| `urlDocumento` | contém a **URN canônica** (`?urn=urn:lex:br:federal:...`) |

Isso é o `status_vigencia` que a base vetorial não expõe.

### Endpoints usados

```
GET /legislacao/{SIGLA}/{numero}/{ano}?v=3   → detalhe da norma
GET /legislacao/urn?urn={urn}&v=3            → detalhe por URN (Constituição)
```

Siglas mapeadas: `LEI`, `LCP`, `DEL`, `DEC`, `EMC`, `MPV`. A Constituição
resolve-se por URN fixa: `urn:lex:br:federal:constituicao:1988-10-05;1988`.

### Armadilha 1 — XML convertido em JSON colapsa listas de um elemento

`disps.disp` é uma lista de 394 itens na Lei 8.112 e um **dict simples** numa
norma nunca alterada. Sem normalizar, a norma mais limpa é justamente a que
quebra o parser:

```python
def _lista(no, chave):
    valor = (no or {}).get(chave)
    if isinstance(valor, list):
        return [v for v in valor if isinstance(v, dict)]
    return [valor] if isinstance(valor, dict) else []
```

### Armadilha 2 — revogação total ≠ revogação parcial

O art. 8º da Lei 8.112/1990 tem o inciso III revogado e o **caput em pleno
vigor**. Tratar os dois casos como um só faria o gate reprovar toda questão que
cite o artigo — e reprovação errada é pior que ausência de gate, porque ensina a
ignorá-lo.

Daí a classificação por **escopo**:

```
'Art. 2 [Lei ...]'                  → escopo "artigo"  → revoga o caput
'Art. 5, § 3 [Lei ...]'             → escopo "parte"
'Art. 8, caput, Inciso 3 [Lei ...]' → escopo "parte"
```

E o resultado é um `StatusArtigo` com quatro situações possíveis:

```
REVOGADO
VIGENTE (partes revogadas: caput, Inciso 3)
VIGENTE (com alterações de redação)
VIGENTE (sem alteração registrada)
```

Os efeitos são classificados por prefixo do comentário do Senado:
revogação (`revogac`, `revogad`, `encerramento de vigencia`) e alteração
(`alterac`, `nova redac`, `acrescim`, `renumerac`).

### Armadilha 3 — extração de citação do texto

O gatilho de "buscar a lei" é **o texto gerado**, não o agente. Isso exige um
extrator robusto. Regex principal (`_RE_NORMA`) cobre:

```
Lei nº 8.112/1990 · Lei 8112 de 1990 · LC 95/98
Decreto-Lei 2.848/1940 · MP 1.045/2021 · EC 45/2004
```

Ano de dois dígitos resolve-se com corte em 40: `'90' → 1990`, `'21' → 2021`.

**O artigo aparece nas duas ordens** e ignorar a segunda deixava dispositivo sem
conferir:

```
"art. 37 da Lei 8.112/1990"      → artigo ANTES  (janela de 60 chars atrás)
"Constituição Federal, Art. 65"  → artigo DEPOIS (janela de 35 chars à frente)
```

Na ordem posterior o artigo só conta se estiver **grudado** na norma — entre os
dois só pode haver vírgula, parêntese ou espaço. Sem essa exigência,
*"A Lei 14.133/2021 mudou tudo. Já o art. 5º trata..."* colaria o art. 5º na Lei
14.133 e a verificação rodaria contra a norma errada.

**Poda de menção sem artigo** (`_preferir_com_artigo`): um texto jurídico cita a
norma de passagem antes de invocar o dispositivo. Sem a poda, a ficha sem artigo
entra junto, a apuração roda sem alvo, devolve `situacao: null` e **deixa passar
dispositivo revogado** — que é exatamente o que a verificação existe para
impedir.

**A Constituição precisa de `finditer`, não `search`.** Ela é quase sempre
mencionada mais de uma vez, e ficar só com a primeira ocorrência perdia o artigo
quando a menção de abertura era genérica.

### Nível de autoridade

`official_metadata` + `identity_verified`. A identidade da norma foi confirmada
na fonte oficial, mas **o texto normativo não veio junto** — e o contrato de
evidência proíbe promover a fundamento o que não tem texto conferido. Por isso
metadado nunca serve de âncora.

---

## 3. Planalto — texto consolidado

**Base:** `https://www.planalto.gov.br/ccivil_03` · sem autenticação.

Existe porque o Senado não serve texto. O Planalto publica a versão
**consolidada** (`cons`/`compilado`), já com as alterações incorporadas — que é
exatamente o "texto integral e atualizado".

### Armadilha 1 — User-Agent obrigatório

Sem cabeçalho de navegador, a conexão fica **pendurada até estourar o timeout**
(não retorna 403; simplesmente não responde). A classe base envia um UA próprio
de aplicação, que não funciona; o cliente do Planalto o substitui por um UA de
Chrome.

### Armadilha 2 — a URL não é derivável de forma única

A convenção mudou várias vezes ao longo de 30 anos:

```
/leis/L8112cons.htm                    (histórica)
/leis/lcp/Lcp95.htm                    (lei complementar)
/_ato2019-2022/2021/lei/L14133.htm     (a partir de 2003)
```

Em vez de fingir uma regra única, o cliente **gera candidatas na ordem da
convenção vigente à época da norma** e fica com a primeira que responder com
mais de 200 palavras. Faixas de diretório `_ato`: 2003-2006, 2007-2010,
2011-2014, 2015-2018, 2019-2022, 2023-2026.

### Armadilha 3 — recorte do artigo (três casos, uma regra)

O HTML é latin-1 antigo com `<script>`, `<style>` e tabelas de layout. Depois de
limpo, extrair um artigo tem três armadilhas medidas no acervo real:

1. **Referência cruzada** — o Código Penal cita "art. 121 deste Código" dentro
   de outro artigo. Exigir `Art` maiúsculo no início da linha descarta a citação
   no meio da frase.
2. **ADCT** — a página da Constituição traz o ADCT no fim, com seu próprio
   "Art. 5º". Pegar a *última* ocorrência devolvia o artigo do ADCT.
3. **Redação alterada** — no consolidado, um artigo alterado aparece duas vezes
   seguidas: primeiro a redação original, depois a vigente com a nota "(Redação
   dada pela Lei ...)". Pegar a *primeira* devolvia texto revogado.

A regra que satisfaz as três: **agrupar ocorrências vizinhas e ficar com a
última do primeiro grupo**. Vizinhas (< 8.000 caracteres de distância) são a
mesma redação em versões sucessivas; um grupo distante é outro artigo homônimo.

O lookahead do número precisa recusar três coisas: outro dígito (`Art. 5` vs
`Art. 55`), letra, e sobretudo o **hífen** — `Art. 121-B` (feminicídio) é
dispositivo autônomo, não o art. 121. E o Planalto usa `º`, `o` e `°` como
ordinal, os três precisam ser aceitos.

### Composição Senado + Planalto

É o coração da ferramenta de legislação. Uma resposta única:

```
LEGISLAÇÃO — Lei nº 8.112, de 11 de dezembro de 1990
ementa: Dispõe sobre o regime jurídico dos servidores públicos civis...
URN oficial: urn:lex:br:federal:lei:1990-12-11;8112

VIGÊNCIA (Senado Federal) ⚠️ art. 8: VIGENTE (partes revogadas: Inciso 3)
    · Revogação — Lei nº 9.527 de 1997, Art. 3
    · Nova redação — Lei nº 9.527 de 1997, Art. 1

TEXTO CONSOLIDADO (Planalto) — art. 8
Art. 8º  A investidura em cargo público ocorrerá com a posse.
fonte do texto: https://www.planalto.gov.br/ccivil_03/leis/L8112cons.htm
```

**A falha de uma não anula a outra**: saber que o artigo está revogado já é
resposta útil sem o texto, e o texto sem a vigência também. Mas se **as duas**
falharem, o retorno é o aviso de fonte indisponível — devolver ficha vazia com
"✓" convidaria o modelo a citar uma lei que não existe.

---

## 4. STJ Dados Abertos (contexto, não é prioridade da migração)

Portal CKAN em `https://dadosabertos.web.stj.jus.br/api/3/action`. Publica
**dumps mensais**, um dataset por órgão julgador (Corte Especial, 1ª–3ª Seção,
1ª–6ª Turma), com um arquivo JSON por mês. A busca é local: baixa-se o período e
filtra-se em memória.

Cada espelho traz ementa, decisão, número do processo, número de registro,
relator, órgão e data. Mediana de ~314 palavras por acórdão, contra ~85 dos
chunks do corpus próprio — é material oficial e completo o bastante para
`official_primary`.

**Se o serviço subjetivo precisar de volume de texto**, esta é a fonte; se
precisar de *cobertura e atualidade*, é a jurisprudencias.ai. O ideal é as duas,
nesta ordem de autoridade.

---

## 5. O que foi removido, e por quê

**LexML** (`research/sources/lexml.py`, mantido no repo como registro): o
endpoint SRU responde com página anti-bot há meses. Uma fonte que falha em 100%
das execuções só polui o relatório de degradação e ensina a equipe a ignorar
avisos de fonte. O papel dele — legislação federal — passou ao Senado, que é
público e não tem desafio.

**Não replicar o LexML no serviço subjetivo.**
