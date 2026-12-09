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

import io
import re
import unicodedata
import zipfile
from datetime import date, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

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


def _normalizar_identidade(valor: Any) -> str:
    sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", str(valor or ""))
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"[^a-z0-9]+", " ", sem_acentos.lower()).strip()


def _digitos(valor: Any) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _numero_registro(item: EvidenceItem) -> str:
    informado = _digitos(item.metadata.get("numero_registro"))
    if informado:
        return informado
    if not item.official_url:
        return ""
    parametros = parse_qs(urlparse(item.official_url).query)
    return _digitos((parametros.get("num_registro") or [""])[0])


def localizar_metadado_integra(
    registros: list[dict[str, Any]],
    item: EvidenceItem,
) -> dict[str, Any] | None:
    """Localiza um único documento oficial que tenha a mesma identidade."""
    numero_registro = _numero_registro(item)
    numero_processo = _digitos(item.process_number)
    data_publicacao = item.publication_date.isoformat() if item.publication_date else ""
    relator = _normalizar_identidade(item.rapporteur)
    tipo = _normalizar_identidade(item.metadata.get("process_type"))
    tokens_tipo = {token for token in tipo.split() if len(token) > 2 and token != "no"}

    correspondencias: list[dict[str, Any]] = []
    for registro in registros:
        registro_numero = _digitos(registro.get("numeroRegistro"))
        registro_processo = _digitos(registro.get("processo"))
        if numero_registro:
            if registro_numero != numero_registro:
                continue
        elif numero_processo:
            if registro_processo != numero_processo:
                continue
        else:
            return None

        if data_publicacao and str(registro.get("dataPublicacao") or "") != data_publicacao:
            continue

        relator_registro = _normalizar_identidade(registro.get("NM_MINISTRO"))
        if (
            relator
            and relator_registro
            and not (relator in relator_registro or relator_registro in relator)
        ):
            continue

        # `numeroRegistro` identifica o documento, não apenas o processo. A
        # classe do agregador pode vir por extenso enquanto o dataset usa sigla
        # (`Agravo Interno` × `AgInt`), então ela só serve para desambiguar o
        # fallback por número de processo.
        if not numero_registro and tokens_tipo:
            descricao = _normalizar_identidade(
                f"{registro.get('recurso') or ''} {registro.get('processo') or ''}"
            )
            if not tokens_tipo.issubset(set(descricao.split())):
                continue

        if registro.get("SeqDocumento") is not None:
            correspondencias.append(registro)

    return correspondencias[0] if len(correspondencias) == 1 else None


def extrair_texto_integra(conteudo_zip: bytes, seq_documento: Any) -> str:
    """Extrai do ZIP diário somente o TXT identificado pelos metadados."""
    nome_esperado = f"{seq_documento}.txt"
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo_zip)) as arquivo:
            alvo = next(
                (nome for nome in arquivo.namelist() if nome.rsplit("/", 1)[-1] == nome_esperado),
                None,
            )
            if alvo is None:
                return ""
            bruto = arquivo.read(alvo)
    except (OSError, zipfile.BadZipFile):
        return ""

    for codificacao in ("utf-8", "latin-1"):
        try:
            return bruto.decode(codificacao).strip()
        except UnicodeDecodeError:
            continue
    return ""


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

    async def consultar_inteiro_teor(
        self,
        item: EvidenceItem,
        *,
        discipline: str | None = None,
    ) -> EvidenceItem:
        """Recupera a íntegra do mesmo documento, sem busca temática substitutiva."""
        if (item.tribunal or "").upper() != "STJ" or item.publication_date is None:
            self.exigir_resultados(
                [],
                fonte=self.nome,
                consulta=item.process_number or item.title,
            )

        recursos = await self.listar_recursos(DATASET_INTEGRAS)
        sufixo = item.publication_date.strftime("%Y%m%d")
        recurso_metadados = next(
            (r for r in recursos if (r.get("name") or "") == f"metadados{sufixo}"),
            None,
        )
        recurso_textos = next(
            (r for r in recursos if (r.get("name") or "") == f"{sufixo}.zip"),
            None,
        )
        if not recurso_metadados or not recurso_textos:
            self.exigir_resultados(
                [],
                fonte=self.nome,
                consulta=f"íntegra de {item.process_number or item.title}",
            )

        dados = await self.obter_json(
            recurso_metadados["url"],
            descricao=f"metadados de íntegras {sufixo}",
        )
        registros = dados if isinstance(dados, list) else []
        metadado = localizar_metadado_integra(registros, item)
        if metadado is None:
            self.exigir_resultados(
                [],
                fonte=self.nome,
                consulta=f"documento exato {item.process_number or item.title}",
            )

        resposta = await self.requisitar(
            "GET",
            recurso_textos["url"],
            descricao=f"textos de íntegras {sufixo}",
        )
        texto = extrair_texto_integra(resposta.content, metadado["SeqDocumento"])
        if not texto:
            self.exigir_resultados(
                [],
                fonte=self.nome,
                consulta=f"SeqDocumento {metadado['SeqDocumento']}",
            )

        numero_registro = _digitos(metadado.get("numeroRegistro"))
        return EvidenceItem(
            evidence_id=f"STJ:{numero_registro}:{metadado['SeqDocumento']}",
            source_type="judgment",
            authority_level="official_primary",
            verification_status="content_verified",
            title=item.title,
            full_text=texto,
            official_url=item.official_url or "https://dadosabertos.web.stj.jus.br/",
            tribunal="STJ",
            process_number=item.process_number,
            decision_date=item.decision_date,
            publication_date=item.publication_date,
            judging_body=item.judging_body,
            rapporteur=str(metadado.get("NM_MINISTRO") or item.rapporteur or "") or None,
            discipline=discipline or item.discipline,
            metadata={
                **item.metadata,
                "numero_registro": numero_registro,
                "seq_documento": metadado["SeqDocumento"],
                "tipo_documento_stj": metadado.get("tipoDocumento"),
                "fonte": "stj_dados_abertos_integras",
                "content_scope": "full_text",
                "evidence_id_descoberta": item.evidence_id,
            },
        )
