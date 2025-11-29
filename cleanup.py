"""Cleanup tool implementation."""
from datetime import datetime
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import and_
from pathlib import Path
from models import Artifact, ArtifactStatus, ArtifactReference
from retention import RetentionManager
from storage import StorageManager
from schemas import CleanupRequest, CleanupResponse


class CleanupTool:
    """Tool for cleaning up artifacts based on retention policies."""
    
    def __init__(self, db: Session):
        self.db = db
        self.storage = StorageManager()
        self.retention = RetentionManager(db)
    
    def run_cleanup(self, request: CleanupRequest) -> CleanupResponse:
        """Run cleanup process."""
        artifacts_deleted = 0
        artifacts_quarantined = 0
        artifacts_skipped = 0
        total_space_freed = 0
        errors = []
        details = []
        
        # Get expired artifacts
        expired_artifacts = self.retention.get_expired_artifacts(include_referenced=request.force)
        
        # Process each artifact
        for artifact in expired_artifacts[:request.max_deletions]:
            try:
                # Check if artifact is referenced
                has_references = self.db.query(ArtifactReference).filter(
                    ArtifactReference.artifact_id == artifact.id
                ).first() is not None
                
                if has_references and not request.force:
                    artifacts_skipped += 1
                    details.append({
                        "artifact_id": artifact.id,
                        "name": artifact.name,
                        "action": "skipped",
                        "reason": "artifact_has_references"
                    })
                    continue
                
                artifact_path = Path(artifact.file_path)
                file_size = artifact.file_size if artifact_path.exists() else 0
                
                if request.dry_run:
                    action = "would_quarantine" if artifact.status == ArtifactStatus.ACTIVE else "would_delete"
                    details.append({
                        "artifact_id": artifact.id,
                        "name": artifact.name,
                        "action": action,
                        "file_size": file_size
                    })
                    if artifact.status == ArtifactStatus.ACTIVE:
                        artifacts_quarantined += 1
                    else:
                        artifacts_deleted += 1
                        total_space_freed += file_size
                else:
                    if artifact.status == ArtifactStatus.ACTIVE:
                        # Quarantine active artifacts
                        self._quarantine_artifact(artifact)
                        artifacts_quarantined += 1
                        details.append({
                            "artifact_id": artifact.id,
                            "name": artifact.name,
                            "action": "quarantined"
                        })
                    elif artifact.status == ArtifactStatus.QUARANTINED:
                        # Delete quarantined artifacts
                        if self._delete_artifact(artifact):
                            artifacts_deleted += 1
                            total_space_freed += file_size
                            details.append({
                                "artifact_id": artifact.id,
                                "name": artifact.name,
                                "action": "deleted",
                                "file_size": file_size
                            })
                        else:
                            errors.append(f"Failed to delete artifact {artifact.id}")
            except Exception as e:
                errors.append(f"Error processing artifact {artifact.id}: {str(e)}")
        
        return CleanupResponse(
            dry_run=request.dry_run,
            artifacts_deleted=artifacts_deleted,
            artifacts_quarantined=artifacts_quarantined,
            artifacts_skipped=artifacts_skipped,
            total_space_freed=total_space_freed,
            errors=errors,
            details=details
        )
    
    def _quarantine_artifact(self, artifact: Artifact):
        """Move artifact to quarantine."""
        artifact_path = Path(artifact.file_path)
        quarantine_path = self.storage.get_quarantine_path(artifact.id)
        
        if artifact_path.exists():
            quarantine_path.parent.mkdir(parents=True, exist_ok=True)
            artifact_path.rename(quarantine_path)
            artifact.file_path = str(quarantine_path)
        
        artifact.status = ArtifactStatus.QUARANTINED
        artifact.quarantined_at = datetime.utcnow()
        self.db.commit()
    
    def _delete_artifact(self, artifact: Artifact) -> bool:
        """Permanently delete artifact."""
        artifact_path = Path(artifact.file_path)
        
        # Delete file
        if artifact_path.exists():
            try:
                artifact_path.unlink()
            except Exception:
                return False
        
        # Delete database record
        artifact.status = ArtifactStatus.DELETED
        artifact.deleted_at = datetime.utcnow()
        self.db.commit()
        
        return True


