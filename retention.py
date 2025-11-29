"""Retention policy management."""
from datetime import datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from models import Artifact, RetentionPolicy, ArtifactStatus
from config import settings


class RetentionManager:
    """Manages artifact retention policies."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def apply_retention_policy(self, artifact: Artifact) -> Optional[datetime]:
        """Apply retention policy to artifact and return expiration date."""
        # Check custom retention
        if artifact.retention_days:
            return datetime.utcnow() + timedelta(days=artifact.retention_days)
        
        # Check matching policies
        policies = self.db.query(RetentionPolicy).filter(
            RetentionPolicy.enabled == True
        ).all()
        
        for policy in policies:
            if self._policy_matches(artifact, policy):
                return datetime.utcnow() + timedelta(days=policy.retention_days)
        
        # Default retention
        return datetime.utcnow() + timedelta(days=settings.retention_days)
    
    def _policy_matches(self, artifact: Artifact, policy: RetentionPolicy) -> bool:
        """Check if artifact matches retention policy."""
        # Check environment pattern
        if policy.environment_pattern:
            if policy.environment_pattern not in artifact.environment:
                return False
        
        # Check metadata filter
        if policy.metadata_filter:
            artifact_metadata = artifact.metadata_json or {}
            for key, value in policy.metadata_filter.items():
                if artifact_metadata.get(key) != value:
                    return False
        
        return True
    
    def get_expired_artifacts(self, include_referenced: bool = False) -> List[Artifact]:
        """Get artifacts that have expired."""
        from models import ArtifactReference
        
        query = self.db.query(Artifact).filter(
            and_(
                Artifact.status == ArtifactStatus.ACTIVE,
                Artifact.expires_at.isnot(None),
                Artifact.expires_at <= datetime.utcnow()
            )
        )
        
        if not include_referenced:
            # Exclude artifacts with references
            referenced_ids = [ref.artifact_id for ref in self.db.query(ArtifactReference.artifact_id).distinct().all()]
            if referenced_ids:
                query = query.filter(~Artifact.id.in_(referenced_ids))
        
        return query.all()
    
    def update_expiration_dates(self):
        """Update expiration dates for artifacts without them."""
        artifacts = self.db.query(Artifact).filter(
            and_(
                Artifact.status == ArtifactStatus.ACTIVE,
                Artifact.expires_at.is_(None)
            )
        ).all()
        
        for artifact in artifacts:
            artifact.expires_at = self.apply_retention_policy(artifact)
        
        self.db.commit()


