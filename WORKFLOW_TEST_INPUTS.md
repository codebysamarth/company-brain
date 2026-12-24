# Company Brain — Workflow Test Inputs & Expected Results

Use these inputs in **Workflow Monitor → + New Workflow** (with **RAG (`8001`)**, **Orchestrator (`8002`)**, **Gateway (`8000`)**, **Frontend (`5173`)**, **PostgreSQL**, **Redis**, and **Qdrant** running) to test all four workflows end-to-end against the ingested corporate knowledge base.

## Login Credentials

| Role | Username | Password | Access Level |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `AdminPass123!` | Full access: all 4 workflows (including `Prompt Regression Test`), Risk deletion, Admin User Management |
| **Operator** | `operator` | `OperatorPass123!` | Trigger standard workflows, add/update Governance entries |
| **Viewer** | `viewer` | `ViewerPass123!` | Read-only access across Dashboard, Workflows, Activity Stream, and Governance Hub |

---

## 1. Procurement Justification
*Allowed roles: **Administrator**, **Operator** (Viewer is blocked with HTTP `403`)*

### Option A — AI GPU Cluster (High-Value Quotes)
- **Knowledge Base Search Query (`query`):** `H100 GPU cluster ComputeCore NovaCloud`
- **Budget Limit (`budget_limit`):** `200000`
- **Expected Result:**
  - Retrieves `AI GPU Cluster Infrastructure Quotes - ComputeCore vs NovaCloud` (`relevance_score ~0.999`).
  - Compares **ComputeCore Labs (`$145,000`)** vs **NovaCloud Systems (`$168,000`)**, `Spread: $23,000`.
  - Recommends **ComputeCore Labs**.

### Option B — Cloud & Enterprise Software Suite
- **Knowledge Base Search Query (`query`):** `CloudGuard Corp Apex Systems enterprise monitoring pricing`
- **Budget Limit (`budget_limit`):** `50000`
- **Expected Result:**
  - Retrieves `Q4 Cloud & Enterprise Software Vendor Pricing and Quotes`.
  - Compares **CloudGuard Corp (`$48,000`)** vs **Apex Systems (`$52,500`)**, `Spread: $4,500`.
  - Recommends **CloudGuard Corp**.

---

## 2. Vendor Onboarding
*Allowed roles: **Administrator**, **Operator***

### Option A — Raw Material Supplier
- **Vendor / Supplier Name (`vendor_name`):** `Kannauj Attar House`
- **Supply Category (`category`):** `Raw Ingredients`
- **Expected Result:**
  - Retrieves `Kannauj Attar House & Raw Material Supplier Onboarding Standard` (`ISO 9001`, `Certificate of Analysis (CoA)`, `GST/tax registration`, `commercial liability insurance`).
  - Shows `Compliance Check: PASSED`, verified compliance documents, and approval chain (`Procurement Lead → Finance Director`).

### Option B — Cloud / AI Infrastructure Vendor
- **Vendor / Supplier Name (`vendor_name`):** `ComputeCore Labs` *(or `CloudGuard Corp`)*
- **Supply Category (`category`):** `Enterprise Cloud & AI Infrastructure`
- **Expected Result:**
  - Retrieves `Vendor Onboarding Compliance Requirements & Due Diligence Policy` (`SOC 2 Type II`, tax certificate, insurance certificate, annual penetration testing, `GDPR/DPA`).

---

## 3. Invoice Verification
*Allowed roles: **Administrator**, **Operator***

### Option A — Existing Audit Ticket
- **Invoice Number (`invoice_number`):** `INV-2026-0042`
- **Purchase Order Ref (`purchase_order`):** `PO-2026-118`
- **Expected Result:**
  - Retrieves `Invoice INV-2026-0042 vs PO-2026-118 Audit Note` (`Ticket AP-4092`, billed `USD 24,500`) and `Invoice Verification & 3-Way Purchase Order Matching Standard` (`0.5%` price tolerance, `USD 500` discrepancy escalation).

### Option B — 3-Way PO Matching Policy Check
- **Invoice Number (`invoice_number`):** `INV-2026-0099`
- **Purchase Order Ref (`purchase_order`):** `3-way matching PO GRN discrepancy`
- **Expected Result:**
  - Retrieves the 3-way matching standard (`PO`, `GRN`, and vendor invoice matching rules).

---

## 4. Prompt Regression Test
*Allowed role: **Administrator only** (Operator & Viewer are blocked with HTTP `403`)*

### Option A — Contract Summarization Suite
- **Prompt Suite (`prompt_suite`):** `contract_summarization`

### Option B — Risk & Compliance Audit Suite
- **Prompt Suite (`prompt_suite`):** `risk_register_audit_policy`
- **Expected Result:**
  - Runs `test_generation → test_execution → comparison` and verifies Admin-only `workflows:trigger_all` RBAC enforcement.

---

## 5. Governance Hub Verification (Follow-Up)
1. **Vendor Evaluations & Rankings:**
   - Create a dedicated session (e.g., `gpu-cluster-rfp-2026`) via **+ New Session**.
   - Select your completed `Procurement Justification` run in **Pre-populate from Completed Workflow Output**.
   - Click each candidate vendor pill (e.g., `ComputeCore Labs · $145,000` and `NovaCloud Systems · $168,000`) and click **Record Vendor Evaluation** to compare them side-by-side.
2. **5×5 Risk Matrix & Register:** Add a risk (e.g., Likelihood `4`, Impact `5` → Score `20`, `CRITICAL`) and verify only **Administrator** can delete entries.
3. **Sequential Audit Checklists:** Verify sequential steps enforce prerequisite sign-off (Step #3 stays locked until Step #2 is signed with evidence).
