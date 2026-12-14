"""API para web, apps y bots: POST /leer con el archivo. Opcional: pip install "lector[servidor]".
Correr: uvicorn lector.servidor:app --host 0.0.0.0 --port 8000
Clave obligatoria: variable LECTOR_API_KEY (ver lector/acceso.py y el README). Sin ella no arranca.
Fotos grandes se reducen solas (preparar.py). Tope de seguridad: LECTOR_MAX_MB (por defecto 200); pasado, 413.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from . import plantillas as P
from . import rubros as R
from .acceso import Acceso
from .motor import AUDIOS, IMAGENES, TEXTOS, leer, paquete_para_ia
from .preparar import ImagenMuyGrande
from .seguridad import (ArchivoMuyGrande, LimiteTamano, copiar_con_limite, extension_permitida,
                        max_bytes, nombre_para_mostrar)

EXTENSIONES = {".pdf"} | IMAGENES | AUDIOS | TEXTOS

api = FastAPI(title="lector")


def _elegir(valor: str | None, permitidos: list[str], que: str) -> str | None:
    """Solo se aceptan nombres que existen en la lista; nada que venga del formulario arma una ruta."""
    if not valor:
        return None
    if valor not in permitidos:
        raise HTTPException(400, f"{que} desconocido. Opciones: {', '.join(permitidos)}")
    return valor


@api.post("/leer")
async def leer_archivo(archivo: UploadFile = File(...), rubro: str | None = Form(None),
                       plantilla: str | None = Form(None)):
    rubro = _elegir(rubro, R.listar(), "rubro")
    plantilla = _elegir(plantilla, P.listar(), "plantilla")
    ext = extension_permitida(archivo.filename, EXTENSIONES)
    if ext is None:
        raise HTTPException(415, "Tipo de archivo no permitido. Usa: " + ", ".join(sorted(EXTENSIONES)))
    # Carpeta temporal propia y nombre puesto por el servidor; se borra sola al terminar.
    with tempfile.TemporaryDirectory(prefix="lector-") as carpeta:
        ruta = Path(carpeta) / f"entrada{ext}"
        try:
            with open(ruta, "wb") as destino:
                await copiar_con_limite(archivo.read, destino, max_bytes())
        except ArchivoMuyGrande as e:
            raise HTTPException(413, str(e)) from None
        finally:
            await archivo.close()
        try:
            res = leer(ruta, rubro, plantilla)
        except ImagenMuyGrande as e:
            raise HTTPException(413, f"{e}. Redúcela antes de subirla.") from None
    nombre = nombre_para_mostrar(archivo.filename)
    d = res.a_dict(con_texto=False)
    d["archivo"] = nombre
    paquete = paquete_para_ia(res, plantilla)
    if paquete:
        paquete["archivo"] = nombre
    d["paquete_para_ia"] = paquete
    return d


# Lo que corre uvicorn, de afuera hacia adentro: clave y pedidos por minuto (401/429),
# luego el tope de tamaño (413, corta antes de leer todo), y recién la API.
app = Acceso(LimiteTamano(api))
