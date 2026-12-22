// robo-motion-i18n — ponte do robo de motions com o Jornal e os Videos internacionais (/en e /es), 22/12/2026.
// Pedido do Edson (22/12 01h17 UTC): "vai ao ar e o robo passa a publicar neles tambem".
// SEGURANCA: nenhum segredo novo. A x-robo-key e conferida perguntando a Edge robo-motion (acao "estado"),
// como faz a robo-motion-app. Escreve SO em public.videos_i18n (nunca em public.videos: la cairia na aba PT,
// no app e no e-mail diario). Nao mexe na robo-motion (que tem fila de versoes com outras conversas).
// Acoes (POST JSON, header x-robo-key):
//   contexto {dia, artigo_id}  -> quantas versoes EN/ES ja sairam no dia (trava de 1 por dia por idioma),
//                                 link da materia no idioma (se ja publicada em artigos_i18n) e se o /en ou /es ja tem conteudo.
//   site {idioma, artigo_id, titulo, descricao, youtube_id, video_mp4_url, thumbnail_url, duracao, short, publicado_em, pt_youtube_id}
//                              -> 1 linha em videos_i18n (repetido pelo youtube_id = devolve a existente).
//                                 publicado_em = hora em que o YouTube solta o video; a RLS so mostra depois dessa hora.
import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const SUPA_URL = Deno.env.get("SUPABASE_URL")!;
const SRV = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const EDGE_ROBO = `${SUPA_URL}/functions/v1/robo-motion`;
const ORIGEM_OK = `${SUPA_URL}/storage/v1/object/public/robo-motion/`;
const SITE = "https://www.redeglobaldecomunicacao.com.br";
const ROTA: Record<string, { home: string; art: string }> = { en: { home: "/en", art: "/en/news/" }, es: { home: "/es", art: "/es/noticias/" } };
const H = { apikey: SRV, Authorization: `Bearer ${SRV}`, "Content-Type": "application/json" };
const json = (o: unknown, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });
const UUID = /^[0-9a-f-]{36}$/;

async function chaveValida(k: string) {
  if (!k) return false;
  const r = await fetch(EDGE_ROBO, { method: "POST", headers: { "Content-Type": "application/json", "x-robo-key": k }, body: JSON.stringify({ acao: "estado" }) });
  await r.body?.cancel();
  return r.ok;
}
async function rest(path: string, init: RequestInit = {}) {
  const r = await fetch(`${SUPA_URL}/rest/v1/${path}`, { ...init, headers: { ...H, ...(init.headers || {}) } });
  const t = await r.text();
  if (!r.ok) throw new Error(`rest ${r.status}: ${t.slice(0, 200)}`);
  return t ? JSON.parse(t) : null;
}

async function contexto(b: any) {
  const dia = String(b.dia || "");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dia)) throw new Error("dia_invalido");
  // versoes que ja SAIRAM no dia (publicado ou so_arquivos), lidas do proprio log do robo
  const logs = await rest(`robo_motion_log?dia=eq.${dia}&status=eq.publicado&select=videos`);
  const feitos: Record<string, number> = { en: 0, es: 0 };
  for (const l of logs || []) for (const v of (l?.videos?.versoes || [])) {
    if (v && feitos[v.idioma] !== undefined && ["publicado", "so_arquivos", "agendado"].includes(v.status)) feitos[v.idioma]++;
  }
  const out: any = { ok: true, feitos, materia: { en: null, es: null }, home: { en: null, es: null } };
  for (const lg of ["en", "es"]) {
    const vivo = await rest(`artigos_i18n?idioma=eq.${lg}&status=eq.publicado&select=id&limit=1`);
    if (vivo?.length) out.home[lg] = SITE + ROTA[lg].home;
    if (b.artigo_id && UUID.test(String(b.artigo_id))) {
      const a = await rest(`artigos_i18n?idioma=eq.${lg}&artigo_id=eq.${b.artigo_id}&status=eq.publicado&select=slug&limit=1`);
      if (a?.[0]?.slug) out.materia[lg] = SITE + ROTA[lg].art + encodeURIComponent(a[0].slug);
    }
  }
  return out;
}

async function site(b: any) {
  const lg = String(b.idioma || "");
  if (!ROTA[lg]) throw new Error("idioma_invalido");
  const yid = String(b.youtube_id || "");
  if (!/^[A-Za-z0-9_-]{6,20}$/.test(yid)) throw new Error("youtube_id_invalido");
  for (const u of [b.video_mp4_url, b.thumbnail_url]) if (u && !String(u).startsWith(ORIGEM_OK)) throw new Error("arquivo_fora_do_bucket_do_robo");
  const ja = await rest(`videos_i18n?youtube_id=eq.${yid}&select=id`);
  if (ja?.length) return { id: ja[0].id, repetido: true };
  let original: string | null = null;
  const pt = String(b.pt_youtube_id || "");
  if (/^[A-Za-z0-9_-]{6,20}$/.test(pt)) original = (await rest(`videos?youtube_id=eq.${pt}&select=id&limit=1`))?.[0]?.id || null;
  const quando = b.publicado_em && !isNaN(Date.parse(b.publicado_em)) ? new Date(b.publicado_em).toISOString() : new Date().toISOString();
  const linha = {
    idioma: lg, original_id: original, artigo_id: UUID.test(String(b.artigo_id || "")) ? b.artigo_id : null,
    titulo: String(b.titulo || "").slice(0, 200), descricao: String(b.descricao || "").slice(0, 4000),
    youtube_id: yid, video_mp4_url: b.video_mp4_url || null, thumbnail_url: b.thumbnail_url || null,
    duracao_segundos: Math.round(Number(b.duracao || 60)), short: !!b.short, ativo: true, publicado_em: quando,
  };
  if (!linha.titulo) throw new Error("sem_titulo");
  const r = await rest("videos_i18n", { method: "POST", headers: { Prefer: "return=representation" }, body: JSON.stringify(linha) });
  return { id: r?.[0]?.id, publicado_em: quando };
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ ok: false, erro: "use POST" }, 405);
  try {
    if (!(await chaveValida(req.headers.get("x-robo-key") || ""))) return json({ ok: false, erro: "acesso_negado" }, 401);
    const b = await req.json().catch(() => ({}));
    switch (b.acao) {
      case "contexto": return json(await contexto(b));
      case "site": return json({ ok: true, ...(await site(b)) });
      default: return json({ ok: false, erro: "acao desconhecida" }, 400);
    }
  } catch (e) {
    return json({ ok: false, erro: String((e as Error)?.message || e).slice(0, 400) }, 500);
  }
});
