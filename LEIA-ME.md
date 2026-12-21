# Robô de motions diários da Rede Global (fase 1)

Montado em 21/12/2026. Faz motion de notícia a partir do jornal Rede Global e publica no YouTube, sozinho.

## O que ele faz
- Roda de 2 em 2 horas, das 8h às 22h (Brasília), pelo GitHub Actions. Cada rodada faz **no máximo 1 motion**.
- Pega o primeiro tema que já tem artigo **publicado naquele dia** no jornal e que ainda não virou vídeo:
  Saúde → @sauderedeglobal · Economia → @redeglobaleconomia · Investimentos e Trabalho → @redeglobaltrabalho ·
  Geopolítica → @jornalredeglobaldecomunicacao (desligada até a notícia diária de geopolítica voltar; sai a partir das 14h).
- Para cada motion: roteiro por IA (só fatos do artigo) → checagem de fatos frase a frase → voz Chirp 3 HD →
  trilha gerada por código (muda todo dia) → render 16:9 e 9:16 → conferência → publica:
  - canal do tema: vídeo 16:9 já e Short 9:16 40 min depois;
  - canal principal @redeglobaldecomunicacao: vídeo 16:9 10 min depois e Short 50 min depois.
- **Nunca repete**: o banco recusa publicar o mesmo artigo duas vezes e o mesmo tema duas vezes no dia.
- **Sem notícia do dia, não publica** aquele tema.
- **Pausa sozinho**: se a checagem de fatos, o layout, a duração, o volume ou um quadro falhar, o tema fica pausado
  e acende um aviso crítico no sininho do admin. Para religar: `update robo_motion_tema set pausado=false where tema='saude';`

## Onde mora cada parte
| Parte | Onde |
|---|---|
| Cérebro (escolha, roteiro, checagem, voz, registro) | Edge `robo-motion` no Supabase nojwziftqhlwewzaoieh |
| Temas, canais, vozes, cores, liga/desliga | tabela `robo_motion_tema` |
| Histórico (o que saiu, IDs no YouTube, erros) | tabela `robo_motion_log` |
| Render e envio | este repositório (`robo.py`, `render/`), no GitHub Actions |

## Segredos (nunca no código)
`ROBO_MOTION_KEY` (chave do robô; o banco guarda só o SHA-256 em `app_segredos`), `YT_CLIENT_SECRET`
(o JSON do cliente OAuth "Robo YouTube RG") e `YT_TOKENS` (os refresh tokens dos 7 canais). O `instalar.ps1` grava os três.

## Monetização
A API do YouTube não tem campo de monetização. Em cada canal monetizado: YouTube Studio → Configurações →
Padrões de envio → Monetização: Ativada. O robô herda esse padrão em todo envio.

## Testar sem publicar
`gh workflow run motion-diario -f publicar=false -f dia=2026-12-20 -f tema=saude` e baixar os MP4 em Actions → Artifacts.

## Próximas fases (combinadas)
Instagram @metavendas (Reels), Páginas do Facebook, site (vídeos), feed do app RG, Telegram RG, e-mail em blocos;
IA e Tecnologia nos canais Escola AI e Especialistas AI.

## Fase 2 (21/12/2026): as outras redes

Depois do YouTube, cada motion vai também para (arquivo `redes.py`):

| Rede | Como | Regra |
|---|---|---|
| Instagram @metavendas | Reel 9:16 pela Graph API | legenda com "link na bio" |
| 6 Páginas do Facebook | Reel 9:16 em cada Página | texto de abertura diferente por Página, 1 min entre elas |
| Threads @metavendas | vídeo + texto com link | token renovado pelo robô toda semana (guardado no Supabase) |
| LinkedIn (perfil) | vídeo 16:9 + texto | token de 60 dias; o robô avisa no Telegram 7 dias antes |
| Telegram RG (canal) | vídeo leve + link | com som só nos 2 primeiros do dia |
| Site (Vídeos) | tabela `videos` com YouTube + MP4 leve | entra sozinho no e-mail diário (seção Vídeos) |
| App Rede Global | grupo Rede Global Debate (Edge `robo-motion-app`) | push só nos 2 primeiros do dia |
| TikTok, Kwai, Bilibili | pacote no seu Telegram privado | essas plataformas não permitem robô: você posta |

- Uma rede que falha não derruba as outras nem o YouTube. 3 falhas seguidas pausam aquela rede
  (tabela `robo_motion_destino` no Supabase) e você recebe aviso no Telegram. Para religar:
  `update robo_motion_destino set pausado=false, falhas_seguidas=0 where destino='instagram';`
- Os vídeos ficam no bucket público `robo-motion`; os grandes são apagados depois de 3 dias, os leves ficam (o site usa).
- Instalar: extrair o zip da fase 2 nesta pasta e rodar `segredos-redes.ps1` (grava os segredos e confere as contas sem publicar).
- Conferir de novo a qualquer momento: Actions > motion-diario > Run workflow > marcar "So conferir as credenciais das redes".

## Melhorias de 21/12/2026: selo, assinatura, rastreio e compilação semanal

- **Abertura**: selo "REDE GLOBAL NOTÍCIAS" (globo desenhado por código) fixo no canto desde o 1º quadro, com a manchete do gancho já legível. Sem vinheta parada: os 3 primeiros segundos decidem a distribuição.
- **Fecho** (5 a 8 s, voz + tela): "Assine nosso conteúdo em reais: acesse redeglobaldecomunicacao.com.br e clique em Assine Já". A moeda vem da variável do repositório `ASSINATURA_MOEDAS` (vazia = "reais"). Para ligar o dólar depois do teste do PayPal: `gh variable set ASSINATURA_MOEDAS --body "reais ou dólar"`.
- **Acervo no fecho** (pedido 21/12): linha "Mais de 400 vídeos no acervo" na tela e nas legendas, pela variável `ASSINATURA_ACERVO` (vazia = padrão). Número conferido no banco em 21/12: 415 vídeos ativos na tabela videos. Trocar: `gh variable set ASSINATURA_ACERVO --body "Mais de N vídeos no acervo"`.
- **Rastreio (UTM)**: todo link para o site leva `utm_source` = rede (youtube, facebook, threads, linkedin, telegram, app, site, bilibili), `utm_medium` = tipo, `utm_campaign` = `motion_<tema>` (ou `motion_semanal_<tema>`), `utm_content` = dia + canal/Página/formato. A assinatura também aparece na 1ª linha da descrição do YouTube. Instagram não aceita link clicável na legenda (vai "link na bio").
- **Compilação semanal** (`semanal.py`, workflow `compilacao-semanal`, domingo 9h BRT): junta os motions publicados de domingo a sábado por tema, abertura nova com a lista das notícias, cada motion sem o próprio fecho, um fecho único, capítulos na descrição. Fonte: artefatos das rodadas diárias (16:9 HD + dados.json, guardados 10 dias). Tema com menos de 3 motions na semana não sai (`SEMANAL_MIN_TEMA`). Principal só recebe a compilação geral quando `PRINCIPAL_PAUSADO = False`.
- Teste sem publicar: Actions > compilacao-semanal > Run workflow com "Publicar" desmarcado.
