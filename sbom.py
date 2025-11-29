"""SBOM export and policy checks."""
from datetime import datetime
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from models import Artifact, Dependency
from schemas import SBOMExport, DependencyResponse


class SBOMManager:
    """Manages SBOM export and dependency policy checks."""
    
    def __init__(self, db: Session):
        self.db = db
        # Mock disallowed dependencies list
        self.disallowed_dependencies = [
            {"name": "vulnerable-package", "version": "*"},
            {"name": "malicious-lib", "version": "*"},
        ]
    
    def export_sbom(self, artifact_id: str, format: str = "spdx") -> SBOMExport:
        """Export SBOM for an artifact."""
        artifact = self.db.query(Artifact).filter(Artifact.id == artifact_id).first()
        
        if not artifact:
            raise ValueError(f"Artifact {artifact_id} not found")
        
        # Get all dependencies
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
        
        # Check for disallowed dependencies
        disallowed = []
        policy_violations = []
        
        for dep in dependencies:
            if self._is_disallowed(dep):
                if not dep.is_disallowed:
                    dep.is_disallowed = True
                    self.db.commit()
                
                disallowed.append(
                    DependencyResponse(
                        id=dep.id,
                        artifact_id=dep.artifact_id,
                        name=dep.name,
                        version=dep.version,
                        package_type=dep.package_type,
                        license=dep.license,
                        vulnerability_score=dep.vulnerability_score,
                        is_disallowed=True,
                        metadata=dep.metadata_json or {},
                        created_at=dep.created_at
                    )
                )
                policy_violations.append(
                    f"Disallowed dependency: {dep.name}@{dep.version}"
                )
        
        # Check for high vulnerability scores
        for dep in dependencies:
            if dep.vulnerability_score and dep.vulnerability_score >= 7:
                policy_violations.append(
                    f"High vulnerability score ({dep.vulnerability_score}) for {dep.name}@{dep.version}"
                )
        
        return SBOMExport(
            artifact_id=artifact.id,
            artifact_name=artifact.name,
            artifact_version=artifact.version,
            format=format,
            dependencies=dependency_responses,
            disallowed_dependencies=disallowed,
            policy_violations=policy_violations,
            generated_at=datetime.utcnow()
        )
    
    def _is_disallowed(self, dependency: Dependency) -> bool:
        """Check if dependency is disallowed by policy."""
        for disallowed in self.disallowed_dependencies:
            if dependency.name == disallowed["name"]:
                if disallowed["version"] == "*" or dependency.version == disallowed["version"]:
                    return True
        return False
    
    def check_policy(self, artifact_id: str) -> Dict[str, Any]:
        """Check artifact against dependency policies."""
        sbom = self.export_sbom(artifact_id)
        
        return {
            "artifact_id": artifact_id,
            "policy_compliant": len(sbom.policy_violations) == 0,
            "violations": sbom.policy_violations,
            "disallowed_count": len(sbom.disallowed_dependencies),
            "high_vulnerability_count": sum(
                1 for dep in sbom.dependencies
                if dep.vulnerability_score and dep.vulnerability_score >= 7
            )
        }


