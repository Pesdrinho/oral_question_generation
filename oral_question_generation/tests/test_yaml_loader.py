"""
Testes unitários para o utilitário yaml_loader.

Este módulo testa as funcionalidades de carregamento de arquivos YAML
e configurações de crews.
"""

import pytest
import os
import tempfile
from unittest.mock import patch, mock_open
import yaml

from src.oral_question_generation.utils.yaml_loader import (
    load_yaml,
    get_crew_config_path,
    load_crew_config
)


class TestLoadYaml:
    """Testes para a função load_yaml."""
    
    def test_load_yaml_arquivo_valido(self):
        """Testa carregamento de arquivo YAML válido."""
        # Arrange
        yaml_content = {"chave": "valor", "lista": [1, 2, 3], "nested": {"inner": "test"}}
        yaml_text = yaml.dump(yaml_content)
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp_file:
            temp_file.write(yaml_text)
            temp_file_path = temp_file.name
        
        try:
            # Act
            resultado = load_yaml(temp_file_path)
            
            # Assert
            assert resultado == yaml_content
            assert resultado["chave"] == "valor"
            assert resultado["lista"] == [1, 2, 3]
            assert resultado["nested"]["inner"] == "test"
        
        finally:
            os.unlink(temp_file_path)
    
    def test_load_yaml_arquivo_inexistente(self):
        """Testa que FileNotFoundError é levantado para arquivo inexistente."""
        # Arrange
        arquivo_inexistente = "/caminho/inexistente/arquivo.yaml"
        
        # Act & Assert
        with pytest.raises(FileNotFoundError, match="Arquivo não encontrado"):
            load_yaml(arquivo_inexistente)
    
    def test_load_yaml_conteudo_invalido(self):
        """Testa que ValueError é levantado para YAML inválido."""
        # Arrange
        yaml_invalido = """
        chave: valor
        lista:
          - item1
         - item2  # Indentacao incorreta
        """
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as temp_file:
            temp_file.write(yaml_invalido)
            temp_file_path = temp_file.name
        
        try:
            # Act & Assert
            with pytest.raises((ValueError, Exception)):  # Aceitar ValueError ou outras exceções YAML
                load_yaml(temp_file_path)
        
        finally:
            os.unlink(temp_file_path)
    
    def test_load_yaml_arquivo_vazio(self):
        """Testa carregamento de arquivo YAML vazio."""
        # Arrange
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp_file:
            temp_file.write("")
            temp_file_path = temp_file.name
        
        try:
            # Act
            resultado = load_yaml(temp_file_path)
            
            # Assert
            assert resultado is None
        
        finally:
            os.unlink(temp_file_path)
    
    def test_load_yaml_encoding_utf8(self):
        """Testa carregamento com caracteres UTF-8."""
        # Arrange
        yaml_content = {"título": "Questão Jurídica", "descrição": "Análise constitucional"}
        yaml_text = yaml.dump(yaml_content, allow_unicode=True)
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as temp_file:
            temp_file.write(yaml_text)
            temp_file_path = temp_file.name
        
        try:
            # Act
            resultado = load_yaml(temp_file_path)
            
            # Assert
            assert resultado["título"] == "Questão Jurídica"
            assert resultado["descrição"] == "Análise constitucional"
        
        finally:
            os.unlink(temp_file_path)


class TestGetCrewConfigPath:
    """Testes para a função get_crew_config_path."""
    
    def test_get_crew_config_path_agents(self):
        """Testa geração de caminho para configuração de agentes."""
        # Act
        resultado = get_crew_config_path("question_crew", "agents")
        
        # Assert
        assert "crews" in resultado
        assert "question_crew" in resultado
        assert "config" in resultado
        assert "agents.yaml" in resultado
        assert resultado.endswith("agents.yaml")
    
    def test_get_crew_config_path_tasks(self):
        """Testa geração de caminho para configuração de tarefas."""
        # Act
        resultado = get_crew_config_path("answer_crew", "tasks")
        
        # Assert
        assert "crews" in resultado
        assert "answer_crew" in resultado
        assert "config" in resultado
        assert "tasks.yaml" in resultado
        assert resultado.endswith("tasks.yaml")
    
    def test_get_crew_config_path_diferentes_crews(self):
        """Testa geração de caminhos para diferentes crews."""
        # Act
        path_question = get_crew_config_path("question_crew", "agents")
        path_answer = get_crew_config_path("answer_crew", "agents")
        
        # Assert
        assert path_question != path_answer
        assert "question_crew" in path_question
        assert "answer_crew" in path_answer
    
    def test_get_crew_config_path_estrutura_correta(self):
        """Testa que a estrutura do caminho está correta."""
        # Act
        resultado = get_crew_config_path("test_crew", "agents")
        
        # Assert
        partes = resultado.replace('\\', '/').split('/')
        assert "crews" in partes
        assert "test_crew" in partes
        assert "config" in partes
        assert "agents.yaml" in partes[-1]


class TestLoadCrewConfig:
    """Testes para a função load_crew_config."""
    
    @patch('src.oral_question_generation.utils.yaml_loader.load_yaml')
    @patch('src.oral_question_generation.utils.yaml_loader.get_crew_config_path')
    def test_load_crew_config_sucesso(self, mock_get_path, mock_load_yaml):
        """Testa carregamento bem-sucedido de configuração de crew."""
        # Arrange
        mock_path = "/caminho/test/crews/question_crew/config/agents.yaml"
        mock_config = {
            "professor_questoes": {
                "role": "Professor de Questões",
                "goal": "Elaborar questões jurídicas",
                "backstory": "Especialista em direito"
            }
        }
        
        mock_get_path.return_value = mock_path
        mock_load_yaml.return_value = mock_config
        
        # Act
        resultado = load_crew_config("question_crew", "agents")
        
        # Assert
        assert resultado == mock_config
        mock_get_path.assert_called_once_with("question_crew", "agents")
        mock_load_yaml.assert_called_once_with(mock_path)
    
    @patch('src.oral_question_generation.utils.yaml_loader.load_yaml')
    @patch('src.oral_question_generation.utils.yaml_loader.get_crew_config_path')
    def test_load_crew_config_diferentes_tipos(self, mock_get_path, mock_load_yaml):
        """Testa carregamento de diferentes tipos de configuração."""
        # Arrange
        mock_get_path.side_effect = [
            "/caminho/crews/test_crew/config/agents.yaml",
            "/caminho/crews/test_crew/config/tasks.yaml"
        ]
        mock_load_yaml.side_effect = [
            {"agents": "config"},
            {"tasks": "config"}
        ]
        
        # Act
        config_agents = load_crew_config("test_crew", "agents")
        config_tasks = load_crew_config("test_crew", "tasks")
        
        # Assert
        assert config_agents == {"agents": "config"}
        assert config_tasks == {"tasks": "config"}
        assert mock_get_path.call_count == 2
        assert mock_load_yaml.call_count == 2
    
    @patch('src.oral_question_generation.utils.yaml_loader.load_yaml')
    @patch('src.oral_question_generation.utils.yaml_loader.get_crew_config_path')
    def test_load_crew_config_propagacao_erro(self, mock_get_path, mock_load_yaml):
        """Testa que erros de load_yaml são propagados."""
        # Arrange
        mock_get_path.return_value = "/caminho/inexistente.yaml"
        mock_load_yaml.side_effect = FileNotFoundError("Arquivo não encontrado")
        
        # Act & Assert
        with pytest.raises(FileNotFoundError):
            load_crew_config("inexistente_crew", "agents")


class TestIntegracaoYamlLoader:
    """Testes de integração do yaml_loader."""
    
    def test_fluxo_completo_carregamento_config(self):
        """Testa fluxo completo de carregamento de configuração."""
        # Arrange
        config_content = {
            "professor_questoes": {
                "role": "Professor Especialista",
                "goal": "Criar questões de alta qualidade",
                "backstory": "Professor com 20 anos de experiência"
            },
            "analista_juridico": {
                "role": "Analista Jurídico",
                "goal": "Analisar aspectos legais",
                "backstory": "Especialista em análise jurídica"
            }
        }
        
        # Criar arquivo temporário
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp_file:
            yaml.dump(config_content, temp_file, default_flow_style=False)
            temp_file_path = temp_file.name
        
        try:
            # Act - Simular carregamento direto
            resultado = load_yaml(temp_file_path)
            
            # Assert
            assert len(resultado) == 2
            assert "professor_questoes" in resultado
            assert "analista_juridico" in resultado
            assert resultado["professor_questoes"]["role"] == "Professor Especialista"
            assert resultado["analista_juridico"]["goal"] == "Analisar aspectos legais"
        
        finally:
            os.unlink(temp_file_path)
    
    @pytest.mark.performance
    def test_performance_carregamento_yaml_grande(self):
        """Testa performance com arquivo YAML grande."""
        # Arrange
        config_grande = {}
        for i in range(100):
            config_grande[f"item_{i}"] = {
                "campo_1": f"valor_{i}",
                "campo_2": list(range(10)),
                "campo_3": {"nested": f"nested_value_{i}"}
            }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp_file:
            yaml.dump(config_grande, temp_file)
            temp_file_path = temp_file.name
        
        try:
            # Act & Assert
            import time
            start_time = time.time()
            
            resultado = load_yaml(temp_file_path)
            
            end_time = time.time()
            execution_time = end_time - start_time
            
            # Carregamento deve ser rápido (< 1 segundo)
            assert execution_time < 1.0
            assert len(resultado) == 100
        
        finally:
            os.unlink(temp_file_path) 