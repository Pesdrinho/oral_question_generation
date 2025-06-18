# Script para configurar aliases git permanentemente no PowerShell
# Este script adiciona os aliases ao perfil do PowerShell para serem carregados automaticamente

Write-Host "Configurando Git Aliases para PowerShell..." -ForegroundColor Yellow

# Verifica se o perfil do PowerShell existe
if (!(Test-Path $PROFILE)) {
    Write-Host "Criando perfil do PowerShell..." -ForegroundColor Cyan
    New-Item -ItemType File -Path $PROFILE -Force | Out-Null
}

# Caminho para o script de aliases
$aliasScript = Join-Path $PSScriptRoot "git-aliases.ps1"
$aliasLine = ". `"$aliasScript`""

# Verifica se os aliases já estão configurados
$profileContent = Get-Content $PROFILE -ErrorAction SilentlyContinue
if ($profileContent -and ($profileContent | Select-String -Pattern "git-aliases.ps1")) {
    Write-Host "Git aliases já estão configurados no perfil!" -ForegroundColor Green
} else {
    # Adiciona a linha para carregar os aliases ao perfil
    Add-Content -Path $PROFILE -Value ""
    Add-Content -Path $PROFILE -Value "# Git Aliases - Carregado automaticamente"
    Add-Content -Path $PROFILE -Value $aliasLine
    
    Write-Host "Git aliases adicionados ao perfil do PowerShell!" -ForegroundColor Green
    Write-Host "Perfil localizado em: $PROFILE" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "Para usar os aliases agora, execute:" -ForegroundColor Yellow
Write-Host "  . .\scripts\git-aliases.ps1" -ForegroundColor Cyan
Write-Host ""
Write-Host "Ou reinicie o PowerShell para carregar automaticamente." -ForegroundColor Yellow
Write-Host ""
Write-Host "Principais aliases disponíveis:" -ForegroundColor Yellow
Write-Host "  gst  -> git status" -ForegroundColor Cyan
Write-Host "  gaa  -> git add --all" -ForegroundColor Cyan
Write-Host "  gcm  -> git commit -m" -ForegroundColor Cyan
Write-Host "  gp   -> git push" -ForegroundColor Cyan
Write-Host "  gpl  -> git pull" -ForegroundColor Cyan
Write-Host "  gco  -> git checkout" -ForegroundColor Cyan
Write-Host "  gcb  -> git checkout -b" -ForegroundColor Cyan
Write-Host "  gl   -> git log --oneline --graph" -ForegroundColor Cyan 