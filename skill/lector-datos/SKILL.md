---
name: lector-datos
description: Úsala cuando haya que sacar datos de una foto, PDF o audio (cotizaciones, boletas, facturas, pedidos, notas de voz) para una app, web, bot o base de datos, o crear un rubro nuevo con su diccionario. Usa el motor "lector" en vez de mirar la imagen.
---

# Lector de datos (foto, PDF, audio)

Responde en español. Regla principal: **no mires la imagen ni escuches el audio tú mismo**; corre el motor y lee su JSON. Mirar una imagen cuesta muchos tokens; el motor cuesta 0.

## Pasos
1. Ubica el motor: repo `lector-datos` (o la carpeta `motor/`). Instala una vez: `pip install -e ".[ocr]"` (agrega `audio` si hay audios).
2. Elige rubro y plantilla: `python -m lector listar`.
   - Rubros: construccion (pulgadas y fracciones), repuestos (llantas, aceites, rodajes, códigos).
   - Plantillas: cotizacion, boleta, pedido.
3. Corre: `python -m lector leer ARCHIVO --rubro R --plantilla P --sin-texto --salida out.json`.
4. Lee solo `campos`, `filas`, `problemas` y `necesita_revision` del JSON.
5. Si `necesita_revision` es true, usa solo `paquete_para_ia` (texto corto + campos dudosos) para completar; nunca inventes una medida o un código: si dudas, déjalo marcado para el usuario.
6. Si el usuario pide un tipo de documento nuevo, crea `plantillas/<tipo>.toml` copiando una existente; si es un rubro nuevo, copia `rubros/_plantilla/` y agrega casos en `casos.toml`, luego `python -m lector probar <rubro>`.

## Para apps, webs y bots
- Python: `from lector import leer`.
- HTTP: `uvicorn lector.servidor:app` y `POST /leer` con el archivo, rubro y plantilla.
- Guardar en Supabase: subir `campos` y `filas` como JSON; lo que tenga `revisar: true` va a una vista de pendientes.

## No hacer
- No usar PyMuPDF (licencia AGPL) ni marker/surya en apps que se venden.
- No subir a GitHub archivos reales de clientes; solo `ejemplos/` inventados.
