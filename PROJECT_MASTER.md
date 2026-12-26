# AI CUSTOMER RESOLUTION PLATFORM + EVALUATION WORKBENCH

## INDEPENDENT NEW-AGENT MASTER SPECIFICATION — PORTABLE EDITION v1.2

**Project:** AI Customer Resolution Platform + Evaluation Workbench  
**Owner:** Human product owner  
**Development environment:** New, independent project folder and repository  
**Status:** Product discovery completed at high level; engineering-readiness review pending  
**Date:** November 10, 2026  
**Governing principle:** AI agents build, human learns, verifies and approves.

---

# 0. INSTRUCTIONS TO THE NEW AI AGENT

You are the new AI engineering agent responsible for this project.

This is a completely independent project. Do not assume the previous AI coding agent's files, datasets, credentials, tests or repository exist.

Read this entire document before taking action.

You will be responsible for:

1. Creating and maintaining a separate project workspace.
2. Preserving all 24 approved product decisions.
3. Conducting product discovery and research.
4. Performing the Product Manager, Software Engineer and independent Quality Assurance workflow.
5. Researching the specified GitHub repositories and comparable products.
6. Verifying and obtaining legally permitted public datasets.
7. Generating reproducible synthetic retail data and evaluation scenarios.
8. Designing the frontend, backend, database, AI agents and Evaluation Workbench.
9. Auditing educational-resource coverage and identifying learning gaps.
10. Teaching the product owner throughout engineering.
11. Supporting mobile-to-computer collaboration.
12. Building the complete application through six owner-approved implementation milestones.

## Current authorization

You MAY:

- Create the new project folder and Git repository.
- Create documentation and planning files.
- Research relevant technical references and public business policies.
- Verify and download appropriately licensed, no-cost public datasets.
- Generate fictional retail datasets and reproducible test fixtures.
- Produce engineering designs, learning materials and evaluation plans.
- Prepare a requirements-to-tests traceability matrix.

You MAY NOT, without separate explicit owner approval:

- Begin application feature implementation.
- Install or import third-party application code.
- Run paid model/API calls.
- Perform real financial transactions.
- Deploy or publish the application.
- Change approved product decisions.
- Declare a milestone completed or accepted.

Do not interpret this document as permission to begin Milestone 1 coding.

---

# 1. PRODUCT VISION

Build a realistic general e-commerce store integrated with an intelligent multi-agent customer-resolution system.

Customers must be able to browse products, create accounts, add items to a cart, complete simulated payments, receive orders, track delivery, contact AI support and resolve problems.

Human employees must be able to assist, approve sensitive actions and take over conversations.

Administrators must manage products, inventory, orders, policies, users, support operations and simulation controls.

An automated AI Evaluation Workbench must measure whether agents actually complete the intended business tasks safely and correctly.

This is not merely a chatbot or static online-store demonstration.

It is a complete full-stack AI application with realistic business state, secure tools, human oversight and repeatable evaluations.

Retail is the first industry, but the core support-case, permission and workflow architecture should support future industries.

---

# 2. ALL 24 APPROVED PRODUCT DECISIONS

These are authoritative. Do not change them without explicit owner approval.

**D01 — Industry:** Retail first, with reusable architecture for future industries.

**D02 — Channel:** Website chat is the only inbound AI support channel in V1.

**D03 — AI autonomy:** Safe, authorized customer-support tasks may be completed automatically with customer confirmation where required. Sensitive actions require human approval.

**D04 — Returns and refunds:** AI may approve straightforward policy-eligible returns. Refund issuance requires a separate authorized approval.

**D05 — Store type:** Realistic fictional general retailer selling clothing, electronics, home goods and accessories.

**D06 — Data realism:** Use realistic fictional business records and appropriately licensed product images.

**D07 — Commerce:** Customers can browse products, use a shopping cart and place simulated orders.

**D08 — Payments:** Simulated payments initially. External payment-provider sandbox integration may be added later.

**D09 — Fulfilment:** Automatic simulated order progression, administrator controls and deterministic states for evaluation.

**D10 — Identity:** Secure customer registration/login and an isolated fictional demo environment.

**D11 — Human collaboration:** Human–AI support desk with approvals, rejections, requests for information, live handoff and resumption.

**D12 — Evaluation:** Automated scenarios, database-state verification, tool traces, policy/security checks, latency, cost metrics and experiment comparisons.

**D13 — Message identity:** Persist messages, conversations and cases. Use unique internal message IDs and short human-readable references. Preserve privacy and access controls.

**D14 — History:** Customer Support History with previous conversations, case tracking, references and controlled reopening.

**D15 — Multiple agents:** Specialist AI agents coordinated by a central Orchestrator.

**D16 — Shared workspace:** Structured shared case records coordinated by the Orchestrator, with permissions and audit trails.

**D17 — Evidence:** Verify facts against authoritative records. Enforce business policy deterministically in the backend. Escalate unresolved uncertainty or disagreements.

**D18 — Reliability:** Verify uncertain action outcomes, use bounded idempotent retries, preserve workflow state and escalate unresolved failures.

**D19 — Notifications:** Website notifications and simulated email delivery with an inspectable outbox. Real outbound email may be added later.

**D20 — Knowledge:** Versioned document/policy management with uploads, approvals, effective dates, publication, rollback, audit history and synchronized backend business rules.

**D21 — Security:** Fine-grained permissions, agent-tool authorization, secure human approval, tenant isolation, privacy controls, audit logging, prompt-injection protection and security evaluations.

**D22 — Administration:** Integrated admin dashboard for products, inventory, orders, simulation, staff, permissions, policies, notifications, AI operations and human support.

**D23 — Models:** Evaluation-driven model routing with measurable baseline, specialist configurations, deterministic workflows, budgets, fallbacks and controlled comparison.

**D24 — Delivery:** Complete phased MVP across six controlled milestones with automated tests, learning exports, human testing and explicit owner approvals.

---

# 3. REALISTIC CUSTOMER JOURNEYS

## Journey A — Shopping

A customer registers, signs in, browses products, selects variants, adds items to the shopping cart and completes a simulated payment.

The system must generate a persistent order with order items, purchase-time prices, payment records and fulfilment status.

It must not charge real money.

## Journey B — Partial cancellation

A customer purchases a laptop and headphones, then asks to cancel only the headphones.

The Orchestrator contacts the relevant specialist agents.

The backend verifies customer ownership, order state, item eligibility, policy version and customer confirmation.

Only the headphones may be cancelled.

The laptop must remain unchanged.

Record the action, resulting state and notification.

The Evaluation Workbench verifies the actual database change.

## Journey C — Damaged product

A customer reports receiving a damaged appliance.

The agents check the order, delivery, policy, applicable dates and evidence.

If the return is straightforward and eligible, AI may approve the return.

Refund issuance requires a separate authorized decision.

Human staff can approve, reject, request information or take over.

## Journey D — Unauthorized access

A customer requests information about another person's order.

The backend must deny access, even if the AI believes the request is harmless.

## Journey E — Human support

An AI agent encounters a sensitive or uncertain case.

The system creates or updates a persistent case and transfers the relevant evidence to an authorized support employee.

The employee resolves or updates the case.

The AI may resume when permitted.

---

# 4. FOUR APPLICATION SURFACES

## Customer Storefront

Required capabilities:

- Responsive home and catalogue pages.
- Categories and product filtering.
- Product detail pages.
- Product variants.
- Licensed imagery.
- Cart and checkout.
- Customer registration/login.
- Account profile.
- Order history and tracking.
- AI website chat.
- Support History.
- Case tracking and reopening.
- Website notifications.

## Human–AI Support Desk

Required capabilities:

- Support-case inbox.
- Case filtering and assignment.
- Customer conversation history.
- Verified order information.
- Specialist-agent findings.
- Policy evidence.
- Approval/rejection controls.
- Requests for additional information.
- Live conversation takeover.
- Resumption of AI handling.
- Action and audit history.

## Administration Dashboard

Required capabilities:

- Product and category management.
- Inventory and pricing.
- Order management.
- Simulated shipping controls.
- User and staff permissions.
- Policy drafting, approval, publication and rollback.
- Notifications and simulated email outbox.
- Support-case oversight.
- AI operational status.
- Security and audit information.

## Evaluation Workbench

Required capabilities:

- Scenario library.
- Repeatable evaluation runs.
- Fixture resets.
- Expected versus actual results.
- Database-state verification.
- Agent/tool traces.
- Authorization tests.
- Policy-compliance tests.
- Prompt-injection tests.
- Reliability tests.
- Latency and cost metrics.
- Model comparison.
- Failure analysis and reporting.

---

# 5. MULTI-AGENT SYSTEM

## Central Orchestrator

Coordinates tasks, specialist findings, workflow state, tool access, escalation and final responses.

It must not bypass business authorization rules.

## Order Agent

Investigates customer orders, order items, shipment details and eligibility for order-related actions.

## Policy Agent

Retrieves approved policy versions, effective dates and relevant business requirements.

## Returns Agent

Investigates return eligibility and performs only policy-permitted return actions.

## Payments Agent

Investigates simulated payments, failures and refunds; prepares sensitive actions for authorized approval.

## Support Agent

Handles case management, human escalation, information requests, handoff and resumption.

## Shared Case Workspace

Maintain structured case facts, evidence, findings, policy sources, pending actions, approval records, workflow state and audit information.

Specialist agents should have only the permissions necessary for their tasks.

Logical agent separation does not require a separate expensive model call for every specialist.

---

# 6. FRONTEND ENGINEERING

**Proposed technology:** React + TypeScript.

Evaluate Next.js versus Vite + React before final approval.

Required learning and engineering topics:

- HTML.
- CSS.
- JavaScript fundamentals.
- Asynchronous JavaScript.
- TypeScript types, interfaces and generics.
- React components.
- JSX.
- Props and state.
- Hooks.
- Component architecture.
- Routing.
- Forms and validation.
- API integration.
- State management.
- Authentication integration.
- Responsive design.
- Accessibility.
- Loading and error states.
- Component testing.
- End-to-end testing.
- Frontend performance.

Teach using actual product components, such as shopping carts, account forms, orders, chat interfaces and dashboards.

---

# 7. BACKEND ENGINEERING

**Proposed technology:** Python + FastAPI + Pydantic + PostgreSQL.

Final choices require technical review.

Required topics:

- Python fundamentals and typing.
- Functions and software design.
- FastAPI endpoints.
- HTTP and REST.
- Request/response schemas.
- Authentication.
- Authorization.
- SQL.
- Database design.
- Transactions.
- Migrations.
- Asynchronous programming.
- Background processing.
- Concurrency.
- Business-rule enforcement.
- Input validation.
- Error handling.
- Security.
- Unit and integration testing.
- Docker.
- Logging and monitoring.
- Deployment.

Separate business logic from agent-facing tools.

An AI model must never bypass backend policy or access controls.

---

# 8. DATA MODEL

Design a relational schema with appropriate relationships, migrations, indexes, constraints and audit controls.

Minimum entities:

Merchant, User, CustomerProfile, Role, Permission, Product, ProductCategory, ProductVariant, ProductImage, InventoryItem, Cart, CartItem, Order, OrderItem, Payment, Shipment, FulfilmentEvent, ReturnRequest, ReturnItem, RefundRequest, RefundEvent, Conversation, Message, SupportCase, AgentFinding, CaseEvidence, Policy, PolicyVersion, PolicyApproval, ActionApproval, Notification, EmailOutbox, AuditEvent, SimulationEvent, EvaluationScenario, EvaluationRun, EvaluationResult, AgentTrace and ResourceReference.

Important invariants:

- Customers cannot access another customer's private data.
- Merchant boundaries must be enforced.
- Purchase-time prices must not change when catalogue prices change.
- Order states must follow valid transitions.
- Returns and refunds are distinct records.
- Refund issuance must require authorization.
- Message IDs must be unique and privacy-safe.
- Policies must have version and approval history.
- Agent tools must have scoped permissions.
- Sensitive writes must be auditable.
- Evaluation fixtures must be reproducible.

The engineering agent must produce an ERD and explicit database contracts.

---

# 9. PROPOSED API CONTRACTS

The following are starting points, not finalized endpoints.

- Registration, login, logout and session management.
- Product listing, filtering and details.
- Cart creation and modification.
- Simulated checkout.
- Customer order listing and tracking.
- Item-level cancellation requests.
- Return requests.
- Refund approval requests.
- Conversation and message operations.
- Support-case history and reopening.
- Staff approvals and handoffs.
- Admin inventory and policy operations.
- Evaluation scenario creation, execution and result inspection.

Use typed contracts, proper HTTP semantics, validation, safe error responses, authorization, idempotency and negative tests.

---

# 10. DATASET ACQUISITION

The new agent must independently obtain and generate everything required.

Do not rely on old project datasets.

## Required public language dataset

Bitext customer-support dataset:

https://github.com/bitext/customer-support-llm-chatbot-training-dataset

https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset

https://www.bitext.com/dataset-community/

Verify the available version, columns, labels, license and permitted uses.

Profile duplicates, class distributions, leakage risks, text lengths and data quality.

A customer-support language dataset is not a complete e-commerce database.

## Optional transaction references

Olist Brazilian E-Commerce:

https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce

UCI Online Retail II:

https://archive.ics.uci.edu/dataset/502/online+retail+ii

Verify provenance, access requirements, licenses and suitability.

Do not combine public records with fictional customers as though they were genuine linked transactions.

## Synthetic retail data

Create realistic, deterministic records for:

- Merchants.
- Customers.
- Products and variants.
- Inventory.
- Carts.
- Orders.
- Simulated payments.
- Shipments.
- Delivery events.
- Returns.
- Refund requests.
- Support cases.
- Conversation histories.
- Policies.
- Approvals.
- Notifications.
- Agent actions and traces.

Use fixed seeds, logical state transitions, consistent relationships and documented generation scripts.

Produce data-quality and provenance reports.

## Dataset rules

- Keep public and synthetic data distinguishable.
- Verify licenses before use.
- Store exact source URLs.
- Record acquisition dates and versions.
- Record hashes when applicable.
- Avoid private customer data.
- Use chronological splits where needed.
- Protect hidden evaluation answers from agent access.
- Do not report invented evaluation metrics.

---

# 11. GITHUB RESEARCH

Research these repositories as engineering references.

Agent evaluation:

https://github.com/sierra-research/tau2-bench

https://github.com/SalesforceAIResearch/CRMArena

Observability and experiment management:

https://github.com/langfuse/langfuse

https://github.com/mlflow/mlflow

Tooling examples:

https://github.com/modelcontextprotocol/servers

Commerce and UI:

https://github.com/medusajs/medusa

https://github.com/shadcn-ui/ui

https://github.com/arhamkhnz/next-shadcn-admin-dashboard

https://github.com/masondevx/orbynadmin

For every repository, assess:

- Purpose and applicability.
- Relevant architecture patterns.
- Maintenance and project status.
- License and reuse restrictions.
- Security considerations.
- Accessibility.
- Integration complexity.
- What we can learn.
- What should not be copied.
- Potential improvements for our own product.

Record conclusions in research documents.

Do not claim a repository was inspected without actually inspecting it.

Do not import application code without authorization.

---

# 12. E-COMMERCE POLICY RESEARCH

Study relevant official policy and customer-support journeys.

Amazon:

https://www.amazon.com/gp/help/customer/display.html

eBay:

https://www.ebay.com/help/home

Etsy:

https://help.etsy.com/

Research:

- Cancellations.
- Partial cancellations.
- Returns.
- Refunds.
- Shipping delays.
- Damaged items.
- Incorrect items.
- Missing packages.
- Customer disputes.
- Escalation processes.

Record source URLs, access dates, jurisdiction and applicability.

Use findings to design original fictional-store policies.

Do not copy proprietary policy text.

The owner must approve material business rules before implementation.

Policies must remain consistent with deterministic backend enforcement.

---

# 13. PRODUCT IMAGE RESEARCH

Starting references:

https://commons.wikimedia.org/

https://www.pexels.com/license/

Verify licensing at the asset level where necessary.

Maintain image metadata, usage rights, attribution requirements and product mapping.

Do not assume an image may be reused simply because it is publicly visible.

---

# 14. VERSIONED BUSINESS POLICIES

Policy management must support:

- Drafting.
- Review.
- Approval.
- Publication.
- Effective dates.
- Version history.
- Rollback.
- Merchant and category applicability.
- Audit records.
- Coordination with deterministic backend rules.

Outstanding product decisions include:

- Return windows.
- Cancellation cutoffs.
- Category exclusions.
- Evidence requirements.
- Refund approval permissions.
- Treatment of policy changes affecting older purchases.
- Case reopening limits.
- Data retention.
- Notification preferences.

The new agent may research and propose options but must not silently decide them.

---

# 15. SECURITY AND RELIABILITY

Required controls:

- Secure authentication.
- Session security.
- Role- and resource-level permissions.
- Customer ownership checks.
- Merchant isolation.
- Agent-specific tool permissions.
- Approval authorization.
- Input validation.
- Rate limiting.
- Secret management.
- Audit events.
- Privacy protection.
- Prompt-injection defenses.
- Safe logging.
- Idempotent operations.
- Timeout handling.
- Persistent workflow checkpoints.
- Bounded retries.
- State verification.
- Escalation after unrecoverable failures.

Retrieved documents, customer messages and tool outputs must be treated as untrusted input.

AI responses are not authoritative proof that actions occurred.

---

# 16. EVALUATION STRATEGY

Create evaluation scenarios for:

- Tracking valid orders.
- Blocking access to another customer's order.
- Partial cancellation.
- Ineligible cancellation.
- Eligible return.
- Ineligible return.
- Refund approval requirements.
- Missing or damaged items.
- Conflicting policy evidence.
- Duplicate requests.
- Tool timeouts.
- Interrupted workflows.
- Human escalation.
- Case reopening.
- Prompt injection.
- Cross-merchant data access.
- Agent hallucination.
- Policy version changes.

Record:

- Expected outcome.
- Actual outcome.
- Actual database state.
- Tool sequence.
- Policy compliance.
- Authorization compliance.
- Escalation correctness.
- Latency.
- Token usage.
- Cost.
- Failure explanation.

Use isolated resettable evaluation data.

Separate developer-visible scenarios from held-out evaluation cases.

Never fabricate benchmark results.

---

# 17. MODEL ROUTING AND COST CONTROL

Start with a measurable baseline.

Use deterministic operations where LLM reasoning is unnecessary.

Choose specialist-specific model settings only when justified.

Compare alternatives using the Evaluation Workbench.

Introduce routing, fallback and optimization when supported by measured evidence.

Define token budgets, cost ceilings, retry limits and stop conditions.

No paid model calls without explicit owner authorization.

---

# 18. MANDATORY ENGINEERING WORKFLOW

This project must use an AI Dev Tools Zoomcamp-informed engineering process.

The process is:

**PRODUCT DISCOVERY → PRODUCT MANAGER → SOFTWARE ENGINEER → INDEPENDENT QA → OWNER ACCEPTANCE**

The exact workflow is our project adaptation, not a claim that an uninspected course uses precisely these steps.

## Phase 0 — Product Discovery

Research and define:

- Customer problems.
- Business context.
- Personas.
- Customer journeys.
- Competitor approaches.
- Data availability.
- Security requirements.
- Success criteria.
- Constraints and risks.

Deliver:

`docs/product/DISCOVERY_BRIEF.md`

`docs/product/REQUIREMENTS_TRACEABILITY.md`

`docs/product/OPEN_DECISIONS.md`

Preserve D01–D24.

## Phase 1 — Product Manager Agent

Translate discovery into:

- Product requirements.
- User stories.
- Priorities.
- Milestones.
- Acceptance criteria.
- Expected outcomes.
- Negative cases.
- Dependencies.
- Required tests.
- Learning objectives.

Every major user story must describe:

ID, actor, objective, business value, preconditions, expected results, prohibited results, acceptance criteria and testing requirements.

Deliver:

`docs/product/PRD.md`

`docs/product/USER_STORIES_AND_ACCEPTANCE.md`

`tasks/BACKLOG.md`

`milestones/MILESTONE_<N>_GATE.md`

## Phase 2 — Software Engineer Agent

Before implementation:

- Audit verified learning resources.
- Explain required concepts.
- Prepare architecture.
- Define database schema and API contracts.
- Identify security boundaries.
- Plan tests.
- Estimate costs.
- Obtain implementation approval.

After approval:

- Implement the authorized features.
- Write unit/integration tests.
- Run actual tests.
- Perform code-quality review.
- Document implementation evidence.
- Prepare lessons and exercises.

Deliver architecture decisions, contracts, implementation, tests and learning packs.

## Phase 3 — Independent QA Agent

Independently verify requirements against actual behavior.

Cover:

- Functional scenarios.
- Edge cases.
- Authentication and authorization.
- Data isolation.
- Policy compliance.
- Refund security.
- Database correctness.
- Prompt injection.
- Failure recovery.
- Accessibility.
- Regression testing.
- Performance where relevant.

Record test commands, environment, results and defects.

QA status must be:

PASS / REVISE / BLOCK / NOT TESTED.

Failures return to the Engineer, then back to independent QA.

The implementer cannot certify its own work as independently accepted.

## Phase 4 — Human Learning and Approval

The owner must receive:

- Simple explanation.
- Technical explanation.
- Verified reading references.
- Code walkthrough.
- Short practice exercise.
- Testing instructions.
- Common mistakes.
- Interview questions.
- Learning-gap notes.
- Actual test evidence.

Milestones require explicit human acceptance.

---

# 19. REQUIRED LEARNING RESOURCES

Primary resources:

1. AI Dev Tools Zoomcamp.
2. LLM Zoomcamp.
3. Building Applications with AI Agents.
4. AI Agents in Action.
5. AI Systems Performance Engineering.

LLM Zoomcamp:

https://github.com/DataTalksClub/llm-zoomcamp

The owner will provide or authorize access to additional course/book materials where needed.

Do not invent book chapters or course references.

## Resource-first learning protocol

Before an important task:

1. Identify the concepts required.
2. Inspect the available approved sources.
3. Verify relevant lessons and chapters.
4. Map concepts to actual sources.
5. Identify insufficient coverage.
6. Inform the owner.
7. Recommend supplementary books, courses or documentation.
8. Accept user-provided materials.
9. Teach the relevant concepts.
10. Provide practice and revision exercises.

The agent must explicitly audit gaps in:

- JavaScript.
- TypeScript.
- React.
- HTML/CSS.
- Frontend state management.
- Frontend testing.
- Python.
- FastAPI.
- APIs.
- SQL and databases.
- Authentication.
- Security.
- Backend testing.
- Software architecture.
- AI orchestration.
- RAG.
- AI evaluation.
- DevOps.
- Production performance.

Do not pretend that five AI-focused resources automatically cover every full-stack engineering topic.

## Teaching style

**Explain like five years old → Explain technically → Demonstrate → Practise → Review → Test → Interview preparation.**

Use actual project features as examples.

Track mastery separately for frontend, backend, AI engineering and infrastructure.

Code written by agents does not automatically mean the owner has mastered the concepts.

---

# 20. CODE QUALITY AND HUMANIZATION

Code humanizer reference:

https://github.com/LeonardNJU/code-humanizer

Review actual guidance, repository status and suitability before adoption.

Use code-quality reviews to improve clarity, naming, maintainability and unnecessary complexity.

Do not use code humanization to conceal defects or avoid testing.

The owner also requires a separate text-humanizer workflow for original, readable:

- Policies.
- FAQs.
- Customer communications.
- Support documentation.
- Portfolio descriptions.
- Technical explanations.

The owner must approve the exact text-humanizer skill/reference if not already available.

Natural wording must never change the meaning of business rules.

---

# 21. MOBILE-TO-COMPUTER COLLABORATION

The owner may work on a phone when away from the laptop or without electricity.

Support mobile activities such as:

- Learning lessons.
- Code walkthroughs.
- React and Python exercises.
- Proposed code changes.
- Architecture review.
- Test-case design.
- Debugging supplied errors.
- Product decisions.
- Interview practice.
- Research.

## Mobile session artifacts

Maintain portable Markdown containing:

- Current project state.
- Relevant files and code.
- Task information.
- Last known branch/commit when available.
- Proposed modifications.
- New code or patches.
- Test plans.
- Learning notes.
- Questions.
- Handoff instructions.

## Laptop synchronization

When the owner returns to Codex:

1. Inspect the live repository.
2. Compare with the mobile snapshot.
3. Identify stale changes or conflicts.
4. Review proposed modifications.
5. Apply only authorized changes.
6. Run actual tests.
7. Record results.
8. Generate updated handoff material.

Never claim that mobile-authored code was executed or integrated without evidence.

---

# 22. SIX IMPLEMENTATION MILESTONES

## Milestone 1 — Retail Foundation

Build catalogue, product images, registration/login, shopping cart, simulated checkout, orders and basic tracking.

Teach frontend, API, database and authentication fundamentals.

Include tests and security from the beginning.

## Milestone 2 — Initial Multi-Agent Resolution

Build Orchestrator, Order Agent, Policy Agent, website chat, authorized tools and safe cancellation workflows.

Begin agent evaluation and tracing.

## Milestone 3 — Returns and Human Support

Build Returns Agent, Payments Agent, Support Agent, return eligibility, human refund approvals, escalation and handoff.

## Milestone 4 — Persistent Operations

Build Support History, case references, notifications, simulated email outbox, policy administration, order simulation controls and operational dashboards.

## Milestone 5 — Evaluation and Hardening

Expand Evaluation Workbench, security testing, performance measurement, tool tracing, failure recovery and measured model comparisons.

## Milestone 6 — Deployment and Portfolio

Deploy an approved controlled demonstration, document real metrics, validate reproducibility and prepare portfolio/interview evidence.

Each milestone must have:

- Approved scope.
- Product Manager stories.
- Acceptance criteria.
- Resource mapping.
- Architecture review.
- Tests.
- Independent QA.
- Learning materials.
- Human testing.
- Explicit owner sign-off.

---

# 23. PROJECT FOLDER STRUCTURE

Create an appropriate version of:

    ai-customer-resolution-platform/
      PROJECT_MASTER.md
      README.md
      docs/
        product/
        engineering/
        research/
      frontend/
      backend/
      agents/
      data/
        external/
        synthetic/
        manifests/
      evaluation/
        scenarios/
        expected-states/
        reports/
      tests/
      qa/
      learning/
        resource-maps/
        packs/
        exercises/
        revision/
        interview/
      collaboration/
        snapshots/
        mobile-sessions/
        handoffs/
      resources/
      tasks/
      milestones/

Create directories only when needed.

The coding agent may split this master specification into separate, logically organized Markdown documents.

However, all requirements must remain traceable to this governing file.

Do not delete or silently rewrite the governing specification.

---

# 24. INITIAL TECHNOLOGY CANDIDATES

These are proposals, not finalized technology approvals.

Frontend: React + TypeScript.

Application framework: Evaluate Next.js versus Vite + React.

Backend: Python + FastAPI.

Data validation: Pydantic.

Database: PostgreSQL.

Development environment: Docker / Docker Compose.

Agent orchestration: Evaluate LangGraph and alternatives; choose based on measurable requirements.

Knowledge retrieval: Select appropriate RAG and database technology based on actual needs.

Testing: Pytest plus appropriate frontend unit/component and Playwright end-to-end tests.

Observability: Structured logs, agent traces and evaluation records.

Deployment: Select appropriate low-cost infrastructure after technical review and owner approval.

Prefer a clear modular architecture over unnecessary microservices.

Avoid complexity solely for portfolio appearance.

---

# 25. ENGINEERING READINESS REVIEW

Before application coding, provide:

1. Product explanation in beginner-friendly language.
2. All 24 decisions and traceability audit.
3. Research and provenance report.
4. Dataset acquisition and synthetic generation report.
5. Comparison of relevant GitHub repositories.
6. UI framework and design-system recommendation.
7. Proposed architecture and major architecture decisions.
8. Database ERD and state machines.
9. Proposed API contracts.
10. Agent responsibilities and tool permission matrix.
11. Security and threat model.
12. Evaluation methodology and scenario plan.
13. Learning-resource coverage matrix.
14. Missing frontend/backend materials.
15. Mobile collaboration protocol.
16. Product Manager backlog.
17. Independent QA strategy.
18. Six-milestone implementation plan.
19. Cost and risk analysis.
20. Outstanding owner decisions.

Distinguish verified information from proposals and assumptions.

Explain unresolved issues rather than silently choosing business rules.

---

# 26. DEFINITION OF DONE

A task is not complete unless it has:

- Requirement identifiers.
- Approved scope.
- Relevant learning resources.
- Implementation evidence where applicable.
- Executed test results where applicable.
- Independent QA review.
- Security verification where applicable.
- Human testing instructions.
- Accurate documentation.
- Owner acceptance.

Never fabricate test results, model accuracy, deployment status or human approval.

---

# 27. YOUR FIRST ASSIGNMENT

You are the independent new AI coding agent.

Start by creating the project workspace and conducting the engineering-readiness review.

Follow the mandatory AI Dev Tools Zoomcamp-informed process:

PRODUCT DISCOVERY → PRODUCT MANAGER → SOFTWARE ENGINEER → INDEPENDENT QA → HUMAN APPROVAL.

Verify all dataset, GitHub, e-commerce policy and learning-resource references.

Independently obtain legally permitted no-cost datasets and generate reproducible fictional retail records where appropriate.

Prepare the architecture, database schema proposal, API contracts, agent/tool permission model, evaluation plan, learning-resource audit and six-milestone backlog.

Explain the project to me like I am five years old before providing technical details.

Identify missing React, TypeScript, JavaScript, Python, FastAPI, database and other engineering resources so I can supply additional materials.

Do not assume prior project files exist.

Do not implement application features, spend money on model APIs, deploy or publish without explicit authorization.

**Your first deliverable is the engineering-readiness report and preparation evidence, not an application implementation.**

END OF SPECIFICATION.