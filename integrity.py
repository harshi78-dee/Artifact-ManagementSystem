"""Integrity verification for artifacts."""
import hashlib
from typing import Optional
from pathlib import Path
from storage import calculate_checksum, calculate_checksum_async


def verify_signature(signature: Optional[str], artifact_data: bytes) -> bool:
    """
    Mock signature verification.
    In production, this would verify cryptographic signatures.
    """
    if signature is None:
        return True  # Allow unsigned uploads if signature not provided
    
    # Mock verification: check if signature is a valid hex string
    try:
        # In real implementation, this would verify against a public key
        # For now, just validate format
        if len(signature) >= 64:  # Minimum signature length
            return True
        return False
    except Exception:
        return False


def verify_checksum(file_path: Path, expected_checksum: str, algorithm: str = "sha256") -> bool:
    """Verify file checksum."""
    try:
        actual_checksum = calculate_checksum(file_path, algorithm)
        return actual_checksum.lower() == expected_checksum.lower()
    except Exception:
        return False


async def verify_checksum_async(file_path: Path, expected_checksum: str, algorithm: str = "sha256") -> bool:
    """Verify file checksum asynchronously."""
    try:
        actual_checksum = await calculate_checksum_async(file_path, algorithm)
        return actual_checksum.lower() == expected_checksum.lower()
    except Exception:
        return False


def verify_checksum_from_bytes(data: bytes, expected_checksum: str, algorithm: str = "sha256") -> bool:
    """Verify checksum from bytes."""
    hash_obj = hashlib.sha256() if algorithm == "sha256" else hashlib.md5()
    hash_obj.update(data)
    actual_checksum = hash_obj.hexdigest()
    return actual_checksum.lower() == expected_checksum.lower()


