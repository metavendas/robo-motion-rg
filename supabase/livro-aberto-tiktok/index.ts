// livro-aberto-tiktok (27/12/2026): põe o recorte da série Livro Aberto na fila do TikTok (tiktok_buffer_fila).
// Quem posta é a Edge tiktok-buffer (Buffer), que já respeita o teto do dia, as janelas e a faixa livre 18h-20h BRT,
// e manda isAiGenerated = true. Aqui só entra na fila.
// REGRA 28 (Edson 27/12: "antes de divulgar os cortes o video deve estar postado na rede global primeiro - isto deve ser
// regra sempre"): o recorte só entra se a página do episódio completo responder 200 no site (o site devolve 404 para
// vídeo que não existe ou está inativo).
// POST {temporada, ep, n, ep_url, video_url, texto, publicar_apos?}  header x-robo-key (mesma chave do robo-motion).
// log_id = 910000 + temporada*1000 + ep*10 + n  (T1 EP.1 recorte 1 = 911011). Repetir não duplica (on conflict ignora).
const SUPA = Deno.env.get("SUPABASE_URL")!;
const SRV = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const H = { apikey: SRV, Authorization: `Bearer ${SRV}`, "Content-Type": "application/json" };
const json = (o: unknown, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });

async function sha256hex(s: string) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}
async function autorizado(req: Request) {
  const k = (req.headers.get("x-robo-key") || "").trim();
  if (!k) return false;
  const r = await fetch(`${SUPA}/rest/v1/app_segredos?chave=eq.robo_motion_key_sha256&select=valor`, { headers: H });
  const v = String((await r.json())?.[0]?.valor || "");
  return v.split(/[,\s]+/).filter(Boolean).includes(await sha256hex(k));
}
async function episodioNoSite(url: string) {
  if (!/^https:\/\/(www\.)?redeglobaldecomunicacao\.com\.br\/video\/[a-z0-9-]+$/.test(url)) return { ok: false, motivo: "ep_url fora do site" };
  const r = await fetch(url, { headers: { "User-Agent": "RG-livro-aberto/1" }, signal: AbortSignal.timeout(20000) });
  const t = await r.text();
  if (r.status !== 200) return { ok: false, motivo: `página do episódio respondeu ${r.status}` };
  if (/Conteúdo não encontrado/i.test(t.slice(0, 5000))) return { ok: false, motivo: "página do episódio diz 'não encontrado'" };
  return { ok: true };
}

Deno.serve(async (req) => {
  try {
    if (req.method !== "POST") return json({ ok: false, erro: "use POST" }, 405);
    if (!(await autorizado(req))) return json({ ok: false, erro: "nao autorizado" }, 401);
    const b = await req.json();
    const t = Number(b.temporada), ep = Number(b.ep), n = Number(b.n);
    if (!(t >= 1 && t <= 9 && ep >= 1 && ep <= 99 && n >= 1 && n <= 9)) return json({ ok: false, erro: "temporada/ep/n invalidos" }, 400);
    const video = String(b.video_url || ""), texto = String(b.texto || "").slice(0, 2100);
    if (!video.startsWith(`${SUPA}/storage/v1/object/public/`) || !texto) return json({ ok: false, erro: "video_url ou texto invalido" }, 400);
    const site = await episodioNoSite(String(b.ep_url || ""));
    if (!site.ok) return json({ ok: false, erro: "REGRA 28: " + site.motivo + " — recorte NÃO entrou na fila do TikTok" }, 409);
    const log_id = 910000 + t * 1000 + ep * 10 + n;
    const linha = { log_id, etapa: "novo", video_url: video, texto, prioridade: 95, publicar_apos: b.publicar_apos ?? null };
    const r = await fetch(`${SUPA}/rest/v1/tiktok_buffer_fila?on_conflict=log_id`, {
      method: "POST", headers: { ...H, Prefer: "resolution=ignore-duplicates,return=representation" }, body: JSON.stringify(linha),
    });
    const out = await r.text();
    if (!r.ok) return json({ ok: false, erro: `fila ${r.status}: ${out.slice(0, 200)}` }, 500);
    const novo = (JSON.parse(out || "[]") as unknown[]).length > 0;
    return json({ ok: true, log_id, na_fila: true, ja_estava: !novo, aviso: "sai na próxima janela livre do TikTok (11h, 15h ou 21h BRT, teto 3/dia)" });
  } catch (e) {
    return json({ ok: false, erro: String((e as Error)?.message || e).slice(0, 300) }, 500);
  }
});
