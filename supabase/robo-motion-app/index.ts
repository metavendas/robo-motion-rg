// robo-motion-app — posta o motion do dia no App Rede Global (21/12/2026, projeto rede-global-app).
// Chamado pelo robo de motions (GitHub Actions) a cada horario da grade.
// SEGURANCA: nenhum segredo novo mora aqui. A chave x-robo-key e conferida perguntando a propria
// Edge robo-motion do Supabase do site (acao "estado"): se ela aceitar a chave, esta tambem aceita.
// Regras do Edson: video vai para o grupo "Rede Global Debate"; push so em 2 por dia (o robo decide e
// manda push=false nos demais, que entram no feed com meta.sem_push). Nunca derruba nem esconde o app.
import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const SUPA_URL = Deno.env.get("SUPABASE_URL")!;
const SRV = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const EDGE_SITE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion";
const ORIGEM_OK = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/";
const GRUPO_PADRAO = "29664ccf-bb2d-47ee-a75c-1e59c76cc1cd"; // Rede Global Debate
const AUTOR = "5d1bdbf5-fd9e-4b1e-97e7-28c1138fb145";       // perfil do Edson no app
const H = { apikey: SRV, Authorization: `Bearer ${SRV}`, "Content-Type": "application/json" };
const json = (o: unknown, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });

async function chaveValida(k: string) {
  if (!k) return false;
  const r = await fetch(EDGE_SITE, { method: "POST", headers: { "Content-Type": "application/json", "x-robo-key": k }, body: JSON.stringify({ acao: "estado" }) });
  return r.ok;
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ ok: false, erro: "use POST" }, 405);
  try {
    if (!(await chaveValida(req.headers.get("x-robo-key") || ""))) return json({ ok: false, erro: "acesso_negado" }, 401);
    const b = await req.json().catch(() => ({}));
    const video = String(b.video_url || "");
    if (!video.startsWith(ORIGEM_OK) || !/\.mp4$/.test(video)) return json({ ok: false, erro: "video_fora_do_bucket_do_robo" }, 400);
    const conversa = String(b.conversa_id || GRUPO_PADRAO);
    if (!/^[0-9a-f-]{36}$/.test(conversa)) return json({ ok: false, erro: "conversa_invalida" }, 400);

    const vr = await fetch(video);
    if (!vr.ok) return json({ ok: false, erro: `baixar_video ${vr.status}` }, 502);
    const bytes = new Uint8Array(await vr.arrayBuffer());
    if (bytes.length > 45 * 1024 * 1024) return json({ ok: false, erro: "video_grande_demais" }, 400);
    const caminho = `${conversa}/${crypto.randomUUID()}.mp4`;
    const up = await fetch(`${SUPA_URL}/storage/v1/object/midia/${caminho}`, {
      method: "POST", headers: { apikey: SRV, Authorization: `Bearer ${SRV}`, "Content-Type": "video/mp4", "x-upsert": "false" }, body: bytes });
    if (!up.ok) return json({ ok: false, erro: `subir_midia ${up.status}: ${(await up.text()).slice(0, 150)}` }, 502);

    const push = b.push === true;
    const msgs = [
      { conversa_id: conversa, autor_id: AUTOR, tipo: "video", corpo: null, midia_caminho: caminho, midia_tipo: "video/mp4",
        meta: push ? { nome: String(b.nome || "motion.mp4").slice(0, 80), tamanho: bytes.length }
                   : { nome: String(b.nome || "motion.mp4").slice(0, 80), tamanho: bytes.length, sem_push: "sim" } },
    ];
    const r1 = await fetch(`${SUPA_URL}/rest/v1/mensagens`, { method: "POST", headers: { ...H, Prefer: "return=representation" }, body: JSON.stringify(msgs[0]) });
    const j1 = await r1.json().catch(() => null);
    if (!r1.ok) return json({ ok: false, erro: `mensagem_video ${r1.status}: ${JSON.stringify(j1).slice(0, 200)}` }, 502);
    let textoId = null;
    if (b.texto) {
      const r2 = await fetch(`${SUPA_URL}/rest/v1/mensagens`, { method: "POST", headers: { ...H, Prefer: "return=representation" },
        body: JSON.stringify({ conversa_id: conversa, autor_id: AUTOR, tipo: "texto", corpo: String(b.texto).slice(0, 1500), meta: { sem_push: "sim" } }) });
      const j2 = await r2.json().catch(() => null);
      textoId = r2.ok ? j2?.[0]?.id : null;
    }
    return json({ ok: true, video_msg: j1?.[0]?.id, texto_msg: textoId, push });
  } catch (e) {
    return json({ ok: false, erro: String((e as Error)?.message || e).slice(0, 300) }, 500);
  }
});
