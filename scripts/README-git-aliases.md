# Git Aliases para PowerShell 🚀

Este sistema de aliases git permite usar comandos curtos em vez dos comandos git completos no PowerShell, tornando o trabalho com git mais rápido e eficiente.

## 📦 Instalação

### Instalação Automática
```powershell
# Navegue até a pasta scripts
cd scripts

# Execute o script de setup
.\setup-git-aliases.ps1
```

### Instalação Manual
1. Execute `scripts/git-aliases.ps1` manualmente quando precisar
2. Ou adicione `. "caminho/para/git-aliases.ps1"` ao seu perfil do PowerShell

## 🎯 Aliases Disponíveis

### Comandos Básicos
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gaa` | `git add --all` | Adiciona todos os arquivos |
| `ga` | `git add` | Adiciona arquivos específicos |
| `gst` | `git status` | Mostra o status do repositório |
| `gs` | `git status --short` | Status resumido |
| `gco` | `git checkout` | Muda de branch ou arquivo |
| `gcob` | `git checkout -b` | Cria e muda para nova branch |
| `gcom` | `git checkout main` | Muda para branch main |
| `gp` | `git push` | Envia commits para remote |
| `gpl` | `git pull` | Puxa commits do remote |
| `gf` | `git fetch` | Busca atualizações do remote |

### Commits
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gc` | `git commit` | Commit simples |
| `gcc` | `git commit -m` | Commit com mensagem |
| `gca` | `git commit --amend` | Corrige último commit |
| `gcam` | `git commit -am` | Add e commit juntos |

### Branches
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gb` | `git branch` | Lista branches |
| `gba` | `git branch -a` | Lista todas as branches |
| `gbd` | `git branch -d` | Deleta branch |
| `gbD` | `git branch -D` | Força deleção de branch |

### Log e Histórico
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gl` | `git log --oneline -10` | Últimos 10 commits |
| `gll` | `git log --oneline` | Log completo resumido |

### Stash
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gss` | `git stash` | Salva mudanças temporariamente |
| `gsp` | `git stash pop` | Restaura mudanças do stash |
| `gsl` | `git stash list` | Lista stashes |

### Diff e Reset
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `gd` | `git diff` | Mostra diferenças |
| `gdc` | `git diff --cached` | Diff dos arquivos staged |
| `grh` | `git reset --hard` | Reset hard |
| `grs` | `git reset --soft` | Reset soft |

### Remote e Tags
| Alias | Comando Git | Descrição |
|-------|-------------|-----------|
| `grv` | `git remote -v` | Lista remotes |
| `gra` | `git remote add` | Adiciona remote |
| `gt` | `git tag` | Lista tags |
| `gta` | `git tag -a` | Cria tag anotada |

### Comandos Especiais
| Alias | Descrição |
|-------|-----------|
| `ginfo` | Mostra informações completas do repositório |
| `git-aliases` | Lista todos os aliases disponíveis |

## 📋 Exemplos de Uso

```powershell
# Workflow típico
gaa                           # git add --all
gcc "feat: nova funcionalidade"  # git commit -m "feat: nova funcionalidade"
gp                            # git push

# Trabalhar com branches
gcob feature/nova-feature     # git checkout -b feature/nova-feature
gaa && gcc "trabalho em progresso"  # add e commit
gco main                      # git checkout main
gm feature/nova-feature       # git merge feature/nova-feature

# Verificar status
gst                           # status completo
gs                            # status resumido
gl                            # últimos commits
ginfo                         # informações completas

# Stash workflow
gss                           # salvar mudanças
gco outras-branch             # mudar de branch
gsp                           # restaurar mudanças
```

## 🛠️ Gerenciamento

### Ver Aliases Instalados
```powershell
git-aliases
```

### Reinstalar/Atualizar
```powershell
.\setup-git-aliases.ps1 -Force
```

### Remover
```powershell
.\setup-git-aliases.ps1 -Remove
```

### Help
```powershell
.\setup-git-aliases.ps1 -h
```

## 📁 Arquivos

- `git-aliases.ps1` - Contém todas as funções dos aliases
- `setup-git-aliases.ps1` - Script de instalação/remoção
- `README-git-aliases.md` - Esta documentação

## 🔧 Customização

Para adicionar seus próprios aliases, edite o arquivo `git-aliases.ps1` e adicione novas funções no formato:

```powershell
function meuAlias { git comando $args }
```

Depois execute `.\setup-git-aliases.ps1 -Force` para atualizar.

## 🚨 Solução de Problemas

### Aliases não funcionam
1. Verifique se o PowerShell permite execução de scripts: `Set-ExecutionPolicy RemoteSigned`
2. Recarregue o perfil: `. $PROFILE`
3. Reinstale com: `.\setup-git-aliases.ps1 -Force`

### Conflitos com outros aliases
Os aliases são implementados como funções, então sobrescrevem aliases simples. Se houver conflitos, remova com `-Remove` e reconfigure.

---

💡 **Dica**: Digite `git-aliases` a qualquer momento para ver a lista completa de comandos disponíveis! 