"""
Testes específicos para validadores Pydantic customizados.

Este módulo testa todos os validadores customizados implementados
nos modelos base para garantir robustez e qualidade dos dados.
"""

# Imports padrão
import os
import sys
from unittest.mock import patch

# Imports de terceiros
import pytest
from pydantic import ValidationError

# Configurar path para imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

# Imports locais
from src.oral_question_generation.models.base import (
    QuesitoCriterio, QuesitosFixos, QuesitoPergunta, ReferenciaLegal,
    TopicoAvaliacao, PerguntaComResposta
)

class TestQuesitoCriterioValidators:
    """Testes para validadores do QuesitoCriterio."""
    
    def test_conceito_valido_deve_passar(self):
        """Testa que conceitos válidos passam na validação."""
        criterio = QuesitoCriterio(
            conceito_0="Ausência total de argumentação jurídica adequada",
            conceito_1="Argumentação jurídica precária com falhas significativas",
            conceito_2="Argumentação jurídica satisfatória e bem fundamentada"
        )
        
        assert criterio.conceito_0 == "Ausência total de argumentação jurídica adequada"
        assert criterio.conceito_1 == "Argumentação jurídica precária com falhas significativas"
        assert criterio.conceito_2 == "Argumentação jurídica satisfatória e bem fundamentada"
    
    def test_conceito_vazio_deve_falhar(self):
        """Testa que conceitos vazios falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="",
                conceito_1="Argumentação precária mas aceitável na avaliação",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Pydantic valida min_length primeiro
        assert "at least 10 characters" in str(exc_info.value)
    
    def test_conceito_apenas_espacos_deve_falhar(self):
        """Testa que conceitos com apenas espaços falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="          ",  # 10 espaços para passar min_length
                conceito_1="Argumentação precária mas aceitável na avaliação",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Nosso validador customizado deve capturar isso
        assert "Conceito não pode estar vazio" in str(exc_info.value)
    
    def test_conceito_muito_curto_deve_falhar(self):
        """Testa que conceitos muito curtos falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="Ruim",  # Muito curto
                conceito_1="Argumentação precária mas aceitável",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Validação de tamanho mínimo do Pydantic
        assert "at least 10 characters" in str(exc_info.value)
    
    def test_conceito_muito_longo_deve_falhar(self):
        """Testa que conceitos muito longos falham na validação."""
        conceito_longo = "x" * 250  # Mais que o limite de 200 caracteres
        
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0=conceito_longo,
                conceito_1="Argumentação precária mas aceitável na avaliação",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Validação de tamanho máximo do Pydantic
        assert "at most 200 characters" in str(exc_info.value)
    
    def test_conceito_sem_texto_valido_deve_falhar(self):
        """Testa que conceitos sem texto válido falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="1234567890",  # 10 números para passar min_length
                conceito_1="Argumentação precária mas aceitável na avaliação",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Nosso validador customizado deve capturar isso
        assert "deve conter texto válido" in str(exc_info.value)
    
    def test_conceito_muito_repetitivo_deve_falhar(self):
        """Testa que conceitos muito repetitivos falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="texto texto texto texto texto",  # Muito repetitivo mas passa min_length
                conceito_1="Argumentação precária mas aceitável na avaliação",
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        # Nosso validador customizado deve capturar isso
        assert "muito repetitivo" in str(exc_info.value)
    
    def test_conceitos_identicos_deve_falhar(self):
        """Testa que conceitos idênticos falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoCriterio(
                conceito_0="Argumentação adequada e bem fundamentada",
                conceito_1="Argumentação adequada e bem fundamentada",  # Idêntico
                conceito_2="Argumentação satisfatória e bem fundamentada"
            )
        
        assert "devem ser únicos e diferentes" in str(exc_info.value)
    
    def test_normalizacao_espacos_deve_funcionar(self):
        """Testa que espaços extras são normalizados."""
        criterio = QuesitoCriterio(
            conceito_0="  Ausência total de argumentação  ",
            conceito_1="  Argumentação precária  ",
            conceito_2="  Argumentação satisfatória  "
        )
        
        assert criterio.conceito_0 == "Ausência total de argumentação"
        assert criterio.conceito_1 == "Argumentação precária"
        assert criterio.conceito_2 == "Argumentação satisfatória"

class TestQuesitosFixosValidators:
    """Testes para validadores do QuesitosFixos."""
    
    @pytest.fixture
    def quesito_valido(self):
        """Fixture com quesito válido."""
        return QuesitoCriterio(
            conceito_0="Desempenho inadequado neste critério",
            conceito_1="Desempenho parcialmente adequado neste critério",
            conceito_2="Desempenho plenamente adequado neste critério"
        )
    
    def test_quesitos_fixos_completos_deve_passar(self, quesito_valido):
        """Testa que quesitos fixos completos passam na validação."""
        quesitos = QuesitosFixos(
            argumentacao=quesito_valido,
            raciocinio=quesito_valido,
            comunicacao=quesito_valido,
            vernaculo=quesito_valido,
            linguagem_juridica=quesito_valido
        )
        
        assert quesitos.argumentacao is not None
        assert quesitos.raciocinio is not None
        assert quesitos.comunicacao is not None
        assert quesitos.vernaculo is not None
        assert quesitos.linguagem_juridica is not None
    
    def test_quesito_faltante_deve_falhar(self, quesito_valido):
        """Testa que quesitos faltantes falham na validação."""
        with pytest.raises(ValidationError):
            QuesitosFixos(
                argumentacao=quesito_valido,
                raciocinio=quesito_valido,
                comunicacao=quesito_valido,
                vernaculo=quesito_valido
                # linguagem_juridica ausente
            )

class TestQuesitoPerguntaValidators:
    """Testes para validadores do QuesitoPergunta."""
    
    def test_quesito_pergunta_valido_deve_passar(self):
        """Testa que quesito de pergunta válido passa na validação."""
        quesito = QuesitoPergunta(
            pergunta_relacionada="Analise os aspectos constitucionais da federação brasileira",
            criterio_especifico="O candidato deve demonstrar conhecimento dos princípios federativos",
            conceitos_avaliacao=[
                "Não demonstra conhecimento dos princípios federativos",
                "Demonstra conhecimento parcial dos princípios federativos",
                "Demonstra conhecimento completo dos princípios federativos"
            ]
        )
        
        assert "federação" in quesito.pergunta_relacionada
        assert "demonstrar" in quesito.criterio_especifico
        assert len(quesito.conceitos_avaliacao) == 3
    
    def test_pergunta_muito_curta_deve_falhar(self):
        """Testa que pergunta muito curta falha na validação."""
        with pytest.raises(ValidationError):
            QuesitoPergunta(
                pergunta_relacionada="Analise",  # Muito curta
                criterio_especifico="O candidato deve demonstrar conhecimento adequado",
                conceitos_avaliacao=["A", "B", "C"]
            )
    
    def test_pergunta_sem_indicadores_deve_falhar(self):
        """Testa que pergunta sem indicadores válidos falha na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoPergunta(
                pergunta_relacionada="Este é apenas um texto comum sem comando",
                criterio_especifico="O candidato deve demonstrar conhecimento adequado",
                conceitos_avaliacao=[
                    "Não demonstra conhecimento",
                    "Demonstra conhecimento parcial",
                    "Demonstra conhecimento completo"
                ]
            )
        
        assert "pergunta ou comando de análise válido" in str(exc_info.value)
    
    def test_criterio_vazio_deve_falhar(self):
        """Testa que critério vazio falha na validação."""
        with pytest.raises(ValidationError):
            QuesitoPergunta(
                pergunta_relacionada="Analise os aspectos constitucionais",
                criterio_especifico="",  # Vazio
                conceitos_avaliacao=["A", "B", "C"]
            )
    
    def test_conceitos_insuficientes_deve_falhar(self):
        """Testa que número incorreto de conceitos falha na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoPergunta(
                pergunta_relacionada="Analise os aspectos constitucionais",
                criterio_especifico="O candidato deve demonstrar conhecimento",
                conceitos_avaliacao=["A", "B"]  # Apenas 2 conceitos
            )
        
        # Pydantic retorna mensagem sobre lista ter pelo menos 3 itens
        assert "at least 3 items" in str(exc_info.value)
    
    def test_conceitos_identicos_deve_falhar(self):
        """Testa que conceitos idênticos falham na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoPergunta(
                pergunta_relacionada="Analise os aspectos constitucionais",
                criterio_especifico="O candidato deve demonstrar conhecimento",
                conceitos_avaliacao=[
                    "Demonstra conhecimento adequado",
                    "Demonstra conhecimento adequado",  # Duplicado
                    "Demonstra conhecimento excelente"
                ]
            )
        
        assert "devem ser únicos" in str(exc_info.value)
    
    def test_conceito_muito_curto_deve_falhar(self):
        """Testa que conceito muito curto falha na validação."""
        with pytest.raises(ValidationError) as exc_info:
            QuesitoPergunta(
                pergunta_relacionada="Analise os aspectos constitucionais",
                criterio_especifico="O candidato deve demonstrar conhecimento",
                conceitos_avaliacao=[
                    "Ruim",  # Muito curto
                    "Demonstra conhecimento parcial adequado",
                    "Demonstra conhecimento completo e excelente"
                ]
            )
        
        assert "muito curto" in str(exc_info.value)

class TestReferenciaLegalValidators:
    """Testes para validadores do ReferenciaLegal."""
    
    def test_referencia_legal_valida_deve_passar(self):
        """Testa que referência legal válida passa na validação."""
        ref = ReferenciaLegal(
            tipo="constituição",
            numero="1988",
            artigo="18",
            descricao="Organização político-administrativa do Estado"
        )
        
        assert ref.tipo == "constituição"
        assert ref.numero == "1988"
        assert ref.artigo == "18"
        assert "político-administrativa" in ref.descricao
    
    def test_tipo_invalido_deve_falhar(self):
        """Testa que tipo inválido falha na validação."""
        with pytest.raises(ValidationError):
            ReferenciaLegal(
                tipo="tipo_inexistente",  # Tipo não permitido
                descricao="Descrição válida para teste"
            )
    
    def test_numero_com_caracteres_invalidos_deve_falhar(self):
        """Testa que número com caracteres inválidos falha na validação."""
        with pytest.raises(ValidationError):
            ReferenciaLegal(
                tipo="lei",
                numero="123@abc",  # Caracteres inválidos
                descricao="Descrição válida para teste"
            )
    
    def test_artigo_com_formato_invalido_deve_falhar(self):
        """Testa que artigo com formato inválido falha na validação."""
        with pytest.raises(ValidationError):
            ReferenciaLegal(
                tipo="lei",
                artigo="artigo@123",  # Formato inválido
                descricao="Descrição válida para teste"
            )
    
    def test_descricao_muito_curta_deve_falhar(self):
        """Testa que descrição muito curta falha na validação."""
        with pytest.raises(ValidationError):
            ReferenciaLegal(
                tipo="lei",
                descricao="Curta"  # Muito curta
            )
    
    def test_campos_opcionais_podem_ser_nulos(self):
        """Testa que campos opcionais podem ser nulos."""
        ref = ReferenciaLegal(
            tipo="doutrina",
            descricao="Descrição adequada para referência doutrinária"
        )
        
        assert ref.numero is None
        assert ref.artigo is None
        assert ref.tipo == "doutrina"
    
    def test_normalizacao_espacos_deve_funcionar(self):
        """Testa que espaços extras são normalizados."""
        ref = ReferenciaLegal(
            tipo="lei",
            numero="  12345  ",
            artigo="  5º  ",
            descricao="Descrição com espaços extras"
        )
        
        assert ref.numero == "12345"
        assert ref.artigo == "5º"

class TestTopicoAvaliacaoValidators:
    """Testes para validadores do TopicoAvaliacao."""
    
    def test_topico_avaliacao_valido_deve_passar(self):
        """Testa que tópico de avaliação válido passa na validação."""
        topico = TopicoAvaliacao(
            topico_principal="Federalismo brasileiro",
            subtopicos=["Competências da União", "Autonomia dos estados", "Repartição tributária"],
            peso_avaliativo=0.8
        )
        
        assert topico.topico_principal == "Federalismo brasileiro"
        assert len(topico.subtopicos) == 3
        assert topico.peso_avaliativo == 0.8
    
    def test_topico_principal_vazio_deve_falhar(self):
        """Testa que tópico principal vazio falha na validação."""
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="",  # Vazio
                subtopicos=["Subtópico válido"]
            )
    
    def test_topico_muito_curto_deve_falhar(self):
        """Testa que tópico muito curto falha na validação."""
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="A",  # Muito curto
                subtopicos=["Subtópico válido"]
            )
    
    def test_subtopico_muito_longo_deve_falhar(self):
        """Testa que subtópico muito longo falha na validação."""
        subtopico_longo = "x" * 60  # Mais que o limite de 50 caracteres
        
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="Tópico válido",
                subtopicos=[subtopico_longo]
            )
    
    def test_peso_fora_do_range_deve_falhar(self):
        """Testa que peso fora do range falha na validação."""
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="Tópico válido",
                peso_avaliativo=1.5  # Maior que 1.0
            )
        
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="Tópico válido",
                peso_avaliativo=-0.1  # Menor que 0.0
            )
    
    def test_normalizacao_capitalizacao_deve_funcionar(self):
        """Testa que capitalização é normalizada."""
        topico = TopicoAvaliacao(
            topico_principal="federalismo brasileiro",  # Minúscula
            subtopicos=["competências da união", "autonomia dos estados"]  # Minúsculas
        )
        
        assert topico.topico_principal == "Federalismo brasileiro"
        assert topico.subtopicos[0] == "Competências da união"
        assert topico.subtopicos[1] == "Autonomia dos estados"
    
    def test_remocao_duplicatas_deve_funcionar(self):
        """Testa que duplicatas são removidas."""
        topico = TopicoAvaliacao(
            topico_principal="Federalismo",
            subtopicos=["Competências", "Autonomia", "competências", "COMPETÊNCIAS"]
        )
        
        # Deve manter apenas uma versão de "competências"
        assert len(topico.subtopicos) == 2
        assert "Competências" in topico.subtopicos
        assert "Autonomia" in topico.subtopicos
    
    def test_subtopicos_vazios_devem_ser_removidos(self):
        """Testa que subtópicos vazios são removidos."""
        topico = TopicoAvaliacao(
            topico_principal="Federalismo",
            subtopicos=["Competências", "", "   ", "Autonomia", "A"]  # Vazios e muito curtos
        )
        
        # Deve manter apenas os válidos
        assert len(topico.subtopicos) == 2
        assert "Competências" in topico.subtopicos
        assert "Autonomia" in topico.subtopicos

class TestPerguntaComRespostaValidators:
    """Testes para validadores do PerguntaComResposta."""
    
    def test_pergunta_com_resposta_valida_deve_passar(self):
        """Testa que pergunta com resposta válida passa na validação."""
        par = PerguntaComResposta(
            pergunta="Analise os princípios constitucionais do federalismo brasileiro",
            padrao_resposta="O candidato deve demonstrar conhecimento dos princípios fundamentais que regem a organização federativa do Estado brasileiro, incluindo autonomia, participação e cooperação entre os entes federativos, bem como a repartição de competências estabelecida pela Constituição Federal de 1988 e seus reflexos na estrutura político-administrativa.",
            pontos_chave=["Autonomia", "Competências", "Cooperação"]
        )
        
        assert "federalismo" in par.pergunta
        assert "candidato deve demonstrar" in par.padrao_resposta
        assert len(par.pontos_chave) == 3
    
    def test_pergunta_sem_indicadores_deve_falhar(self):
        """Testa que pergunta sem indicadores falha na validação."""
        with pytest.raises(ValidationError):
            PerguntaComResposta(
                pergunta="Este é apenas um texto sem comando",  # Sem indicadores
                padrao_resposta="O candidato deve demonstrar conhecimento adequado sobre o tema abordado na questão, considerando os aspectos principais."
            )
    
    def test_padrao_resposta_muito_curto_deve_falhar(self):
        """Testa que padrão de resposta muito curto falha na validação."""
        with pytest.raises(ValidationError):
            PerguntaComResposta(
                pergunta="Analise os aspectos constitucionais",
                padrao_resposta="Resposta muito curta"  # Muito curta
            )
    
    def test_pontos_chave_muito_longos_devem_falhar(self):
        """Testa que pontos-chave muito longos falham na validação."""
        ponto_longo = "x" * 110  # Mais que o limite de 100 caracteres
        
        with pytest.raises(ValidationError):
            PerguntaComResposta(
                pergunta="Analise os aspectos constitucionais",
                padrao_resposta="O candidato deve demonstrar conhecimento adequado sobre o tema abordado na questão, considerando os aspectos principais da matéria.",
                pontos_chave=[ponto_longo]
            )
    
    def test_pontos_chave_duplicados_devem_ser_removidos(self):
        """Testa que pontos-chave duplicados são removidos."""
        par = PerguntaComResposta(
            pergunta="Analise os aspectos constitucionais",
            padrao_resposta="O candidato deve demonstrar conhecimento adequado sobre o tema abordado na questão, considerando os aspectos principais da matéria constitucional brasileira, incluindo princípios fundamentais, direitos e garantias constitucionais, organização dos poderes e estrutura federativa do Estado brasileiro.",
            pontos_chave=["Autonomia", "Competências", "autonomia", "AUTONOMIA", "Cooperação"]
        )
        
        # Verificar que duplicatas foram removidas (case-insensitive)
        assert len(par.pontos_chave) == 3  # autonomia, competências, cooperação
        pontos_normalizados = [p.lower() for p in par.pontos_chave]
        assert "autonomia" in pontos_normalizados
        assert "competências" in pontos_normalizados
        assert "cooperação" in pontos_normalizados
    
    def test_pontos_chave_vazios_devem_ser_removidos(self):
        """Testa que pontos-chave vazios são removidos."""
        par = PerguntaComResposta(
            pergunta="Analise os aspectos constitucionais",
            padrao_resposta="O candidato deve demonstrar conhecimento adequado sobre o tema abordado na questão, considerando os aspectos principais da matéria constitucional brasileira, incluindo princípios fundamentais, direitos e garantias constitucionais, organização dos poderes e estrutura federativa do Estado brasileiro.",
            pontos_chave=["Autonomia", "", "   ", "A", "Competências"]  # Vazios e muito curtos
        )
        
        # Verificar que vazios e muito curtos foram removidos
        assert len(par.pontos_chave) == 2  # Apenas "Autonomia" e "Competências"
        assert "Autonomia" in par.pontos_chave
        assert "Competências" in par.pontos_chave
        assert "" not in par.pontos_chave
        assert "A" not in par.pontos_chave

# ===== TESTES DE INTEGRAÇÃO DOS VALIDADORES =====

@pytest.mark.integration
class TestValidadoresIntegracao:
    """Testes de integração para validadores."""
    
    def test_pipeline_completo_validacao_deve_funcionar(self):
        """Testa pipeline completo de validação de modelos."""
        # Criar quesito válido
        quesito = QuesitoCriterio(
            conceito_0="Argumentação jurídica inadequada e sem fundamentação",
            conceito_1="Argumentação jurídica precária com falhas significativas",
            conceito_2="Argumentação jurídica satisfatória e bem fundamentada"
        )
        
        # Criar quesitos fixos válidos
        quesitos_fixos = QuesitosFixos(
            argumentacao=quesito,
            raciocinio=quesito,
            comunicacao=quesito,
            vernaculo=quesito,
            linguagem_juridica=quesito
        )
        
        # Criar quesito de pergunta válido
        quesito_pergunta = QuesitoPergunta(
            pergunta_relacionada="Analise os aspectos constitucionais do federalismo",
            criterio_especifico="O candidato deve demonstrar conhecimento dos princípios federativos",
            conceitos_avaliacao=[
                "Não demonstra conhecimento dos princípios federativos",
                "Demonstra conhecimento parcial dos princípios federativos",
                "Demonstra conhecimento completo dos princípios federativos"
            ]
        )
        
        # Criar tópico de avaliação válido
        topico = TopicoAvaliacao(
            topico_principal="Federalismo brasileiro",
            subtopicos=["Competências", "Autonomia", "Cooperação"],
            peso_avaliativo=0.8
        )
        
        # Criar pergunta com resposta válida
        pergunta_resposta = PerguntaComResposta(
            pergunta="Analise os princípios do federalismo brasileiro",
            padrao_resposta="O candidato deve demonstrar conhecimento dos princípios fundamentais que regem a organização federativa do Estado brasileiro, incluindo autonomia, participação e cooperação entre os entes federativos, bem como a repartição de competências estabelecida pela Constituição Federal de 1988 e seus reflexos na estrutura político-administrativa.",
            pontos_chave=["Autonomia", "Competências", "Cooperação"]
        )
        
        # Verificar que todos foram criados com sucesso
        assert quesitos_fixos.argumentacao.conceito_2 == "Argumentação jurídica satisfatória e bem fundamentada"
        assert quesito_pergunta.criterio_especifico == "O candidato deve demonstrar conhecimento dos princípios federativos"
        assert topico.topico_principal == "Federalismo brasileiro"
        assert pergunta_resposta.pergunta == "Analise os princípios do federalismo brasileiro"
    
    def test_validacao_cruzada_consistencia_deve_funcionar(self):
        """Testa validação cruzada de consistência entre modelos."""
        # Este teste verifica se modelos relacionados mantêm consistência
        
        # Criar pergunta e quesito relacionado
        pergunta = "Analise os aspectos constitucionais da federação"
        
        pergunta_resposta = PerguntaComResposta(
            pergunta=pergunta,
            padrao_resposta="O candidato deve demonstrar conhecimento dos aspectos constitucionais que regem a organização federativa brasileira, incluindo os princípios fundamentais do federalismo, a distribuição de competências entre os entes federativos e os mecanismos de cooperação estabelecidos pela Constituição Federal.",
            pontos_chave=["Constituição", "Federação", "Organização"]
        )
        
        quesito_pergunta = QuesitoPergunta(
            pergunta_relacionada=pergunta,  # Mesma pergunta
            criterio_especifico="Deve demonstrar conhecimento constitucional adequado",
            conceitos_avaliacao=[
                "Não demonstra conhecimento constitucional adequado",
                "Demonstra conhecimento constitucional parcial",
                "Demonstra conhecimento constitucional completo"
            ]
        )
        
        # Verificar consistência
        assert pergunta_resposta.pergunta == quesito_pergunta.pergunta_relacionada
        # Verificar presença da palavra "constitucional" (case-insensitive)
        assert "constitucionais" in pergunta_resposta.padrao_resposta.lower()
        assert "federação" in pergunta_resposta.pergunta.lower()
        assert len(quesito_pergunta.conceitos_avaliacao) == 3

@pytest.mark.performance
class TestValidadoresPerformance:
    """Testes de performance dos validadores."""
    
    def test_validacao_em_lote_deve_ser_eficiente(self):
        """Testa que validação em lote é eficiente."""
        import time
        
        # Criar dados de teste
        dados_quesito = {
            "conceito_0": "Desempenho inadequado neste critério de avaliação",
            "conceito_1": "Desempenho parcialmente adequado neste critério",
            "conceito_2": "Desempenho plenamente adequado neste critério"
        }
        
        # Medir tempo de validação em lote
        start_time = time.time()
        
        quesitos = []
        for i in range(100):  # 100 validações
            quesito = QuesitoCriterio(**dados_quesito)
            quesitos.append(quesito)
        
        end_time = time.time()
        
        # Deve completar em menos de 1 segundo
        assert end_time - start_time < 1.0
        assert len(quesitos) == 100
    
    def test_validacao_com_dados_grandes_deve_ser_rapida(self):
        """Testa que validação com dados grandes é rápida."""
        import time
        
        # Criar dados grandes
        texto_grande = "Esta é uma descrição muito longa que contém muitas palavras e frases para testar a performance da validação com textos extensos. " * 10
        
        start_time = time.time()
        
        # Validar modelo com texto grande
        topico = TopicoAvaliacao(
            topico_principal="Tópico para teste de performance",
            subtopicos=[f"Subtópico {i}" for i in range(20)]  # 20 subtópicos
        )
        
        end_time = time.time()
        
        # Deve completar rapidamente
        assert end_time - start_time < 0.1
        assert len(topico.subtopicos) == 20 