// Reduce una foto en el navegador antes de subirla: la gira bien, quita GPS y datos del celular
// y la pasa a WebP. Una foto de 8 MB suele quedar en menos de 1 MB sin perder lo que el lector necesita.
// Uso: const liviana = await reducirFoto(input.files[0]); formData.append("archivo", liviana);
export async function reducirFoto(archivo, { ladoMax = 3000, calidad = 0.9 } = {}) {
  if (!archivo.type.startsWith("image/")) return archivo;          // PDF y audio van tal cual
  const bmp = await createImageBitmap(archivo, { imageOrientation: "from-image" });
  const f = Math.min(1, ladoMax / Math.max(bmp.width, bmp.height)); // nunca agranda aquí
  const lienzo = new OffscreenCanvas(Math.round(bmp.width * f), Math.round(bmp.height * f));
  const ctx = lienzo.getContext("2d");
  ctx.fillStyle = "#fff";                                            // fondo blanco si es PNG transparente
  ctx.fillRect(0, 0, lienzo.width, lienzo.height);
  ctx.drawImage(bmp, 0, 0, lienzo.width, lienzo.height);
  bmp.close();
  const blob = await lienzo.convertToBlob({ type: "image/webp", quality: calidad });
  if (blob.size >= archivo.size) return archivo;                    // si no ganó nada, se queda la original
  return new File([blob], archivo.name.replace(/\.[^.]+$/, "") + ".webp", { type: "image/webp" });
}
