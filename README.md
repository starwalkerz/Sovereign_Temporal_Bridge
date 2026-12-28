# sovereign-temporal-bridge

**Version:** 0.1.0

A standalone, stateless, location-agnostic Temporal worker and HTTP/JSON bridge for an external Sovereign Engine.

`sovereign-temporal-bridge` provides durable workflow orchestration for controlled agent execution, including human approval, proposal integrity verification, timeout handling, and forwarding approved requests to an external Sovereign Engine.

It deliberately does not implement its own authority model, capability system, policy engine, or authorization database.

## 1. Design goals

The bridge has five primary responsibilities:

1. Accept agent execution requests.
2. Start durable Temporal workflows.
3. Forward requests to an external Sovereign Engine.
4. Suspend execution while human approval is pending.
5. Resume or reject execution based on the approval decision.

The bridge is designed to remain:

- Stateless outside Temporal workflow execution.
- Independent of deployment location.
- Independent of the Sovereign Engine's internal implementation.
- Transport-oriented rather than authority-oriented.
- Configurable through environment variables.
- Composable with external systems through HTTP/JSON.

## 2. Architecture

```text
                    External Client
                          |
                          | CLI / Python API
                          v
                 sovereign-temporal-bridge
                          |
                          v
                    Temporal Server
                          |
                          v
                 ControlledAgentWorkflow
                          |
              +-----------+-----------+
              |                       |
              v                       v
       Initial Execution        Human Approval
              |                       |
              v                       v
       Sovereign Engine          Approval Decision
              |                       |
              |                 Proposal Hash Check
              |                       |
              |                       v
              |                Approved Execution
              |                       |
              +-----------+-----------+
                          |
                          v
                  Sovereign Engine
                          |
                          v
                    Final Result
```

### Component responsibilities

| Component | Responsibility |
|---|---|
| CLI | Submit requests and manage approval decisions |
| BridgeClient | Connect to Temporal and start workflows |
| Temporal | Durable workflow orchestration |
| Worker | Register workflows and activities |
| Workflow | Control execution and approval transitions |
| Activities | Perform external HTTP requests |
| Sovereign Engine | Authoritative execution and authorization |
| Notification webhook | Optional approval/event notifications |

The bridge does not require the Sovereign Engine to run on the same machine, network, or infrastructure.

## 3. Installation

Requires Python 3.10 or later.

Clone the repository:

```bash
git clone https://github.com/starwalkerz/sovereign-temporal-bridge.git
cd sovereign-temporal-bridge
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Activate it on Linux:

```bash
source .venv/bin/activate
```

Install:

```bash
pip install -e .
```

For development:

```bash
pip install -e ".[dev]"
```

## 4. Configuration

Configuration is supplied through environment variables.

Copy the example configuration:

```bash
cp .env.example .env
```

On Windows:

```powershell
Copy-Item .env.example .env
```

### Temporal configuration

| Variable | Default | Description |
|---|---|---|
| `TEMPORAL_ADDRESS` | `localhost:7233` | Temporal server address |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace |
| `TEMPORAL_TASK_QUEUE` | `sovereign-bridge` | Worker task queue |
| `TEMPORAL_API_KEY` | Unset | Optional Temporal API key |
| `TEMPORAL_TLS` | `false` | Enable Temporal TLS |

### Sovereign Engine configuration

| Variable | Default | Description |
|---|---|---|
| `SOVEREIGN_ENDPOINT_URL` | Required | External engine HTTP endpoint |
| `SOVEREIGN_API_KEY` | Unset | Optional API authentication key |
| `SOVEREIGN_TIMEOUT_SECONDS` | `120` | HTTP request timeout |

### Workflow configuration

| Variable | Default | Description |
|---|---|---|
| `APPROVAL_TIMEOUT_SECONDS` | `3600` | Maximum approval waiting period |

### Notification configuration

| Variable | Default | Description |
|---|---|---|
| `APPROVAL_WEBHOOK_URL` | Unset | Optional notification webhook |

Sensitive configuration should be supplied through the deployment environment or an appropriate secrets-management mechanism.

Do not commit `.env` files, API keys, or private credentials.

## 5. Starting the Temporal worker

The worker is responsible for connecting to Temporal, registering the workflow and activities, and polling the configured task queue.

Start it with:

```bash
sovereign-bridge-worker
```

Alternatively:

```bash
python -m sovereign_bridge.worker
```

The worker registers:

- `ControlledAgentWorkflow`
- `forward_to_sovereign`
- `notify_human`

The worker does not start workflows itself.

It remains an execution process that receives work from Temporal.

A Temporal server must be available before the worker can connect.

## 6. CLI workflow

The CLI provides four primary operations:

| Command | Purpose |
|---|---|
| `submit` | Submit a new execution request |
| `approve` | Approve a pending proposal |
| `deny` | Reject a pending proposal |
| `status` | Retrieve workflow status |

### 6.1 Submit a request

```bash
sovereign-bridge submit --input "Analyze the requested task."
```

Optionally specify a skill domain:

```bash
sovereign-bridge submit \
  --input "Analyze the requested task." \
  --skill-domain "research"
```

The CLI submits the request to Temporal and starts a `ControlledAgentWorkflow`.

The workflow receives:

- The request payload.
- The configured approval timeout.

A workflow ID identifies the execution.

### 6.2 Workflow execution

The workflow performs an initial execution request against the Sovereign Engine.

The initial response may contain a proposal requiring human approval.

When approval is required, the workflow enters a durable waiting state.

Temporal maintains the workflow execution while the worker is available to process subsequent activities.

The bridge does not need to maintain a separate in-memory approval queue.

### 6.3 Check workflow status

```bash
sovereign-bridge status WORKFLOW_ID
```

Status queries provide workflow execution information without exposing approval tokens.

### 6.4 Approve a proposal

```bash
sovereign-bridge approve WORKFLOW_ID \
  --proposal-hash PROPOSAL_HASH \
  --operator-id OPERATOR_ID \
  --approval-token APPROVAL_TOKEN
```

Approval requires:

- The workflow ID.
- The proposal hash.
- An operator identifier.
- An opaque approval token.

The proposal hash is checked against the proposal awaiting approval.

A mismatched proposal hash must not authorize execution.

The approval token is forwarded to the Sovereign Engine. The bridge does not interpret it as an authorization credential of its own.

### 6.5 Deny a proposal

```bash
sovereign-bridge deny WORKFLOW_ID \
  --proposal-hash PROPOSAL_HASH \
  --operator-id OPERATOR_ID \
  --comment "Execution rejected."
```

The denial decision terminates the approval path without proceeding to approved execution.

The optional comment provides additional decision context.

## 7. Programmatic workflow execution

The bridge also exposes a Python client for applications that need to initiate workflows without invoking the CLI.

Example:

```python
from sovereign_bridge.client import BridgeClient
from sovereign_bridge.config import BridgeConfig


config = BridgeConfig.from_env()

client = BridgeClient(config)

request_payload = {
    "request_id": "request-001",
    "input_text": "Analyze the requested task.",
    "skill_domain": "research",
    "context": {},
}

workflow_id = "controlled-agent-request-001"

await client.start_workflow(
    request_payload,
    workflow_id,
)
```

The client starts:

```python
ControlledAgentWorkflow.run
```

with the following workflow inputs:

```python
request_payload
config.approval_timeout_seconds
```

The workflow is submitted to:

```python
config.temporal_task_queue
```

The approval timeout is an explicit workflow input rather than a search attribute.

This ensures that the workflow receives its execution constraints directly.

## 8. Sovereign Engine HTTP/JSON boundary

The bridge communicates with the external Sovereign Engine using HTTP POST requests.

The endpoint is configured through:

```text
SOVEREIGN_ENDPOINT_URL
```

Requests use JSON.

The bridge supports Bearer authentication when an API key is configured.

The request contract includes:

```json
{
  "request_id": "request-001",
  "input_text": "Analyze the requested task.",
  "skill_domain": "research",
  "context": {},
  "approval_token": null
}
```

The approval token is omitted or supplied as appropriate for the execution stage.

### Idempotency

Requests include an `Idempotency-Key` header.

The initial execution uses:

```text
request_id
```

The approved execution uses:

```text
request_id:approval
```

This separates the initial execution from its approved continuation and allows the receiving engine to distinguish the two operations.

The receiving Sovereign Engine must implement compatible idempotency behavior.

### Retry behavior

The HTTP activity uses bounded retries for:

- Transport errors.
- HTTP 408.
- HTTP 425.
- HTTP 429.
- HTTP 5xx responses.

Other unsuccessful HTTP responses are not treated as automatically retryable.

Retries do not replace application-level idempotency guarantees.

## 9. Approval and execution integrity

The approval workflow implements a controlled two-pass execution model.

```text
Request
  |
  v
Initial Sovereign Execution
  |
  v
Proposal Returned
  |
  v
Human Approval Required
  |
  v
Workflow Waits
  |
  +------ Denied ------> Rejected
  |
  +------ Timeout -----> Rejected
  |
  v
Approval Received
  |
  v
Proposal Hash Verified
  |
  v
Approval Token Forwarded
  |
  v
Second Sovereign Execution
  |
  v
Final Result
```

The workflow enforces the following conditions:

1. Only one approval cycle is supported.
2. The approval must refer to the expected proposal hash.
3. An expired approval window results in rejection.
4. An additional approval cycle is not supported.
5. Approval tokens are not included in status query responses.

The workflow controls the sequence of operations.

The Sovereign Engine remains responsible for validating the approval token and determining whether the requested execution is authorized.

## 10. Security boundaries

The separation of authority from orchestration is a fundamental design requirement.

### What the bridge does

- Coordinates execution through Temporal.
- Maintains durable workflow state through Temporal.
- Enforces the approval sequence.
- Checks proposal hash consistency.
- Transports opaque approval tokens.
- Applies bounded HTTP retries.
- Supports optional notification delivery.

### What the bridge does not do

The bridge does not implement:

- Root authority or administrator identity.
- Capability issuance.
- Capability signature validation.
- Delegation or authority inheritance.
- Independent authorization decisions.
- Policy overrides.
- An independent authorization database.
- Long-term authorization state.
- Cryptographic verification of Sovereign Engine credentials.

These responsibilities remain outside the bridge.

### Trust boundaries

The bridge treats the Sovereign Engine as an external authority boundary.

It does not assume that receiving a human approval automatically grants execution authority.

The approval token must be validated by the Sovereign Engine.

Likewise, a proposal hash comparison is an integrity check within the workflow, not a cryptographic authorization mechanism.

Temporal provides durable orchestration, not a replacement for the Sovereign Engine's authorization model.

### Deployment security

Production deployments should:

- Protect Temporal connectivity with appropriate authentication and TLS.
- Protect Sovereign Engine credentials.
- Restrict access to approval operations.
- Authenticate and authorize operators outside the bridge.
- Protect webhook destinations.
- Use HTTPS for external service communication.
- Avoid exposing approval tokens in logs or status interfaces.
- Apply network access controls appropriate to the deployment.

The bridge does not independently establish the identity of a human operator merely because an `operator_id` is supplied.

## 11. Optional notifications

An approval notification webhook can be configured through:

```text
APPROVAL_WEBHOOK_URL
```

When configured, the notification activity can communicate approval-related events to an external system.

The webhook is optional.

Notification delivery is separate from the authoritative approval decision.

A notification does not constitute approval.

## 12. Deployment model

The bridge is location-agnostic.

A typical deployment consists of:

```text
Application / CLI
       |
       v
Temporal Server
       |
       v
Bridge Worker
       |
       v
External Sovereign Engine
```

The Temporal server and worker may operate on separate machines.

Multiple workers can participate in polling the same task queue, subject to Temporal's execution model.

The Sovereign Engine can be hosted independently.

The bridge does not require a shared filesystem or local database with the engine.

## 13. Development and testing

Install development dependencies:

```bash
pip install -e ".[dev]"
```

Run the test suite:

```bash
pytest
```

The project uses standard Python tooling and is intended to keep its integration boundary explicit.

Tests should cover:

- Configuration validation.
- Workflow execution.
- Approval waiting.
- Approval timeout.
- Proposal hash mismatch.
- Approval rejection.
- Duplicate approval attempts.
- HTTP retry behavior.
- Idempotency headers.
- Approval token handling.
- Workflow status responses.
- Worker registration.

Integration testing should use a Temporal test environment or a dedicated Temporal server and a controlled mock Sovereign Engine endpoint.

## 14. Project structure

```text
sovereign-temporal-bridge/
│
├── src/
│   └── sovereign_bridge/
│       ├── __init__.py
│       ├── __main__.py
│       ├── config.py
│       ├── contracts.py
│       ├── exceptions.py
│       ├── activities.py
│       ├── workflows.py
│       ├── worker.py
│       ├── client.py
│       └── cli.py
│
├── tests/
│
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

## 15. Non-goals

This project is intentionally not:

- A standalone agent runtime.
- An authorization engine.
- A capability authority.
- A cryptographic identity provider.
- A policy management system.
- A replacement for Sovereign Engine.
- A database for authority or delegation records.
- A general-purpose agent framework.

Its purpose is narrower:

**Provide durable, controlled, and location-independent orchestration between external clients, human approval processes, Temporal, and Sovereign Engine.**

## 16. Version

**v0.1.0 — Initial research and integration release**

The initial release establishes:

- Temporal workflow orchestration.
- A dedicated worker process.
- A programmatic workflow client.
- CLI-based submission and approval.
- Durable human approval waiting.
- Proposal hash verification.
- Approval timeout handling.
- HTTP/JSON forwarding.
- Idempotency-aware execution.
- Optional notification delivery.

Future development should preserve the separation between orchestration, transport, and authority.

The bridge should remain replaceable without requiring changes to the Sovereign Engine's underlying authority model.

---

**License:** MIT