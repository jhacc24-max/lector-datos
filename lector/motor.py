"""Punto de entrada: leer(archivo) elige el camino más barato y devuelve un Resultado."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import plantillas as P
from .resultado import Resultado
from .rubros import Rubro

IMAGENES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
AUDIOS = {".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aac", ".flac", ".webm", ".mp4"}
TEXTOS = {".txt", ".md"}
UMBRAL_IA = 0.6
MAX_PAGINAS_OCR = 100


def max_paginas_ocr() -> int:
    """Páginas escaneadas que se pasan por OCR (LECTOR_MAX_PAGINAS). Las demás se avisan, no se rechazan."""
    try:
        v = int(os.environ.get("LECTOR_MAX_PAGINAS", "") or MAX_PAGINAS_OCR)
        return v if v > 0 else MAX_PAGINAS_OCR
    except ValueError:
        return MAX_PAGINAS_OCR


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def tipo_de(ruta: Path) -> str:
    ext = ruta.suffix.lower()
    with open(ruta, "rb") as f:
        cab = f.read(12)
    if cab.startswith(b"%PDF") or ext == ".pdf":
        return "pdf"
    if ext in IMAGENES or cab[:3] == b"\xff\xd8\xff" or cab.startswith(b"\x89PNG"):
        return "imagen"
    if ext in AUDIOS or cab[4:8] == b"ftyp" or cab.startswith((b"OggS", b"ID3", b"RIFF")):
        return "audio"
    return "texto"


def leer(archivo, rubro: str | Rubro | None = None, plantilla: str | None = None,
         catalogo: str | None = None, cache: str | Path | None = None) -> Resultado:
    ruta = Path(archivo)
    huella = sha256(ruta)
    if cache:
        hit = Path(cache) / f"{huella}.json"
        if hit.exists():
            return _desde_cache(json.loads(hit.read_text(encoding="utf-8")))
    rb = Rubro.cargar(rubro, catalogo=Path(catalogo) if catalogo else None) if isinstance(rubro, str) else rubro
    tipo = tipo_de(ruta)
    huecos: set[int] = set()
    cajas_ocr = None
    if tipo == "pdf":
        from . import pdf
        con_texto, n = pdf.tiene_texto(ruta)
        if con_texto:
            res = Resultado(str(ruta), "pdf_texto", "pdfplumber", "\n\n".join(pdf.leer_texto(ruta)), n)
        else:
            from . import ocr
            from .preparar import preparar
            textos, confs = [], []
            tope = max_paginas_ocr()
            for img in pdf.a_imagenes(ruta, hasta=tope):
                img, _ = preparar(img)
                lineas = ocr.leer_imagen(img)
                cajas_ocr = (cajas_ocr or []) + lineas if n == 1 else cajas_ocr
                t, _ = ocr.a_texto(lineas)
                textos.append(t)
                confs.append(ocr.confianza_media(lineas))
            res = Resultado(str(ruta), "pdf_escaneado", "rapidocr", "\n\n".join(textos), n,
                            round(sum(confs) / len(confs), 3) if confs else 0.0)
            if n > tope:
                res.problema("AVISO", "paginas_parciales",
                             f"PDF escaneado de {n} páginas: se leyeron las primeras {tope} "
                             "(sube LECTOR_MAX_PAGINAS o divide el PDF)")
    elif tipo == "imagen":
        from . import ocr
        from .preparar import ImagenMuyGrande, preparar
        notas: list[str] = []
        try:
            img, notas = preparar(ruta)
        except ImagenMuyGrande:
            raise
        except Exception:   # formato que Pillow no abre (p. ej. HEIC sin pillow-heif): va tal cual
            img = ruta
        lineas = ocr.leer_imagen(img)
        cajas_ocr = lineas
        texto, huecos = ocr.a_texto(lineas)
        res = Resultado(str(ruta), "imagen", "rapidocr", texto, 1, ocr.confianza_media(lineas))
        for nota in notas:
            res.problema("INFO", "imagen_ajustada", f"Foto {nota}")
    elif tipo == "audio":
        from . import audio
        texto, conf, segs = audio.transcribir(ruta)
        res = Resultado(str(ruta), "audio", "faster-whisper", texto, 0, conf)
        res.campos_extra = segs  # type: ignore[attr-defined]
    else:
        res = Resultado(str(ruta), "texto", "texto", ruta.read_text(encoding="utf-8", errors="replace"), 1)
    res.sha256 = huella
    if not res.texto.strip():
        res.problema("ERROR", "sin_texto", "No se pudo leer texto del archivo")
    elif res.confianza_lectura < UMBRAL_IA:
        res.problema("AVISO", "lectura_baja", f"Confianza de lectura {res.confianza_lectura}: foto borrosa o audio con ruido")
    if rb is not None:
        res.entidades = rb.entidades(res.texto, huecos)
        for e in res.entidades:
            if e.get("revisar"):
                res.problema("AVISO", "dato_dudoso", f"{e['original']}: {e['nota']}")
    if plantilla == "comprobante":
        from . import comprobantes
        if cajas_ocr:
            comprobantes.extraer(cajas_ocr, res, rb)
        else:   # PDF con texto o texto plano: se usa la plantilla de texto
            P.aplicar(res, P.cargar("boleta"), rb, base_conf=res.confianza_lectura)
    elif plantilla:
        P.aplicar(res, P.cargar(plantilla), rb, base_conf=res.confianza_lectura)
    if cache:
        Path(cache).mkdir(parents=True, exist_ok=True)
        (Path(cache) / f"{huella}.json").write_text(res.a_json(), encoding="utf-8")
    return res


def paquete_para_ia(res: Resultado, plantilla: str | None = None) -> dict | None:
    """Solo si hace falta: un paquete corto para que una IA complete lo que las reglas no pudieron.
    Lleva el texto (no la imagen) y solo los campos dudosos, para gastar pocos tokens."""
    if not res.necesita_revision:
        return None
    dudosos = [k for k, c in res.campos.items() if c.revisar]
    return {
        "archivo": Path(res.archivo).name,
        "plantilla": plantilla,
        "completar": dudosos,
        "filas_dudosas": [{"fila": i, "campos": {k: c.valor for k, c in f.items()},
                           "revisar": [k for k, c in f.items() if c.revisar]}
                          for i, f in enumerate(res.filas, 1) if any(c.revisar for c in f.values())],
        "problemas": [f"{p.nivel}: {p.detalle}" for p in res.problemas],
        "ya_leido": {k: c.valor for k, c in res.campos.items() if not c.revisar},
        "texto": res.texto[:6000],
    }


def _desde_cache(d: dict) -> Resultado:
    from .resultado import Campo, Problema
    r = Resultado(d["archivo"], d["tipo_archivo"], d["metodo"] + " (caché)", d.get("texto", ""),
                  d.get("paginas", 0), d.get("confianza_lectura", 1.0), sha256=d.get("sha256", ""))
    r.campos = {k: Campo(**v) for k, v in d.get("campos", {}).items()}
    r.filas = [{k: Campo(**v) for k, v in f.items()} for f in d.get("filas", [])]
    r.entidades = d.get("entidades", [])
    r.problemas = [Problema(**p) for p in d.get("problemas", [])]
    return r
