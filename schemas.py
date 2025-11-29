"""Pydantic schemas for API request/response validation."""
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Dict, List, Any
from datetime import datetime
from enum import Enum


class ArtifactStatus(str, Enum):
    """Artifact status."""
    ACTIVE = "active"
    QUARANTINED = "quarantined"
    DELETED = "deleted"


class UploadRequest(BaseModel):
    """Request schema for artifact upload."""
    name: str = Field(..., description="Artifact name")
    version: str = Field(..., description="Artifact version")
    commit_hash: str = Field(..., description="Git commit hash")
    commit_message: Optional[str] = Field(None, description="Commit message")
    environment: str = Field(..., description="Build environment (e.g., prod, staging)")
    signature: Optional[str] = Field(None, description="Mock signature for upload verification")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional metadata")
    retention_days: Optional[int] = Field(None, description="Custom retention period in days")


class MultipartUploadInit(BaseModel):
    """Initialize multipart upload."""
    name: str
    version: str
    commit_hash: str
    commit_message: Optional[str] = None
    environment: str
    total_size: int = Field(..., gt=0, description="Total file size in bytes")
    chunk_size: int = Field(default=5242880, description="Chunk size in bytes (default 5MB)")
    signature: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)
    retention_days: Optional[int] = None


class MultipartUploadPart(BaseModel):
    """Upload a part of multipart upload."""
    part_number: int = Field(..., ge=1)
    checksum_sha256: str = Field(..., description="SHA256 checksum of the part")


class MultipartUploadComplete(BaseModel):
    """Complete multipart upload."""
    checksum_sha256: str = Field(..., description="SHA256 checksum of complete file")


class ArtifactResponse(BaseModel):
    """Artifact response schema."""
    id: str
    name: str
    version: str
    commit_hash: str
    commit_message: Optional[str]
    environment: str
    file_size: int
    content_type: Optional[str]
    checksum_sha256: str
    checksum_md5: Optional[str]
    status: ArtifactStatus
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime]
    quarantined_at: Optional[datetime]
    retention_days: Optional[int]
    expires_at: Optional[datetime]
    metadata: Dict[str, Any] = Field(default_factory=dict, alias="metadata_json")
    
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ArtifactSearch(BaseModel):
    """Artifact search query."""
    name: Optional[str] = None
    version: Optional[str] = None
    commit_hash: Optional[str] = None
    environment: Optional[str] = None
    status: Optional[ArtifactStatus] = None
    metadata: Optional[Dict[str, Any]] = None
    created_after: Optional[datetime] = None
    created_before: Optional[datetime] = None
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class DependencyCreate(BaseModel):
    """Create dependency entry."""
    name: str
    version: str
    package_type: Optional[str] = None
    license: Optional[str] = None
    vulnerability_score: Optional[int] = Field(None, ge=0, le=10)
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)


class DependencyResponse(BaseModel):
    """Dependency response schema."""
    id: int
    artifact_id: str
    name: str
    version: str
    package_type: Optional[str]
    license: Optional[str]
    vulnerability_score: Optional[int]
    is_disallowed: bool
    metadata: Dict[str, Any] = Field(default_factory=dict, alias="metadata_json")
    created_at: datetime
    
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ProvenanceReport(BaseModel):
    """Provenance report response."""
    artifact_id: str
    artifact_name: str
    artifact_version: str
    commit_hash: str
    environment: str
    build_timestamp: datetime
    dependencies: List[DependencyResponse]
    build_metadata: Dict[str, Any]
    integrity_verified: bool


class SBOMExport(BaseModel):
    """SBOM export response."""
    artifact_id: str
    artifact_name: str
    artifact_version: str
    format: str  # e.g., "spdx", "cyclonedx"
    dependencies: List[DependencyResponse]
    disallowed_dependencies: List[DependencyResponse]
    policy_violations: List[str]
    generated_at: datetime


class RetentionPolicyCreate(BaseModel):
    """Create retention policy."""
    name: str
    description: Optional[str] = None
    retention_days: int = Field(..., gt=0)
    environment_pattern: Optional[str] = None
    metadata_filter: Optional[Dict[str, Any]] = None
    enabled: bool = True


class RetentionPolicyResponse(BaseModel):
    """Retention policy response."""
    id: int
    name: str
    description: Optional[str]
    retention_days: int
    environment_pattern: Optional[str]
    metadata_filter: Optional[Dict[str, Any]]
    enabled: bool
    created_at: datetime
    
    model_config = ConfigDict(from_attributes=True)


class CleanupRequest(BaseModel):
    """Cleanup tool request."""
    dry_run: bool = Field(default=True, description="If true, only report what would be deleted")
    force: bool = Field(default=False, description="Force cleanup even if artifacts are referenced")
    max_deletions: int = Field(default=1000, ge=1, le=10000)


class CleanupResponse(BaseModel):
    """Cleanup tool response."""
    dry_run: bool
    artifacts_deleted: int
    artifacts_quarantined: int
    artifacts_skipped: int
    total_space_freed: int  # bytes
    errors: List[str]
    details: List[Dict[str, Any]]


