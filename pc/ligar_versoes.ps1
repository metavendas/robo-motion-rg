# Liga as versoes em INGLES e ESPANHOL dos motions (21/12/2026). Roda UMA vez no PC do Edson, depois de criar os 2 canais.
# Uso (na pasta do robo):  .\pc\ligar_versoes.ps1 -CanalEn "@handleDoCanalIngles" -CanalEs "@handleDoCanalEspanhol"
# 1) autoriza os 2 canais novos (o navegador abre: escolha o canal certo e clique em Permitir)
# 2) atualiza o segredo YT_TOKENS no GitHub com todos os canais (o token nunca aparece na tela)
# 3) liga as variaveis VERSOES, CANAL_EN e CANAL_ES. Desligar depois: gh variable set VERSOES --body nao
param([Parameter(Mandatory = $true)][string]$CanalEn, [Parameter(Mandatory = $true)][string]$CanalEs)
$ErrorActionPreference = "Stop"
$CanalEn = $CanalEn.ToLower(); $CanalEs = $CanalEs.ToLower()
if (-not $CanalEn.StartsWith("@")) { $CanalEn = "@" + $CanalEn }
if (-not $CanalEs.StartsWith("@")) { $CanalEs = "@" + $CanalEs }
Set-Location (Split-Path $PSScriptRoot -Parent)
python pc\autorizar_canais.py $CanalEn $CanalEs
$pasta = Join-Path $env:USERPROFILE "Documents\robo-youtube"
$tokens = @{}
Get-ChildItem (Join-Path $pasta "tokens") -Filter *.json | ForEach-Object {
  $t = Get-Content $_.FullName -Raw | ConvertFrom-Json
  $tokens[$t.handle.ToLower()] = @{ refresh_token = $t.refresh_token; canal_id = $t.canal_id }
}
foreach ($c in @($CanalEn, $CanalEs)) { if (-not $tokens.ContainsKey($c)) { throw "Sem token do canal $c. Rode de novo e escolha esse canal no navegador." } }
($tokens | ConvertTo-Json -Compress) | gh secret set YT_TOKENS
gh variable set CANAL_EN --body $CanalEn
gh variable set CANAL_ES --body $CanalEs
gh variable set VERSOES --body "en,es"
Write-Host ""
Write-Host "PRONTO: versoes EN ($CanalEn) e ES ($CanalEs) ligadas. Canais com token:" ($tokens.Keys -join ", ") -ForegroundColor Green
