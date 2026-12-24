# {{PROJECT_TITLE}} – Kanban board

Work for **{{ORG}}/{{REPO}}** flows from left to right. Pull work only when
there is capacity – finish before you start something new.

| Column | Meaning |
|---|---|
| Backlog | Captured, not yet refined |
| Ready | Refined and meets the Definition of Ready – can be pulled |
| In progress | Being worked on (keep the number of items per person small) |
| In review | Pull request open and in review |
| Done | Merged and meets the Definition of Done |

Use **Priority** (P0–P3) to order the Ready column and **Size** (XS–XL) to
spot items that are too large – split everything bigger than L.

## Definition of Ready

- Problem, acceptance criteria and priority are clear
- Size is estimated, dependencies and security/data protection impact are known

## Definition of Done

- Code reviewed and merged via pull request, all required checks green
- Tests and documentation updated, `CHANGELOG.md` entry added
- No open security findings introduced

Closed issues and merged pull requests move to **Done** automatically.
