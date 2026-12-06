---
description: Orchestrator + Specialists com seleção de modelos por papel (pergunta ao usuário). worktree isolada → Goldfish Review (A/S/C/Security/UX) → commit artefatos → implement → build → Validator (A/S/C/Security/UX) → Code-Review → QA → loop até PASS
---

Execute agora o fluxo completo da skill `egm-openspec`.

**Antes de qualquer outra coisa:**

1. **Carregue a skill** com o tool `skill`, usando o id exato `egm-openspec`, antes de qualquer outra ação.
2. **Preencha o nome da spec:** se "$ARGUMENTS" contiver um nome, use-o como spec-alvo. Se vazio, infira do contexto. Se ambíguo, pergunte.
3. **Pergunte ao usuário os modelos** para cada papel (segundo a Pré-Fase da skill):
   - Goldfish A (arquitetura)
   - Goldfish S (SOLID)
   - Goldfish C (Clean Code)
   - Goldfish Security (segurança)
   - Goldfish UX (design / UX)
   - Validator (revisão por especialista)
   - Developer (implementação)
   - Fallback Developer
   - Reviewer (QA)
   - Bugfix (correção)
   - Mostre `{modelo_default}` (o modelo ativo na sessão) como sugerido
   - Permita deixar vazio = usa modelo da sessão
4. **Siga todas as fases na ordem, sem pular nenhuma:**
   - **Pré-Fase — Seleção de Modelos:** pedir confirmação ao usuário.
   - **Fase 0 — Worktree isolada (Orchestrator):** criar worktree, mover sessão.
   - **Fase 1 — Preflight + Goldfish Review (Orchestrator + Goldfish):** A → S → C → Security → UX sequencial.
   - **Fase 2 — Commit artefatos (Orchestrator).**
   - **Fase 3 — Implementação por tarefa (Orchestrator + Developer):** com fallback automático.
   - **Fase 5 — Validação por especialista (Orchestrator + Validator):** cada Goldfish valida o que foi planejado.
   - **Fase 6 — QA independente (Orchestrator + Reviewer).**
   - **Fase 7 — Loop de correção (Orchestrator + Bugfix):** máx. 5 iterações.
   - **Fase 8 — Encerramento (Orchestrator):** commit, push, PR, relatório HTML.
