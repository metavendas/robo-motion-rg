// Edge Function: serie-protegida  (27/12/2026, thread "Proteger o episódio completo do Livro Aberto")
// Por que existe: o episódio completo das séries (Livro Aberto etc.) é só para assinantes, mas o MP4 ficava no
// bucket PÚBLICO robo-motion; quem tivesse o link assistia sem assinar. O molde agora é:
//   1) os arquivos do completo moram no bucket PRIVADO "serie-completa" (esta função move do público para lá);
//   2) a linha de public.videos leva video_privado = caminho e video_mp4_url NULL;
//   3) o site toca pela Edge serie-video-token (confere login + assinatura, URL assinada de 4 h).
// Recortes grátis e capas continuam no bucket público. (Bunny Stream foi tentado: a chave BUNNY_STREAM_API_KEY
// do projeto responde 401 em 27/12, por isso o molde usa o Storage privado.)
// Verify JWT = OFF; a chave é conferida aqui: x-robo-key (mesma do robo-motion, hash em app_segredos
// robo_motion_key_sha256) ou chave de uso pontual (hash em app_segredos serie_protegida_uso_sha256, apagar após o uso).
// Ações (POST JSON):
//   {acao:"mover", arquivos:[caminho...], prefixo_destino}  -> robo-motion (público) -> serie-completa (privado).
//   {acao:"link_privado", caminho, segundos?}               -> URL assinada temporária do bucket privado
//                                                            (o robô usa para baixar o master p/ o YouTube).
const SUPA = Deno.env.get("SUPABASE_URL")!;
const SRV = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const PRIV = "serie-completa";
const PUB = "robo-motion";
const H = { apikey: SRV, Authorization: `Bearer ${SRV}` };
const json = (o: unknown, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });

async function sha256hex(s: string) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}
async function segredo(chave: string) {
  const r = await fetch(`${SUPA}/rest/v1/app_segredos?chave=eq.${chave}&select=valor`, { headers: H });
  return String((await r.json())?.[0]?.valor || "").split(/[,\s]+/).filter(Boolean);
}
async function autorizado(req: Request) {
  const k = (req.headers.get("x-robo-key") || "").trim();
  if (!k) return false;
  const h = await sha256hex(k);
  return (await segredo("robo_motion_key_sha256")).includes(h) || (await segredo("serie_protegida_uso_sha256")).includes(h);
}
const caminhoOk = (c: string) => /^[A-Za-z0-9._\/-]+$/.test(c) && !c.includes("..");

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ error: "use POST" }, 405);
  if (!(await autorizado(req))) return json({ error: "nao_autorizado" }, 401);
  const b = await req.json().catch(() => ({}));
  try {
    if (b.acao === "mover") {
      const pref = String(b.prefixo_destino || "");
      if (pref && !caminhoOk(pref)) return json({ error: "prefixo" }, 400);
      const out: Record<string, unknown> = {};
      for (const c of (b.arquivos || []) as string[]) {
        if (!caminhoOk(c)) { out[c] = "caminho invalido"; continue; }
        const destino = pref + c.split("/").pop();
        const r = await fetch(`${SUPA}/storage/v1/object/move`, {
          method: "POST", headers: { ...H, "content-type": "application/json" },
          body: JSON.stringify({ bucketId: PUB, sourceKey: c, destinationBucket: PRIV, destinationKey: destino }),
        });
        out[c] = r.ok ? `${PRIV}/${destino}` : `falhou ${r.status}: ${(await r.text()).slice(0, 200)}`;
      }
      return json({ ok: true, movidos: out });
    }
    if (b.acao === "link_privado") {
      const c = String(b.caminho || "");
      if (!caminhoOk(c)) return json({ error: "caminho" }, 400);
      const seg = Math.min(Math.max(Number(b.segundos) || 3600, 60), 6 * 3600);
      const r = await fetch(`${SUPA}/storage/v1/object/sign/${PRIV}/${c}`, {
        method: "POST", headers: { ...H, "content-type": "application/json" }, body: JSON.stringify({ expiresIn: seg }),
      });
      if (!r.ok) return json({ error: "assinar", http: r.status }, 404);
      const s = await r.json();
      return json({ ok: true, url: `${SUPA}/storage/v1${s.signedURL}`, expira_em_s: seg });
    }
    return json({ error: "acao desconhecida" }, 400);
  } catch (e) {
    return json({ error: "excecao", detalhe: String(e) }, 500);
  }
});
