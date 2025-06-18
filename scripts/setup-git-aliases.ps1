# Setup Git Aliases
# Este script configura os aliases git no seu perfil do PowerShell

param(
    [switch]$Remove,
    [switch]$Force
)

$profilePath = $PROFILE
$aliasesPath = Join-Path $PSScriptRoot "git-aliases.ps1"
$markerStart = "# ===== GIT ALIASES START ====="
$markerEnd = "# ===== GIT ALIASES END ====="

function Write-ColorText {
    param($Text, $Color = "White")
    Write-Host $Text -ForegroundColor $Color
}

function Install-GitAliases {
    Write-ColorText ">> Configurando Git Aliases..." "Green"
    
    # Verifica se o arquivo de aliases existe
    if (!(Test-Path $aliasesPath)) {
        Write-ColorText "ERRO: Arquivo git-aliases.ps1 nao encontrado!" "Red"
        Write-ColorText "Certifique-se de que o arquivo existe em: $aliasesPath" "Yellow"
        return
    }
    
    # Cria o diretório do perfil se não existir
    $profileDir = Split-Path $profilePath -Parent
    if (!(Test-Path $profileDir)) {
        New-Item -Path $profileDir -ItemType Directory -Force | Out-Null
        Write-ColorText "Diretorio do perfil criado: $profileDir" "Yellow"
    }
    
    # Cria o arquivo de perfil se não existir
    if (!(Test-Path $profilePath)) {
        New-Item -Path $profilePath -ItemType File -Force | Out-Null
        Write-ColorText "Arquivo de perfil criado: $profilePath" "Yellow"
    }
    
    # Lê o conteúdo atual do perfil
    $profileContent = Get-Content $profilePath -Raw -ErrorAction SilentlyContinue
    if (!$profileContent) { $profileContent = "" }
    
    # Verifica se os aliases já estão instalados
    if ($profileContent -match [regex]::Escape($markerStart) -and !$Force) {
        Write-ColorText "AVISO: Git aliases ja estao instalados!" "Yellow"
        Write-ColorText "Use -Force para reinstalar ou -Remove para remover." "Cyan"
        return
    }
    
    # Remove instalação existente se estiver usando -Force
    if ($Force -and $profileContent -match [regex]::Escape($markerStart)) {
        Write-ColorText "Removendo instalacao anterior..." "Yellow"
        Remove-GitAliases -Silent
        $profileContent = Get-Content $profilePath -Raw -ErrorAction SilentlyContinue
        if (!$profileContent) { $profileContent = "" }
    }
    
    # Adiciona os aliases ao perfil
    $aliasesBlock = @"

$markerStart
# Git Aliases - Carregado automaticamente
# Para ver todos os aliases disponíveis, digite: git-aliases
. "$aliasesPath"
$markerEnd

"@
    
    $profileContent += $aliasesBlock
    Set-Content -Path $profilePath -Value $profileContent -Encoding UTF8
    
    Write-ColorText "SUCESSO: Git aliases instalados com sucesso!" "Green"
    Write-ColorText "Localizacao do perfil: $profilePath" "Cyan"
    Write-ColorText "Reabra o PowerShell ou execute: . `$PROFILE" "Yellow"
    Write-ColorText "Digite 'git-aliases' para ver todos os comandos disponiveis" "Cyan"
}

function Remove-GitAliases {
    param([switch]$Silent)
    
    if (!$Silent) {
        Write-ColorText "Removendo Git Aliases..." "Red"
    }
    
    if (!(Test-Path $profilePath)) {
        if (!$Silent) {
            Write-ColorText "AVISO: Arquivo de perfil nao encontrado: $profilePath" "Yellow"
        }
        return
    }
    
    $profileContent = Get-Content $profilePath -Raw
    
    # Remove o bloco dos aliases usando regex
    $pattern = [regex]::Escape($markerStart) + ".*?" + [regex]::Escape($markerEnd)
    $newContent = [regex]::Replace($profileContent, $pattern, "", [System.Text.RegularExpressions.RegexOptions]::Singleline)
    
    # Remove linhas em branco excessivas
    $newContent = $newContent -replace "`n`n`n+", "`n`n"
    $newContent = $newContent.Trim()
    
    Set-Content -Path $profilePath -Value $newContent -Encoding UTF8
    
    if (!$Silent) {
        Write-ColorText "SUCESSO: Git aliases removidos com sucesso!" "Green"
        Write-ColorText "Reabra o PowerShell para aplicar as mudancas" "Yellow"
    }
}

function Show-Help {
    Write-ColorText "Git Aliases Setup" "Green"
    Write-ColorText "=================" "Green"
    Write-ColorText ""
    Write-ColorText "Uso:"
    Write-ColorText "  .\setup-git-aliases.ps1          # Instala os aliases"
    Write-ColorText "  .\setup-git-aliases.ps1 -Force   # Reinstala os aliases"
    Write-ColorText "  .\setup-git-aliases.ps1 -Remove  # Remove os aliases"
    Write-ColorText ""
    Write-ColorText "Exemplos de aliases que serão instalados:"
    Write-ColorText "  gaa   -> git add --all"
    Write-ColorText "  gst   -> git status"
    Write-ColorText "  gcc   -> git commit -m"
    Write-ColorText "  gco   -> git checkout"
    Write-ColorText "  gp    -> git push"
    Write-ColorText "  gpl   -> git pull"
    Write-ColorText ""
    Write-ColorText "Para ver todos os aliases após a instalação, digite: git-aliases"
}

# Execução principal
if ($Remove) {
    Remove-GitAliases
} elseif ($args -contains "-h" -or $args -contains "--help" -or $args -contains "help") {
    Show-Help
} else {
    Install-GitAliases
} 