# Instala o robo de motions diarios no GitHub (roda UMA vez, no PC do Edson, depois do OK do piloto).
# Usa Documents\robo-youtube\client_secret.json e a pasta tokens\ que ja estao no PC.
# Gera aqui uma chave nova do robo; ela vai direto para os segredos do GitHub e nunca aparece na tela.
# No fim mostra so a IMPRESSAO DIGITAL (SHA-256) da chave, que nao e segredo: cole na conversa.
$ErrorActionPreference = "Continue"
$pasta = Join-Path $env:USERPROFILE "Documents\robo-youtube"
$codigo = $PSScriptRoot
foreach ($f in @("client_secret.json")) {
  if (-not (Test-Path (Join-Path $pasta $f))) { throw "Falta $f em $pasta" }
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
  winget install --id GitHub.cli -e --accept-source-agreements --accept-package-agreements
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
gh auth status 2>$null; if ($LASTEXITCODE -ne 0) { gh auth login --web --git-protocol https }

# tokens dos 7 canais -> um JSON so (handle -> refresh_token e canal_id)
$tokens = @{}
Get-ChildItem (Join-Path $pasta "tokens") -Filter *.json | ForEach-Object {
  $t = Get-Content $_.FullName -Raw | ConvertFrom-Json
  $tokens[$t.handle.ToLower()] = @{ refresh_token = $t.refresh_token; canal_id = $t.canal_id }
}
Write-Host "Canais com token:" ($tokens.Keys -join ", ")
if ($tokens.Count -lt 4) { throw "Esperava os tokens dos canais em $pasta\tokens" }

Set-Location $codigo
if (-not (Test-Path .git)) { git init -b main; git add .; git commit -m "Robo de motions diarios da Rede Global (fase 1)" }
gh repo view robo-motion-rg 2>$null
if ($LASTEXITCODE -ne 0) { gh repo create robo-motion-rg --public --source . --remote origin --push } else { git push -u origin main }

$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$chave = "rgm_" + ([Convert]::ToBase64String($bytes) -replace '[+/=]', '')
gh secret set ROBO_MOTION_KEY --body $chave
$sha = [System.Security.Cryptography.SHA256]::Create()
$digital = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($chave)) | ForEach-Object { $_.ToString("x2") })
$chave = $null
Get-Content (Join-Path $pasta "client_secret.json") -Raw | gh secret set YT_CLIENT_SECRET
($tokens | ConvertTo-Json -Compress) | gh secret set YT_TOKENS
gh secret list
Write-Host ""
Write-Host "PRONTO. Cole esta impressao digital na conversa com o Claude (nao e segredo):" -ForegroundColor Green
Write-Host $digital -ForegroundColor Yellow
