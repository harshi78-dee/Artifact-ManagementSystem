"""Provenance and dependency tracking."""
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from models import Artifact, Dependency
from schemas import ProvenanceReport, DependencyResponse


class ProvenanceManager:
    """Manages artifact provenance and dependency tracking."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_provenance_report(self, artifact_id: str) -> ProvenanceReport:
        """Generate provenance report for an artifact."""
        artifact = self.db.query(Artifact).filter(Artifact.id == artifact_id).first()
        
        if not artifact:
            raise ValueError(f"Artifact {artifact_id} not found")
        
        # Get dependencies
        dependencies = self.db.query(Dependency).filter(
            Dependency.artifact_id == artifact_id
        ).all()
        
        dependency_responses = [
            DependencyResponse(
                id=dep.id,
                artifact_id=dep.artifact_id,
                name=dep.name,
                version=dep.version,
                package_type=dep.package_type,
                license=dep.license,
                vulnerability_score=dep.vulnerability_score,
                is_disallowed=dep.is_disallowed,
                metadata=dep.metadata_json or {},
                created_at=dep.created_at
            )
            for dep in dependencies
        ]
        
        # Verify integrity (simplified check)
        integrity_verified = artifact.checksum_sha256 is not None and artifact.signature is not None
        
        return ProvenanceReport(
            artifact_id=artifact.id,
            artifact_name=artifact.name,
            artifact_version=artifact.version,
            commit_hash=artifact.commit_hash,
            environment=artifact.environment,
            build_timestamp=artifact.created_at,
            dependencies=dependency_responses,
            build_metadata=artifact.metadata_json or {},
            integrity_verified=integrity_verified
        )
    
    def add_dependencies(self, artifact_id: str, dependencies: List[Dict[str, Any]]):
        """Add dependencies to an artifact."""
        artifact = self.db.query(Artifact).filter(Artifact.id == artifact_id).first()
        
        if not artifact:
            raise ValueError(f"Artifact {artifact_id} not found")
        
        for dep_data in dependencies:
            dependency = Dependency(
                artifact_id=artifact_id,
                name=dep_data["name"],
                version=dep_data["version"],
                package_type=dep_data.get("package_type"),
                license=dep_data.get("license"),
                vulnerability_score=dep_data.get("vulnerability_score"),
                metadata_json=dep_data.get("metadata", {})
            )
            self.db.add(dependency)
        
        self.db.commit()
    
    def get_dependency_manifest(self, artifact_id: str) -> List[DependencyResponse]:
        """Get dependency manifest for an artifact."""
        dependencies = self.db.query(Dependency).filter(
            Dependency.artifact_id == artifact_id
        ).all()
        
        return [
            DependencyResponse(
                id=dep.id,
                artifact_id=dep.artifact_id,
                name=dep.name,
                version=dep.version,
                package_type=dep.package_type,
                license=dep.license,
                vulnerability_score=dep.vulnerability_score,
                is_disallowed=dep.is_disallowed,
                metadata=dep.metadata_json or {},
                created_at=dep.created_at
            )
            for dep in dependencies
        ]


