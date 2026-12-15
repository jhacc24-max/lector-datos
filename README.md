# lector · leer fotos, PDF y audio sin gastar tokens

Motor gratis que convierte una foto, un PDF o un audio en datos ordenados (JSON) para apps, webs y bots.
La IA solo entra cuando las reglas no alcanzan, y aun así recibe un paquete corto de texto, nunca la imagen.

## Cómo decide (de lo más barato a lo más caro)
| Archivo | Camino | Tokens |
|---|---|---|
| PDF con texto | pdfplumber / pypdfium2 | 0 |
| Foto o PDF escaneado | RapidOCR (modelos PaddleOCR, CPU) | 0 |
| Audio | faster-whisper large-v3-turbo int8 (CPU) | 0 |
| Texto de chat | directo | 0 |
| Algo dudoso | `paquete_para_ia`: solo texto + campos dudosos | pocos |

Después de leer:
1. **Rubro** (`rubros/<nombre>/rubro.toml`): sinónimos, formatos protegidos, letras que el OCR confunde, medidas.
2. **Plantilla** (`plantillas/<tipo>.toml`): qué campos y filas sacar, y qué debe cuadrar (cantidad x precio, suma, IGV, RUC).
3. **Facturas y boletas por foto** (`--plantilla comprobante`, `lector/comprobantes.py`): usa la posición de cada texto en la foto (sirve con fotos inclinadas), lee columnas (código del proveedor, lote, vencimiento, precio, subtotal) o tickets en dos renglones, y confirma el total con 2 o más fuentes (suma de líneas, gravado + IGV, gravado x 1.18 y total en letras).
3. **Confianza por dato** y `necesita_revision`: lo dudoso no se adivina, se marca.

## Uso
```bash
pip install -e ".[ocr]"          # PDF + fotos
pip install -e ".[todo]"         # + audio + API
python -m lector listar
python -m lector leer foto.jpg --rubro construccion --plantilla cotizacion --salida out.json
python -m lector probar repuestos   # corre los casos del rubro
python -m lector leer factura.jpg --rubro botica --plantilla comprobante
```
En Python:
```python
from lector import leer, paquete_para_ia
res = leer("factura.pdf", rubro="repuestos", plantilla="boleta", cache="cache/")
datos = res.a_dict(con_texto=False)
if res.necesita_revision:
    paquete = paquete_para_ia(res, "boleta")   # mandar a revisión humana o a una IA
```
Como API (web, app o bot de WhatsApp/Telegram):
```bash
uvicorn lector.servidor:app --port 8000
# POST /leer  archivo=@foto.jpg  rubro=repuestos  plantilla=pedido
```

## Rubro nuevo (ej. repuestos, floristería, botica)
1. Copia `rubros/_plantilla/` con el nombre del rubro.
2. Llena sinónimos, patrones y confusiones con términos reales (facturas, catálogos, pedidos).
3. Pon `catalogo.csv` (codigo,nombre,medida): los códigos solo se corrigen si existen ahí.
4. Escribe 20 a 30 casos en `casos.toml` y corre `python -m lector probar <rubro>`.

## Medidas en pulgadas
`1 1/4"`, `1-1/4`, `1¼`, `1.1/4` se leen bien. Si el OCR pega `11/4"`:
- si vio un hueco entre `1` y `1/4` en la foto, es `1 1/4"`;
- si no, y `2 3/4"` no es medida comercial pero `1 1/4"` sí, se toma `1 1/4"` y se marca para revisar;
- si las dos son posibles, queda ambigua y se revisa.
En repuestos las barras son de llantas (`185/65R15`, `90/90-17`) y nunca se leen como fracción.

## Requisitos y límites
- CPU, sin GPU. Corre en un servidor, en tu PC o en GitHub Actions. No en Supabase Edge (solo guarda el resultado).
- La primera vez, faster-whisper descarga su modelo de Hugging Face.
- RapidOCR 1.x trae modelos chinos/inglés que leen bien letras latinas; para tildes y fotos difíciles, probar `rapidocr` 3.x (PP-OCRv5 latín) o PaddleOCR-VL.
- Licencias: todo Apache/MIT/BSD. Se evitó PyMuPDF (AGPL).

## Pruebas
`python -m pytest tests` (14 pruebas: rubros, PDF con texto, foto, PDF escaneado, pedido de chat, factura con RUC malo y comprobantes con datos inventados).
Ejemplos en `ejemplos/` (datos inventados).
