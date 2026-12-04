# Backend Scripts

Reusable utility scripts for development and testing.

## Available Scripts

### generate_jwt_token.py

Generates JWT tokens for testing authenticated API endpoints.

```bash
python scripts/generate_jwt_token.py
python scripts/generate_jwt_token.py --user-id "admin@example.com" --roles "user,admin"
```

### preview_playbook_export.py

Generates the playbook static site from local DB and serves it for browser preview.

```bash
python scripts/preview_playbook_export.py
```

### service_credentials.py

Manages machine credentials (`vzh_svc_...`) for service callers. The secret is printed once on `create` and `rotate`.

```bash
uv run python -m scripts.service_credentials create NAME --scope internal:projects:read
uv run python -m scripts.service_credentials list
uv run python -m scripts.service_credentials revoke NAME
uv run python -m scripts.service_credentials rotate NAME
```

In production the image has no `uv`; run the module with the container's Python (workdir `/app`):

```bash
docker exec hub-backend python -m scripts.service_credentials list
docker exec hub-backend python -m scripts.service_credentials create NAME --scope internal:projects:read
```
