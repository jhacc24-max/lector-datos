"""Audio a texto, local y gratis: faster-whisper (MIT). Modelo por defecto large-v3-turbo en int8 (CPU)."""
from __future__ import annotations

import math
import os

_modelos: dict = {}


def transcribir(ruta, modelo: str | None = None, idioma: str = "es") -> tuple[str, float, list[dict]]:
    from faster_whisper import WhisperModel
    nombre = modelo or os.environ.get("LECTOR_WHISPER", "large-v3-turbo")
    if nombre not in _modelos:
        _modelos[nombre] = WhisperModel(nombre, device="cpu", compute_type="int8")
    segmentos, info = _modelos[nombre].transcribe(str(ruta), language=idioma, vad_filter=True, beam_size=1)
    segs = [{"inicio": round(s.start, 2), "fin": round(s.end, 2), "texto": s.text.strip(),
             "confianza": round(math.exp(s.avg_logprob), 3)} for s in segmentos]
    texto = " ".join(s["texto"] for s in segs)
    conf = round(sum(s["confianza"] for s in segs) / len(segs), 3) if segs else 0.0
    return texto, conf, segs
