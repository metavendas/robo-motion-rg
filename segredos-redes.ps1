# Fase 2 do robo de motions (21/12/2026): grava os segredos das outras redes no GitHub e confere.
# Roda UMA vez no PC do Edson, dentro da pasta Desktop\robo-motion-rg, depois de extrair o zip da fase 2.
# Le os tokens que ja estao em Documents\robo-youtube (nunca mostra o valor na tela):
#   instagram_token.txt -> META_TOKEN (Instagram + Paginas do Facebook, usuario do sistema PublicadorRG)
#   threads_token.txt   -> THREADS_TOKEN (o robo renova sozinho toda semana)
#   linkedin_token.txt  -> LINKEDIN_TOKEN + LINKEDIN_EXPIRA (data do arquivo + 60 dias; o robo avisa 7 dias antes)
$ErrorActionPreference = "Continue"
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
$pasta = Join-Path $env:USERPROFILE "Documents\robo-youtube"
Set-Location $PSScriptRoot

# 1) codigo novo para o GitHub
git add redes.py robo.py segredos-redes.ps1 LEIA-ME.md .github/workflows/motion-diario.yml supabase
git commit -m "Fase 2: Instagram, Paginas do Facebook, Threads, LinkedIn, Telegram, site, app e pacote TikTok/Kwai/Bilibili"
git push

# 2) segredos (vao direto do arquivo para o GitHub, sem aparecer na tela)
$mapa = @{ "instagram_token.txt" = "META_TOKEN"; "threads_token.txt" = "THREADS_TOKEN"; "linkedin_token.txt" = "LINKEDIN_TOKEN" }
foreach ($arq in $mapa.Keys) {
  $p = Join-Path $pasta $arq
  if (Test-Path $p) {
    (Get-Content $p -Raw).Trim() | gh secret set $mapa[$arq]
    Write-Host "OK  $($mapa[$arq]) gravado ($arq)" -ForegroundColor Green
  } else {
    Write-Host "FALTA $arq em $pasta (essa rede fica desligada ate gravar)" -ForegroundColor Yellow
  }
}
$li = Join-Path $pasta "linkedin_token.txt"
if (Test-Path $li) {
  $vence = (Get-Item $li).LastWriteTime.AddDays(60).ToString("yyyy-MM-dd")
  $vence | gh secret set LINKEDIN_EXPIRA
  Write-Host "OK  LINKEDIN_EXPIRA = $vence" -ForegroundColor Green
}
gh secret list

# 3) conferencia na nuvem: so le as contas, nao publica nada (resultado chega tambem no seu Telegram)
gh workflow run motion-diario.yml -f checar_redes=true
Start-Sleep -Seconds 8
$id = gh run list --workflow motion-diario.yml --limit 1 --json databaseId --jq ".[0].databaseId"
gh run watch $id --exit-status
gh run view $id --log | Select-String -Pattern '"ok"|"erro"|"conta"|"paginas"|"nome"|"pulado"|vence'
