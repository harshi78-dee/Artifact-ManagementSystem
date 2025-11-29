"""Upload handlers for multipart and resume functionality."""
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_
from models import MultipartUpload, UploadPart, Artifact, UploadStatus, ArtifactStatus
from storage import StorageManager, calculate_checksum_async, calculate_checksum
from integrity import verify_checksum_async
from schemas import MultipartUploadInit, MultipartUploadPart, MultipartUploadComplete
import aiofiles
from datetime import datetime


class UploadManager:
    """Manages multipart uploads and resume functionality."""
    
    def __init__(self, db: Session):
        self.db = db
        self.storage = StorageManager()
    
    def initiate_upload(self, upload_data: MultipartUploadInit) -> MultipartUpload:
        """Initiate a new multipart upload."""
        upload_id = str(uuid.uuid4())
        
        upload = MultipartUpload(
            id=upload_id,
            name=upload_data.name,
            version=upload_data.version,
            commit_hash=upload_data.commit_hash,
            commit_message=upload_data.commit_message,
            environment=upload_data.environment,
            signature=upload_data.signature,
            metadata_json=upload_data.metadata or {},
            retention_days=upload_data.retention_days,
            total_size=upload_data.total_size,
            chunk_size=upload_data.chunk_size,
            status=UploadStatus.IN_PROGRESS,
        )
        
        self.db.add(upload)
        self.db.commit()
        self.db.refresh(upload)
        
        return upload
    
    async def upload_part(
        self,
        upload_id: str,
        part_number: int,
        content: bytes,
        expected_checksum: str
    ) -> UploadPart:
        """Upload a single part."""
        upload = self.db.query(MultipartUpload).filter(
            MultipartUpload.id == upload_id,
            MultipartUpload.status == UploadStatus.IN_PROGRESS
        ).first()
        
        if not upload:
            raise ValueError(f"Upload {upload_id} not found or not in progress")
        
        # Check if part already exists
        existing_part = self.db.query(UploadPart).filter(
            and_(
                UploadPart.upload_id == upload_id,
                UploadPart.part_number == part_number
            )
        ).first()
        
        if existing_part:
            # Verify existing part checksum matches
            part_path = Path(existing_part.file_path)
            if part_path.exists():
                if await verify_checksum_async(part_path, expected_checksum):
                    return existing_part  # Part already uploaded correctly
                # Part exists but checksum doesn't match, delete and re-upload
                part_path.unlink(missing_ok=True)
        
        # Save part
        part_path = self.storage.get_part_path(upload_id, part_number)
        async with aiofiles.open(part_path, 'wb') as f:
            await f.write(content)
        
        # Verify checksum
        if not await verify_checksum_async(part_path, expected_checksum):
            part_path.unlink(missing_ok=True)
            raise ValueError(f"Checksum verification failed for part {part_number}")
        
        # Create or update part record
        if existing_part:
            existing_part.file_path = str(part_path)
            existing_part.size = len(content)
            existing_part.checksum_sha256 = expected_checksum
            existing_part.uploaded_at = datetime.utcnow()
            part = existing_part
        else:
            part = UploadPart(
                upload_id=upload_id,
                part_number=part_number,
                file_path=str(part_path),
                size=len(content),
                checksum_sha256=expected_checksum
            )
            self.db.add(part)
        
        self.db.commit()
        self.db.refresh(part)
        
        return part
    
    def get_upload_status(self, upload_id: str) -> Optional[MultipartUpload]:
        """Get upload status and list of uploaded parts."""
        return self.db.query(MultipartUpload).filter(
            MultipartUpload.id == upload_id
        ).first()
    
    def get_uploaded_parts(self, upload_id: str) -> List[UploadPart]:
        """Get list of uploaded parts for resume functionality."""
        return self.db.query(UploadPart).filter(
            UploadPart.upload_id == upload_id
        ).order_by(UploadPart.part_number).all()
    
    async def complete_upload(
        self,
        upload_id: str,
        final_checksum: str
    ) -> Artifact:
        """Complete multipart upload and create artifact."""
        upload = self.get_upload_status(upload_id)
        
        if not upload:
            raise ValueError(f"Upload {upload_id} not found")
        
        if upload.status != UploadStatus.IN_PROGRESS:
            raise ValueError(f"Upload {upload_id} is not in progress")
        
        # Get all parts
        parts = self.get_uploaded_parts(upload_id)
        
        if not parts:
            raise ValueError("No parts uploaded")
        
        # Verify all parts are present
        expected_parts = (upload.total_size + upload.chunk_size - 1) // upload.chunk_size
        if len(parts) < expected_parts:
            raise ValueError(f"Missing parts: expected {expected_parts}, got {len(parts)}")
        
        # Combine parts
        artifact_id = str(uuid.uuid4())
        artifact_path = self.storage.get_artifact_path(artifact_id)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        
        total_size = 0
        async with aiofiles.open(artifact_path, 'wb') as outfile:
            for part in sorted(parts, key=lambda p: p.part_number):
                part_path = Path(part.file_path)
                async with aiofiles.open(part_path, 'rb') as infile:
                    while chunk := await infile.read(8192):
                        await outfile.write(chunk)
                        total_size += len(chunk)
        
        # Verify final checksum
        if not await verify_checksum_async(artifact_path, final_checksum):
            artifact_path.unlink(missing_ok=True)
            raise ValueError("Final checksum verification failed")
        
        # Calculate MD5 checksum
        md5_checksum = calculate_checksum(artifact_path, algorithm="md5")
        
        # Verify size
        if total_size != upload.total_size:
            artifact_path.unlink(missing_ok=True)
            raise ValueError(f"Size mismatch: expected {upload.total_size}, got {total_size}")
        
        # Create artifact
        artifact = Artifact(
            id=artifact_id,
            name=upload.name,
            version=upload.version,
            commit_hash=upload.commit_hash,
            commit_message=upload.commit_message,
            environment=upload.environment,
            file_path=str(artifact_path),
            file_size=total_size,
            checksum_sha256=final_checksum,
            checksum_md5=md5_checksum,
            signature=upload.signature,
            status=ArtifactStatus.ACTIVE,
            retention_days=upload.retention_days,
            metadata_json=upload.metadata_json or {}
        )
        
        self.db.add(artifact)
        
        # Update upload status
        upload.status = UploadStatus.COMPLETED
        upload.artifact_id = artifact_id
        upload.completed_at = datetime.utcnow()
        
        # Link parts to artifact
        for part in parts:
            part.artifact_id = artifact_id
        
        self.db.commit()
        self.db.refresh(artifact)
        
        # Cleanup part files
        for part in parts:
            part_path = Path(part.file_path)
            if part_path.exists():
                part_path.unlink(missing_ok=True)
        
        return artifact
    
    def abort_upload(self, upload_id: str):
        """Abort an upload and clean up parts."""
        upload = self.get_upload_status(upload_id)
        
        if not upload:
            return
        
        parts = self.get_uploaded_parts(upload_id)
        
        # Delete part files
        for part in parts:
            part_path = Path(part.file_path)
            if part_path.exists():
                part_path.unlink(missing_ok=True)
        
        # Delete part records
        self.db.query(UploadPart).filter(UploadPart.upload_id == upload_id).delete()
        
        # Update upload status
        upload.status = UploadStatus.ABORTED
        self.db.commit()


