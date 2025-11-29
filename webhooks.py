"""Webhook notification system."""
import httpx
import json
from typing import Dict, Any, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from models import WebhookEvent, Artifact
from config import settings


class WebhookManager:
    """Manages webhook notifications."""
    
    def __init__(self, db: Session):
        self.db = db
        self.webhook_url = settings.webhook_url
    
    async def send_webhook(self, event_type: str, artifact: Artifact, payload: Optional[Dict[str, Any]] = None):
        """Send webhook notification."""
        if not self.webhook_url:
            return  # Webhooks disabled
        
        webhook_payload = {
            "event_type": event_type,
            "artifact_id": artifact.id,
            "artifact_name": artifact.name,
            "artifact_version": artifact.version,
            "commit_hash": artifact.commit_hash,
            "environment": artifact.environment,
            "timestamp": datetime.utcnow().isoformat(),
            **(payload or {})
        }
        
        # Log webhook event
        webhook_event = WebhookEvent(
            artifact_id=artifact.id,
            event_type=event_type,
            payload=webhook_payload,
            status="pending"
        )
        self.db.add(webhook_event)
        self.db.commit()
        
        # Send webhook asynchronously
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    self.webhook_url,
                    json=webhook_payload,
                    headers={"Content-Type": "application/json"}
                )
                
                webhook_event.status = "sent" if response.is_success else "failed"
                webhook_event.attempts += 1
                webhook_event.sent_at = datetime.utcnow()
        except Exception as e:
            webhook_event.status = "failed"
            webhook_event.attempts += 1
        
        self.db.commit()
    
    async def notify_artifact_published(self, artifact: Artifact):
        """Notify when artifact is published."""
        await self.send_webhook("artifact.published", artifact)
    
    async def notify_artifact_deleted(self, artifact: Artifact):
        """Notify when artifact is deleted."""
        await self.send_webhook("artifact.deleted", artifact)
    
    async def notify_artifact_quarantined(self, artifact: Artifact):
        """Notify when artifact is quarantined."""
        await self.send_webhook("artifact.quarantined", artifact)


