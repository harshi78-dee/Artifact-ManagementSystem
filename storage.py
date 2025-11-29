"""File storage operations."""
import os
import hashlib
import aiofiles
from pathlib import Path
from typing import BinaryIO, Optional
from config import settings


class StorageManager:
    """Manages artifact file storage."""
    
    def __init__(self, base_path: Optional[str] = None):
        self.base_path = Path(base_path or settings.storage_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
    
    def get_artifact_path(self, artifact_id: str) -> Path:
        """Get storage path for an artifact."""
        # Use first 2 chars of ID for directory structure
        subdir = artifact_id[:2]
        dir_path = self.base_path / subdir
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path / artifact_id
    
    def get_part_path(self, upload_id: str, part_number: int) -> Path:
        """Get storage path for an upload part."""
        parts_dir = self.base_path / "parts" / upload_id
        parts_dir.mkdir(parents=True, exist_ok=True)
        return parts_dir / f"part_{part_number}"
    
    async def save_file(self, file_path: Path, content: BinaryIO) -> int:
        """Save file content and return size."""
        size = 0
        async with aiofiles.open(file_path, 'wb') as f:
            while chunk := await content.read(8192):
                await f.write(chunk)
                size += len(chunk)
        return size
    
    async def read_file(self, file_path: Path) -> bytes:
        """Read file content."""
        async with aiofiles.open(file_path, 'rb') as f:
            return await f.read()
    
    def file_exists(self, file_path: Path) -> bool:
        """Check if file exists."""
        return file_path.exists() and file_path.is_file()
    
    def get_file_size(self, file_path: Path) -> int:
        """Get file size."""
        return file_path.stat().st_size
    
    def delete_file(self, file_path: Path) -> bool:
        """Delete file."""
        try:
            if file_path.exists():
                file_path.unlink()
                return True
            return False
        except Exception:
            return False
    
    def get_quarantine_path(self, artifact_id: str) -> Path:
        """Get quarantine storage path."""
        quarantine_dir = self.base_path / "quarantine"
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        subdir = artifact_id[:2]
        dir_path = quarantine_dir / subdir
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path / artifact_id


def calculate_checksum(file_path: Path, algorithm: str = "sha256") -> str:
    """Calculate file checksum."""
    hash_obj = hashlib.sha256() if algorithm == "sha256" else hashlib.md5()
    
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(4096), b''):
            hash_obj.update(chunk)
    
    return hash_obj.hexdigest()


async def calculate_checksum_async(file_path: Path, algorithm: str = "sha256") -> str:
    """Calculate file checksum asynchronously."""
    hash_obj = hashlib.sha256() if algorithm == "sha256" else hashlib.md5()
    
    async with aiofiles.open(file_path, 'rb') as f:
        while chunk := await f.read(4096):
            hash_obj.update(chunk)
    
    return hash_obj.hexdigest()


def calculate_checksum_from_bytes(data: bytes, algorithm: str = "sha256") -> str:
    """Calculate checksum from bytes."""
    hash_obj = hashlib.sha256() if algorithm == "sha256" else hashlib.md5()
    hash_obj.update(data)
    return hash_obj.hexdigest()


