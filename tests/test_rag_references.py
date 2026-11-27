"""
Testes unitários para os modelos de referências RAG.

Verifica criação, serialização e funcionalidades dos modelos
ReferenciaRAG e ReferenciasRAGCollection.
"""

import pytest
from pydantic import ValidationError

from src.oral_question_generation.models.rag_references import (
    ReferenciaRAG,
    ReferenciasRAGCollection,
)


class TestReferenciaRAG:
    """Testes para o modelo ReferenciaRAG."""

    def test_criacao_completa(self):
        """Testa criação com todos os campos preenchidos."""
        ref = ReferenciaRAG(
            documento_nome="CF_1988_Titulo_II.pdf",
            documento_fonte="/docs/legislacao/CF_1988_Titulo_II.pdf",
            tipo_documento="lei",
            conteudo_recuperado="Art. 5º Todos são iguais perante a lei...",
            score_similaridade=0.92,
            query_utilizada="direitos fundamentais igualdade",
            metadados={"disciplina": "Direito_Constitucional", "area": "Direito Constitucional"},
            artigo="Art. 5º",
            tribunal=None,
            area_juridica="Direito Constitucional",
            disciplina="Direito_Constitucional",
        )

        assert ref.documento_nome == "CF_1988_Titulo_II.pdf"
        assert ref.documento_fonte == "/docs/legislacao/CF_1988_Titulo_II.pdf"
        assert ref.tipo_documento == "lei"
        assert ref.score_similaridade == 0.92
        assert ref.artigo == "Art. 5º"
        assert ref.tribunal is None
        assert ref.area_juridica == "Direito Constitucional"

    def test_criacao_minima(self):
        """Testa criação com campos obrigatórios apenas."""
        ref = ReferenciaRAG(
            documento_nome="Documento Genérico",
            documento_fonte="Fonte desconhecida",
            tipo_documento="documento",
            conteudo_recuperado="Conteúdo do chunk",
            score_similaridade=0.75,
            query_utilizada="busca genérica",
        )

        assert ref.documento_nome == "Documento Genérico"
        assert ref.metadados == {}
        assert ref.artigo is None
        assert ref.tribunal is None
        assert ref.area_juridica is None
        assert ref.disciplina is None

    def test_score_similaridade_limites(self):
        """Testa que score respeita limites 0.0 a 1.0."""
        ref = ReferenciaRAG(
            documento_nome="Doc",
            documento_fonte="Fonte",
            tipo_documento="lei",
            conteudo_recuperado="Conteúdo",
            score_similaridade=0.0,
            query_utilizada="query",
        )
        assert ref.score_similaridade == 0.0

        ref2 = ReferenciaRAG(
            documento_nome="Doc",
            documento_fonte="Fonte",
            tipo_documento="lei",
            conteudo_recuperado="Conteúdo",
            score_similaridade=1.0,
            query_utilizada="query",
        )
        assert ref2.score_similaridade == 1.0

    def test_score_similaridade_invalido(self):
        """Testa que score fora dos limites gera erro."""
        with pytest.raises(ValidationError):
            ReferenciaRAG(
                documento_nome="Doc",
                documento_fonte="Fonte",
                tipo_documento="lei",
                conteudo_recuperado="Conteúdo",
                score_similaridade=1.5,
                query_utilizada="query",
            )

    def test_serializacao_model_dump(self):
        """Testa serialização via model_dump."""
        ref = ReferenciaRAG(
            documento_nome="Sumula_331_TST.pdf",
            documento_fonte="/docs/jurisprudencia/Sumula_331_TST.pdf",
            tipo_documento="jurisprudencia",
            conteudo_recuperado="Súmula 331 do TST...",
            score_similaridade=0.88,
            query_utilizada="terceirização responsabilidade",
            metadados={"tribunal": "TST"},
            tribunal="TST",
        )

        dump = ref.model_dump()
        assert isinstance(dump, dict)
        assert dump["documento_nome"] == "Sumula_331_TST.pdf"
        assert dump["tipo_documento"] == "jurisprudencia"
        assert dump["score_similaridade"] == 0.88
        assert dump["tribunal"] == "TST"


class TestReferenciasRAGCollection:
    """Testes para o modelo ReferenciasRAGCollection."""

    def test_criacao_vazia(self):
        """Testa criação de coleção vazia."""
        col = ReferenciasRAGCollection()
        assert col.referencias == []
        assert col.total_consultas_realizadas == 0
        assert col.total_documentos_recuperados == 0
        assert col.consultas_realizadas == []

    def test_adicionar_resultados_simples(self):
        """Testa adição de resultados de uma consulta."""
        col = ReferenciasRAGCollection()
        resultados = [
            {
                "content": "Art. 5º Todos são iguais perante a lei...",
                "similarity": 0.92,
                "metadata": {
                    "document_name": "CF_1988.pdf",
                    "source": "/docs/CF_1988.pdf",
                    "tipo": "lei",
                    "artigo": "Art. 5º",
                    "area": "Direito Constitucional",
                    "disciplina": "Direito_Constitucional",
                },
            }
        ]

        col.adicionar_resultados("direitos fundamentais", resultados)

        assert col.total_consultas_realizadas == 1
        assert col.total_documentos_recuperados == 1
        assert len(col.referencias) == 1
        assert col.consultas_realizadas == ["direitos fundamentais"]

        ref = col.referencias[0]
        assert ref.documento_nome == "CF_1988.pdf"
        assert ref.documento_fonte == "/docs/CF_1988.pdf"
        assert ref.tipo_documento == "lei"
        assert ref.score_similaridade == 0.92
        assert ref.artigo == "Art. 5º"
        assert ref.query_utilizada == "direitos fundamentais"

    def test_adicionar_multiplas_consultas(self):
        """Testa acúmulo de múltiplas consultas."""
        col = ReferenciasRAGCollection()

        # Consulta 1 - 2 resultados
        col.adicionar_resultados(
            "direitos fundamentais",
            [
                {
                    "content": "Conteúdo 1",
                    "similarity": 0.90,
                    "metadata": {"document_name": "Doc1", "source": "s1", "tipo": "lei"},
                },
                {
                    "content": "Conteúdo 2",
                    "similarity": 0.85,
                    "metadata": {"document_name": "Doc2", "source": "s2", "tipo": "doutrina"},
                },
            ],
        )

        # Consulta 2 - 1 resultado
        col.adicionar_resultados(
            "responsabilidade civil",
            [
                {
                    "content": "Conteúdo 3",
                    "similarity": 0.78,
                    "metadata": {
                        "document_name": "Doc3",
                        "source": "s3",
                        "tipo": "jurisprudencia",
                        "tribunal": "STJ",
                    },
                }
            ],
        )

        assert col.total_consultas_realizadas == 2
        assert col.total_documentos_recuperados == 3
        assert len(col.referencias) == 3
        assert col.consultas_realizadas == ["direitos fundamentais", "responsabilidade civil"]

        # Verificar tipos
        tipos = [r.tipo_documento for r in col.referencias]
        assert "lei" in tipos
        assert "doutrina" in tipos
        assert "jurisprudencia" in tipos

    def test_adicionar_resultados_sem_metadata(self):
        """Testa adição de resultados com metadata mínima ou ausente."""
        col = ReferenciasRAGCollection()
        resultados = [{"content": "Conteúdo sem metadata", "similarity": 0.70, "metadata": {}}]

        col.adicionar_resultados("query genérica", resultados)

        assert col.total_documentos_recuperados == 1
        ref = col.referencias[0]
        assert ref.documento_nome == "Documento não identificado"
        assert ref.documento_fonte == "Fonte não identificada"
        assert ref.tipo_documento == "documento"

    def test_identidade_normativa_prevalece_sobre_tag_incorreta(self):
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "liberdade religiosa",
            [
                {
                    "content": "É inviolável a liberdade de consciência e de crença.",
                    "similarity": 0.9,
                    "metadata": {
                        "document_name": "Constituição Federal — Art. 5º, VI",
                        "source": "CF_1988.md",
                        "tipo": "jurisprudencia",
                    },
                }
            ],
        )

        assert col.referencias[0].tipo_documento == "lei"

    def test_julgado_do_bundle_com_classe_incomum_e_jurisprudencia(self):
        """
        Regressão (prod, 27/11/2026): a âncora "CARTA ROGATÓRIA 22380" virava
        "documento" porque a heurística não conhece a sigla, e a questão foi
        reprovada por "âncora ignorada" mesmo citando o julgado em toda resposta.
        O source_type verificado na pesquisa tem de prevalecer.
        """
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "carta rogatória citação de magistrado",
            [
                {
                    "content": "A Corte Especial denegou o exequatur à carta rogatória.",
                    "similarity": 0.0,
                    "metadata": {
                        "document_name": "CARTA ROGATÓRIA 22380",
                        "source": "https://scon.stj.jus.br/SCON/pesquisar.jsp?livre=22380",
                        "source_type": "judgment",
                    },
                }
            ],
        )

        assert col.referencias[0].tipo_documento == "jurisprudencia"

    def test_source_type_nao_contradiz_identidade_reconhecida(self):
        """O título reconhecível continua mandando; source_type só preenche lacuna."""
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "liberdade religiosa",
            [
                {
                    "content": "É inviolável a liberdade de consciência e de crença.",
                    "similarity": 0.9,
                    "metadata": {
                        "document_name": "Constituição Federal — Art. 5º, VI",
                        "source_type": "judgment",
                    },
                }
            ],
        )

        assert col.referencias[0].tipo_documento == "lei"

    def test_adicionar_resultados_vazios(self):
        """Testa adição de consulta sem resultados."""
        col = ReferenciasRAGCollection()
        col.adicionar_resultados("query sem resultados", [])

        assert col.total_consultas_realizadas == 1
        assert col.total_documentos_recuperados == 0
        assert len(col.referencias) == 0
        assert col.consultas_realizadas == ["query sem resultados"]

    def test_resumo_auditoria_com_resultados(self):
        """Testa geração de resumo de auditoria."""
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "direitos fundamentais",
            [
                {
                    "content": "Conteúdo",
                    "similarity": 0.92,
                    "metadata": {"document_name": "CF_1988.pdf", "source": "s1", "tipo": "lei"},
                }
            ],
        )

        resumo = col.resumo_auditoria()
        assert "1 documento(s)" in resumo
        assert "1 consulta(s)" in resumo
        assert "CF_1988.pdf" in resumo
        assert "LEI" in resumo

    def test_resumo_auditoria_vazio(self):
        """Testa resumo quando não há referências."""
        col = ReferenciasRAGCollection()
        resumo = col.resumo_auditoria()
        assert "Nenhuma referência RAG capturada" in resumo

    def test_serializacao_completa(self):
        """Testa serialização model_dump da coleção completa."""
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "query teste",
            [
                {
                    "content": "Conteúdo",
                    "similarity": 0.85,
                    "metadata": {"document_name": "Doc", "source": "src", "tipo": "lei"},
                }
            ],
        )

        dump = col.model_dump()
        assert isinstance(dump, dict)
        assert dump["total_consultas_realizadas"] == 1
        assert dump["total_documentos_recuperados"] == 1
        assert len(dump["referencias"]) == 1
        assert dump["referencias"][0]["documento_nome"] == "Doc"
        assert dump["consultas_realizadas"] == ["query teste"]


class TestIntegracaoReferenciasRAG:
    """Testes de integração com o modelo QuestaoJuridica."""

    def test_questao_juridica_com_referencias(self):
        """Testa que QuestaoJuridica aceita e serializa referências RAG."""
        from datetime import datetime

        from src.oral_question_generation.models.final_output import QuestaoJuridica
        from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "teste",
            [
                {
                    "content": "Conteúdo jurídico",
                    "similarity": 0.9,
                    "metadata": {"document_name": "Lei.pdf", "source": "/lei.pdf", "tipo": "lei"},
                }
            ],
        )

        questao = QuestaoJuridica(
            id_questao="Q-TEST-001",
            disciplina="Direito Civil",
            id_materia="CIV001",
            texto_apoio="Texto de apoio teste",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta 1"],
            padrao_resposta="Padrão de resposta",
            quesitos_fixos=obter_quesitos_fixos(),
            data_geracao=datetime(2026, 1, 1),
            referencias_rag=col,
        )

        assert questao.referencias_rag is not None
        assert questao.referencias_rag.total_documentos_recuperados == 1

        # Verificar export dict
        export = questao.to_dict_for_export()
        assert "referencias_rag" in export
        assert export["referencias_rag"]["total_documentos_recuperados"] == 1

    def test_questao_juridica_sem_referencias(self):
        """Testa que QuestaoJuridica funciona sem referências RAG."""
        from datetime import datetime

        from src.oral_question_generation.models.final_output import QuestaoJuridica
        from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

        questao = QuestaoJuridica(
            id_questao="Q-TEST-002",
            disciplina="Direito Civil",
            id_materia="CIV002",
            texto_apoio="Texto de apoio",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta 1"],
            padrao_resposta="Padrão",
            quesitos_fixos=obter_quesitos_fixos(),
            data_geracao=datetime(2026, 1, 1),
        )

        assert questao.referencias_rag is None

        # Export dict não deve conter referencias_rag
        export = questao.to_dict_for_export()
        assert "referencias_rag" not in export
