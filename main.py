"""FastAPI application for the Artifact Management System."""
import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiofiles
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from cleanup import CleanupTool
from config import settings
from database import get_db, init_db
from integrity import verify_signature
from models import Artifact, ArtifactReference, ArtifactStatus, RetentionPolicy, UploadStatus
from provenance import ProvenanceManager
from retention import RetentionManager
from sbom import SBOMManager
from schemas import (
    ArtifactResponse,
    ArtifactSearch,
    CleanupRequest,
    CleanupResponse,
    DependencyCreate,
    DependencyResponse,
    MultipartUploadComplete,
    MultipartUploadInit,
    ProvenanceReport,
    RetentionPolicyCreate,
    RetentionPolicyResponse,
    SBOMExport,
    UploadRequest,
)
from storage import StorageManager
from upload import UploadManager
from webhooks import WebhookManager


app = FastAPI(
    title="Artifact Management System",
    description="Immutable artifact storage with provenance, integrity, and retention.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage_manager = StorageManager()


@app.on_event("startup")
def on_startup():
    """Initialize database and storage."""
    init_db()
    Path(settings.storage_path).mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def parse_metadata(metadata: Optional[str]) -> Dict[str, Any]:
    """Parse metadata JSON safely."""
    if metadata in (None, "", {}):
        return {}
    if isinstance(metadata, dict):
        return metadata
    try:
        return json.loads(metadata)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid metadata JSON: {exc}",
        )


async def persist_upload_file(upload_file: UploadFile, artifact_id: str) -> Dict[str, Any]:
    """Persist uploaded file to disk while streaming."""
    artifact_path = storage_manager.get_artifact_path(artifact_id)
    sha256 = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0

    async with aiofiles.open(artifact_path, "wb") as destination:
        while chunk := await upload_file.read(1024 * 1024):
            size += len(chunk)
            if size > settings.max_file_size:
                await upload_file.close()
                artifact_path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Artifact exceeds configured max_file_size",
                )
            await destination.write(chunk)
            sha256.update(chunk)
            md5.update(chunk)

    await upload_file.close()

    return {
        "path": artifact_path,
        "size": size,
        "checksum_sha256": sha256.hexdigest(),
        "checksum_md5": md5.hexdigest(),
        "content_type": upload_file.content_type,
    }


def ensure_write_once(
    db: Session,
    name: str,
    version: str,
    commit_hash: str,
    environment: str,
) -> None:
    """Enforce write-once semantics for artifacts."""
    existing = (
        db.query(Artifact)
        .filter(
            Artifact.name == name,
            Artifact.version == version,
            Artifact.commit_hash == commit_hash,
            Artifact.environment == environment,
            Artifact.status != ArtifactStatus.DELETED,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Artifact already exists for this name/version/commit/environment",
        )


def ensure_checksum_unique(db: Session, checksum: str) -> None:
    """Prevent duplicate uploads by checksum."""
    existing = (
        db.query(Artifact)
        .filter(
            Artifact.checksum_sha256 == checksum,
            Artifact.status != ArtifactStatus.DELETED,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Artifact with identical checksum already exists",
        )


def serialize_artifact_list(artifacts: List[Artifact]) -> List[ArtifactResponse]:
    """Convert ORM models to response schemas."""
    return [ArtifactResponse.model_validate(artifact) for artifact in artifacts]


# ---------------------------------------------------------------------------
# Browsing UI Stub
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def browse_artifacts(
    name: Optional[str] = None,
    version: Optional[str] = None,
    environment: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """Enhanced HTML UI for browsing artifacts with filtering."""
    query = db.query(Artifact).filter(Artifact.status != ArtifactStatus.DELETED)
    
    if name:
        query = query.filter(Artifact.name.contains(name))
    if version:
        query = query.filter(Artifact.version.contains(version))
    if environment:
        query = query.filter(Artifact.environment == environment)
    if status:
        try:
            status_enum = ArtifactStatus(status)
            query = query.filter(Artifact.status == status_enum)
        except ValueError:
            pass
    
    artifacts = query.order_by(Artifact.created_at.desc()).limit(limit).all()
    
    # Get unique environments and statuses for filter dropdowns
    all_artifacts = db.query(Artifact).filter(Artifact.status != ArtifactStatus.DELETED).all()
    environments = sorted(set(a.environment for a in all_artifacts))
    statuses = sorted(set(a.status.value for a in all_artifacts))

    rows = "".join(
        f"""<tr>
            <td><a href="/api/v1/artifacts/{a.id}" target="_blank">{a.id[:8]}...</a></td>
            <td>{a.name}</td>
            <td>{a.version}</td>
            <td>{a.environment}</td>
            <td><code>{a.commit_hash[:7]}</code></td>
            <td><span class="status-{a.status.value}">{a.status.value}</span></td>
            <td>{a.file_size // 1024} KB</td>
            <td>{a.created_at.strftime('%Y-%m-%d %H:%M') if a.created_at else 'N/A'}</td>
            <td>
                <a href="/api/v1/artifacts/{a.id}/download" class="btn-download">Download</a>
                <a href="/api/v1/artifacts/{a.id}/provenance" target="_blank" class="btn-link">Provenance</a>
            </td>
        </tr>"""
        for a in artifacts
    )
    
    env_options = "".join(
        f'<option value="{env}" {"selected" if env == environment else ""}>{env}</option>'
        for env in environments
    )
    
    status_options = "".join(
        f'<option value="{s}" {"selected" if s == status else ""}>{s}</option>'
        for s in statuses
    )
    
    html = f"""
    <!DOCTYPE html>
    <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Artifact Management System - Browser</title>
            <style>
                * {{ margin: 0; padding: 0; box-sizing: border-box; }}
                body {{ 
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
                    background: #f5f5f5;
                    padding: 2rem;
                    color: #333;
                }}
                .container {{ max-width: 1400px; margin: 0 auto; }}
                h1 {{ 
                    color: #2c3e50; 
                    margin-bottom: 0.5rem;
                    font-size: 2rem;
                }}
                .subtitle {{ color: #7f8c8d; margin-bottom: 2rem; }}
                .filters {{
                    background: white;
                    padding: 1.5rem;
                    border-radius: 8px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                    margin-bottom: 1.5rem;
                }}
                .filters form {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                    gap: 1rem;
                    align-items: end;
                }}
                .form-group {{ display: flex; flex-direction: column; }}
                .form-group label {{
                    font-size: 0.875rem;
                    font-weight: 600;
                    color: #555;
                    margin-bottom: 0.25rem;
                }}
                .form-group input, .form-group select {{
                    padding: 0.5rem;
                    border: 1px solid #ddd;
                    border-radius: 4px;
                    font-size: 0.9rem;
                }}
                .btn {{
                    padding: 0.5rem 1rem;
                    background: #3498db;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    cursor: pointer;
                    font-size: 0.9rem;
                    text-decoration: none;
                    display: inline-block;
                }}
                .btn:hover {{ background: #2980b9; }}
                .btn-secondary {{
                    background: #95a5a6;
                    margin-left: 0.5rem;
                }}
                .btn-secondary:hover {{ background: #7f8c8d; }}
                .table-container {{
                    background: white;
                    border-radius: 8px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                    overflow-x: auto;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                }}
                th {{
                    background: #34495e;
                    color: white;
                    padding: 1rem;
                    text-align: left;
                    font-weight: 600;
                    font-size: 0.875rem;
                    text-transform: uppercase;
                    letter-spacing: 0.5px;
                }}
                td {{
                    padding: 0.75rem 1rem;
                    border-bottom: 1px solid #eee;
                }}
                tr:hover {{ background: #f8f9fa; }}
                .status-active {{ 
                    color: #27ae60; 
                    font-weight: 600;
                }}
                .status-quarantined {{ 
                    color: #e67e22; 
                    font-weight: 600;
                }}
                .status-deleted {{ 
                    color: #e74c3c; 
                    font-weight: 600;
                }}
                .btn-download {{
                    background: #27ae60;
                    color: white;
                    padding: 0.25rem 0.5rem;
                    border-radius: 4px;
                    text-decoration: none;
                    font-size: 0.8rem;
                    margin-right: 0.5rem;
                }}
                .btn-download:hover {{ background: #229954; }}
                .btn-link {{
                    color: #3498db;
                    text-decoration: none;
                    font-size: 0.8rem;
                }}
                .btn-link:hover {{ text-decoration: underline; }}
                code {{
                    background: #ecf0f1;
                    padding: 0.2rem 0.4rem;
                    border-radius: 3px;
                    font-family: 'Courier New', monospace;
                    font-size: 0.85rem;
                }}
                .empty-state {{
                    text-align: center;
                    padding: 3rem;
                    color: #7f8c8d;
                }}
                .api-link {{
                    margin-top: 1rem;
                    text-align: center;
                }}
                .api-link a {{
                    color: #3498db;
                    text-decoration: none;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Artifact Management System</h1>
                <p class="subtitle">Browse and manage build artifacts</p>
                
                <div class="filters">
                    <form method="get" action="/">
                        <div class="form-group">
                            <label for="name">Name</label>
                            <input type="text" id="name" name="name" value="{name or ''}" placeholder="Filter by name">
                        </div>
                        <div class="form-group">
                            <label for="version">Version</label>
                            <input type="text" id="version" name="version" value="{version or ''}" placeholder="Filter by version">
                        </div>
                        <div class="form-group">
                            <label for="environment">Environment</label>
                            <select id="environment" name="environment">
                                <option value="">All</option>
                                {env_options}
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="status">Status</label>
                            <select id="status" name="status">
                                <option value="">All</option>
                                {status_options}
                            </select>
                        </div>
                        <div class="form-group">
                            <button type="submit" class="btn">Filter</button>
                            <a href="/" class="btn btn-secondary">Clear</a>
                        </div>
                    </form>
                </div>
                
                <div class="table-container">
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Name</th>
                        <th>Version</th>
                        <th>Environment</th>
                        <th>Commit</th>
                        <th>Status</th>
                                <th>Size</th>
                                <th>Created</th>
                                <th>Actions</th>
                    </tr>
                </thead>
                        <tbody>
                            {rows or '<tr><td colspan="9" class="empty-state">No artifacts found. Upload artifacts via the API.</td></tr>'}
                        </tbody>
            </table>
                </div>
                
                <div class="api-link">
                    <p>API Documentation: <a href="/docs" target="_blank">/docs</a></p>
                </div>
            </div>
        </body>
    </html>
    """
    return HTMLResponse(content=html)


# ---------------------------------------------------------------------------
# Artifact Upload & Retrieval
# ---------------------------------------------------------------------------


@app.post("/api/v1/artifacts/upload", response_model=ArtifactResponse)
async def upload_artifact(
    name: str = Form(...),
    version: str = Form(...),
    commit_hash: str = Form(...),
    commit_message: Optional[str] = Form(None),
    environment: str = Form(...),
    signature: Optional[str] = Form(None),
    metadata: Optional[str] = Form(None),
    retention_days: Optional[int] = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Handle single-shot artifact uploads with write-once semantics."""
    metadata_dict = parse_metadata(metadata)
    upload_req = UploadRequest(
        name=name,
        version=version,
        commit_hash=commit_hash,
        commit_message=commit_message,
        environment=environment,
        signature=signature,
        metadata=metadata_dict,
        retention_days=retention_days,
    )

    ensure_write_once(db, upload_req.name, upload_req.version, upload_req.commit_hash, upload_req.environment)

    artifact_id = str(uuid.uuid4())
    saved = await persist_upload_file(file, artifact_id)

    ensure_checksum_unique(db, saved["checksum_sha256"])

    if not verify_signature(upload_req.signature, saved["checksum_sha256"].encode()):
        Path(saved["path"]).unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid upload signature")

    artifact = Artifact(
        id=artifact_id,
        name=upload_req.name,
        version=upload_req.version,
        commit_hash=upload_req.commit_hash,
        commit_message=upload_req.commit_message,
        environment=upload_req.environment,
        file_path=str(saved["path"]),
        file_size=saved["size"],
        content_type=saved["content_type"],
        checksum_sha256=saved["checksum_sha256"],
        checksum_md5=saved["checksum_md5"],
        signature=upload_req.signature,
        status=ArtifactStatus.ACTIVE,
        retention_days=upload_req.retention_days,
        metadata_json=upload_req.metadata or {},
    )

    retention_manager = RetentionManager(db)
    artifact.expires_at = retention_manager.apply_retention_policy(artifact)

    db.add(artifact)
    db.commit()
    db.refresh(artifact)

    webhook = WebhookManager(db)
    await webhook.notify_artifact_published(artifact)

    return ArtifactResponse.model_validate(artifact)


@app.post("/api/v1/artifacts/upload/multipart", response_model=Dict[str, Any])
def initiate_multipart_upload(
    payload: MultipartUploadInit,
    db: Session = Depends(get_db),
):
    """Start multipart upload and return upload identifier."""
    ensure_write_once(db, payload.name, payload.version, payload.commit_hash, payload.environment)
    upload_manager = UploadManager(db)
    upload = upload_manager.initiate_upload(payload)
    return {
        "upload_id": upload.id,
        "chunk_size": upload.chunk_size,
        "total_size": upload.total_size,
    }


@app.put("/api/v1/artifacts/upload/multipart/{upload_id}/parts/{part_number}", response_model=Dict[str, Any])
async def upload_multipart_part(
    upload_id: str,
    part_number: int,
    checksum_sha256: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload a single part of a multipart upload."""
    content = await file.read()
    await file.close()
    manager = UploadManager(db)
    part = await manager.upload_part(upload_id, part_number, content, checksum_sha256)
    return {"part_number": part.part_number, "size": part.size, "checksum": part.checksum_sha256}


@app.post("/api/v1/artifacts/upload/multipart/{upload_id}/complete", response_model=ArtifactResponse)
async def complete_multipart_upload(
    upload_id: str,
    payload: MultipartUploadComplete,
    db: Session = Depends(get_db),
):
    """Complete multipart upload, verify checksum, and create artifact."""
    manager = UploadManager(db)
    upload = manager.get_upload_status(upload_id)
    if not upload:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found")
    if upload.status != UploadStatus.IN_PROGRESS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Upload is {upload.status}")

    ensure_write_once(db, upload.name, upload.version, upload.commit_hash, upload.environment)
    ensure_checksum_unique(db, payload.checksum_sha256)

    artifact = await manager.complete_upload(upload_id, payload.checksum_sha256)

    retention_manager = RetentionManager(db)
    artifact.expires_at = retention_manager.apply_retention_policy(artifact)
    db.commit()
    db.refresh(artifact)

    webhook = WebhookManager(db)
    await webhook.notify_artifact_published(artifact)

    return ArtifactResponse.model_validate(artifact)


@app.get("/api/v1/artifacts/upload/multipart/{upload_id}", response_model=Dict[str, Any])
def get_multipart_status(upload_id: str, db: Session = Depends(get_db)):
    """Provide resume information for multipart uploads."""
    manager = UploadManager(db)
    upload = manager.get_upload_status(upload_id)
    if not upload:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found")
    parts = manager.get_uploaded_parts(upload_id)
    return {
        "upload_id": upload.id,
        "status": upload.status,
        "total_size": upload.total_size,
        "chunk_size": upload.chunk_size,
        "uploaded_parts": [part.part_number for part in parts],
    }


@app.get("/api/v1/artifacts/{artifact_id}", response_model=ArtifactResponse)
def get_artifact(artifact_id: str, db: Session = Depends(get_db)):
    """Retrieve artifact metadata."""
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if not artifact or artifact.status == ArtifactStatus.DELETED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")
    return ArtifactResponse.model_validate(artifact)


@app.get("/api/v1/artifacts/{artifact_id}/download")
def download_artifact(artifact_id: str, db: Session = Depends(get_db)):
    """Download artifact file contents."""
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if not artifact or artifact.status == ArtifactStatus.DELETED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    file_path = Path(artifact.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="artifact file missing")

    return FileResponse(
        path=file_path,
        media_type=artifact.content_type or "application/octet-stream",
        filename=f"{artifact.name}-{artifact.version}",
    )


@app.get("/api/v1/artifacts", response_model=List[ArtifactResponse])
def search_artifacts_get(
    name: Optional[str] = None,
    version: Optional[str] = None,
    commit_hash: Optional[str] = None,
    environment: Optional[str] = None,
    status: Optional[ArtifactStatus] = None,
    created_after: Optional[datetime] = None,
    created_before: Optional[datetime] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    """Search artifacts via query parameters."""
    query = db.query(Artifact).filter(Artifact.status != ArtifactStatus.DELETED)

    if name:
        query = query.filter(Artifact.name == name)
    if version:
        query = query.filter(Artifact.version == version)
    if commit_hash:
        query = query.filter(Artifact.commit_hash == commit_hash)
    if environment:
        query = query.filter(Artifact.environment == environment)
    if status:
        query = query.filter(Artifact.status == status)
    if created_after:
        query = query.filter(Artifact.created_at >= created_after)
    if created_before:
        query = query.filter(Artifact.created_at <= created_before)

    artifacts = query.offset(offset).limit(limit).all()
    return serialize_artifact_list(artifacts)


@app.post("/api/v1/artifacts/search", response_model=List[ArtifactResponse])
def search_artifacts(payload: ArtifactSearch, db: Session = Depends(get_db)):
    """Search artifacts via metadata and attributes (POST with body)."""
    query = db.query(Artifact).filter(Artifact.status != ArtifactStatus.DELETED)

    if payload.name:
        query = query.filter(Artifact.name == payload.name)
    if payload.version:
        query = query.filter(Artifact.version == payload.version)
    if payload.commit_hash:
        query = query.filter(Artifact.commit_hash == payload.commit_hash)
    if payload.environment:
        query = query.filter(Artifact.environment == payload.environment)
    if payload.status:
        query = query.filter(Artifact.status == payload.status)
    if payload.created_after:
        query = query.filter(Artifact.created_at >= payload.created_after)
    if payload.created_before:
        query = query.filter(Artifact.created_at <= payload.created_before)

    artifacts = query.offset(payload.offset).limit(payload.limit).all()

    if payload.metadata:
        artifacts = [
            artifact
            for artifact in artifacts
            if artifact.metadata_json and all(artifact.metadata_json.get(k) == v for k, v in payload.metadata.items())
        ]

    return serialize_artifact_list(artifacts)


@app.delete("/api/v1/artifacts/{artifact_id}", response_model=ArtifactResponse)
async def soft_delete_artifact(artifact_id: str, db: Session = Depends(get_db)):
    """Soft delete artifacts by moving them into quarantine."""
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if not artifact or artifact.status == ArtifactStatus.DELETED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    reference = db.query(ArtifactReference).filter(ArtifactReference.artifact_id == artifact.id).first()
    if reference:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Artifact is referenced and cannot be deleted")

    if artifact.status == ArtifactStatus.ACTIVE:
        quarantine_path = storage_manager.get_quarantine_path(artifact.id)
        src_path = Path(artifact.file_path)
        if src_path.exists():
            quarantine_path.parent.mkdir(parents=True, exist_ok=True)
            src_path.rename(quarantine_path)
            artifact.file_path = str(quarantine_path)
        artifact.status = ArtifactStatus.QUARANTINED
        artifact.quarantined_at = datetime.utcnow()
        db.commit()

    webhook = WebhookManager(db)
    await webhook.notify_artifact_quarantined(artifact)

    return ArtifactResponse.model_validate(artifact)


# ---------------------------------------------------------------------------
# Dependencies, Provenance, SBOM
# ---------------------------------------------------------------------------


@app.get("/api/v1/artifacts/{artifact_id}/dependencies", response_model=List[DependencyResponse])
def list_dependencies(artifact_id: str, db: Session = Depends(get_db)):
    """List dependency manifest for an artifact."""
    manager = ProvenanceManager(db)
    return manager.get_dependency_manifest(artifact_id)


@app.post("/api/v1/artifacts/{artifact_id}/dependencies", response_model=List[DependencyResponse])
def add_dependencies(
    artifact_id: str,
    dependencies: List[DependencyCreate],
    db: Session = Depends(get_db),
):
    """Attach dependencies to an artifact."""
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if not artifact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    manager = ProvenanceManager(db)
    manager.add_dependencies(artifact_id, [dep.model_dump() for dep in dependencies])
    return manager.get_dependency_manifest(artifact_id)


@app.get("/api/v1/artifacts/{artifact_id}/provenance", response_model=ProvenanceReport)
def get_provenance(artifact_id: str, db: Session = Depends(get_db)):
    """Produce provenance report for an artifact."""
    manager = ProvenanceManager(db)
    try:
        return manager.get_provenance_report(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@app.get("/api/v1/artifacts/{artifact_id}/sbom", response_model=SBOMExport)
def export_sbom(artifact_id: str, db: Session = Depends(get_db)):
    """Export SBOM and policy checks."""
    manager = SBOMManager(db)
    try:
        return manager.export_sbom(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@app.get("/api/v1/artifacts/{artifact_id}/policy", response_model=Dict[str, Any])
def policy_check(artifact_id: str, db: Session = Depends(get_db)):
    """Evaluate dependency policies for an artifact."""
    manager = SBOMManager(db)
    return manager.check_policy(artifact_id)


# ---------------------------------------------------------------------------
# Retention Policies & Cleanup
# ---------------------------------------------------------------------------


@app.get("/api/v1/retention/policies", response_model=List[RetentionPolicyResponse])
def list_retention_policies(db: Session = Depends(get_db)):
    """List retention policies."""
    policies = db.query(RetentionPolicy).order_by(RetentionPolicy.created_at.desc()).all()
    return [RetentionPolicyResponse.model_validate(policy) for policy in policies]


@app.post("/api/v1/retention/policies", response_model=RetentionPolicyResponse, status_code=status.HTTP_201_CREATED)
def create_retention_policy(payload: RetentionPolicyCreate, db: Session = Depends(get_db)):
    """Create a new retention policy."""
    policy = RetentionPolicy(
        name=payload.name,
        description=payload.description,
        retention_days=payload.retention_days,
        environment_pattern=payload.environment_pattern,
        metadata_filter=payload.metadata_filter,
        enabled=payload.enabled,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return RetentionPolicyResponse.model_validate(policy)


@app.post("/api/v1/cleanup", response_model=CleanupResponse)
def run_cleanup(payload: CleanupRequest, db: Session = Depends(get_db)):
    """Run cleanup tool respecting retention and references."""
    tool = CleanupTool(db)
    return tool.run_cleanup(payload)


# ---------------------------------------------------------------------------
# Webhook replay placeholder (stub)
# ---------------------------------------------------------------------------


@app.post("/api/v1/webhooks/replay/{artifact_id}")
async def replay_webhook(artifact_id: str, db: Session = Depends(get_db)):
    """Replay publish webhook for troubleshooting."""
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if not artifact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")
    webhook = WebhookManager(db)
    await webhook.notify_artifact_published(artifact)
    return {"status": "sent"}

