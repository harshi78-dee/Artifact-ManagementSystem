"""SQLAlchemy database models."""
from sqlalchemy import (
    Column,
    String,
    Integer,
    DateTime,
    Boolean,
    Text,
    ForeignKey,
    JSON,
    Enum as SQLEnum,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime
import enum
from database import Base


class ArtifactStatus(str, enum.Enum):
    """Artifact status enumeration."""
    ACTIVE = "active"
    QUARANTINED = "quarantined"
    DELETED = "deleted"


class UploadStatus(str, enum.Enum):
    """Multipart upload status."""
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ABORTED = "aborted"


class Artifact(Base):
    """Artifact model - immutable build artifacts."""
    __tablename__ = "artifacts"
    
    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    version = Column(String, nullable=False, index=True)
    commit_hash = Column(String, nullable=False, index=True)
    commit_message = Column(Text)
    environment = Column(String, nullable=False, index=True)
    file_path = Column(String, nullable=False, unique=True)
    file_size = Column(Integer, nullable=False)
    content_type = Column(String)
    
    # Integrity
    checksum_sha256 = Column(String, nullable=False, unique=True, index=True)
    checksum_md5 = Column(String, index=True)
    signature = Column(Text)  # Mock signature data
    
    # Status and lifecycle
    status = Column(SQLEnum(ArtifactStatus), default=ArtifactStatus.ACTIVE, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    quarantined_at = Column(DateTime(timezone=True), nullable=True)
    
    # Retention
    retention_days = Column(Integer, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    
    # Metadata
    metadata_json = Column(JSON, default=dict)
    
    # Relationships
    dependencies = relationship("Dependency", back_populates="artifact", cascade="all, delete-orphan")
    references = relationship("ArtifactReference", foreign_keys="ArtifactReference.artifact_id", back_populates="artifact")
    upload_parts = relationship("UploadPart", back_populates="artifact", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Artifact(id={self.id}, name={self.name}, version={self.version})>"


class Dependency(Base):
    """Dependency model - tracks artifact dependencies."""
    __tablename__ = "dependencies"
    
    id = Column(Integer, primary_key=True, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False, index=True)
    version = Column(String, nullable=False)
    package_type = Column(String)  # e.g., npm, maven, pip
    license = Column(String)
    vulnerability_score = Column(Integer, nullable=True)
    is_disallowed = Column(Boolean, default=False, index=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    artifact = relationship("Artifact", back_populates="dependencies")
    
    def __repr__(self):
        return f"<Dependency(name={self.name}, version={self.version})>"


class ArtifactReference(Base):
    """Tracks references to artifacts (prevents deletion of referenced artifacts)."""
    __tablename__ = "artifact_references"
    
    id = Column(Integer, primary_key=True, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True)
    referrer_type = Column(String, nullable=False)  # e.g., "build", "deployment", "test"
    referrer_id = Column(String, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    artifact = relationship("Artifact", foreign_keys=[artifact_id], back_populates="references")
    
    def __repr__(self):
        return f"<ArtifactReference(artifact_id={self.artifact_id}, referrer={self.referrer_type}:{self.referrer_id})>"


class MultipartUpload(Base):
    """Multipart upload tracking."""
    __tablename__ = "multipart_uploads"
    
    id = Column(String, primary_key=True, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=True)
    name = Column(String, nullable=False, index=True)
    version = Column(String, nullable=False, index=True)
    commit_hash = Column(String, nullable=False, index=True)
    commit_message = Column(Text)
    environment = Column(String, nullable=False, index=True)
    signature = Column(Text)
    metadata_json = Column(JSON, default=dict)
    retention_days = Column(Integer, nullable=True)
    total_size = Column(Integer, nullable=False)
    chunk_size = Column(Integer, nullable=False)
    status = Column(SQLEnum(UploadStatus), default=UploadStatus.IN_PROGRESS, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    
    parts = relationship("UploadPart", back_populates="upload", cascade="all, delete-orphan")
    artifact = relationship("Artifact", foreign_keys=[artifact_id])
    
    def __repr__(self):
        return f"<MultipartUpload(id={self.id}, status={self.status})>"


class UploadPart(Base):
    """Individual part of a multipart upload."""
    __tablename__ = "upload_parts"
    
    id = Column(Integer, primary_key=True, index=True)
    upload_id = Column(String, ForeignKey("multipart_uploads.id", ondelete="CASCADE"), nullable=False, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=True)
    part_number = Column(Integer, nullable=False)
    file_path = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    checksum_sha256 = Column(String, nullable=False)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    upload = relationship("MultipartUpload", back_populates="parts")
    artifact = relationship("Artifact", foreign_keys=[artifact_id])
    
    __table_args__ = (
        UniqueConstraint("upload_id", "part_number", name="uq_upload_part_number"),
    )
    
    def __repr__(self):
        return f"<UploadPart(upload_id={self.upload_id}, part_number={self.part_number})>"


class RetentionPolicy(Base):
    """Retention policy configuration."""
    __tablename__ = "retention_policies"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, unique=True, index=True)
    description = Column(Text)
    retention_days = Column(Integer, nullable=False)
    environment_pattern = Column(String)  # Pattern to match environments
    metadata_filter = Column(JSON)  # Filter by metadata
    enabled = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    def __repr__(self):
        return f"<RetentionPolicy(name={self.name}, retention_days={self.retention_days})>"


class WebhookEvent(Base):
    """Webhook event log."""
    __tablename__ = "webhook_events"
    
    id = Column(Integer, primary_key=True, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type = Column(String, nullable=False, index=True)  # e.g., "artifact.published", "artifact.deleted"
    payload = Column(JSON, nullable=False)
    status = Column(String, nullable=False)  # "pending", "sent", "failed"
    attempts = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    
    def __repr__(self):
        return f"<WebhookEvent(event_type={self.event_type}, status={self.status})>"


