// Supabase Edge Function "leer": puente entre tu app y el lector. La clave del lector vive aquí,
// como secreto del servidor, nunca en el código de la app o del navegador.
//
// 1. supabase secrets set LECTOR_URL=https://tu-lector.ejemplo.com LECTOR_API_KEY=<la clave>
// 2. supabase functions deploy leer
// 3. La app llama: supabase.functions.invoke("leer", { body: formData })  (con el usuario conectado)
import { createClient } from "jsr:@supabase/supabase-js@2";

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("Usa POST", { status: 405 });
  // Solo usuarios conectados a tu app (la puerta de Supabase ya revisa el JWT; esto lo confirma).
  const supabase = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
    global: { headers: { Authorization: req.headers.get("Authorization") ?? "" } },
  });
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return new Response("Inicia sesión", { status: 401 });

  const datos = await req.formData();                   // archivo, rubro, plantilla
  const resp = await fetch(`${Deno.env.get("LECTOR_URL")}/leer`, {
    method: "POST",
    headers: { "X-API-Key": Deno.env.get("LECTOR_API_KEY")! },
    body: datos,
  });
  return new Response(resp.body, {
    status: resp.status,
    headers: { "content-type": resp.headers.get("content-type") ?? "application/json" },
  });
});
