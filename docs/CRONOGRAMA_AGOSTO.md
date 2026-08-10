# Cronograma de entregas — 10 de agosto a 8 de outubro de 2026

Sessenta dias, três fases encadeadas:

1. **Fontes reais nas questões orais** — dar aos agentes a capacidade de
  consultar jurisprudência e legislação de verdade durante a geração.
2. **Mesma capacidade nas questões subjetivas** — replicar o que a fase 1
  validar, nas três modalidades de prova discursiva.
3. **Correção das respostas** — o agente que avalia a resposta do aluno na
  plataforma, com ciclo de feedback para melhorá-lo.

---

## Onde estamos hoje

O motor de geração está construído e funcionando nas duas frentes: uma questão
sai em cerca de um minuto, com enunciado, perguntas, padrão de resposta e
critérios de correção.

O que ainda não existe é o lastro. Hoje o sistema apoia-se na base interna de
documentos e, quando ela não cobre o assunto, no conhecimento geral do modelo.
Daí vêm os dois defeitos que precisamos eliminar:


| Defeito            | O que acontece hoje                                                 |
| ------------------ | ------------------------------------------------------------------- |
| Citação sem origem | O sistema menciona acórdão ou súmula que ninguém consegue localizar |
| Lei desatualizada  | O sistema cita dispositivo cuja redação mudou, ou que foi revogado  |


A correção para os dois é a mesma: **o agente precisa poder consultar a fonte
durante a geração**, e o sistema precisa recusar-se a citar o que não veio de lá.
É o que estas nove semanas entregam.

---



## Fase 1 — Fontes reais nas questões orais



### Semanas 1 a 3 · 10 a 30 de agosto

**Semana 1 — Ponto de partida medido e consulta de legislação**

Antes de melhorar, medir: um lote de questões geradas hoje é auditado para
contar quantas citações não têm origem verificável. Esse número é a referência
contra a qual o resultado será comparado.

Em paralelo, começa a consulta à legislação: dada uma lei, obter o texto
atualizado do artigo e saber se ele ainda está em vigor.

**Semana 2 — Consulta de jurisprudência**

O agente passa a poder buscar decisões reais por assunto, e a receber de volta
número do processo, tribunal, órgão julgador, relator, data e o endereço oficial
da decisão.

Junto vem a regra que fecha o circuito: quando a consulta não retorna nada, o
agente é instruído a não citar — em vez de preencher a lacuna de memória.

**Semana 3 — Conferência automática e questão ancorada**

Toda lei mencionada no texto gerado passa a ser conferida sozinha, sem depender
de o agente lembrar de consultar. A questão passa a nascer de uma decisão
identificada, e cada afirmação passa a registrar de onde veio.

> **Entrega da fase:** questões orais fundamentadas em decisão real e
> legislação vigente, com origem verificável de cada citação.

---



## Fase 2 — Mesma capacidade nas questões subjetivas



### Semanas 4 a 6 · 31 de agosto a 20 de setembro

**Semana 4 — Consultas ligadas às discursivas**

As duas capacidades validadas na fase 1 são levadas ao serviço de questões
subjetivas. Mesma medição de ponto de partida, para que o ganho seja
comparável.

**Semana 5 — Material recuperado chegando ao texto**

Ter a fonte não basta: ela precisa entrar no pedido feito ao modelo com a
instrução certa. Esta semana ajusta as instruções das três modalidades — questão
padrão, parecer e peça processual — para que usem o material recuperado e digam
quando não têm material.

É a semana que remove o comportamento que hoje produz a citação inventada.

**Semana 6 — Cobertura e auditoria**

Geração e conferência nas três modalidades, com registro completo das fontes
consultadas. Nova medição contra o ponto de partida da semana 4.

> **Entrega da fase:** questões subjetivas com o mesmo lastro das orais, nas
> três modalidades.

---



## Fase 3 — Correção das respostas e ciclo de feedback



### Semanas 7 a 9 · 21 de setembro a 8 de outubro

**Semana 7 — Correção como serviço**

A avaliação da resposta do aluno passa a ser um serviço próprio, versionado e
testável. A correção é feita **um critério por vez**, contra os critérios da
própria questão — que é o que impede a nota de nivelar tudo em "bom".

O que é mensurável sem inteligência artificial (extensão, parágrafos, estrutura
da peça) passa a ser medido diretamente.

**Semana 8 — Feedback ao aluno e ciclo de melhoria**

A correção passa a devolver, para cada critério, o trecho da resposta comparado
ao trecho do padrão esperado. Nota sem isso é número; com isso é aprendizado.

E entra a conferência que reaproveita a fase 1: **verificar se o precedente
citado pelo aluno existe de verdade**.

Começa aqui o ciclo de feedback: a nota automática é comparada com a do corretor
humano, critério a critério, e cada divergência grande é investigada. Quase
sempre ela revela um critério mal descrito, não um erro do corretor — e o ajuste
volta para a geração da questão.

**Semana 9 — Homologação e entrega**

Publicação em produção, integração com a plataforma, documentação de operação e
de reversão, transferência de conhecimento.

> **Entrega da fase:** correção automática com feedback justificado e
> concordância medida contra corretor humano.

---



## Resumo


| Fase | Semanas | Período       | Entrega                                                 |
| ---- | ------- | ------------- | ------------------------------------------------------- |
| 1    | 1 – 3   | 10 – 30/08    | Questões orais com jurisprudência e legislação reais    |
| 2    | 4 – 6   | 31/08 – 20/09 | Mesma capacidade nas três modalidades de discursiva     |
| 3    | 7 – 9   | 21/09 – 08/10 | Correção das respostas com feedback e ciclo de melhoria |


---



## Premissas

- **Revisor jurídico disponível em dois momentos:** ao fim da fase 1, para
validar um lote de questões geradas com as fontes; na semana 8, para corrigir
um lote de respostas que servirá de referência ao corretor automático. É a
única dependência externa do projeto.
- **Acesso ao formato das respostas da plataforma** até a semana 7: quanto o
aluno escreveu, qual era o limite, quanto tempo levou.
- **Contratação do acervo de jurisprudência definida até a semana 2.** O acesso
gratuito permite poucas consultas por dia, o que atrasa os testes.
- Acesso mantido aos serviços de modelo de linguagem e ao banco de dados.
- Escopo congelado: tribunais adicionais, fontes secundárias e pesquisa
autônoma ficam para fase posterior.

---



## Critério de aceite

**Geração de questões (orais e subjetivas)**

- Nenhuma questão publicável sem material jurídico verificado.
- Toda lei citada conferida quanto à vigência, com a fonte registrada.
- Redução comprovada de citações sem origem, medida contra o ponto de partida.
- Três modalidades de discursiva cobertas e testadas.

**Correção das respostas**

- Concordância com o corretor humano em pelo menos 75% dos critérios.
- Feedback com o trecho da resposta que justifica cada nota.
- Correção de uma resposta em menos de 30 segundos.

Caso a concordância não seja atingida, a entrega ocorre com a correção
automática em **modo de observação**: o sistema calcula e registra a nota, e a
decisão permanece com o corretor humano. As sinalizações — citação inexistente,
dispositivo revogado, resposta fora do tema — continuam ativas nos dois
cenários.

## Premissa de volume de testes nos 60 dias

Orçamento de execuções definido pelo cliente — deliberadamente enxuto:


| Frente               | Execuções |
| -------------------- | --------- |
| Geração subjetiva    | **100**   |
| Geração oral         | **50**    |
| Correção de resposta | **150**   |


**Total: 14 milhões de tokens** (13 M de entrada, 1 M de saída).

### Custo estimado

| Fase | Execuções | Modelo atual | Modelo mais avançado |
| ---- | --------- | ------------ | -------------------- |
| 1 · Fontes reais nas orais | 50 gerações | US$ 2 | US$ 9 |
| 2 · Replicação nas subjetivas | 100 gerações | US$ 4 | US$ 13 |
| 3 · Correção e ciclo de feedback | 150 correções | US$ 5 | US$ 17 |
| **Total** | **300** | **US$ 11** | **US$ 39** |

**Provisionar US$ 60** (≈ R$ 330), já com margem de segurança de 40% para
repetições de teste, contextos maiores que o previsto e erro da própria
estimativa. A margem cobre os dois cenários.

Três observações que o número torna evidentes:

- **O custo de processamento não é uma restrição do projeto.** A diferença entre
  o modelo atual e um bem mais avançado é de US$ 28 em dois meses. A decisão
  deve ser tomada por qualidade da questão, não por preço.
- **A troca de modelo está temporariamente bloqueada nas questões orais**, por
  incompatibilidade entre os modelos mais recentes e a biblioteca de agentes em
  uso — não por custo nem por qualidade. A medição comparativa foi remanejada
  para a fase 2, onde a troca é uma linha de configuração. O registro técnico
  está em `docs/DECISAO_MODELO_GERACAO.md`.
- **A restrição real é o número de execuções.** São 50 gerações orais para 16
  disciplinas e 100 subjetivas para três modalidades. Isso obriga a testar por
  amostragem, com um conjunto fixo de disciplinas representativas mais uma
  sorteada a cada rodada. Ampliar a cobertura custa cerca de US$ 30 — é a
  decisão mais barata do projeto.

---

