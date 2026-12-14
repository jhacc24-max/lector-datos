"""API para web, apps y bots: POST /leer con el archivo. Opcional: pip install "lector[servidor]".
Correr: uvicorn lector.servidor:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile

from .motor import leer, paquete_para_ia

app = FastAPI(title="lector")


@app.post("/leer")
async def leer_archivo(archivo: UploadFile = File(...), rubro: str | None = Form(None),
                       plantilla: str | None = Form(None)):
    sufijo = Path(archivo.filename or "x").suffix
    with tempfile.NamedTemporaryFile(suffix=sufijo) as tmp:
        tmp.write(await archivo.read())
        tmp.flush()
        res = leer(tmp.name, rubro, plantilla)
    d = res.a_dict(con_texto=False)
    d["archivo"] = archivo.filename
    d["paquete_para_ia"] = paquete_para_ia(res, plantilla)
    return d
