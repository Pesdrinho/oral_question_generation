"""
Armazenamento de jobs assíncronos da API.

Os jobs viviam num `dict` de módulo: sumiam no restart do contêiner, e o
Portainer reinicia. Um cliente que recebesse `task_id` e consultasse
`/status/{id}` depois de um deploy recebia 404 sem explicação, como se a
tarefa nunca tivesse existido.

Aqui o estado é gravado em disco, um arquivo por job. É o suficiente para
sobreviver a restart sem depender do Supabase — que pode estar indisponível
justamente quando se quer saber por que a geração falhou.

A escrita é atômica (grava em temporário e renomeia): um job lido no meio da
escrita traria JSON truncado.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

StatusJob = Literal["aceita", "executando", "concluida", "falhou"]

DIRETORIO_PADRAO = Path(os.getenv("API_JOBS_DIR", ".jobs"))

# Jobs mais velhos que isto são descartados na limpeza. Sete dias cobre uma
# investigação de incidente sem deixar o diretório crescer sem limite.
TTL_SEGUNDOS = 7 * 24 * 3600


@dataclass
class Job:
    """Uma execução assíncrona pedida pela API."""

    job_id: str = field(default_factory=lambda: f"task_{uuid.uuid4().hex[:12]}")
    status: StatusJob = "aceita"
    disciplina: str = ""
    request_id: str | None = None
    criado_em: str = field(default_factory=lambda: datetime.now().isoformat())
    atualizado_em: str = field(default_factory=lambda: datetime.now().isoformat())
    resultado: dict[str, Any] | None = None
    erro: str | None = None
    trace: dict[str, Any] | None = None

    def para_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "disciplina": self.disciplina,
            "request_id": self.request_id,
            "criado_em": self.criado_em,
            "atualizado_em": self.atualizado_em,
            "resultado": self.resultado,
            "erro": self.erro,
            "trace": self.trace,
        }

    @classmethod
    def de_dict(cls, dados: dict[str, Any]) -> Job:
        return cls(**{k: v for k, v in dados.items() if k in cls.__dataclass_fields__})


class JobStore:
    """Persistência de jobs em arquivo, um por job."""

    def __init__(self, diretorio: Path | None = None) -> None:
        self.diretorio = diretorio or DIRETORIO_PADRAO

    def _caminho(self, job_id: str) -> Path:
        # `job_id` vem da URL: impedir que um `../` escape do diretório.
        seguro = "".join(c for c in job_id if c.isalnum() or c in "-_")
        return self.diretorio / f"{seguro}.json"

    def criar(self, disciplina: str, request_id: str | None = None) -> Job:
        job = Job(disciplina=disciplina, request_id=request_id)
        self.gravar(job)
        return job

    def gravar(self, job: Job) -> None:
        """Grava de forma atômica, para não deixar JSON truncado a meio caminho."""
        job.atualizado_em = datetime.now().isoformat()
        self.diretorio.mkdir(parents=True, exist_ok=True)
        destino = self._caminho(job.job_id)

        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.diretorio, delete=False, suffix=".tmp"
        ) as tmp:
            json.dump(job.para_dict(), tmp, ensure_ascii=False, indent=2)
            temporario = Path(tmp.name)
        temporario.replace(destino)

    def buscar(self, job_id: str) -> Job | None:
        caminho = self._caminho(job_id)
        if not caminho.exists():
            return None
        try:
            return Job.de_dict(json.loads(caminho.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, TypeError):
            return None

    def atualizar(self, job_id: str, **campos: Any) -> Job | None:
        job = self.buscar(job_id)
        if job is None:
            return None
        for chave, valor in campos.items():
            if hasattr(job, chave):
                setattr(job, chave, valor)
        self.gravar(job)
        return job

    def listar(self, limite: int = 50) -> list[Job]:
        """Jobs mais recentes primeiro."""
        if not self.diretorio.exists():
            return []
        arquivos = sorted(
            self.diretorio.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        jobs = [j for a in arquivos[:limite] if (j := self.buscar(a.stem)) is not None]
        return jobs

    def limpar_antigos(self, ttl_segundos: int = TTL_SEGUNDOS) -> int:
        """Descarta jobs vencidos. Devolve quantos foram removidos."""
        if not self.diretorio.exists():
            return 0
        limite = time.time() - ttl_segundos
        removidos = 0
        for arquivo in self.diretorio.glob("*.json"):
            try:
                if arquivo.stat().st_mtime < limite:
                    arquivo.unlink()
                    removidos += 1
            except OSError:
                continue
        return removidos


# Instância padrão usada pela API.
job_store = JobStore()
