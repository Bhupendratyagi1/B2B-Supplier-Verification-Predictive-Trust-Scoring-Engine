# Vendorly — Supplier Trust Registry

A locally hosted supplier due-diligence demo for small procurement teams. It brings supplier profiles, buyer-recorded order outcomes, credential evidence, explainable risk indicators, and shared-identity review signals into one workspace.

## Run it

**Requirements:** Python 3.10 or newer. No packages, external services, API keys, or build step are needed.

From this directory:

```powershell
python server.py
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000). Stop the server with `Ctrl+C`.

The application binds to localhost by default. To use another port:

```powershell
$env:PORT = "8080"
python server.py
```

## Included features

- Buyer and supplier account registration, role selection, password-based login, and logout.
- Passwords stored as salted PBKDF2 hashes; local sessions expire after 14 days.
- Supplier registry with search, trust-level filtering, editable profiles, and CSV export.
- Supplier detail views with explainable trust, quality, and flight-risk indicators.
- Buyer-recorded transactions, delivery dates, quality outcomes, and notes that update supplier history.
- Credential register with issuer/reference/expiry completeness checks and local PDF/PNG/JPG evidence uploads (maximum 5 MB).
- Shared director, address, and internal account-fingerprint relationship signals for manual review.
- Assessment history, recent activity, SQLite persistence, and eight synthetic seed suppliers.
- Responsive dashboard and security headers for the local web application.

## Demo data and limitations

Seed data is synthetic and is created the first time the app starts. The SQLite database and uploaded files are stored in `data/`; keep or remove that folder to retain or reset your local workspace.

Assessments use a transparent local three-model ensemble: logistic regression, Gaussian Naive Bayes, and k-nearest neighbors. The ensemble is implemented with Python's standard library and is not an external AI service or calibrated credit model. Document checks assess entered metadata (issuer, reference, expiry); files are stored and hashed but are not OCR-processed or verified with issuing authorities. Shared-identity matches are based solely on profile fields entered in this app. No external corporate registries, sanctions lists, court records, trade data, web analytics, or buyer networks are queried. A model output or flag is a prompt for investigation, not evidence of wrongdoing.

Accounts sign in to the same shared local registry. Buyer/supplier roles are saved and displayed, but this prototype does not yet separate data by account or enforce role-specific permissions. For production deployment, add organization authorization and tenant isolation, TLS, consent and data-retention controls, malware scanning, audited data-provider integrations, review/appeal workflows, validated representative training data, model calibration and monitoring, and legal/privacy review. Do not enter sensitive bank account numbers or confidential third-party data into this demo.

## API overview

All endpoints are served by the same local Python process. Account registration, login, and the health check are public; registry APIs require a valid login session:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| POST | `/api/auth/register` | Create an account with buyer or supplier role |
| POST | `/api/auth/login` | Sign in and start a local session |
| POST | `/api/auth/logout` | End the current session |
| GET | `/api/auth/session` | Check the current login |
| GET | `/api/dashboard` | Dashboard metrics, suppliers, activity, and recent transactions |
| GET | `/api/suppliers?q=&band=` | Search/filter the supplier registry |
| GET | `/api/suppliers/{id}` | Supplier detail, documents, transactions, and assessments |
| POST | `/api/suppliers` | Add supplier |
| PATCH | `/api/suppliers/{id}` | Edit supplier profile |
| POST | `/api/suppliers/{id}/assess` | Save a score snapshot |
| POST | `/api/suppliers/{id}/documents` | Record credential metadata and optional base64 evidence |
| GET | `/api/documents/{id}/download` | Download a locally stored evidence file |
| GET | `/api/transactions` | List transaction history |
| POST | `/api/transactions` | Record a buyer-reported transaction outcome |
| GET | `/api/relationships` | Shared-identity signals from current supplier profiles |

This project is a functional local prototype, not a decentralized network: it has no blockchain, distributed consensus, external identity source, or production-ready ML service.


