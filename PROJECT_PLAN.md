## 1. Problem Understanding

### 1.1 What is the problem statement in your own words?
Modern CI/CD pipelines need a trustworthy way to capture every build output together with verifiable evidence (metadata, checksums, dependency data, provenance) so releases cannot be tampered with and can be audited later. We are solving the gap between raw file storage and a true artifact ledger that enforces immutability plus supply chain hygiene.

### 1.2 Why does this problem exist or matter?
Engineering teams, release managers, auditors, and security/compliance stakeholders all rely on artifacts to diagnose incidents and ship confidently. Without immutable storage, signed uploads, retention controls, and SBOM/policy checks, organizations risk releasing compromised binaries, losing traceability, or failing regulatory requirements (SOX, FedRAMP, etc.).

### 1.3 Key inputs and expected outputs

| Inputs | Process | Outputs |
| --- | --- | --- |
| Build payload (file stream), metadata (commit/env), signatures, dependency manifests | FastAPI orchestration, checksum/signature validation, SQLAlchemy persistence, storage writes | Stored artifact + metadata record with immutable ID |
| Search/query params (name, env, metadata) | SQL filtering + JSON metadata matching | Filtered artifact list |
| Cleanup requests, retention policies | Policy evaluation, reference checks, quarantine/delete logic | Report of quarantined/deleted artifacts |
| Provenance/SBOM requests | Dependency aggregation, policy evaluation | JSON provenance report, SBOM export, policy verdict |

## 2. Functional Scope

### 2.1 Core features (must-haves)
1. Immutable write-once artifact uploads with checksum + signature validation.
2. Metadata storage & search (commit, environment, custom attributes).
3. Multipart/resumable uploads with integrity validation.
4. Retention policies, quarantine-based soft delete, and cleanup tool that honors references.
5. Provenance reports, dependency manifests, SBOM export, and webhook notifications on publish.

### 2.2 Stretch goals
- UI polish for artifact browsing, filtering, and download links.
- Background job for automatic retention enforcement and webhook retries.
- Integration with real signing (KMS/HSM) and policy-as-code engines (OPA).
- Support for cloud object stores (S3/GCS/Azure Blob) with CDN-backed downloads.

### 2.3 Libraries / tools
- FastAPI + Uvicorn for the API server and docs.
- SQLAlchemy ORM with SQLite (swap-ready for Postgres).
- Pydantic v2 for schema validation; python-multipart for uploads.
- hashlib/cryptography for checksums and mock signing.
- Pytest + pytest-asyncio for test coverage.

## 3. System & Design Thinking

### 3.1 App flow / pipeline
1. Client uploads artifact (single or multipart) + metadata.
2. API streams file to disk, verifies checksum/signature, persists metadata in DB.
3. Retention policies applied, webhook sent, artifact exposed via API/UI.
4. Search/report endpoints query SQL + JSON metadata for analytics.
5. Cleanup tool/quarantine enforces retention while preserving referenced artifacts.

### 3.2 Core data structures / algorithms
- SQL tables for `artifacts`, `dependencies`, `references`, `multipart_uploads`, `retention_policies`, `webhook_events`.
- Hash-based integrity (SHA-256, MD5) and signature stubs.
- Resume logic using part tracking (`upload_parts`) keyed by upload_id + part number.
- Policy evaluation loops (metadata filters, disallowed dependency checks).

### 3.3 Testing strategy
- Unit tests for storage/integrity helpers.
- API tests (pytest-asyncio + httpx) covering uploads, search, retention, cleanup.
- Scenario tests for multipart resume, SBOM export, and policy violations.

## 4. Timeline & Milestones (4 Weeks)

| Week | Planned Deliverables | Mentor Checkpoint |
| --- | --- | --- |
| W1 | Schema design, DB setup, single upload API with write-once semantics | ☐ |
| W2 | Integrity layers (checksums/signatures), multipart resume, attribute search | ☐ |
| W3 | Retention policies, quarantine cleanup, webhook notifications | ☐ |
| W4 | Provenance + SBOM reports, cleanup CLI/tooling, documentation/tests | ☐ |

## 5. Risks & Dependencies

### 5.1 Hardest technical areas
- Getting resumable uploads right (chunk ordering, checksum validation, recovery).
- Ensuring retention/cleanup never deletes referenced artifacts.
- Modeling SBOM/policy logic flexibly for future integration with real scanners.

### 5.2 Needed support
- Mentor guidance on best practices for provenance/SBOM formats.
- Feedback on retention policy semantics and webhook contract expectations.

## 6. Evaluation Readiness

### 6.1 Proof that it works
- API demos (Swagger UI), CLI recordings, and screenshots of the browsing stub.
- Pytest coverage reports and sample provenance/SBOM JSON outputs.
- Optional hosted demo via uvicorn + tunnel for reviewers.

### 6.2 Success metrics
- 100% of uploads enforce immutability (no overwrites, checksum collisions rejected).
- Resume flow passes integrity validation end-to-end.
- Cleanup tool reports zero deletions for referenced artifacts.
- SBOM export/policy endpoint flags all disallowed dependencies in test fixtures.

## 7. Responsibilities

### 7.1 Responsibilities
- Own architecture/design, implement API + storage layers, deliver docs/tests.
- Coordinate reviews, incorporate mentor feedback, and ensure deployment readiness.

