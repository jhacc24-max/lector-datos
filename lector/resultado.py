"""Formato único de salida del motor. Todo lector devuelve un Resultado."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

NIVELES = ("ERROR", "AVISO", "INFO")


@dataclass
class Campo:
    valor: Any
    confianza: float = 1.0          # 0 a 1
    origen: str = ""                # texto o regla de donde salió
    pagina: int | None = None
    revisar: bool = False


@dataclass
class Problema:
    nivel: str                      # ERROR | AVISO | INFO
    tipo: str
    detalle: str


@dataclass
class Resultado:
    archivo: str
    tipo_archivo: str               # pdf_texto | pdf_escaneado | imagen | audio | texto
    metodo: str                     # qué lector se usó
    texto: str = ""
    paginas: int = 0
    confianza_lectura: float = 1.0
    campos: dict[str, Campo] = field(default_factory=dict)
    filas: list[dict[str, Campo]] = field(default_factory=list)
    entidades: list[dict] = field(default_factory=list)   # medidas, códigos, etc. del rubro
    problemas: list[Problema] = field(default_factory=list)
    sha256: str = ""

    def problema(self, nivel: str, tipo: str, detalle: str) -> None:
        assert nivel in NIVELES
        self.problemas.append(Problema(nivel, tipo, detalle))

    @property
    def necesita_revision(self) -> bool:
        if any(p.nivel == "ERROR" for p in self.problemas):
            return True
        todos = list(self.campos.values()) + [c for f in self.filas for c in f.values()]
        return any(c.revisar for c in todos)

    def a_dict(self, con_texto: bool = True) -> dict:
        d = asdict(self)
        d["necesita_revision"] = self.necesita_revision
        if not con_texto:
            d.pop("texto")
        return d

    def a_json(self, con_texto: bool = True) -> str:
        return json.dumps(self.a_dict(con_texto), ensure_ascii=False, indent=2)
