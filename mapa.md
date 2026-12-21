---
markmap:
  colorFreezeLevel: 2
  initialExpandLevel: 2
---
# Lector de datos (imagen, PDF, audio)
## Siguiente paso
- ⏳ Probar con tus fotos, PDF y audios reales
- ✅ Repo privado lector-datos (14-dic)
## Investigación (paso 1)
- ✅ 30 repos revisados (14-dic)
- ✅ Informe y tabla comparativa
- ✅ Aprobado por ti (14-dic)
- ❓ Límites gratis de Gemini y Groq
## Lector de albrisa (paso 2)
- ✅ Repo leído: solo PDF con texto
- ✅ Reutilizable: validaciones y caché
- ⏳ Código de fotos (proyecto cotizacion)
## Motor (paso 3)
- ✅ Ruteador por tipo de archivo
- ✅ PDF texto: pypdfium2 + pdfplumber
- ✅ Fotos: RapidOCR y PaddleOCR-VL
- ⏳ Probar PP-OCRv5 latín y PaddleOCR-VL
- 🔄 Audio: faster-whisper (sin probar)
- ✅ Normalizador de medidas
- ✅ Plantillas JSON por documento
- ✅ Confianza y revisión humana
- ✅ API para web y bots
- ✅ API segura: límite de tamaño y rutas seguras (14-dic, PR)
- ✅ Clave de la API y límite por minuto (14-dic, PR)
- ✅ Fotos y PDF grandes se adaptan, tope 200 MB (14-dic, PR)
- ⏳ Poner la clave en el servidor y en tu app
## Paquetes por uso
- 🔄 Cotizaciones albrisa (plantilla base)
- 🔄 Boletas de la botica (plantilla base)
- 🔄 Pedidos de chat y audio
## Paquetes por rubro
- ✅ Plantilla de paquete de rubro
- 🔄 Repuestos autos y motos (7/7 casos)
- ⏳ Panel de especialistas por rubro
## Skill y pruebas
- 🔄 Skill delgada lector-datos (falta guardarla)
- ⏳ Pruebas con tus archivos reales
## Relaciones
- Repo privado lector-datos (14-dic) -> Skill delgada lector-datos : alimenta
- Informe y tabla comparativa -> Ruteador por tipo de archivo : alimenta
- Reutilizable: validaciones y caché -> Confianza y revisión humana : alimenta
- Normalizador de medidas -> Cotizaciones albrisa : valida
- Fotos: RapidOCR y PaddleOCR-VL -> Normalizador de medidas : alimenta
- Plantillas JSON por documento -> Boletas de la botica : usa
- Audio: faster-whisper -> Pedidos de chat y audio : alimenta
- Ruteador por tipo de archivo -> Skill delgada lector-datos : depende de
- Pruebas con tus archivos reales -> Plantillas JSON por documento : valida
- Código de fotos (proyecto cotizacion) -> Normalizador de medidas : alimenta
- Normalizador de medidas -> Plantilla de paquete de rubro : reemplaza
- Plantilla de paquete de rubro -> Repuestos autos y motos : usa
- API segura: límite de tamaño y rutas seguras -> API para web y bots : protege
- Clave de la API y límite por minuto -> Poner la clave en el servidor y en tu app : depende de
## Resúmenes
- PDF texto: pypdfium2 + pdfplumber + Fotos: RapidOCR y PaddleOCR-VL + Audio: faster-whisper : lectores gratis
