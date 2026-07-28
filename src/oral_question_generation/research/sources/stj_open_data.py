"""
Cliente dos Dados Abertos do STJ.

O portal roda CKAN e publica **dumps mensais**, não uma API de consulta: para
cada órgão julgador há um dataset de "espelhos de acórdãos" com um arquivo JSON
por mês. A busca, portanto, é local — baixa-se o período e filtra-se em memória.

Cada espelho traz ementa, decisão, número do processo, número de registro,
relator, órgão julgador e data. É material oficial e completo o bastante para
`authority_level="official_primary"`: a mediana medida no acervo é de ~314
palavras por acórdão, contra ~85 dos chunks do corpus próprio.

O dataset de íntegras (`integras-...`) publica o inteiro teor em ZIP e é o
próximo passo natural quando o volume por acórdão precisar ser maior.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from ...models.evidence import EvidenceItem
from .base import FonteOficial

BASE_CKAN = "https://dadosabertos.web.stj.jus.br/api/3/action"

# Um dataset por órgão julgador.
DATASETS_ESPELHOS = {
    "CORTE ESPECIAL": "espelhos-de-acordaos-corte-especial",
    "PRIMEIRA SECAO": "espelhos-de-acordaos-primeira-secao",
    "SEGUNDA SECAO": "espelhos-de-acordaos-segunda-secao",
    "TERCEIRA SECAO": "espelhos-de-acordaos-terceira-secao",
    "PRIMEIRA TURMA": "espelhos-de-acordaos-primeira-turma",
    "SEGUNDA TURMA": "espelhos-de-acordaos-segunda-turma",
    "TERCEIRA TURMA": "espelhos-de-acordaos-terceira-turma",
    "QUARTA TURMA": "espelhos-de-acordaos-quarta-turma",
    "QUINTA TURMA": "espelhos-de-acordaos-quinta-turma",
    "SEXTA TURMA": "espelhos-de-acordaos-sexta-turma",
}

DATASET_INTEGRAS = "integras-de-decisoes-terminativas-e-acordaos-do-diario-da-justica"


def _para_data(valor: Any) -> date | None:
    """Converte o `YYYYMMDD` usado pelo STJ."""
    texto = str(valor or "").strip()
    if not re.fullmatch(r"\d{8}", texto):
        return None
    try:
        return datetime.strptime(texto, "%Y%m%d").date()
    except ValueError:
        return None


def _texto_do_acordao(espelho: dict[str, Any]) -> str:
    """
    Concatena as partes que constituem fundamento.

    Ementa, decisão e tese jurídica são o que se pode citar. Campos auxiliares
    (notas, termos) ficam de fora: são apoio de indexação, não fundamento.
    """
    partes = []
    for campo, rotulo in (
        ("ementa", "EMENTA"),
        ("teseJuridica", "TESE JURÍDICA"),
        ("decisao", "DECISÃO"),
    ):
        valor = (espelho.get(campo) or "").strip()
        if valor:
            partes.append(f"{rotulo}:\n{valor}")
    return "\n\n".join(partes)


def espelho_para_evidencia(espelho: dict[str, Any], discipline: str | None = None) -> EvidenceItem:
    """
    Converte um espelho do STJ em `EvidenceItem`.

    Nasce como `official_primary` + `content_verified` porque vem do portal
    oficial já com o texto e com os dados que permitem conferir a identidade do
    julgado — número do processo, registro, órgão e data.
    """
    numero_registro = str(espelho.get("numeroRegistro") or "").strip()
    numero_processo = str(espelho.get("numeroProcesso") or "").strip()
    identificador = numero_registro or numero_processo or str(espelho.get("id") or "")

    texto = _texto_do_acordao(espelho)
    classe = (espelho.get("descricaoClasse") or espelho.get("siglaClasse") or "").strip()
    titulo = f"{classe} {numero_processo}".strip() or identificador

    return EvidenceItem(
        evidence_id=f"STJ:{identificador}",
        source_type="judgment",
        authority_level="official_primary",
        verification_status="content_verified" if texto else "discovered",
        title=titulo,
        full_text=texto,
        official_url=(
            f"https://scon.stj.jus.br/SCON/pesquisar.jsp?b=ACOR&livre={numero_registro}"
            if numero_registro
            else "https://dadosabertos.web.stj.jus.br/"
        ),
        tribunal="STJ",
        process_number=numero_processo or None,
        decision_date=_para_data(espelho.get("dataDecisao")),
        judging_body=(espelho.get("nomeOrgaoJulgador") or "").strip() or None,
        rapporteur=(espelho.get("ministroRelator") or "").strip() or None,
        discipline=discipline,
        metadata={
            "numero_registro": numero_registro,
            "sigla_classe": espelho.get("siglaClasse"),
            "data_publicacao": espelho.get("dataPublicacao"),
            "referencias_legislativas": espelho.get("referenciasLegislativas"),
            "jurisprudencia_citada": espelho.get("jurisprudenciaCitada"),
            "tema": espelho.get("tema"),
            "fonte": "stj_dados_abertos",
        },
    )


class STJOpenDataClient(FonteOficial):
    """Consulta os espelhos de acórdãos do STJ."""

    nome = "STJ Dados Abertos"

    async def listar_recursos(self, dataset: str) -> list[dict[str, Any]]:
        """Recursos (arquivos) de um dataset CKAN."""
        chave = f"package_show:{dataset}"
        if (cache := self.ler_cache(chave)) is not None:
            return cache

        dados = await self.obter_json(
            f"{BASE_CKAN}/package_show",
            descricao=f"dataset {dataset}",
            params={"id": dataset},
        )
        recursos = (dados.get("result") or {}).get("resources", [])
        self.gravar_cache(chave, recursos)
        return recursos

    async def baixar_espelhos(self, dataset: str, arquivo: str) -> list[dict[str, Any]]:
        """
        Baixa um dump mensal de espelhos.

        Os arquivos são imutáveis, então o cache não expira.
        """
        chave = f"espelhos:{dataset}:{arquivo}"
        if (cache := self.ler_cache(chave)) is not None:
            return cache

        recursos = await self.listar_recursos(dataset)
        alvo = next(
            (r for r in recursos if r.get("format") == "JSON" and arquivo in (r.get("name") or "")),
            None,
        )
        if alvo is None:
            self.exigir_resultados([], fonte=self.nome, consulta=f"{dataset}/{arquivo}")

        dados = await self.obter_json(alvo["url"], descricao=f"{dataset}/{arquivo}")
        espelhos = dados if isinstance(dados, list) else []
        self.gravar_cache(chave, espelhos)
        return espelhos

    async def buscar_acordaos(
        self,
        termos: str,
        *,
        orgao: str = "CORTE ESPECIAL",
        arquivo: str | None = None,
        limite: int = 5,
        discipline: str | None = None,
    ) -> list[EvidenceItem]:
        """
        Busca acórdãos por termos, dentro de um dump mensal.

        A filtragem é local porque a fonte publica arquivos, não um índice.

        Raises:
            SourceEmptyError: nenhum acórdão casou com os termos.
            SourceUnavailableError: a fonte não pôde ser consultada.
        """
        dataset = DATASETS_ESPELHOS.get(orgao.upper())
        if dataset is None:
            raise ValueError(
                f"órgão julgador desconhecido: {orgao!r}. "
                f"Disponíveis: {', '.join(sorted(DATASETS_ESPELHOS))}"
            )

        if arquivo is None:
            recursos = await self.listar_recursos(dataset)
            jsons = sorted(
                (r for r in recursos if r.get("format") == "JSON"),
                key=lambda r: r.get("name") or "",
                reverse=True,
            )
            self.exigir_resultados(jsons, fonte=self.nome, consulta=dataset)
            arquivo = jsons[0]["name"]

        espelhos = await self.baixar_espelhos(dataset, arquivo)
        palavras = [t for t in re.split(r"\W+", termos.lower()) if len(t) > 3]
        if not palavras:
            raise ValueError(f"consulta sem termos aproveitáveis: {termos!r}")

        # Exigir cobertura, não uma palavra solta. Um único termo comum
        # ('termo', 'processo') aparece em quase todo acórdão e produziria
        # correspondência para qualquer consulta — inclusive uma sem relação
        # nenhuma com o acervo.
        minimo = 1 if len(palavras) == 1 else max(2, (len(palavras) + 1) // 2)

        pontuados: list[tuple[int, dict]] = []
        for espelho in espelhos:
            corpo = _texto_do_acordao(espelho).lower()
            pontos = sum(1 for p in palavras if p in corpo)
            if pontos >= minimo:
                pontuados.append((pontos, espelho))

        self.exigir_resultados(pontuados, fonte=self.nome, consulta=termos)
        pontuados.sort(key=lambda x: -x[0])

        return [espelho_para_evidencia(e, discipline) for _p, e in pontuados[:limite]]
