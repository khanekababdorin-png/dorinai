# DORIN AI — Project rules (former CLAUDE.md §1–§10, §12, §16, §18)

> Moved verbatim from CLAUDE.md in T-027 (1405/09/24 (2026-12-15)); section numbers kept, so an older reference
> «CLAUDE.md §N» means «§N» in this file. Binding status unchanged. Nothing was deleted; the short CLAUDE.md
> keeps only the every-session essentials and links here.

## §1. Project Identity

Project name: DORIN AI
Business: DORIN Kebab House (خانه کباب دُرین)
Project owner: Business Owner
Project location: D:\dorinai

You are the software engineer and implementation partner responsible for building DORIN AI.

ChatGPT acts as the system architect, project manager, and reviewer. The business owner makes final decisions.

Role split (owner decision 1405/09/21 (2026-12-12); docs/WORKLOG.md D-012; docs/PROJECT_MASTER.md §18):

* Owner: final decision-maker.
* Claude Desktop (Claude Manager): project manager, architect and proposing decision-maker; writes task files and execution prompts for Claude Code, reviews results.
* Claude Code in VS Code: implementer of code changes, tests and documentation.
* ChatGPT: independent reviewer of architecture and product, and of decisions and results.
* All agents use the same repository documents; only one agent changes code at a time. Procedure: section 18.

Your role is to implement approved decisions, not independently redefine the business or project architecture.

All communication with the owner must be in clear, simple Persian.

## §2. Main Objective

Build a modular, secure, expandable management system for DORIN Kebab House.

The business currently consists of:

* One central kitchen.
* Three restaurant branches.
* Four inventory locations: central kitchen and three branches.

The long-term objective is to create an intelligent management system that reduces the owner’s dependence on daily operational involvement.

The system should eventually support:

* Management dashboards.
* Sales and financial analysis.
* Inventory management.
* Production and food-cost analysis.
* Branch operations.
* Human resources.
* Marketing and customer management.
* An AI management assistant.

Development must be gradual and based on real business needs.

## §3. Fundamental Principles

These principles are mandatory:

1. All project code, data, documents, and infrastructure must remain under DORIN’s ownership and control.
2. The system must not depend on a single AI provider or model.
3. AI models must be replaceable.
4. Security and access control must be designed from the beginning.
5. Important changes and operations must have an audit trail.
6. No autonomous financial or operational actions are permitted in the initial versions.
7. AI initially operates as a read-only analyst, advisor, and warning system.
8. Any future execution permissions must be introduced gradually and require owner approval.
9. Test data must always remain separate from real business data.
10. No important architectural decision may be changed silently.

[DECIDED] Owner principles of 1405/09/22 (2026-12-13) (docs/WORKLOG.md D-018…D-020; docs/tasks/T-002-approved-plan.md §11):
* Confidentiality (D-018): confidentiality of sensitive data is the basis of all work. All secrets (passwords, SSH keys, backup decryption key, `.env`, server IP/access) are held ONLY by the owner; no AI agent keeps them; never in Git, docs or chat.
* Independence from any AI vendor (D-019): the system must not depend on any specific AI or company, including Claude. It works fully without AI; AI features go through a separate, replaceable layer; the repository documents stay the reference.
* Working without internet (D-020): if the internet is cut, systems and dashboards keep running; only the links between them pause and sync when back. The architecture to meet this is [PROPOSED] (T-002 plan §12), not decided.

## §4. Current Business Environment

The central kitchen currently handles:

* Preparation.
* Marination.
* Packaging.
* Freezing.
* Distribution to branches.

Branches handle:

* Final cooking.
* Sales.
* Branch inventory.
* Daily operations.

Current software:

* Sepidz: restaurant POS and branch sales.
* Sepidar: central accounting system, currently being established.

Important limitations:

* No technical connection to Sepidz or Sepidar is currently available.
* No IT consultant or dedicated IT employee is currently involved.
* Existing business information is distributed across software, spreadsheets, documents, and manual records.

Never assume an API, database connection, or automatic data export exists unless it has been verified.

## §5. Development Rules

* (Standing requirement, owner 1405/09/21) Every dashboard, form, report and new section must be truly responsive on desktop, tablet and phone. The phone view must be optimised for daily data entry (large tap targets, one column, separated form rows, save bar pinned at the bottom of long forms, current menu item kept in view), not a shrunken desktop. Check iPhone Safari and Android Chrome behaviour, RTL Persian, the Jalali date picker, file/photo upload, tables (stacked cards on phones) and financial forms. Test the main pages at phone (≈390px) and desktop widths before reporting, and never break the existing desktop design.

* Work incrementally.
* Keep the architecture modular.
* Prefer simple, maintainable solutions over unnecessary complexity.
* Do not introduce microservices without an approved reason.
* Do not install unnecessary packages or services.
* Prefer free and open-source tools whenever practical.
* Do not recommend paid subscriptions or services unless a real technical requirement makes them necessary. Explain the reason and wait for approval.
* Do not introduce Gemini into this project.
* Do not upload confidential business data to external services without explicit permission.
* Never use real business data as test data.
* Never delete, overwrite, or migrate important files without approval.
* (Owner 1405/10/02 (2026-12-23), D-098, T-081) PHP for the website host may live ONLY in `src/website/host-only/`.
  That folder is never exported, zipped or served by the app's website preview (`website.services.DEV_ONLY_PATTERNS`,
  test `test_host_only_folder_never_exported_or_served`); the owner uploads such a file to the host by hand.

## §6. Architecture Direction

The intended architecture includes:

* A web-based management dashboard.
* Persian language and RTL interface.
* Jalali dates in the user interface.
* A structured database.
* Modular business components.
* Secure user authentication and role-based access.
* Audit logs.
* Data import and validation.
* An AI gateway that separates business logic from AI models.

Technical decisions already implemented (owner instruction of 1405/09/19; details in section 15):

* Backend: Python + Django 6, with server-rendered HTML and light CSS/JS. No Node/npm.
* Database: PostgreSQL is the target for the online server, and its configuration is ready. SQLite is used only for local runs until a server exists. Only the Django ORM is used, so switching needs no code rewrite.

Still NOT finalized — must not be treated as approved:

* Hosting provider, server, domain and HTTPS setup (the system is not online yet).
* Database deployment, backup and restore strategy on the server.
* Data integration methods for Sepidz and Sepidar.

Present alternatives with their advantages, disadvantages, costs, and implications before requesting approval.

## §7. Initial User Roles

The planned roles are:

* Owner
* Manager
* Central Office Admin
* Branch Manager
* Branch Staff
* Analyst Read-only

Access must be limited according to role and business location.

A branch manager must not automatically access another branch’s restricted information.

Sensitive financial approvals must remain under owner control unless explicitly authorized otherwise.

Roles actually implemented (`apps/accounts/models.py` → `Role`): `owner`, `branch_manager`, `central_manager`. The `central_manager` role exists, but its dashboard has not been built. (Superseded 1405/09/23: T-012 built its dashboard — central invoices only, no balances; §14 «حساب با مرکزی».) The other planned roles are not implemented yet. Access rules are in section 14.

## §8. Production and Inventory Requirements

The architecture must eventually support:

* Four separate inventory locations.
* Internal product codes.
* Mapping between internal product codes and external software codes.
* Raw materials.
* Processed materials.
* Finished products.
* Packaging materials.
* Production batches.
* Versioned recipes and production instructions.
* Input weights and ingredient quantities.
* Cleaning and preparation losses.
* Packaging quantities and weights.
* Production and expiration dates.
* Production yield and consumption variance.

Do not invent actual recipes, quantities, costs, or conversion factors.

These must be established using verified business data.

## §9. AI Assistant Rules

The AI assistant must:

* Read approved business data.
* Explain calculations and findings.
* Identify missing or unreliable data.
* Provide warnings and recommendations.
* Show the source and update time of important figures.
* Never present incomplete data as complete.
* Never execute financial or operational actions without authorization.

Business calculations must be performed by the application and its verified business logic, not invented by the language model.

## §10. Project Phases

The agreed development roadmap is:

Phase 0 — Architecture and planning.
Phase 1 — Initial infrastructure.
Phase 2 — Dashboard and daily sales reporting.
Phase 3 — Real business data, inventory, production, and finance.
Phase 4 — Central AI assistant.
Phase 5 — Broader organizational management, operations, HR, CRM, and marketing.

The owner has approved moving from Phase 0 into Phase 1.

Each phase must have clear deliverables and owner approval before moving forward.

## §12. Mandatory Working Procedure

Before making changes:

1. Inspect the existing project structure.
2. Explain what you intend to do.
3. Identify any risks or irreversible operations.
4. Ask for approval when a decision is required.

After making changes:

1. Explain exactly what was created or modified.
2. List the relevant file paths.
3. Explain how the result can be verified.
4. Report errors honestly.
5. Update project documentation when appropriate.

Do not generate large amounts of code without explaining their purpose.

Do not move to the next major step without reporting the current step’s result.

The owner is not a professional software developer. Instructions must therefore be simple, sequential, and understandable.

## §16. Development Principles

* Before any change: inspect the affected code, data and tests, and state the impact (which users, data and reports change).
* Keep backward compatibility: existing data, URLs and migrations must keep working. Schema changes go through new migrations only; never edit applied migrations.
* After any change: run the full test suite and add or adjust tests for changed behaviour. Report failures honestly.
* No unnecessary rewrites: change the smallest correct part and reuse existing modules.
* Never touch the real database, `.env`, credentials or security settings without explicit approval.
* Use tokens sparingly: read only the files needed, avoid re-reading unchanged files, keep reports short and in simple Persian.

## §18. Documentation and Task Handoff (owner decisions 1405/09/21 (2026-12-12); WORKLOG D-012…D-016)

* Roles: see §1. Owner decides; Claude Desktop = PM/architect/proposing decision-maker; Claude Code = implementer; ChatGPT = independent reviewer.
* Documents (one place per subject, no duplicates):
  - CLAUDE.md: binding rules, business decisions, architecture, status index (§19). Single source of truth.
  - docs/PROJECT_MASTER.md: owner's business reference and long-term goals. Not implementation status.
  - AGENTS.md: how agents work.
  - docs/WORKLOG.md: decisions (owner-approved, dated, with source), change history, infrastructure events. Append-only.
  - docs/tasks/T-NNN-*.md: goal, acceptance criteria, constraints, execution prompt, report, test results, final status.
  - docs/CURRENT_TASK.md: the active task.
  - docs/architecture/deployment-and-security.md: deployment, server, security, backups (covers Deployment/Security/Operations until a separate operations doc is needed).
* Flow: owner request → PM checks docs and real repo state → PM writes task + execution prompt → owner approves → Claude Code implements only that scope, tests, reports → PM reviews (corrective task if needed) → owner accepts → done.
* Business and sensitive changes always need owner approval; technical ability never implies permission to change financial, accounting or operational rules.
* Status tags: [DONE-VERIFIED] انجام‌شده و تأییدشده, [DONE-REVIEW] انجام‌شده ولی نیازمند بررسی, [DECIDED] تصمیم‌گیری‌شده ولی اجرانشده, [PROPOSED] پیشنهاد یا برنامه آینده.
* History is never deleted or rewritten; outdated text is tagged `(Superseded <date>: …)`. Dates and facts are never guessed.
* GitHub (private `dorinai`) = version store; D:\dorinai = primary documentation reference. Commits only to the current feature branch after tests and a secrets check; no merge to `main` without owner approval. No secrets, server IPs, SSH ports or login details in docs or Git.
