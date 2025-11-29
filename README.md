# Artifact Management System

A production-ready artifact storage system with immutable builds, integrity verification, and software supply chain hygiene.

## Features

- **Immutable Storage**: Write-once semantics with verified checksums
- **Signed Uploads**: Mock signature verification for uploads
- **Metadata Management**: Store commit info, environment, checksums, and custom attributes
- **Search**: Query artifacts by attributes and metadata
- **Retention Policies**: Automatic cleanup based on retention rules
- **Soft Delete**: Quarantine deleted artifacts instead of permanent deletion
- **Multipart Uploads**: Resume interrupted uploads with integrity validation
- **Provenance Reports**: Track artifact lineage and dependencies
- **Dependency Manifests**: SBOM export and policy checks
- **Webhooks**: Notifications on artifact publish
- **Cleanup Tool**: Respects retention policies and reference tracking
- **Browsing UI**: Web interface for artifact exploration

## Tech Stack

- FastAPI - Modern async web framework
- SQLAlchemy - ORM for database operations
- SQLite - Database (can be swapped for PostgreSQL)
- Pydantic - Data validation
- pytest - Testing framework

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

Create a `.env` file:

```env
DATABASE_URL=sqlite:///./artifacts.db
STORAGE_PATH=./storage
SECRET_KEY=your-secret-key-here
WEBHOOK_URL=http://localhost:8000/webhooks
RETENTION_DAYS=90
```

## Running the Application

```bash
uvicorn main:app --reload
```

The API will be available at `http://localhost:8000`

API documentation: `http://localhost:8000/docs`

## Project Structure

```
.
├── main.py                 # FastAPI application entry point
├── models.py               # SQLAlchemy database models
├── schemas.py              # Pydantic schemas for API
├── database.py             # Database connection and session management
├── storage.py              # File storage operations
├── upload.py               # Upload handlers (multipart, resume)
├── integrity.py            # Checksum and signature verification
├── retention.py            # Retention policy management
├── cleanup.py              # Cleanup tool implementation
├── webhooks.py             # Webhook notifications
├── provenance.py           # Provenance and dependency tracking
├── sbom.py                 # SBOM export and policy checks
├── static/                 # Static files for UI
├── templates/              # HTML templates
└── tests/                  # Test suite
```

## API Endpoints

### Artifacts
- `POST /api/v1/artifacts/upload` - Upload artifact (with signature)
- `POST /api/v1/artifacts/upload/multipart` - Initiate multipart upload
- `PUT /api/v1/artifacts/upload/multipart/{upload_id}/parts/{part_number}` - Upload part
- `POST /api/v1/artifacts/upload/multipart/{upload_id}/complete` - Complete multipart upload
- `GET /api/v1/artifacts/upload/multipart/{upload_id}` - Get multipart upload status (for resume)
- `GET /api/v1/artifacts/{artifact_id}` - Get artifact metadata
- `GET /api/v1/artifacts` - Search artifacts (with query parameters)
- `POST /api/v1/artifacts/search` - Search artifacts (with request body)
- `DELETE /api/v1/artifacts/{artifact_id}` - Soft delete (quarantine)
- `GET /api/v1/artifacts/{artifact_id}/download` - Download artifact

### Provenance & Dependencies
- `GET /api/v1/artifacts/{artifact_id}/provenance` - Get provenance report
- `GET /api/v1/artifacts/{artifact_id}/dependencies` - Get dependency manifest
- `POST /api/v1/artifacts/{artifact_id}/dependencies` - Add dependencies
- `GET /api/v1/artifacts/{artifact_id}/sbom` - Export SBOM

### Management
- `POST /api/v1/cleanup` - Run cleanup tool
- `GET /api/v1/retention/policies` - List retention policies
- `POST /api/v1/retention/policies` - Create retention policy

### UI
- `GET /` - Browsing UI

## Testing

```bash
pytest tests/ -v
```

## Development Timeline

- **Week 1**: Schema + write-once upload
- **Week 2**: Integrity + resume + search
- **Week 3**: Retention + quarantine + webhooks
- **Week 4**: Provenance + cleaner + docs


