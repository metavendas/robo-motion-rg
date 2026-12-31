// robo-motion — cerebro do robo de motions diarios do YouTube da Rede Global (21/12/2026).
// O render e o upload rodam fora (GitHub Actions, repositorio do robo). Aqui ficam as partes
// que precisam do banco e das credenciais do Supabase, para o robo guardar UM segredo so.
//
// Acoes (POST JSON, header x-robo-key; o SHA-256 da chave esta em app_segredos.robo_motion_key_sha256):
//   estado                         -> temas, ativo/pausado
//   escolher  {dia?}               -> por tema: o artigo PUBLICADO NAQUELE DIA (BRT) ainda nunca usado
//   roteiro   {artigo_id, tema}    -> roteiro em JSON pela ia-chamar + conferencia contra o artigo
//   voz       {voz, itens[]}       -> MP3 base64 (Chirp 3 HD, mesma cota mensal da tts-roteiro)
//   registrar {dia,tema,artigo_id,status,roteiro?,videos?,erro?,pausar?} -> log; falha pausa o tema e acende o sininho
// Fase 2 (21/12): upload_url, limpar, destinos, destino_resultado, segredo_get/set (so Threads),
//   telegram {para:canal|edson}, site (tabela videos), avisar (Telegram do Edson). 3 falhas numa rede = ela pausa.
// Estrategia dos 7 canais (21/12): ponte (narracao de ligacao da compilacao de domingo), horas (painel semanal).
// Idiomas (21/12): localizar {titulo, descricao, falas[]} -> titulo/descricao proprios em ingles e espanhol + legenda EN.
//
// Regras do Edson: nunca repetir noticia nem video (indice unico no log); sem noticia do dia = nao publica;
// conferencia falhou = pausa sozinho e avisa. Nada aqui publica no YouTube.
import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const SUPA_URL = Deno.env.get("SUPABASE_URL")!;
const SRV = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const SA_JSON = Deno.env.get("GSC_SA_JSON") || "";
const BUDGET = Number(Deno.env.get("GTTS_BUDGET_MES") || "950000");
const SITE = "https://www.redeglobaldecomunicacao.com.br";

const H = { apikey: SRV, Authorization: `Bearer ${SRV}`, "Content-Type": "application/json" };
const json = (o: unknown, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });

async function sha256hex(s: string) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(b)).map((x) => x.toString(16).padStart(2, "0")).join("");
}
async function rest(path: string, init: RequestInit = {}) {
  const r = await fetch(`${SUPA_URL}/rest/v1/${path}`, { ...init, headers: { ...H, ...(init.headers || {}) } });
  const t = await r.text();
  if (!r.ok) throw new Error(`rest ${r.status} ${path.split("?")[0]}: ${t.slice(0, 200)}`);
  return t ? JSON.parse(t) : null;
}
// Sem cache de proposito: trocar a chave (update em app_segredos) vale na hora.
async function autorizado(req: Request) {
  const k = req.headers.get("x-robo-key") || "";
  if (!k) return false;
  const j = await rest("app_segredos?chave=eq.robo_motion_key_sha256&select=valor");
  // aceita mais de uma impressao digital separada por virgula (chave de teste temporaria)
  const hs = String(j?.[0]?.valor || "").split(",").map((x) => x.trim()).filter(Boolean);
  return hs.length > 0 && hs.includes(await sha256hex(k));
}

// Dia no horario de Brasilia (UTC-3 fixo, sem horario de verao desde 2019).
function diaBRT(d = new Date()) { return new Date(d.getTime() - 3 * 3600e3).toISOString().slice(0, 10); }
function janelaUTC(dia: string) {
  const ini = new Date(`${dia}T03:00:00Z`);
  return [ini.toISOString(), new Date(ini.getTime() + 86400e3).toISOString()];
}
function textoPuro(html: string) {
  return String(html || "").replace(/<\/(p|h\d|li|blockquote)>/gi, "\n").replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'")
    .replace(/[ \t]+/g, " ").replace(/\n\s+/g, "\n").trim();
}

async function temas() { return await rest("robo_motion_tema?select=*&order=ordem"); }

async function escolher(dia: string) {
  const [ini, fim] = janelaUTC(dia);
  const agora = new Date().toISOString();
  const usados = new Set(((await rest("robo_motion_log?status=eq.publicado&select=artigo_id")) || []).map((x: any) => x.artigo_id));
  const feitosHoje = new Set(((await rest(`robo_motion_log?status=eq.publicado&dia=eq.${dia}&select=tema`)) || []).map((x: any) => x.tema));
  const out: any[] = [];
  for (const t of await temas()) {
    if (!t.ativo) { out.push({ tema: t.tema, pulado: "tema_desligado" }); continue; }
    if (t.pausado) { out.push({ tema: t.tema, pulado: "tema_pausado", motivo: t.motivo_pausa }); continue; }
    if (feitosHoje.has(t.tema)) { out.push({ tema: t.tema, pulado: "ja_publicado_hoje" }); continue; }
    const cats = t.categorias.map((c: string) => `"${c}"`).join(",");
    let q = `artigos?select=id,titulo,subtitulo,resumo,slug,categoria,tags,thumbnail_url,capa_credito,publicado_em,visualizacoes` +
      `&ativo=eq.true&status=eq.publicado&categoria=in.(${encodeURIComponent(cats)})` +
      `&publicado_em=gte.${ini}&publicado_em=lt.${fim}&publicado_em=lte.${agora}&order=visualizacoes.desc.nullslast,publicado_em.desc&limit=20`;
    if (t.tag_obrigatoria) q += `&tags=cs.${encodeURIComponent(`{${t.tag_obrigatoria}}`)}`;
    const lista = ((await rest(q)) || []).filter((a: any) => !usados.has(a.id));
    if (!lista.length) { out.push({ tema: t.tema, pulado: "sem_noticia_do_dia" }); continue; }
    const a = lista[0];
    out.push({ tema: t.tema, config: t, artigo: { ...a, link: `${SITE}/jornal/${a.slug}` } });
  }
  return { dia, itens: out };
}

async function ia(papel: string, sistema: string, prompt: string, max_tokens = 2200) {
  const r = await fetch(`${SUPA_URL}/functions/v1/ia-chamar`, {
    method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${SRV}` },
    body: JSON.stringify({ papel, sistema, prompt, json: true, max_tokens, temperature: 0.4, funcao: "robo-motion", timeout_ms: 60000 }),
  });
  const j = await r.json().catch(() => null);
  if (!j?.ok || !j.json) throw new Error(`ia ${papel}: ${j?.erro || r.status} ${j?.finish_reason || ""}`);
  return { dados: j.json, modelo: j.modelo };
}
async function iaComReserva(sistema: string, prompt: string, max_tokens = 2200) {
  let ultimo = "";
  for (const papel of ["volume", "tempo_real", "raciocinio"]) {
    try { return await ia(papel, sistema, prompt, max_tokens); } catch (e) { ultimo = String((e as Error).message); }
  }
  throw new Error("toda a cadeia de IA falhou: " + ultimo);
}

const SIS_ROTEIRO = `Voce e roteirista de videos curtos de noticia da Rede Global de Comunicação Conhecimento é Poder (Brasil).
Transforme o ARTIGO num roteiro de motion de 45 a 60 segundos narrado em portugues do Brasil.
REGRAS: use SOMENTE fatos que estao no artigo. Nunca invente numero, nome, data, instituicao ou estudo.
Numeros e nomes copiados exatamente como no artigo. Sem opiniao politica, sem promessa de cura, sem conselho
financeiro individual. Frases curtas e faladas, sem siglas soltas, sem emoji, sem travessao.
Preserve o sentido exato: figura de linguagem do artigo nunca vira o contrario, e "esta ligado a" nunca vira
"causa" ou "ativa". Tom: jornalistico, claro, util para quem assiste.`;

function promptRoteiro(a: any, texto: string) {
  return `ARTIGO
Titulo: ${a.titulo}
Subtitulo: ${a.subtitulo || ""}
Resumo: ${a.resumo || ""}
Texto:
${texto.slice(0, 9000)}

Devolva este JSON:
{"gancho":{"tela":"ate 7 palavras, a ideia mais forte","fala":"1 ou 2 frases, ate 200 caracteres, que prendem nos 3 primeiros segundos"},
 "pontos":[{"destaque":"um numero que esta no artigo ou uma palavra de impacto, ate 10 caracteres, nunca generica como Praticas ou Dicas","tela":"ate 8 palavras, frase completa e correta","fala":"ate 200 caracteres"}],
 "fecho":{"tela":"ate 9 palavras","fala":"ate 200 caracteres: a conclusao pratica do artigo"},
 "titulo_youtube":"ate 90 caracteres, fiel ao artigo, sem exagero",
 "descricao":"3 a 5 frases resumindo o video",
 "tags":["ate 10 palavras-chave"]}
"pontos" deve ter 3 ou 4 itens, em ordem logica. A soma de todas as falas fica entre 550 e 750 caracteres (o video tem de caber em 60 segundos).
Cada fala e texto corrido para ser lido em voz alta: sem lista numerada, sem "1)", sem parenteses, sem abreviacao.`;
}

const SIS_CONF = `Voce e o checador de fatos da Rede Global. Compare cada fala do ROTEIRO com o ARTIGO.
Para cada fala, copie o trecho do artigo que a sustenta e diga se o SENTIDO e igual. Marque ok=false se houver
fato inventado, numero diferente, sentido trocado ou invertido (inclusive em figura de linguagem: "o bolso fica
mais leve" quer dizer gastar dinheiro, nunca ganhar), afirmacao mais forte que a do artigo (ex.: "esta ligado a"
virar "ativa"), conselho medico ou financeiro que o artigo nao da, ou opiniao politica. Seja rigoroso.`;

function digitos(s: string) { return (String(s).match(/\d+(?:[.,]\d+)?/g) || []); }

function checarForma(r: any, texto: string) {
  const prob: string[] = [];
  if (!r?.gancho?.fala || !r?.gancho?.tela) prob.push("gancho incompleto");
  if (!Array.isArray(r?.pontos) || r.pontos.length < 3 || r.pontos.length > 4) prob.push("pontos fora de 3 a 4");
  if (!r?.fecho?.fala) prob.push("fecho sem fala");
  if (!r?.titulo_youtube || r.titulo_youtube.length > 100) prob.push("titulo_youtube invalido");
  const falas = [r?.gancho?.fala, ...(r?.pontos || []).map((p: any) => p?.fala), r?.fecho?.fala].filter(Boolean).join(" ");
  if (falas.length < 450 || falas.length > 850) prob.push(`falas com ${falas.length} caracteres`);
  const base = texto.replace(/\s/g, "");
  for (const p of r?.pontos || []) {
    if (!p?.destaque || String(p.destaque).length > 14) prob.push(`destaque \"${p?.destaque}\" passa de 10 caracteres`);
    if (/(^|[\s;:])\d{1,2}[.)]\s/.test(String(p?.fala))) prob.push("fala com lista numerada");
    for (const n of digitos(`${p?.destaque} ${p?.tela} ${p?.fala}`)) {
      if (!base.includes(n) && !base.includes(n.replace(",", ".")) && !base.includes(n.replace(".", ","))) prob.push(`numero ${n} nao esta no artigo`);
    }
  }
  for (const n of digitos(`${r?.gancho?.fala} ${r?.gancho?.tela} ${r?.fecho?.fala} ${r?.fecho?.tela} ${r?.titulo_youtube}`)) {
    if (!base.includes(n) && !base.includes(n.replace(",", ".")) && !base.includes(n.replace(".", ","))) prob.push(`numero ${n} nao esta no artigo`);
  }
  return prob;
}

async function roteiro(artigo_id: string) {
  const a = (await rest(`artigos?id=eq.${artigo_id}&select=id,titulo,subtitulo,resumo,conteudo,slug,categoria`))?.[0];
  if (!a) throw new Error("artigo nao encontrado");
  const texto = textoPuro(a.conteudo);
  const doArtigo = `${a.titulo}\n${a.subtitulo || ""}\n${a.resumo || ""}\n${texto}`;
  let ultimoProb: string[] = [];
  for (let tentativa = 1; tentativa <= 4; tentativa++) {
    const correcao = ultimoProb.length ? `\n\nA versao anterior foi RECUSADA por: ${ultimoProb.join("; ")}. Corrija isso.` : "";
    const { dados: r, modelo } = await iaComReserva(SIS_ROTEIRO, promptRoteiro(a, texto) + correcao);
    const forma = checarForma(r, doArtigo);
    if (forma.length) { ultimoProb = forma; continue; }
    const falasConf = [{ id: "gancho", texto: `${r.gancho.tela}. ${r.gancho.fala}` },
      ...r.pontos.map((p: any, i: number) => ({ id: `ponto${i + 1}`, texto: `${p.destaque}: ${p.tela}. ${p.fala}` })),
      { id: "fecho", texto: `${r.fecho.tela}. ${r.fecho.fala}` }, { id: "titulo", texto: r.titulo_youtube }];
    const { dados: c, modelo: mc } = await iaComReserva(SIS_CONF,
      `ARTIGO:\n${doArtigo.slice(0, 9000)}\n\nFALAS DO ROTEIRO:\n${JSON.stringify(falasConf)}\n\n` +
      `Devolva {"falas":[{"id":"gancho","trecho_do_artigo":"...","ok":true,"motivo":""}],"aprovado":true}`, 2400);
    const itensC = Array.isArray(c?.falas) ? c.falas : [];
    const ruins = itensC.filter((x: any) => x?.ok !== true);
    const cobriu = falasConf.every((f) => itensC.some((x: any) => x?.id === f.id));
    if (c?.aprovado === true && !ruins.length && cobriu) return { ok: true, tentativa, modelo, modelo_conferencia: mc, roteiro: r, conferencia: c };
    ultimoProb = ruins.length ? ruins.map((x: any) => `${x.id}: ${x.motivo || "sem motivo"}`) : [cobriu ? "conferencia reprovou" : "conferencia nao checou todas as falas"];
  }
  return { ok: false, problemas: ultimoProb };
}

// ------------------------------------------------------------------ compilacao de domingo (mudanca 2, 21/12/2026)
// ponte {tema, nome, periodo, itens:[{dia, titulo}], alvo_chars:[...]} -> narracao NOVA que liga as noticias da semana:
// abertura, 1 ponte antes de cada noticia (menos a 1a) e uma sintese final. Fonte = os artigos dos motions publicados
// (achados pelo log dia+tema). Mesma regra dos roteiros: so fatos dos artigos, numero conferido e checagem por IA.
const SIS_PONTE = `Voce e o apresentador da Rede Global de Comunicação Conhecimento é Poder (Brasil) num resumo semanal em video.
Escreva a narracao que LIGA as noticias da semana: contexto, por que importa para quem assiste e o elo com a noticia anterior.
REGRAS: use SOMENTE fatos dos ARTIGOS. Nunca invente numero, nome, data, instituicao ou estudo. Nao repita a manchete
que o video da noticia vai dizer logo depois: prepare o espectador para ela. Sem opiniao politica, sem promessa de cura,
sem conselho financeiro individual, sem emoji, sem travessao, sem lista numerada. Frases faladas e claras.`;

async function ponte(b: any) {
  const itens = Array.isArray(b.itens) ? b.itens.slice(0, 15) : [];
  if (itens.length < 2) throw new Error("ponte_precisa_2_itens");
  const arts: any[] = [];
  for (const it of itens) {
    const lg = (await rest(`robo_motion_log?status=eq.publicado&dia=eq.${encodeURIComponent(it.dia)}&tema=eq.${encodeURIComponent(it.tema || b.tema)}&select=artigo_id&limit=1`))?.[0];
    const a = lg ? (await rest(`artigos?id=eq.${lg.artigo_id}&select=titulo,subtitulo,resumo,conteudo`))?.[0] : null;
    arts.push({ titulo: it.titulo, texto: a ? `${a.titulo}\n${a.subtitulo || ""}\n${a.resumo || ""}\n${textoPuro(a.conteudo)}`.slice(0, 3500) : String(it.titulo) });
  }
  const base = arts.map((a) => a.texto).join("\n").replace(/\s/g, "");
  const alvo: number[] = itens.map((_: any, i: number) => Math.max(150, Math.min(650, Number(b.alvo_chars?.[i]) || 300)));
  const bloco = arts.map((a, i) => `NOTICIA ${i + 1}: ${a.titulo}\n${a.texto}`).join("\n\n");
  const pedido = `Resumo semanal "${b.nome}" (${b.periodo}).\n\nARTIGOS, na ordem do video:\n${bloco}\n\nDevolva este JSON:
{"abertura":{"fala":"ate 260 caracteres: apresenta a semana e o fio que liga as noticias, sem numero"},
 "pontes":[{"antes_da":2,"fala":"texto"}],
 "sintese":{"tela":"ate 9 palavras","fala":"350 a 600 caracteres: o que as noticias da semana tem em comum e o que observar na proxima"}}
"pontes" tem exatamente ${itens.length - 1} itens, um antes de cada noticia da 2 em diante. Tamanho de cada fala de ponte, em caracteres:
${alvo.slice(1).map((n, i) => `antes da noticia ${i + 2}: entre ${Math.round(n * .8)} e ${Math.round(n * 1.15)}`).join("; ")}.`;
  let prob: string[] = [];
  for (let tentativa = 1; tentativa <= 3; tentativa++) {
    const corr = prob.length ? `\n\nA versao anterior foi RECUSADA por: ${prob.join("; ")}. Corrija.` : "";
    const { dados: r, modelo } = await iaComReserva(SIS_PONTE, pedido + corr, 3500);
    prob = [];
    const pontes = Array.isArray(r?.pontes) ? r.pontes : [];
    if (!r?.abertura?.fala || !r?.sintese?.fala || !r?.sintese?.tela) prob.push("faltou abertura ou sintese");
    if (pontes.length !== itens.length - 1) prob.push(`pontes ${pontes.length} (esperado ${itens.length - 1})`);
    const falas = [r?.abertura?.fala, ...pontes.map((x: any) => x?.fala), r?.sintese?.fala, r?.sintese?.tela].filter(Boolean).map(String);
    for (const f of falas) {
      if (/[\u2013\u2014]/.test(f) || /(^|[\s;:])\d{1,2}[.)]\s/.test(f)) prob.push("travessao ou lista numerada");
      for (const n of digitos(f)) if (!base.includes(n) && !base.includes(n.replace(",", ".")) && !base.includes(n.replace(".", ","))) prob.push(`numero ${n} nao esta nos artigos`);
    }
    pontes.forEach((x: any, i: number) => { const n = String(x?.fala || "").length, a = alvo[i + 1];
      if (n < a * .6 || n > a * 1.4) prob.push(`ponte ${i + 2} com ${n} caracteres (alvo ${a})`); });
    if (prob.length) continue;
    const conf = [{ id: "abertura", texto: r.abertura.fala }, ...pontes.map((x: any, i: number) => ({ id: `ponte${i + 2}`, texto: x.fala })),
      { id: "sintese", texto: `${r.sintese.tela}. ${r.sintese.fala}` }];
    const { dados: c } = await iaComReserva(SIS_CONF, `ARTIGOS:\n${bloco.slice(0, 16000)}\n\nFALAS DO ROTEIRO:\n${JSON.stringify(conf)}\n\n` +
      `Devolva {"falas":[{"id":"abertura","trecho_do_artigo":"...","ok":true,"motivo":""}],"aprovado":true}`, 3000);
    const ruins = (Array.isArray(c?.falas) ? c.falas : []).filter((x: any) => x?.ok !== true);
    const cobriu = conf.every((f) => (c?.falas || []).some((x: any) => x?.id === f.id));
    if (c?.aprovado === true && !ruins.length && cobriu) return { ok: true, tentativa, modelo, abertura: r.abertura, pontes, sintese: r.sintese };
    prob = ruins.length ? ruins.map((x: any) => `${x.id}: ${x.motivo || "sem motivo"}`) : ["conferencia reprovou"];
  }
  return { ok: false, problemas: prob };
}

// ------------------------------------------------------------------ painel de horas (mudanca 4, 21/12/2026)
// horas {linhas:[{dia, handle, canal_id, ...numeros}]} -> grava a semana em robo_youtube_horas e devolve a medicao anterior
// de cada canal (para o painel mostrar quanto subiu). So numeros do YouTube Analytics; nenhum token passa por aqui.
async function horas(b: any) {
  const linhas = (Array.isArray(b.linhas) ? b.linhas : []).slice(0, 20).map((l: any) => ({
    dia: String(l.dia), handle: String(l.handle).toLowerCase(), canal_id: String(l.canal_id || ""),
    h365_longo: Number(l.h365_longo) || 0, h365_total: Number(l.h365_total) || 0, h28_longo: Number(l.h28_longo) || 0,
    views28: Number(l.views28) || 0, shorts_views90: Number(l.shorts_views90) || 0, inscritos: Number(l.inscritos) || 0,
    detalhe: l.detalhe ?? null }));
  const anteriores: Record<string, any> = {};
  for (const l of linhas) {
    anteriores[l.handle] = (await rest(`robo_youtube_horas?handle=eq.${encodeURIComponent(l.handle)}&dia=lt.${l.dia}&order=dia.desc&limit=1&select=*`))?.[0] || null;
  }
  if (linhas.length) await rest("robo_youtube_horas?on_conflict=dia,handle", { method: "POST",
    headers: { Prefer: "resolution=merge-duplicates,return=minimal" }, body: JSON.stringify(linhas) });
  return { gravadas: linhas.length, anteriores };
}

// ------------------------------------------------------------------ idiomas (21/12/2026, camada 1 da expansao global)
// localizar {titulo, descricao, falas:[{id, fala}]} -> {en:{titulo, descricao, falas:{id:texto}}, es:{titulo, descricao}}
// Titulo e descricao NAO sao traducao literal: cada idioma ganha o seu angulo (regra de conteudo repetido do YouTube,
// jul/2026). As falas em ingles viram a legenda EN do video, entao ali a traducao e fiel, frase a frase.
// Mesma trava dos roteiros: nenhum numero que nao esteja no roteiro em portugues. Falhou 3x = o robo publica so em PT.
const SIS_IDIOMAS = `Voce e editor internacional da Rede Global de Comunicação Conhecimento é Poder (Brasil). Recebe um video curto de noticia narrado
em portugues e prepara a pagina dele no YouTube para quem fala INGLES e para quem fala ESPANHOL (America Latina).
TITULO: escrito como um editor nativo escreveria, com o angulo que interessa a quem esta fora do Brasil
(se a noticia e brasileira, diga Brazil/Brasil; se e global, va direto ao fato). Nunca traducao palavra por palavra,
nunca caca-clique, nunca exagero. DESCRICAO: 2 a 4 frases proprias para aquele publico.
LEGENDA (so ingles): traducao FIEL de cada fala, frase a frase, sem acrescentar nem cortar fato.
REGRAS: use so os fatos do texto em portugues. Numeros, nomes e datas exatamente iguais. Sem emoji, sem os sinais < e >.`;

async function localizar(b: any) {
  const falas = (Array.isArray(b.falas) ? b.falas : []).slice(0, 12)
    .map((f: any) => ({ id: String(f.id), fala: String(f.fala || "") })).filter((f: any) => f.fala);
  if (!b.titulo || !falas.length) throw new Error("localizar_precisa_titulo_e_falas");
  const base = `${b.titulo} ${b.descricao || ""} ${falas.map((f: any) => f.fala).join(" ")}`.replace(/\s/g, "");
  const pedido = `VIDEO EM PORTUGUES
Titulo: ${b.titulo}
Descricao: ${b.descricao || ""}
Falas (na ordem do video): ${JSON.stringify(falas)}

Devolva este JSON:
{"en":{"titulo":"ate 90 caracteres","descricao":"2 a 4 frases","falas":{${falas.map((f: any) => `"${f.id}":"traducao fiel"`).join(",")}}},
 "es":{"titulo":"ate 90 caracteres","descricao":"2 a 4 frases"}}`;
  let prob: string[] = [];
  for (let tentativa = 1; tentativa <= 3; tentativa++) {
    const corr = prob.length ? `\n\nA versao anterior foi RECUSADA por: ${prob.join("; ")}. Corrija.` : "";
    const { dados: r, modelo } = await iaComReserva(SIS_IDIOMAS, pedido + corr, 2600);
    prob = [];
    for (const lg of ["en", "es"]) {
      const t = String(r?.[lg]?.titulo || ""), d = String(r?.[lg]?.descricao || "");
      if (t.length < 15 || t.length > 100) prob.push(`${lg}.titulo com ${t.length} caracteres`);
      if (d.length < 60 || d.length > 1200) prob.push(`${lg}.descricao com ${d.length} caracteres`);
      if (/[<>]/.test(t + d)) prob.push(`${lg} com < ou >`);
      if (t.trim().toLowerCase() === String(b.titulo).trim().toLowerCase()) prob.push(`${lg}.titulo igual ao portugues`);
      for (const n of digitos(`${t} ${d}`)) if (!base.includes(n) && !base.includes(n.replace(",", ".")) && !base.includes(n.replace(".", ","))) prob.push(`${lg}: numero ${n} nao esta no video`);
    }
    if (String(r?.en?.titulo || "").trim().toLowerCase() === String(r?.es?.titulo || "").trim().toLowerCase()) prob.push("titulos en e es iguais");
    const fe = r?.en?.falas || {};
    for (const f of falas) {
      const t = String(fe[f.id] || "");
      if (!t) prob.push(`legenda sem a fala ${f.id}`);
      else if (t.length < f.fala.length * 0.45 || t.length > f.fala.length * 1.8) prob.push(`legenda ${f.id} fora do tamanho`);
      // numero da fala tem de aparecer na traducao (pega numero trocado na legenda); "70 bilhoes" pode virar "70 billion"
      for (const n of digitos(f.fala)) { const m = n.replace(/[.,]/g, ""); if (!t.replace(/[.,]/g, "").includes(m)) prob.push(`legenda ${f.id} perdeu o numero ${n}`); }
    }
    if (prob.length) continue;
    return { ok: true, tentativa, modelo,
      en: { titulo: r.en.titulo.trim(), descricao: r.en.descricao.trim(), falas: Object.fromEntries(falas.map((f: any) => [f.id, String(fe[f.id]).trim()])) },
      es: { titulo: r.es.titulo.trim(), descricao: r.es.descricao.trim() } };
  }
  return { ok: false, problemas: prob };
}

function b64url(b: Uint8Array) {
  let s = ""; for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
async function googleToken(): Promise<string> {
  const sa = JSON.parse(SA_JSON);
  const now = Math.floor(Date.now() / 1000);
  const enc = (o: unknown) => b64url(new TextEncoder().encode(JSON.stringify(o)));
  const unsigned = `${enc({ alg: "RS256", typ: "JWT" })}.${enc({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/cloud-platform", aud: "https://oauth2.googleapis.com/token", exp: now + 3600, iat: now })}`;
  const pem = String(sa.private_key).replace(/-----BEGIN PRIVATE KEY-----/, "").replace(/-----END PRIVATE KEY-----/, "").replace(/\s+/g, "");
  const der = Uint8Array.from(atob(pem), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("pkcs8", der, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(unsigned)));
  const r = await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: `${unsigned}.${b64url(sig)}` }) });
  const j = await r.json();
  if (!j.access_token) throw new Error("oauth: " + JSON.stringify(j).slice(0, 200));
  return j.access_token;
}
async function voz(nome: string, itens: any[]) {
  if (!SA_JSON) throw new Error("sem_credencial_tts");
  if (!itens.length || itens.length > 12) throw new Error("itens_1_a_12");
  const total = itens.reduce((s, it) => s + String(it?.texto || "").length, 0);
  if (total > 3000) throw new Error("texto_longo");
  try {
    const ur = await fetch(`${SUPA_URL}/rest/v1/rpc/tts_uso_mes`, { method: "POST", headers: H, body: "{}" });
    const uso = ur.ok ? await ur.json() : null;
    if (uso && Number(uso.chars_total || 0) + total > BUDGET) throw new Error("cota_mensal_atingida");
  } catch (e) { if (String(e).includes("cota_mensal")) throw e; }
  const token = await googleToken();
  const lang = nome.split("-").slice(0, 2).join("-");
  const out = [];
  for (const it of itens) {
    const gr = await fetch("https://texttospeech.googleapis.com/v1/text:synthesize", {
      method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json; charset=utf-8" },
      body: JSON.stringify({ input: { text: String(it.texto).trim() }, voice: { languageCode: lang, name: nome }, audioConfig: { audioEncoding: "MP3", sampleRateHertz: 24000 } }),
    });
    const gj = await gr.json();
    if (!gj.audioContent) throw new Error(`tts ${it.id}: ${JSON.stringify(gj).slice(0, 200)}`);
    out.push({ id: it.id, audio: gj.audioContent, chars: String(it.texto).length });
  }
  return { voz: nome, chars: total, itens: out };
}

async function registrar(b: any) {
  const linha = { dia: b.dia, tema: b.tema, artigo_id: b.artigo_id, status: b.status, roteiro: b.roteiro ?? null,
    videos: b.videos ?? null, erro: b.erro ? String(b.erro).slice(0, 2000) : null };
  const r = await rest("robo_motion_log", { method: "POST", headers: { Prefer: "return=representation" }, body: JSON.stringify(linha) });
  if (b.status === "falhou" && b.pausar !== false) {
    await rest(`robo_motion_tema?tema=eq.${encodeURIComponent(b.tema)}`, { method: "PATCH",
      body: JSON.stringify({ pausado: true, motivo_pausa: String(b.erro || "falha").slice(0, 300), atualizado_em: new Date().toISOString() }) });
    await rest("admin_avisos", { method: "POST", body: JSON.stringify({ chave: `robo-motion-${b.tema}-${b.dia}`, sev: "critico",
      titulo: `Robo de motions pausou o tema ${b.tema}`, detalhe: String(b.erro || "").slice(0, 900),
      link: "/admin.html" }) }).catch(() => {});
  }
  return r?.[0];
}


// ------------------------------------------------------------------ fase 2: outras redes (21/12/2026)
const BUCKET = "robo-motion";
const TG_TOKEN = Deno.env.get("TELEGRAM_BOT_TOKEN") || "";
const TG_CANAL = Deno.env.get("TELEGRAM_CHANNEL") || "";
const SEGREDOS_ROBO = ["robo_threads_token", "robo_threads_token_em"];
const CATEGORIA_SITE: Record<string, string> = { saude: "saude", economia: "economia", trabalho: "trabalho", geopolitica: "geopolitica" };

async function storage(path: string, init: RequestInit = {}) {
  const r = await fetch(`${SUPA_URL}/storage/v1/${path}`, { ...init, headers: { ...H, ...(init.headers || {}) } });
  const t = await r.text();
  if (!r.ok) throw new Error(`storage ${r.status}: ${t.slice(0, 200)}`);
  return t ? JSON.parse(t) : null;
}
// URL assinada para o robo subir UM arquivo (sem a chave do Supabase sair daqui) + o endereco publico.
async function uploadUrl(caminho: string) {
  if (!/^\d{4}-\d{2}-\d{2}\/[a-z]+\/[a-z0-9_]+\.(mp4|jpg)$/.test(caminho)) throw new Error("caminho_invalido");
  const j = await storage(`object/upload/sign/${BUCKET}/${caminho}`, { method: "POST", headers: { "x-upsert": "true" }, body: "{}" });
  return { upload: `${SUPA_URL}/storage/v1${j.url}`, publico: `${SUPA_URL}/storage/v1/object/public/${BUCKET}/${caminho}` };
}
// Apaga os arquivos grandes com mais de N dias (as redes ja copiaram). Os "_leve" ficam: o site usa.
async function limpar(dias = 3) {
  const apagar: string[] = [];
  for (let d = dias; d < dias + 30; d++) {
    const dia = diaBRT(new Date(Date.now() - d * 86400e3));
    const temasDia = await storage(`object/list/${BUCKET}`, { method: "POST", body: JSON.stringify({ prefix: `${dia}/`, limit: 100 }) }).catch(() => []);
    for (const t of temasDia || []) {
      const arqs = await storage(`object/list/${BUCKET}`, { method: "POST", body: JSON.stringify({ prefix: `${dia}/${t.name}/`, limit: 100 }) }).catch(() => []);
      for (const a of arqs || []) if (a.name && !a.name.includes("_leve") && !a.name.startsWith("capa")) apagar.push(`${dia}/${t.name}/${a.name}`);
    }
  }
  if (apagar.length) await storage(`object/${BUCKET}`, { method: "DELETE", body: JSON.stringify({ prefixes: apagar }) });
  return { apagados: apagar.length };
}
async function destinos(dia: string) {
  const lista = await rest("robo_motion_destino?select=*&order=destino");
  const hoje = (await rest(`robo_motion_log?status=eq.publicado&dia=eq.${dia}&select=tema,videos`)) || [];
  return { destinos: lista, publicados_hoje: hoje.length, temas_hoje: hoje.map((x: any) => x.tema) };
}
async function alertaEdson(titulo: string, texto: string, urgente = false) {
  await fetch(`${SUPA_URL}/rest/v1/rpc/alerta_edson`, { method: "POST", headers: H,
    body: JSON.stringify({ p_titulo: titulo, p_texto: texto, p_urgente: urgente, p_projeto: "Robô de motions", p_voz: false }) }).catch(() => {});
}
// 3 falhas seguidas numa rede = ela pausa sozinha (as outras seguem) e o Edson e avisado.
async function destinoResultado(destino: string, ok: boolean, erro = "") {
  const d = (await rest(`robo_motion_destino?destino=eq.${encodeURIComponent(destino)}&select=*`))?.[0];
  if (!d) throw new Error("destino_desconhecido");
  const agora = new Date().toISOString();
  if (ok) {
    await rest(`robo_motion_destino?destino=eq.${encodeURIComponent(destino)}`, { method: "PATCH", body: JSON.stringify({ falhas_seguidas: 0, ultimo_ok_em: agora, atualizado_em: agora }) });
    return { pausou: false };
  }
  const f = (d.falhas_seguidas || 0) + 1;
  const pausar = f >= 3;
  await rest(`robo_motion_destino?destino=eq.${encodeURIComponent(destino)}`, { method: "PATCH",
    body: JSON.stringify({ falhas_seguidas: f, ultimo_erro: String(erro).slice(0, 600), pausado: pausar || d.pausado, atualizado_em: agora }) });
  if (pausar && !d.pausado) {
    await rest("admin_avisos", { method: "POST", body: JSON.stringify({ chave: `robo-motion-destino-${destino}-${diaBRT()}`, sev: "critico",
      titulo: `Robô de motions pausou ${d.nome}`, detalhe: String(erro).slice(0, 900), link: "/admin.html" }) }).catch(() => {});
    await alertaEdson(`Pausei ${d.nome}`, `3 falhas seguidas. Último erro: ${String(erro).slice(0, 300)}. As outras redes continuam.`, true);
  }
  return { pausou: pausar, falhas: f };
}
async function segredoGet(chave: string) {
  if (!SEGREDOS_ROBO.includes(chave)) throw new Error("segredo_nao_permitido");
  return (await rest(`app_segredos?chave=eq.${chave}&select=valor`))?.[0]?.valor || "";
}
async function segredoSet(chave: string, valor: string) {
  if (!SEGREDOS_ROBO.includes(chave) || !valor) throw new Error("segredo_nao_permitido");
  await rest("app_segredos?on_conflict=chave", { method: "POST", headers: { Prefer: "resolution=merge-duplicates,return=minimal" },
    body: JSON.stringify({ chave, valor, descricao: "robo de motions (renovado pelo proprio robo)", atualizado_em: new Date().toISOString() }) });
  return true;
}
// Telegram: canal RG (som so quando silencioso=false) ou o privado do Edson (pacote TikTok/Kwai).
async function telegram(b: any) {
  if (!TG_TOKEN) throw new Error("sem_bot_telegram");
  const chat = b.para === "edson" ? (await rest("app_segredos?chave=eq.telegram_alerta_chat_id&select=valor"))?.[0]?.valor : TG_CANAL;
  if (!chat) throw new Error("sem_chat_telegram");
  // 21/12/2026: o limite de 1024 do Telegram conta o texto VISIVEL; cortar o HTML cru quebrava uma tag <a> (HTTP 500).
  // Agora o HTML vai inteiro (ate 4000) e, se o Telegram recusar, vai de novo em texto puro cortado em 1024.
  const cru = String(b.texto || "");
  const puro = cru.replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").slice(0, 1024);
  const corpo: any = { chat_id: chat, caption: cru.slice(0, 4000), parse_mode: "HTML",
    disable_notification: b.silencioso !== false, supports_streaming: true, video: String(b.video_url) };
  if (b.capa_url) corpo.thumbnail = String(b.capa_url);
  let r = await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendVideo`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
  let j = await r.json().catch(() => ({}));
  if (!j.ok && corpo.thumbnail) { delete corpo.thumbnail; r = await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendVideo`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); j = await r.json().catch(() => ({})); }
  if (!j.ok) {
    const motivo = String(j.description || r.status).slice(0, 200);
    delete corpo.parse_mode; corpo.caption = puro;
    r = await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendVideo`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
    j = await r.json().catch(() => ({}));
    if (!j.ok) return { ok: false, erro: "telegram: " + String(j.description || r.status).slice(0, 200) + " (antes, com HTML: " + motivo + ")" };
  }
  if (b.foto_url) { // arte de foto do dia (pacote do perfil do Facebook, 21/12/2026); falhar aqui nao derruba o envio
    await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendPhoto`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chat, photo: String(b.foto_url), caption: "Foto do dia (4:5) para o seu perfil", disable_notification: true }) }).catch(() => {});
  }
  if (b.texto_extra) {
    await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendMessage`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chat, text: String(b.texto_extra).slice(0, 4000), disable_web_page_preview: true, disable_notification: true }) });
  }
  return { message_id: j.result?.message_id };
}
// Site: vira um item da pagina Videos (e entra sozinho no e-mail diario, secao "Videos do canal").
async function site(b: any) {
  const ja = await rest(`videos?youtube_id=eq.${encodeURIComponent(String(b.youtube_id || "x"))}&select=id,slug`);
  if (ja?.length) return ja[0];
  const linha = { titulo: String(b.titulo).slice(0, 200), descricao: String(b.descricao || "").slice(0, 4000), youtube_id: b.youtube_id || null,
    categoria: CATEGORIA_SITE[b.tema] || "geral", thumbnail_url: b.capa_url, og_image: b.capa_url, video_mp4_url: b.video_url,
    duracao_segundos: Math.round(Number(b.duracao || 60)), tags: (b.tags || []).slice(0, 12), destaque: false, novidade: true,
    exclusivo: false, gratuito: true, ativo: true, short: false, musica: false, tg_divulgar: false, publicado_em: new Date().toISOString(),
    meta_title: String(b.titulo).slice(0, 70), meta_description: String(b.descricao || "").slice(0, 155) };
  const r = await rest("videos", { method: "POST", headers: { Prefer: "return=representation" }, body: JSON.stringify(linha) });
  return { id: r?.[0]?.id, slug: r?.[0]?.slug };
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ ok: false, erro: "use POST" }, 405);
  try {
    if (!(await autorizado(req))) return json({ ok: false, erro: "acesso_negado" }, 401);
    const b = await req.json().catch(() => ({}));
    switch (b.acao) {
      case "estado": return json({ ok: true, dia_brt: diaBRT(), temas: await temas() });
      case "escolher": return json({ ok: true, ...(await escolher(b.dia || diaBRT())) });
      case "roteiro": return json(await roteiro(String(b.artigo_id)));
      case "voz": return json({ ok: true, ...(await voz(String(b.voz), b.itens || [])) });
      case "registrar": return json({ ok: true, linha: await registrar(b) });
      case "upload_url": return json({ ok: true, ...(await uploadUrl(String(b.caminho))) });
      case "limpar": return json({ ok: true, ...(await limpar(Number(b.dias) || 3)) });
      case "destinos": return json({ ok: true, ...(await destinos(b.dia || diaBRT())) });
      case "destino_resultado": return json({ ok: true, ...(await destinoResultado(String(b.destino), !!b.ok, b.erro || "")) });
      case "segredo_get": return json({ ok: true, valor: await segredoGet(String(b.chave)) });
      case "segredo_set": return json({ ok: await segredoSet(String(b.chave), String(b.valor || "")) });
      case "telegram": return json({ ok: true, ...(await telegram(b)) });  // telegram() devolve ok:false + erro legivel quando o Telegram recusa
      case "site": return json({ ok: true, ...(await site(b)) });
      case "ponte": return json(await ponte(b));
      case "localizar": return json(await localizar(b));
      case "horas": return json({ ok: true, ...(await horas(b)) });
      case "avisar": await alertaEdson(String(b.titulo || "Aviso"), String(b.texto || ""), !!b.urgente); return json({ ok: true });
      default: return json({ ok: false, erro: "acao desconhecida" }, 400);
    }
  } catch (e) {
    return json({ ok: false, erro: String((e as Error)?.message || e).slice(0, 400) }, 500);
  }
});
