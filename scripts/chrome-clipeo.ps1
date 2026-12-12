# Abre el Chrome dedicado a las cuentas de TikTok de Clipeo, con su perfil propio y el puerto CDP 9231,
# para que Claude Code lo maneje con el MCP de Playwright (--cdp-endpoint). Ver docs/crecimiento/NAVEGADOR.md.
#   powershell -ExecutionPolicy Bypass -File scripts\chrome-clipeo.ps1
$puerto = 9231
$perfil = Join-Path $env:USERPROFILE "ChromeProfiles\clipeo-tiktok"

$chrome = @(
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) { Write-Error "No encontré chrome.exe"; exit 1 }

try {
  Invoke-RestMethod "http://localhost:$puerto/json/version" -TimeoutSec 2 | Out-Null
  Write-Host "El Chrome de TikTok de Clipeo ya está abierto (puerto $puerto)."
  exit 0
} catch {}

Start-Process $chrome -ArgumentList "--user-data-dir=`"$perfil`"", "--remote-debugging-port=$puerto", "https://www.tiktok.com/"
Write-Host "Chrome de TikTok de Clipeo abierto: perfil $perfil, puerto $puerto."
