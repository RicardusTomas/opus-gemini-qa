---
name: opus-gemini-qa
description: Orquestra demandas de engenharia usando Claude Opus 5.5 como Orquestrador e QA (com loop de devolução do que não atender) e Gemini 4 Hydrogen como Executor isolado em Git worktree via gemini CLI ou agy CLI. Use quando o usuário pedir para delegar implementação ao Gemini, rodar fluxo Orquestrador + Executor + QA, ou invocar /opus-gemini-qa.
argument-hint: "<demanda> | doctor | status | cleanup"
---

# Opus 5.5 (Orquestrador & QA) + Gemini 4 Hydrogen (Executor)

Esta skill padroniza o fluxo de trabalho da equipe dividindo responsabilidades entre duas contas/modelos de IA:

- **Orquestrador & QA (Você — Lead / Claude Opus 5.5):** entende o contexto, define critérios de aceite objetivos, quebra a demanda, gera o brief técnico, revisa o diff e os testes ao final, **devolve ao executor tudo o que não atender** e só integra no checkout principal após aprovação total.
- **Executor (Worker — Gemini 4 Hydrogen via `gemini` ou `agy` CLI):** implementa as alterações de código em um **Git worktree isolado** com aprovação automática de edições (`auto_edit` / `accept-edits`), sem tocar diretamente na branch principal.

## Configuração padrão (sobrescrevível por env ou flags)

| Variável de ambiente | Padrão | Descrição |
| --- | --- | --- |
| `OPUS_GEMINI_CLI` | `auto` | `agy`, `gemini`, ou `auto` (prefere `agy`, fallback `gemini`) |
| `OPUS_GEMINI_MODEL` | `gemini-4-hydrogen` | Modelo do executor (ex.: `gemini-4-hydrogen`, `gemini-2.5-pro`, `gemini-3.5-flash`) |
| `OPUS_GEMINI_APPROVAL_MODE` | `auto_edit` | Modo do `gemini` CLI: `auto_edit` (padrão seguro), `plan` ou `yolo` |
| `OPUS_GEMINI_MAX_ROUNDS` | `3` | Máximo de rodadas de execução + devolução de QA antes de escalar ao humano |

> **Nota sobre o modelo:** se a conta do desenvolvedor ainda não tiver `gemini-4-hydrogen` liberado no CLI escolhido, o comando `doctor` avisa imediatamente e lista os modelos disponíveis para que o dev escolha um fallback ou habilite recursos de preview.

---

## Passo 0: Preflight (`doctor`)

Antes da primeira execução em uma sessão (ou quando o usuário pedir `doctor`), rode:

```bash
python "<pasta-da-skill>/scripts/run_executor.py" doctor
```

Confirme:
1. Repositório Git válido (necessário para worktree isolado; se não for Git, informe o usuário e pergunte se deseja rodar com `--no-worktree`).
2. Presença do CLI executor (`gemini` e/ou `agy`) e disponibilidade do modelo configurado.
3. Se houver erro de autenticação ou modelo indisponível, pare e oriente o usuário antes de gastar tokens.

---

## Passo 1: Planejamento e Contrato de Aceite (Orquestrador — Opus 5.5)

Antes de chamar o executor, faça você mesmo o levantamento mínimo necessário no repositório e produza:

1. **Objetivo claro** (1–2 frases).
2. **Arquivos permitidos / escopo** (lista exata de arquivos ou pastas que o executor pode criar/modificar).
3. **Arquivos proibidos** (ex.: arquivos de configuração sensíveis, migrações fora de escopo, `.env`).
4. **Critérios de Aceite numerados (`CA-1`, `CA-2`, ...)** — objetivos, testáveis e sem ambiguidade.
5. **Comandos de verificação** que você (QA) vai rodar após a execução (ex.: `pytest`, `npm test`, `npm run lint`, `tsc --noEmit`).

Salve o brief em um arquivo temporário dentro da pasta da rodada (usando o template em [references/qa-checklist.md](references/qa-checklist.md)).

---

## Passo 2: Execução Isolada (Executor — Gemini 4 Hydrogen)

1. Crie a sessão/worktree isolado (uma vez por demanda):
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" init --task "<slug-curto>"
   ```
   O comando retorna JSON com `runId`, `runDir` e `worktreePath`.

2. Escreva o arquivo de brief em `<runDir>/round-1-brief.md` e dispare o executor:
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" run \
     --run-id "<runId>" \
     --round 1 \
     --brief "<runDir>/round-1-brief.md"
   ```
   *(Flags opcionais: `--cli gemini|agy`, `--model <modelo>`, `--approval-mode auto_edit|yolo|plan`, `--timeout 600`.)*

3. O script executa o Gemini dentro do `worktreePath`, captura `stdout`, `stderr`, gera `diff.patch` e `status.json`, e retorna um resumo estruturado.

---

## Passo 3: QA Rigoroso (Orquestrador — Opus 5.5)

**Nunca confie apenas no texto de resumo do executor.** Sempre valide com evidências reais no worktree:

1. Inspecione o diff gerado:
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" diff --run-id "<runId>"
   ```
   Verifique:
   - O executor alterou **apenas** arquivos dentro do escopo autorizado?
   - Há regressões, código morto, segredos expostos, ou atalhos que burlam testes?
2. Execute os **comandos de verificação** (testes, lint, build/typecheck) apontando para `<worktreePath>`.
3. Avalie cada critério (`CA-1`, `CA-2`, ...) marcando **PASS** ou **FAIL** com evidência concreta.

---

## Passo 4: Decisão — Aprovar ou Devolver ao Executor

### Caso A — APROVADO (todos os critérios PASS e verificações verdes)
1. Aplique as mudanças aprovadas do worktree no checkout principal:
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" apply --run-id "<runId>"
   ```
2. Rode uma validação rápida final no checkout principal (se aplicável).
3. Limpe o worktree temporário:
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" cleanup --run-id "<runId>"
   ```
4. Entregue ao usuário o resumo final: critérios atendidos, arquivos alterados, testes executados e quantas rodadas foram necessárias.

### Caso B — REPROVADO (1 ou mais critérios FAIL ou testes/lint falhando)
1. **Não** corrija silenciosamente se o trabalho for do executor — **devolva a demanda** ao Gemini no **mesmo worktree** (ele já tem o código da rodada anterior lá).
2. Escreva `<runDir>/round-<N+1>-brief.md` usando o **Template de Devolução de QA** em [references/qa-checklist.md](references/qa-checklist.md), listando de forma cirúrgica:
   - Quais critérios falharam (`CA-X`);
   - Arquivo e linha exatos;
   - Erro/comportamento observado (saída real de teste/lint ou trecho do diff);
   - Comportamento esperado e o que **não** deve ser alterado (preservar o que já passou no QA).
3. Dispare a próxima rodada:
   ```bash
   python "<pasta-da-skill>/scripts/run_executor.py" run \
     --run-id "<runId>" \
     --round <N+1> \
     --brief "<runDir>/round-<N+1>-brief.md"
   ```
4. Volte ao **Passo 3 (QA)**.

### Limite de rodadas (`OPUS_GEMINI_MAX_ROUNDS`, padrão 3)
Se após a última rodada ainda houver falhas:
- **Pare o loop** (não entre em loop infinito).
- **Mantenha o worktree preservado** para inspeção.
- Informe ao usuário exatamente o que já passou, o que continuou falhando, o caminho do `worktreePath` e pergunte se deseja: (1) fazer mais uma rodada com ajuste de especificação, (2) você (Opus) finalizar o ajuste pontual, ou (3) descartar o worktree (`cleanup`).

---

## Regras de Ouro

- **Nunca** faça `git commit`, `git push`, `git tag` ou abra PR automaticamente — nem o Orquestrador nem o Executor — salvo se o usuário pedir explicitamente.
- **Nunca** coloque senhas, tokens ou chaves de API nos arquivos de brief ou logs.
- Mantenha os briefs curtos e apontando para caminhos de arquivos reais em vez de colar arquivos inteiros no prompt.
