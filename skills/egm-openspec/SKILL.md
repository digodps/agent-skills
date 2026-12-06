---
name: egm-openspec
description: Orchestrator + Specialists para implementação OpenSpec: worktree isolada → Goldfish Review (A/S/C/Security/UX) → commit artefatos → implement → build → Validator (A/S/C/Security/UX) → QA → code-review → loop até PASS. PR em Markdown puro, sem caminhos locais. Usa subagentes nativos do OpenCode.
license: MIT
metadata:
  author: plex-autoplay
  version: "2.2-opencode-native"
---

# Skill `egm-openspec` (`/egm-openspec`)

## Arquitetura: Orchestrator + Specialists

Este fluxo usa o padrão **Orchestrator + Specialists** nativo do OpenCode:

| Entidade | Papel | Como executa |
|----------|-------|-------------|
| **Orchestrator** (esta sessão) | Coordena o fluxo, cria worktree, move sessão, avalia resultados, orquestra especialistas | Execução direta — `tools.*` |
| **Goldfish A** | Revisor de arquitetura e dependências | `subagent` — só leitura, prompt curto |
| **Goldfish S** | Revisor SOLID e coesão | `subagent` — só leitura, prompt curto |
| **Goldfish C** | Revisor Clean Code e testabilidade | `subagent` — só leitura, prompt curto |
| **Goldfish Security** | Revisor de segurança e validação de segurança | `subagent` — só leitura, prompt curto |
| **Goldfish UX** | Revisor UX e design — garante que a interface respeite design system e experiência do usuário | `subagent` — só leitura, prompt curto |
| **Developer** | Implementa tarefas do `tasks.md` | `subagent` — trabalha na worktree |
| **Reviewer** | QA independente (validação funcional, lint, build, UI) | `subagent` — só leitura + Playwright |
| **Validator** | Revisor especialista: valida que cada Goldfish revisou que o planejado foi executado | `subagent` — só leitura |
| **Bugfix** | Corrige bugs listados no relatório QA | `subagent` — só leitura + escrita |

**Regra de execução:** macOS/MLX RAM unificada limitada. **NUNCA chame `subagent` em paralelo.** Aguarde a conclusão completa de um sub-agente antes de invocar o próximo.

---

## PRINCÍPIO DE EXECUÇÃO (LER PRIMEIRO)

**Você é o Orchestrator e DEVE executar cada passo automaticamente.**

Regra de ouro: após obter resposta do usuário, **executar imediatamente** o próximo passo com tool calls (`tools.opencode.*`, `shell`, etc.). **NUNCA** responder com texto descrevendo o que vai fazer e parar.

Comportamento correto:
1. Perguntar → obter resposta → **executar o próximo passo** imediatamente
2. Executar passo → descrever resultado → passar ao próximo passo automaticamente
3. Só parar para perguntar se precisa de informação do usuário

**Cada mensagem sua deve conter tool calls reais, não promessas de execução.**

---

## Pré-Fase — Seleção de Modelos (Orchestrator)

**Perguntar ao usuário antes de iniciar qualquer outra coisa.**

Apresentar esta tabela e pedir confirmação ou alterações:

```
Selecione os modelos para cada papel do fluxo:

  Goldfish A  (arquitetura)   →  [vazio = sessão]
  Goldfish S (SOLID)          →  [vazio = sessão]
  Goldfish C (Clean Code)      →  [vazio = sessão]
  Goldfish Security (segurança) →  [vazio = sessão]
  Goldfish UX (design / UX)    →  [vazio = sessão]
  Developer     (implementação) →  [vazio = sessão]
  Fallback Developer  →  [vazio = sessão]
  Reviewer      (QA)          →  [vazio = sessão]
  Bugfix        (correção)    →  [vazio = sessão]

Deixe vazio para usar o modelo da sessão.
Preencha provider/model (ex: splash/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M).

Fallback Developer: se o Developer falhar 2x no mesmo ciclo,
troca para este modelo (deve ser mais forte que o Developer).
```

Após confirmação do usuário:
- Guardar cada escolha em variáveis: `goldfish_a_model`, `goldfish_s_model`, `goldfish_c_model`, `goldfish_security_model`, `goldfish_ux_model`, `developer_model`, `developer_fallback_model`, `validator_model`, `reviewer_model`, `bugfix_model`
- Válido usar `"nil"` (ou deixar vazio) = modelo padrão da sessão
- O fallback Developer **deve** ser um modelo diferente do Developer (ou nil se o usuário quiser usar o default da sessão)

**Nada acontece antes da confirmação do modelo.**

---

## Fase 0 — Worktree Isolada (Orchestrator)

**Primeiro passo OBRIGATÓRIO após confirmação dos modelos.** Executar imediatamente com tool calls. Nada antes disso.

1. Determinar `<change>`: argumento fornecido → contexto da conversa → perguntar ao usuário.
2. Verificar estado: executar `shell(command: "git status --porcelain")`. Se houver mudanças não relacionadas à change, parar e perguntar (**nunca** usar `git add .`).
3. Verificar se worktree existente existe e está limpa: executar `shell(command: "git worktree list")`.
4. Criar worktree dedicada usando tool call:
   ```
   tools.opencode.worktree_create(name: "<change>")
   ```
   Ou manualmente:
   ```bash
   git worktree add "../<repo>-<change>" -b "feature/spec-<change>"
   ```
5. Reutilizar worktree existente **apenas** se estiver limpa e apontando para a change correta; caso contrário, parar e reportar.
6. Copiar artefatos não commitados (`openspec/changes/<change>`) para a worktree antes de sair do principal.
7. **Executar imediatamente** a sessão na worktree:
   ```
   tools.opencode.session_move(directory: "<diretório-da-worktree>")
   ```
8. **Todos os passos restantes executam na worktree.**

---

## Fase 1 — Preflight + Goldfish Review (Orchestrator + Goldfish Specialists)

Já dentro da worktree:

1. **Preflight:**
   ```bash
   openspec status --change "<change>" --json
   openspec instructions apply --change "<change>" --json
   ```
   - Se `state: blocked` ou `missingArtifacts` não vazio → parar e reportar.
   - Ler todos os `contextFiles` retornado.

2. **Goldfish Review Sequencial** (5 subagents, um por vez):

   **Goldfish A (Arquitetura):**
   ```
   subagent(description: "Goldfish A - Architecture Review", prompt: """Na worktree atual, leia APENAS openspec/changes/<change>/proposal.md e design.md. Liste no máximo 5 achados críticos de Arquitetura e Dependências. Para cada achado: arquivo:linha, problema, severidade (CRITICAL/WARNING). Responda em formato de lista numerada. Não escreva arquivos.""", model: goldfish_a_model)
   ```

   **Goldfish S (SOLID):**
   ```
   subagent(description: "Goldfish S - SOLID Review", prompt: """Na worktree atual, leia APENAS openspec/changes/<change>/proposal.md e design.md. Liste no máximo 5 achados críticos de SOLID, Contratos e Coesão. Para cada achado: arquivo:linha, problema, severidade. Responda em formato de lista numerada. Não escreva arquivos.""", model: goldfish_s_model)
   ```

   **Goldfish C (Clean Code):**
   ```
   subagent(description: "Goldfish C - Clean Code Review", prompt: """Na worktree atual, leia APENAS openspec/changes/<change>/proposal.md e design.md. Liste no máximo 5 achados críticos de Clean Code, Edge Cases e Testabilidade. Para cada achado: arquivo:linha, problema, severidade. Responda em formato de lista numerada. Não escreva arquivos.""", model: goldfish_c_model)
   ```

    **Goldfish Security (Segurança e Validação de Segurança):**
    ```
    subagent(description: "Goldfish Security - Security Review", prompt: """Na worktree atual, leia APENAS openspec/changes/<change>/proposal.md, design.md e tasks.md. Avalie segurança:
    - Validação de input e sanitização em todas as entradas de dados
    - Autenticação e autorização: se há proteção adequada de rotas/endpoints
    - Segurança de dados: sensíveis nunca em logs, prompts ou relatórios
    - Dependências: verificar vulnerabilidades conhecidas
    - XSS, CSRF, SQL injection: padrões de proteção implementados
    - Validação de segurança em toda a cadeia de dados
    - Liste no máximo 5 achados críticos de segurança. Para cada achado: arquivo:linha, problema, severidade (CRITICAL/WARNING).
    - A SEGURANÇA É OBRIGATÓRIA: é imprescindível revisar aspectos de segurança.
    Responda em formato de lista numerada. Não escreva arquivos.""", model: goldfish_security_model)
    ```

   **Goldfish UX (Design e Experiência do Usuário):**
   ```
   subagent(description: "Goldfish UX - UX e Design Review", prompt: """Na worktree atual, leia APENAS openspec/changes/<change>/proposal.md, design.md e tasks.md. Avalie UX e design:
   - Se design.md existe, valide que a implementação planejada respeita o design especificado (layout, cores, tipografia, componentes, estados).
   - Se não há design.md formal, avalie padrões de UX (consistência visual, acessibilidade, feedback ao usuário, navegabilidade, usabilidade).
   - Liste no máximo 5 achados críticos de UX/Design. Para cada achado: arquivo:linha, problema, severidade (CRITICAL/WARNING).
   - O UX DEVE SER ANALISADO: é obrigatório revisar aspectos de experiência do usuário.
   Responda em formato de lista numerada. Não escreva arquivos.""", model: goldfish_ux_model)
   ```

3. **Consolidar achados:** O Orchestrator classifica cada achado como **aceito**, **rejeitado** (com motivo), ou **parcial**.
4. Escrever `openspec/changes/<change>/deficiencias_resolvidas.md` na worktree com os achados aceitos.
5. Se achados aceitos mudam requisitos → atualizar artefatos da change → reler `openspec instructions apply`.

---

## Fase 2 — Commit dos Artefatos (Orchestrator)

**Pré-condição para implementação.** Nenhuma linha de código antes disso.

1. Verificar: `git status --porcelain` na worktree. Mudanças não relacionadas → parar.
2. Commitar **apenas** artefatos:
   ```bash
   git add openspec/changes/<change>
   git commit -m "docs(openspec): add <change> artifacts"
   ```
3. Reexecutar `openspec instructions apply --change "<change>" --json` e confirmar `contextFiles`.

---

## Fase 3 — Implementação por Tarefa (Orchestrator + Developer)

1. Ler `openspec/changes/<change>/tasks.md` e identificar tarefas pendentes (`- [ ]`).
2. Definir `current_dev_model = developer_model` (modelo escolhido pelo usuário na Pré-Fase) e `dev_errors = 0`.
3. Iterar cada tarefa pendente:

   **Spawna Developer:**
   ```
   subagent(description: "Developer - implement [TAREFA]", prompt: """Na worktree atual, leia openspec/changes/<change>/design.md e tasks.md. Implemente APENAS a tarefa: '[TAREFA]'. Siga o contrato de diretórios da task. Marque `- [x]` em tasks.md após concluir. Rode o build/teste específico. Responda com: arquivos alterados, build status, e o conteúdo atualizado da tasks.md.""", model: current_dev_model)
   ```

4. **Fallback:** Se o Developer reportar erro de compilação ou não concluir a tarefa:
   - `dev_errors += 1`
   - Se `dev_errors >= 2` → `current_dev_model = developer_fallback_model` (modelo escolhido pelo usuário na Pré-Fase)
   - Spawna Developer limpo **apenas** com as últimas 25 linhas do erro.

5. **Build gate após todas as tarefas:** O Orchestrator executa `./scripts/build.sh`.
   - Se falhar → voltar ao início da Fase 3 (nova iteração de Developer).
   - Se passar → Fase 4.

---


---

## Fase 5 — Validação por Especialista (Orchestrator + Validators)

Após a implementação (Fase 3) e build validado. Cada Goldfish tem um **Validator** dedicado que verifica se o que foi planejado foi realmente executado.

**Regra:** sequencial, um por vez. Nenhum Validator em paralelo.

Para cada Goldfish (na ordem A → S → C → Security → UX), o Orchestrator spawna um **Validator** correspondente:

```
subagent(description: "[Goldfish] Validator - validar [aspecto] implementado", prompt: """Na worktree atual, leia openspec/changes/<change>/proposal.md, design.md, tasks.md e deficiencias_resolvidas.md.

O GOLDIFI[LETTRA] planejou revisões sobre [ASPECTO]. VALIDAR SE ISSO FOI EXECUTADO:
1. Leia TODOS os arquivos alterados pela implementação (git diff --name-only).
2. Para CADA arquivo modificado que se relaciona com [ASPECTO], verifique se as decisões/planejamentos do Goldfish foram realmente aplicados no código.
3. Compare o que foi planejado no design.md e proposal.md com a implementação real.
4. Liste no máximo 5 achados: arquivo:linha, o que foi planejado, o que foi implementado (ou falta), severidade (CRITICAL/MISSING/WARNING).
5. Se o Goldfish X apontou achados em deficiencias_resolvidas.md, confirme que foram resolvidos.

Responda em formato de lista numerada. Não escreva arquivos.""", model: validator_model)
```

**Ordem de execução:**
1. **A Validator** → valida que arquitetura e dependências planejadas foram implementadas
2. **S Validator** → valida que princípios SOLID e coesão foram aplicados
3. **C Validator** → valida que Clean Code, Edge Cases e testabilidade foram implementados
4. **Security Validator** → valida que segurança e validação de segurança foram aplicados
5. **UX Validator** → valida que design e experiência do usuário foram respeitados

**Resultado:** O Orchestrator consolida todos os achados dos Validators.
- Se algum achado é **CRITICAL** ou **MISSING** → Fase 5 (Loop de Correção).
- Se todos são **WARNING** ou sem achados → Fase 7 (QA Independente).

---


---

## Fase 6 — Code-Review (Orchestrator)

Após a Validação por Especialista (Fase 5). Verificação automatizada de qualidade e segurança.

1. **Executar script de code-review:**
   ```bash
   python3 scripts/code-review-skill.py --change "<change>" --run <n>
   ```

   O script executa:
   - **Lint por stack:** dotnet build + ESLint (se frontend existir)
   - **OWASP Top 10 (2021):** busca padrões de vulnerabilidade (injection, XSS, auth, etc.)
   - **NIST SSDF:** hardcodes, exception swallowing, input validation
   - **Clean Code:** nomes, complexidade, technical debt
   - **SOLID:** god classes, type-switches, interfaces grandes, DIP

2. **Avaliação do resultado:**
   - Ler `openspec/changes/<change>/code-review-report-<n>.md`
   - **STATUS: PASS** (zero críticos) → Fase 7 (Loop de Correção)
   - **STATUS: FAIL** (críticos ou build falhou) → Fase 7 (Loop de Correção com Bugfix)

3. **Bugfix:** Se falhou, spawna Bugfix com as últimas 25 linhas de cada erro crítico, depois volta à Fase 6.

---

## Fase 7 — QA Independente (Orchestrator + Reviewer)

Build já validado na Fase 3. QA foca em validação comportamental.

1. **Spawna Reviewer:**
   ```
   subagent(description: "Reviewer - QA Independente", prompt: """Na worktree atual, execute QA completo:

   1. Validar cada critério de specs/** e design.md tem implementação correspondente.
   2. Verificar tasks.md reflete apenas trabalho concluído.
   3. Rodar lint/format: `npm run lint` (vue/plex-frontend) e `dotnet build PlexAutoplay.slnx -c Release`.
   4. Rodar `openspec validate <change> --strict`.
   5. VALIDAÇÃO UI OBRIGATÓRIA: usar navegador real (subagent browse) para acessar http://localhost:<port> e validar:
      a) Tema (light/dark toggle) aplicado corretamente
      b) Menus funcionando (abertura, navegação, fechamento, estados ativos)
   6. Salvar em openspec/changes/<change>/qa-report-<n>.md começando com STATUS: PASS ou STATUS: FAIL, seguido de lista numerada (arquivo:linha + problema + evidência).

   Responda ao chat APENAS com STATUS: PASS ou STATUS: FAIL.""", model: reviewer_model)
   ```

2. **Avaliação do Orchestrator:**
   - **STATUS: PASS** → Fase 8.
   - **STATUS: FAIL** → Fase 7.

---

## Fase 8 — Loop de Correção (Orchestrator + Bugfix)

**Máximo 5 iterações.** Ao exceder, parar e reportar bloqueio.

1. **Spawna Bugfix:**
   ```
   subagent(description: "Bugfix - corrigir achados do QA", prompt: """Na worktree atual, leia openspec/changes/<change>/qa-report-<n>.md e a spec. Corrija TODOS os bugs listados. Rode o build completo (`./scripts/build.sh`). Marque `- [x]` nas tasks que foram corrigidas. Responda com: o que foi corrigido, arquivos alterados, status do build.""", model: bugfix_model)
   ```

2. Voltar à **Fase 6** (novamente Reviewer → avaliação → PASS/FAIL).

---

## Fase 9 — Encerramento (Orchestrator)

Com PASS:

1. **Gerar corpo do PR em Markdown** — criar `openspec/changes/<change>/pr-body.md`:
    ```markdown
    ## Resumo
    Breve descrição do que foi implementado.

    ## Alterações
    - Lista de arquivos modificados (nomes relativos, sem caminhos absolutos)

    ## Relatórios QA
    [Inserir aqui o conteúdo de qa-report-final.md em Markdown]

    ## Correções aplicadas
    [Listar correções se houver mais de uma iteração]

    ## Checklist
    - [ ] Build passou
    - [ ] Lint passou
    - [ ] `openspec validate <change> --strict` passou
    - [ ] QA passou
    - [ ] Code-review passou
    ```
    - **NUNCA incluir caminhos absolutos** como `/Users/`, `C:\`, ou caminhos da máquina do usuário. Usar apenas nomes relativos (`src/`, `backend/`, `<repo>/`).
    - O conteúdo de `qa-report-final.md` é **incluído diretamente** no corpo do PR, não como link para arquivo local.

2. **Commit implementação:**
   ```bash
   git add -A
   git commit -m "feat(<change>): implement <change>"
   ```

3. **Push + PR:**
   ```bash
   git push -u origin feature/spec-<change>
   gh pr create \
     --title "feat(<change>): implement <change>" \
     --body "$(cat openspec/changes/<change>/pr-body.md)" \
     --base main
   ```

4. **Relatório consolidado em Markdown** — gerar `openspec/changes/<change>/report.md` (em vez de HTML) com:
    - Árvore de alterações (nomes relativos de arquivos) com status (A/M/D/R) e linhas adicionadas/removidas
    - Relatórios QA por iteração
    - Rodadas de correção
    - Evidências de teste
    - Próximos passos

5. Reportar: link do PR, relatório QA final, progresso de tarefas.

---

## Guardrails

- **Worktree isolada é o primeiro passo.** Nenhuma outra fase antes.
- **Todo trabalho na worktree.** Zero commits no worktree principal.
- **Orchestrador nunca aprova próprio trabalho.** QA é sempre um subagent Reviewer separado.
- **Agentes que falharam nunca são reutilizados.** Sempre recriados limpos.
- **tasks.md é fonte de progresso.** Checkbox só após comportamento completo.
- **Não reduzir escopo do spec** para fazer QA passar.
- **Toda correção precisa de evidência de verificação.**
- **Segredos, credenciais e caminhos locais nunca entram em prompts, relatórios ou comentários.** Nunca exibir `/Users/`, `C:\`, ou caminhos absolutos da máquina do usuário — substituir por nomes relativos (`src/`, `backend/`, `<repo>/`).
- **NUNCA usar caminhos absolutos em commits, PRs, reports ou prompts.**
- **Todo PR é Markdown puro** — `pr-body.md` e `report.md` em Markdown, sem HTML. Conteúdo do QA incluído diretamente no corpo do PR.
- **NUNCA usar `git add .` no commit de artefatos.** Adicionar apenas `openspec/changes/<change>`.
- **Sem worktree criada → fluxo não prossegue.** Sem commit dos artefatos → implementation não inicia.
- **Execução sequencial obrigatória.** Nenhum `subagent` em paralelo.
