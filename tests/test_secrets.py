"""
Testes da ponte entre secrets em disco e o ambiente.

O caminho de produção é o Swarm montando `/run/secrets/<nome>`. Aqui o
diretório é um `tmp_path`, e `SECRETS_DIR`/`DIRETORIO_SECRETS` é redirecionado
para ele — nenhum teste toca o sistema de arquivos real.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.config import secrets as mod


@pytest.fixture
def secretos(tmp_path, monkeypatch):
    """Diretório de secrets isolado, com o ambiente limpo das chaves usadas."""
    monkeypatch.setattr(mod, "DIRETORIO_SECRETS", tmp_path)
    monkeypatch.setattr(mod, "_ORIGENS", {})

    # `carregar_secrets` escreve direto em os.environ, então o que um teste
    # injeta vaza para o seguinte. Limpar os canônicos e todos os seus aliases
    # mantém cada caso independente.
    nomes = {"MINHA_CHAVE", "MINHA_CHAVE_FILE", "OPENROUTER_API_KEY_SUBJETIVAS"}
    for canonico, aliases in mod.ALIASES.items():
        nomes.add(canonico)
        nomes.update(aliases)
    for nome in nomes:
        monkeypatch.delenv(nome, raising=False)
    return tmp_path


class TestResolucao:
    def test_secret_em_disco_vira_variavel(self, secretos, monkeypatch):
        (secretos / "MINHA_CHAVE").write_text("valor-secreto")
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "valor-secreto"

    def test_nome_minusculo_e_promovido(self, secretos):
        (secretos / "minha_chave").write_text("valor-secreto")
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "valor-secreto"

    def test_quebra_de_linha_final_e_removida(self, secretos):
        """A caixa de texto do Portainer acrescenta \\n; o token não pode levá-lo."""
        (secretos / "MINHA_CHAVE").write_text("token-limpo\n")
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "token-limpo"

    def test_variavel_ja_definida_vence_o_secret(self, secretos, monkeypatch):
        monkeypatch.setenv("MINHA_CHAVE", "do-ambiente")
        (secretos / "MINHA_CHAVE").write_text("do-secret")
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "do-ambiente"

    def test_variavel_vazia_nao_vence_o_secret(self, secretos, monkeypatch):
        """
        Regressão do modo de falha real: o compose referencia `${VAR}` e a stack
        não define `VAR`, então o Docker injeta string vazia. Se vazio contasse
        como definido, o branco venceria o secret e a chave sumiria de novo.
        """
        monkeypatch.setenv("MINHA_CHAVE", "")
        (secretos / "MINHA_CHAVE").write_text("do-secret")
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "do-secret"

    def test_sufixo_file_aponta_para_fora_do_diretorio(self, secretos, tmp_path, monkeypatch):
        externo = tmp_path / "fora.txt"
        externo.write_text("valor-externo")
        monkeypatch.setenv("MINHA_CHAVE_FILE", str(externo))
        mod.carregar_secrets()
        assert mod.os.environ["MINHA_CHAVE"] == "valor-externo"

    def test_arquivo_inexistente_nao_quebra(self, secretos, monkeypatch):
        monkeypatch.setenv("MINHA_CHAVE_FILE", str(secretos / "nao-existe"))
        mod.carregar_secrets()
        assert "MINHA_CHAVE" not in mod.os.environ

    def test_diretorio_ausente_nao_quebra(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mod, "DIRETORIO_SECRETS", tmp_path / "inexistente")
        assert mod.carregar_secrets() == {}

    def test_idempotente(self, secretos):
        (secretos / "MINHA_CHAVE").write_text("primeiro")
        mod.carregar_secrets()
        (secretos / "MINHA_CHAVE").write_text("segundo")
        mod.carregar_secrets()
        # A segunda passada não sobrescreve o que já está definido.
        assert mod.os.environ["MINHA_CHAVE"] == "primeiro"

    def test_chave_por_servico_satisfaz_o_nome_canonico(self, secretos, monkeypatch):
        """
        As chaves de LLM são separadas por serviço no Portainer
        (`openrouter_api_key_orais`). Sem promover o alias, o secret é montado
        e mesmo assim a geração falha com "OPENROUTER_API_KEY não encontrada".
        """
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        (secretos / "openrouter_api_key_orais").write_text("sk-or-das-orais")

        mod.carregar_secrets()

        assert mod.os.environ["OPENROUTER_API_KEY"] == "sk-or-das-orais"
        assert mod.resolver("OPENROUTER_API_KEY") == ("sk-or-das-orais", "secret")

    def test_chave_de_subjetivas_nao_e_adotada(self, secretos, monkeypatch):
        """Pegar a chave do outro serviço gastaria o orçamento errado, calado."""
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        (secretos / "openrouter_api_key_subjetivas").write_text("sk-or-das-subjetivas")

        mod.carregar_secrets()

        assert "OPENROUTER_API_KEY" not in mod.os.environ

    def test_nome_canonico_vence_o_alias(self, secretos, monkeypatch):
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        (secretos / "OPENROUTER_API_KEY").write_text("canonico")
        (secretos / "openrouter_api_key_orais").write_text("alias")

        mod.carregar_secrets()

        assert mod.os.environ["OPENROUTER_API_KEY"] == "canonico"

    def test_origem_continua_secret_apos_hidratar(self, secretos):
        """
        Depois de injetado, o valor está em `os.environ` — mas reportá-lo como
        'ambiente' apagaria a única informação que importa aqui: variável de
        serviço some no próximo redeploy, secret não.
        """
        (secretos / "MINHA_CHAVE").write_text("v")
        mod.carregar_secrets()
        assert mod.resolver("MINHA_CHAVE") == ("v", "secret")

    def test_resolver_informa_a_origem(self, secretos, monkeypatch):
        assert mod.resolver("MINHA_CHAVE") == (None, "ausente")
        (secretos / "MINHA_CHAVE").write_text("v")
        assert mod.resolver("MINHA_CHAVE") == ("v", "secret")
        monkeypatch.setenv("MINHA_CHAVE", "w")
        assert mod.resolver("MINHA_CHAVE") == ("w", "ambiente")


class TestInventario:
    def test_nao_expoe_valor_de_segredo(self, secretos, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-nao-pode-vazar")
        estado = mod.estado_da_configuracao()
        assert estado["segredos"]["OPENROUTER_API_KEY"]["configurada"] is True
        assert "sk-nao-pode-vazar" not in str(estado)

    def test_alias_do_jurisprudencias_e_reconhecido(self, secretos, monkeypatch):
        """
        O cliente aceita quatro grafias. Reportar 'ausente' porque o operador
        usou um alias mandaria alguém depurar uma chave que está lá.
        """
        monkeypatch.setenv("JURISPRUDENCIAS_AI_TOKEN", "jur_token")
        registro = mod.estado_da_configuracao()["segredos"]["JURISPRUDENCIA_AI_API_KEY"]
        assert registro["configurada"] is True
        assert registro["via_alias"] == "JURISPRUDENCIAS_AI_TOKEN"

    def test_segredo_ausente_aparece_na_lista(self, secretos, monkeypatch):
        monkeypatch.delenv("DATAJUD_API_KEY", raising=False)
        estado = mod.estado_da_configuracao()
        assert "DATAJUD_API_KEY" in estado["segredos_ausentes"]

    def test_config_mostra_valor_e_origem_default(self, secretos, monkeypatch):
        monkeypatch.delenv("MAX_PALAVRAS_MATERIAL", raising=False)
        registro = mod.estado_da_configuracao()["configuracao"]["MAX_PALAVRAS_MATERIAL"]
        assert registro == {"valor": "4000", "origem": "default"}

    def test_default_do_evidence_pipeline_bate_com_o_fluxo(self, monkeypatch):
        """
        Regressão: `api.py` reportava default `false` enquanto o fluxo usava
        `true`. O endpoint dizia que a pesquisa em fontes oficiais estava
        desligada enquanto ela rodava — leitura falsa na hora de validar prod.

        O teste compara comportamentos, não texto: com a variável ausente, o
        que o fluxo faz e o que a API relata têm de concordar.
        """
        from src.oral_question_generation.api import politica_de_qualidade
        from src.oral_question_generation.flow.questao_flow import QuestaoFlow

        monkeypatch.delenv("USE_EVIDENCE_PIPELINE", raising=False)

        import asyncio

        relatado = asyncio.run(politica_de_qualidade())["flags"]["USE_EVIDENCE_PIPELINE"]
        efetivo = QuestaoFlow._evidence_pipeline_habilitado()

        assert (relatado.lower() in ("true", "1", "yes")) is efetivo
        assert mod.VARIAVEIS_DE_CONFIG["USE_EVIDENCE_PIPELINE"] == "true"
