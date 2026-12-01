# Templates de Brief, QA e Devolução

Use estes formatos ao acionar o executor (`Gemini 4 Hydrogen`) e ao devolver pendências de QA.

---

## 1. Template de Brief Inicial (`round-1-brief.md`)

```markdown
# Demanda — Rodada 1

## Objetivo
<Descreva em 1–3 frases o que precisa ser implementado ou corrigido.>

## Escopo Autorizado (somente estes arquivos/pastas)
- `src/caminho/arquivo_a.ts`
- `tests/caminho/arquivo_a.test.ts`

## Restrições (NÃO fazer)
- NÃO alterar arquivos fora do escopo autorizado.
- NÃO executar `git commit`, `git push` ou alterar branches.
- NÃO desabilitar regras de lint ou pular testes para fazer passar.

## Critérios de Aceite
- **CA-1:** <Critério objetivo e verificável>
- **CA-2:** <Critério objetivo e verificável>
- **CA-3:** <Critério objetivo e verificável>

## Contexto Técnico / Padrões do Repositório
- <Convenções relevantes, referências de arquivos existentes para seguir o padrão>

## Formato Obrigatório da Resposta Final
Ao terminar, encerre exatamente com:
STATUS: DONE | DONE_WITH_CONCERNS | BLOCKED
FILES_CHANGED: <lista separada por vírgula>
SUMMARY: <resumo objetivo em até 5 linhas do que foi feito e qualquer risco>
```

---

## 2. Checklist de QA (Orquestrador — Opus 5.5)

Antes de aprovar qualquer rodada, valide:

- [ ] **Escopo:** apenas arquivos autorizados foram alterados (`diff --stat`).
- [ ] **Critérios de Aceite:** cada `CA-N` foi verificado diretamente no código/comportamento.
- [ ] **Testes / Build / Lint:** executados no worktree com resultado verde.
- [ ] **Qualidade & Segurança:** sem segredos hardcoded, sem código morto, sem tratamento de erro engolido, sem regressões evidentes.

---

## 3. Template de Devolução de QA (`round-N-brief.md`)

```markdown
# Devolução de QA — Rodada <N>

Você já implementou a versão anterior neste mesmo worktree.
**NÃO refaça o que já foi aprovado.** Corrija estritamente os itens reprovados abaixo.

## Já Aprovado (preservar)
- **CA-1:** OK
- **CA-3:** OK

## Itens Reprovados (corrigir obrigatoriamente)

### 1. CA-2 — <Título curto da falha>
- **Arquivo / Linha:** `src/caminho/arquivo_a.ts:42`
- **Observado:** <O que o código/teste fez ou erro retornado>
- **Esperado:** <O que precisa acontecer para atender o CA-2>

### 2. Falha de Teste / Lint
- **Comando:** `npm test -- arquivo_a.test.ts`
- **Erro:**
  ```text
  <Trecho curto e relevante do erro>
  ```
- **Correção esperada:** <Ação objetiva>

## Regras
- Mantenha todas as alterações dentro do escopo autorizado.
- NÃO faça `git commit` ou `git push`.

## Formato Obrigatório da Resposta Final
STATUS: DONE | DONE_WITH_CONCERNS | BLOCKED
FILES_CHANGED: <lista separada por vírgula>
SUMMARY: <resumo objetivo das correções aplicadas nesta rodada>
```
