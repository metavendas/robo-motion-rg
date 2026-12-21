# Painel de horas (21/12/2026): da aos 7 canais a leitura do YouTube Analytics e atualiza o segredo do robo.
# Antes: ative a "YouTube Analytics API" no Google Cloud (projeto Rede Global). O Claude manda o link.
# Rode no PowerShell, dentro da pasta Desktop\robo-motion-rg:  .\pc\reautorizar_analytics.ps1
$ErrorActionPreference = "Continue"
$pasta = Join-Path $env:USERPROFILE "Documents\robo-youtube"
Copy-Item (Join-Path $PSScriptRoot "autorizar_canais.py") $pasta -Force
python -m pip install --user --quiet --upgrade google-auth-oauthlib google-api-python-client
python (Join-Path $pasta "autorizar_canais.py")
$tokens = @{}
Get-ChildItem (Join-Path $pasta "tokens") -Filter *.json | ForEach-Object {
  $t = Get-Content $_.FullName -Raw | ConvertFrom-Json
  $tokens[$t.handle.ToLower()] = @{ refresh_token = $t.refresh_token; canal_id = $t.canal_id }
}
if ($tokens.Count -lt 7) { Write-Host "Faltam canais: segredo NAO atualizado." -ForegroundColor Red; exit 1 }
Set-Location (Split-Path $PSScriptRoot -Parent)
($tokens | ConvertTo-Json -Compress) | gh secret set YT_TOKENS
gh workflow run painel-horas -f enviar=true
Write-Host "PRONTO: tokens novos no GitHub e painel rodando (chega no Telegram em ~2 min)." -ForegroundColor Green
