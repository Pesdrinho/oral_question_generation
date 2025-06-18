# oral_question_generation

Sistema de geração automática de questões jurídicas para concursos públicos usando IA.

## Git Aliases

Este repositório inclui aliases úteis para comandos git que facilitam o desenvolvimento:

### Configuração Rápida

Execute o script de configuração para adicionar os aliases permanentemente:

```powershell
.\scripts\setup-git-aliases.ps1
```

### Uso Manual

Para usar os aliases apenas na sessão atual:

```powershell
. .\scripts\git-aliases.ps1
```

### Principais Aliases Disponíveis

| Alias | Comando Original | Descrição |
|-------|------------------|-----------|
| `gst` | `git status` | Mostra o status do repositório |
| `gaa` | `git add --all` | Adiciona todos os arquivos |
| `ga` | `git add` | Adiciona arquivos específicos |
| `gcm` | `git commit -m` | Commit com mensagem |
| `gcam` | `git commit -a -m` | Commit de todos os arquivos com mensagem |
| `gp` | `git push` | Envia alterações para o repositório remoto |
| `gpl` | `git pull` | Puxa alterações do repositório remoto |
| `gco` | `git checkout` | Muda de branch ou restaura arquivos |
| `gcb` | `git checkout -b` | Cria e muda para nova branch |
| `gl` | `git log --oneline --graph` | Log em formato resumido e gráfico |
| `gd` | `git diff` | Mostra diferenças não commitadas |
| `gb` | `git branch` | Lista branches |
| `gsh` | `git stash` | Salva alterações temporariamente |

### Exemplos de Uso

```powershell
# Verificar status
gst

# Adicionar todos os arquivos e fazer commit
gaa
gcm "feat: adicionar novos aliases git"

# Enviar para o repositório
gp

# Criar nova branch
gcb feature/nova-funcionalidade

# Ver histórico
gl
```

## Sobre o Projeto

Para mais informações sobre o projeto principal, veja a documentação em `oral_question_generation/README.md`.