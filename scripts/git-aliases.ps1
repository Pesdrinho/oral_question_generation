# Git Aliases para PowerShell
# Arquivo: git-aliases.ps1
# Este arquivo contém funções que funcionam como aliases para comandos git comuns

# Aliases para comandos básicos
function gaa { git add --all $args }
function ga { git add $args }
function gco { git checkout $args }
function gcob { git checkout -b $args }
function gcom { git checkout main $args }
function gst { git status $args }
function gs { git status --short $args }
function gl { git log --oneline -10 $args }
function gll { git log --oneline $args }
function gp { git push $args }
function gpl { git pull $args }
function gf { git fetch $args }

# Aliases para commits
function gc { git commit $args }
function gcc { git commit -m $args }
function gca { git commit --amend $args }
function gcam { git commit -am $args }

# Aliases para branches
function gb { git branch $args }
function gba { git branch -a $args }
function gbd { git branch -d $args }
function gbD { git branch -D $args }

# Aliases para merge e rebase
function gm { git merge $args }
function gr { git rebase $args }
function gri { git rebase -i $args }

# Aliases para stash
function gss { git stash $args }
function gsp { git stash pop $args }
function gsl { git stash list $args }

# Aliases para diff
function gd { git diff $args }
function gdc { git diff --cached $args }

# Aliases para reset
function grh { git reset --hard $args }
function grs { git reset --soft $args }

# Aliases para remote
function grv { git remote -v $args }
function gra { git remote add $args }

# Aliases para tags
function gt { git tag $args }
function gta { git tag -a $args }

# Alias para mostrar informações úteis
function ginfo {
    Write-Host "=== Git Status ===" -ForegroundColor Green
    git status --short
    Write-Host "`n=== Current Branch ===" -ForegroundColor Green
    git branch --show-current
    Write-Host "`n=== Recent Commits ===" -ForegroundColor Green
    git log --oneline -5
    Write-Host "`n=== Remote Info ===" -ForegroundColor Green
    git remote -v
}

# Função para mostrar todos os aliases disponíveis
function git-aliases {
    Write-Host "Git Aliases Disponíveis:" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Comandos Básicos:" -ForegroundColor Green
    Write-Host "  gaa  - git add --all"
    Write-Host "  ga   - git add"
    Write-Host "  gco  - git checkout"
    Write-Host "  gcob - git checkout -b"
    Write-Host "  gcom - git checkout main"
    Write-Host "  gst  - git status"
    Write-Host "  gs   - git status --short"
    Write-Host "  gl   - git log --oneline -10"
    Write-Host "  gll  - git log --oneline"
    Write-Host "  gp   - git push"
    Write-Host "  gpl  - git pull"
    Write-Host "  gf   - git fetch"
    Write-Host ""
    Write-Host "Commits:" -ForegroundColor Green
    Write-Host "  gc   - git commit"
    Write-Host "  gcc  - git commit -m"
    Write-Host "  gca  - git commit --amend"
    Write-Host "  gcam - git commit -am"
    Write-Host ""
    Write-Host "Branches:" -ForegroundColor Green
    Write-Host "  gb   - git branch"
    Write-Host "  gba  - git branch -a"
    Write-Host "  gbd  - git branch -d"
    Write-Host "  gbD  - git branch -D"
    Write-Host ""
    Write-Host "Outros:" -ForegroundColor Green
    Write-Host "  gm   - git merge"
    Write-Host "  gr   - git rebase"
    Write-Host "  gss  - git stash"
    Write-Host "  gsp  - git stash pop"
    Write-Host "  gd   - git diff"
    Write-Host "  grh  - git reset --hard"
    Write-Host "  ginfo - Mostra informações do repositório"
    Write-Host ""
    Write-Host "Para ver esta lista novamente, digite: git-aliases" -ForegroundColor Cyan
}

Write-Host "Git aliases carregados com sucesso! Digite 'git-aliases' para ver a lista completa." -ForegroundColor Green 