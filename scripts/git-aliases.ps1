# Git Aliases para PowerShell
# Este arquivo contém aliases para comandos git comuns
# Execute: `. .\scripts\git-aliases.ps1` para carregar os aliases

# Aliases básicos de status e navegação
function gst { git status $args }
function gl { git log --oneline --graph --decorate $args }
function gd { git diff $args }
function gdc { git diff --cached $args }

# Aliases para adicionar arquivos
function ga { git add $args }
function gaa { git add --all $args }
function gap { git add --patch $args }

# Aliases para commits
function gc { git commit $args }
function gca { git commit --amend $args }
function gcm { git commit -m $args }
function gcam { git commit -a -m $args }

# Aliases para branches
function gb { git branch $args }
function gba { git branch -a $args }
function gbd { git branch -d $args }
function gco { git checkout $args }
function gcb { git checkout -b $args }

# Aliases para pull/push
function gp { git push $args }
function gpu { git push -u origin HEAD $args }
function gpl { git pull $args }
function gpr { git pull --rebase $args }

# Aliases para stash
function gsh { git stash $args }
function gshp { git stash pop $args }
function gshl { git stash list $args }

# Aliases para merge e rebase
function gm { git merge $args }
function gr { git rebase $args }
function gri { git rebase -i $args }

# Aliases para reset
function grs { git reset $args }
function grsh { git reset --hard $args }
function grss { git reset --soft $args }

# Aliases para remote
function grv { git remote -v $args }
function gra { git remote add $args }

# Aliases úteis
function gclean { git clean -fd $args }
function gwho { git shortlog -sn $args }
function gignore { git update-index --assume-unchanged $args }
function gunignore { git update-index --no-assume-unchanged $args }

Write-Host "Git aliases carregados com sucesso!" -ForegroundColor Green
Write-Host "Exemplos de uso:" -ForegroundColor Yellow
Write-Host "  gst     -> git status" -ForegroundColor Cyan
Write-Host "  gaa     -> git add --all" -ForegroundColor Cyan
Write-Host "  gcm     -> git commit -m" -ForegroundColor Cyan
Write-Host "  gp      -> git push" -ForegroundColor Cyan
Write-Host "  gpl     -> git pull" -ForegroundColor Cyan 