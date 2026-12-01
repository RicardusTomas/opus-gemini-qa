# Opus 5.5 (Orquestrador & QA) + Gemini 4 Hydrogen (Executor)

Skill e Plugin compatíveis com **Claude Code** e **Antigravity** para trabalhar com **duas contas/modelos de IA** em um fluxo estruturado de engenharia:

1. **Orquestrador (Claude Opus 5.5):** entende a demanda, define o escopo de arquivos e critérios de aceite (`CA-1`, `CA-2`, ...).
2. **Executor (Gemini 4 Hydrogen via `gemini` ou `agy` CLI):** implementa as alterações em um **Git worktree isolado** (`auto_edit`), sem tocar diretamente na branch principal.
3. **QA & Devolução (Claude Opus 5.5):** inspeciona o `git diff`, executa testes/lint/build e valida cada critério de aceite.
   - **Aprovado:** aplica o diff no checkout principal e limpa o worktree temporário.
   - **Reprovado:** devolve a demanda ao Gemini no mesmo worktree apontando exatamente o que não atendeu (até 3 rodadas por padrão).

---

## Pré-requisitos

1. **Python 3.9+** e **Git** no `PATH`.
2. **Orquestrador:** Claude Code (`claude`) ou Antigravity.
3. **Executor:**
   - **Antigravity CLI (`agy`) *(recomendado)*:** instalado e autenticado (onde fica disponível o `gemini-4-hydrogen` para contas Google); **e/ou**
   - **Gemini CLI (`gemini`):** `npm install -g @google/gemini-cli` usando `GEMINI_API_KEY` ou conta corporativa suportada.

---

## Instalação rápida

```bash
git clone https://github.com/RicardusTomas/opus-gemini-qa.git
cd opus-gemini-qa
```

### Windows (PowerShell)
```powershell
.\install.ps1
```

### macOS / Linux
```bash
chmod +x install.sh && ./install.sh
```

O instalador instala automaticamente:
- A **skill** para **Claude Code** em `~/.claude/skills/opus-gemini-qa`;
- O **plugin** para **Antigravity** em `~/.gemini/config/plugins/opus-gemini-qa`.

> Também é possível carregar diretamente no Claude Code sem instalar globalmente:
> `claude --plugin-dir ./opus-gemini-qa`

---

## Como usar

1. Abra o **Claude Code** (com **Opus 5.5** selecionado) no repositório do projeto.
2. Valide o ambiente na primeira vez:
   ```text
   /opus-gemini-qa doctor
   ```
3. Envie uma demanda:
   ```text
   /opus-gemini-qa implementar validação de CPF no endpoint /clientes com testes unitários
   ```

---

## Configuração opcional (variáveis de ambiente)

| Variável | Padrão | Opções |
| --- | --- | --- |
| `OPUS_GEMINI_CLI` | `auto` | `auto`, `gemini`, `agy` |
| `OPUS_GEMINI_MODEL` | `gemini-4-hydrogen` | Qualquer modelo listado em `gemini --list-models` ou `agy` |
| `OPUS_GEMINI_APPROVAL_MODE` | `auto_edit` | `auto_edit`, `plan`, `yolo` |
| `OPUS_GEMINI_MAX_ROUNDS` | `3` | Número máximo de rodadas de execução + QA |

Exemplo no PowerShell para trocar o modelo do executor:
```powershell
$env:OPUS_GEMINI_MODEL = "gemini-2.5-pro"
```
