// Edge Function: serie-video-token  (27/12/2026, thread "Proteger o episódio completo do Livro Aberto")
// Toca o episódio COMPLETO das séries (Livro Aberto e as próximas) só para quem tem acesso.
// O MP4 mora no bucket PRIVADO "serie-completa"; a linha de public.videos guarda só o caminho em
// video_privado (video_mp4_url fica NULL). Esta função confere o login e a assinatura
// (is_assinante_ativo: admin/editor/colunista/moderador ou subscriptions ativa e não vencida)
// e devolve uma URL ASSINADA de curta duração (padrão 4 h, igual à lógica do bunny-embed-token).
// Verify JWT = ON. Chamada pelo site: _sb.functions.invoke('serie-video-token', {body:{video_id}}).
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const BUCKET = "serie-completa";
const TTL = 4 * 60 * 60;
const json = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s, headers: { ...CORS, "Content-Type": "application/json" } });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  try {
    const auth = req.headers.get("Authorization");
    if (!auth) return json({ error: "no_auth" }, 401);
    const URL_ = Deno.env.get("SUPABASE_URL")!;
    const user = createClient(URL_, Deno.env.get("SUPABASE_ANON_KEY")!, { global: { headers: { Authorization: auth } } });
    const adm = createClient(URL_, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);

    const { data: u } = await user.auth.getUser();
    if (!u?.user) return json({ error: "unauthorized" }, 401);

    const body = await req.json().catch(() => ({}));
    const id = String(body?.video_id || "");
    if (!/^[0-9a-f-]{36}$/i.test(id)) return json({ error: "missing_video_id" }, 400);

    const { data: v } = await adm.from("videos").select("video_privado, gratuito, ativo").eq("id", id).maybeSingle();
    if (!v || !v.video_privado || v.ativo === false) return json({ error: "video_not_found" }, 404);

    let ok = v.gratuito === true;
    if (!ok) {
      const { data: tem } = await user.rpc("is_assinante_ativo");
      ok = tem === true;
    }
    if (!ok) return json({ error: "no_access" }, 403);

    const { data: s, error } = await adm.storage.from(BUCKET).createSignedUrl(v.video_privado, TTL);
    if (error || !s?.signedUrl) return json({ error: "sign_failed" }, 500);
    return json({ url: s.signedUrl, expires_in: TTL });
  } catch (e) {
    return json({ error: "server_error", detail: String(e) }, 500);
  }
});
