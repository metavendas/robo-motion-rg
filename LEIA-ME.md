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
