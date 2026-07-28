"""
Erros que interrompem o fluxo de geração.

Antes, quando uma crew essencial falhava, o flow substituía o resultado por
conteúdo fabricado: um `texto_apoio` genérico, duas perguntas montadas a partir
do nome da disciplina e um padrão de resposta vindo de um dicionário hardcoded.
Esses objetos eram construídos com `model_construct()`, que **ignora a validação
Pydantic** — logo, passavam por contratos de tamanho que nenhum output legítimo
conseguiria burlar.

O efeito prático era o pior possível: a execução terminava com `success=True` e
uma questão de aparência normal, sem lastro documental algum.

Agora a falha de uma etapa essencial interrompe o flow. `FlowManager` converte a
exceção em `FlowOutput(success=False, error_message=...)`, e a API responde com
`status="error"`. Nenhuma questão publicável nasce de uma etapa que falhou.
"""


class FlowAbortedError(RuntimeError):
    """Base das interrupções deliberadas do fluxo de geração."""


class EssentialStepFailedError(FlowAbortedError):
    """
    Uma etapa sem a qual a questão não pode existir falhou.

    Corresponde ao gate `essential_fallback_used`: não há degradação graciosa
    possível, porque qualquer substituto seria conteúdo jurídico inventado.
    """

    def __init__(self, etapa: str, motivo: str) -> None:
        self.etapa = etapa
        self.motivo = motivo
        super().__init__(
            f"Etapa essencial '{etapa}' falhou e não admite fallback: {motivo}. "
            "A execução foi interrompida para não produzir conteúdo sem lastro."
        )


class FormattingFailedError(FlowAbortedError):
    """
    O flow terminou sem produzir a questão formatada.

    Substitui a antiga questão placeholder do `FlowManager`, que era montada com
    enunciado genérico e perguntas fixas sempre que a formatação não entregava
    resultado — e chegava ao chamador indistinguível de uma questão real.
    """
