# Security & Privacy Policy

## 1. How Secrets Are Handled

- **Never commit `.env` files**: All database credentials, JWT signing keys (`SECRET_KEY`), internal service keys (`INTERNAL_API_KEY`), and SMTP credentials (`SMTP_USER`, `SMTP_PASSWORD`) must live only in local `.env` files or environment variables.
- **Example templates only**: `backend/.env.example` and `web/.env.example` contain only fake placeholder values.
- **Internal endpoint protection**: `POST /internal/violations` and `POST /internal/gps-check` require a matching `X-API-Key` header checked against `INTERNAL_API_KEY`.

## 2. Biometric, Photo, and CCTV Data Protection

- **Local-only processing**: Passenger registration photos (`backend/uploads/`) and ArcFace embeddings (`ai/models/passenger_embeddings.npy`) stay on the local host and are never uploaded to third-party face APIs.
- **Excluded from Git**: Passenger photos, CCTV clips, evidence clips (`backend/evidence/`), face crops (`ai/debug_out/`), and model weights (`ai/models/`) are blocked by `.gitignore`.
- **Database isolation**: Sensitive CCTV evidence clips and violation records can be isolated in a separate `armor_violations` PostgreSQL database (`VIOLATIONS_DATABASE_URL`).
- **Human-in-the-loop safety**: Low-confidence, occluded, or unmatched faces are never issued automatic challans; they are routed to `needs_review` for a Ticket Collector (TC) to verify.

## 3. Reporting a Security Issue or Leaked Secret

If you discover a security vulnerability or accidentally committed secret:

1. **Do not open a public GitHub issue containing sensitive details.**
2. Contact the project maintainers privately with steps to reproduce.
3. If a secret was committed to Git:
   - **Rotate/revoke the credential immediately** (changing the file in a new commit does not erase git history).
   - Remove the secret from history using `git filter-repo` or BFG Repo-Cleaner before pushing.
