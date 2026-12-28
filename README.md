# Karya AI

### Your words. Real actions.

A multilingual AI agent that transforms everyday intentions into executable workflows and meaningful real-world actions.

![Status](https://img.shields.io/badge/Status-Hackathon%20MVP-blue)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![Next.js](https://img.shields.io/badge/Frontend-Next.js-black)
![Sarvam](https://img.shields.io/badge/AI-Sarvam-purple)
![Tests](https://img.shields.io/badge/Tests-754%20Passed-brightgreen)

## Hackathon

- Event: Sarvam Year-End Hackathon 2026
- Track: Resolution - Stop Procrastinating
- Developer: Namburi Venkata Sai Maruthi Sashank
- Version: 0.1.0
- Status: Functional local MVP

## Problem

People often know what they need to do but struggle to take the first step. Traditional productivity applications provide reminders and suggestions, but users still need to perform the actual work.

## Solution

Karya AI bridges the gap between intention and action through multilingual AI planning, safe workflow execution and verified results.

## Features

- English, Telugu and Hindi support.
- Text and voice-based requests.
- Sarvam 105B structured agent planning.
- FirstMove Engine for safe initial actions.
- Dependency-aware workflow execution.
- Downloadable Word document generation.
- Python code syntax validation.
- Local email preparation.
- Gmail draft creation and approved email sending.
- Google Calendar availability checks.
- Approved calendar event creation.
- Google OAuth integration.
- Multilingual speech-to-text and text-to-speech.
- Localized spoken execution results.
- Workflow history and verified artifacts.

## Sarvam AI Integration

| Product | Purpose |
| --- | --- |
| Sarvam 105B | Planning and document generation |
| Saaras | Multilingual speech-to-text |
| Bulbul | Multilingual text-to-speech |
| Sarvam Python SDK | Provider integration |

## FirstMove Engine

The FirstMove Engine identifies the earliest eligible, safe and meaningful action in a workflow.

For example, Karya AI can generate interview notes even when the recipient information required for a later email action is missing.

External write actions require explicit user approval.

## Workflow

1. Receive a text or voice request.
2. Generate a structured execution plan.
3. Validate parameters and dependencies.
4. Identify the first safe action.
5. Execute supported tools.
6. Request approval for external write operations.
7. Verify execution results.
8. Present downloadable artifacts and spoken summaries.

## Example

Prepare Python interview notes and schedule a one-hour practice session tomorrow at 3 PM.

Karya AI can generate a Word document, check calendar availability, request approval and create the calendar event.

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16.5.3, React 19, TypeScript |
| Styling | Tailwind CSS, shadcn/ui |
| Backend | Python 3.11, FastAPI |
| Database | SQLite, SQLAlchemy, Alembic |
| AI | Sarvam 105B, Saaras, Bulbul |
| Documents | python-docx |
| Integrations | Google OAuth, Gmail API, Calendar API |
| Testing | Pytest, TypeScript, ESLint |

## Project Structure

    backend/
        app/
            agent/
            api/
            core/
            db/
            models/
            schemas/
            services/
            tools/
        alembic/
        scripts/
        tests/
    frontend/
        src/
            app/
            components/
            lib/
    docs/
    requirements.txt
    .env.example
    README.md

## Local Setup

Prerequisites: Python 3.11, Node.js 22.18 or newer compatible LTS, npm, Git and a Sarvam API key.

Clone the repository:

    git clone https://github.com/Namburisashank/karya-ai.git
    cd karya-ai

Create a virtual environment for a fresh installation:

    python -m venv venv
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt

Copy .env.example to .env for a fresh installation and configure SARVAM_API_KEY.

Never overwrite an existing configured environment file.

Initialize the database:

    python -m alembic upgrade head

Start the backend in PowerShell:

    $env:KARYA_DEV_USER_ID = (python -m backend.scripts.init_dev_user).Trim()
    $env:KARYA_DEV_API_TOKEN = (python -c "import secrets; print(secrets.token_hex(32))").Trim()
    Set-Content "$env:TEMP\karya-dev-token.txt" $env:KARYA_DEV_API_TOKEN -NoNewline
    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log

Start the frontend in a separate PowerShell terminal:

    cd frontend
    npm ci
    $env:KARYA_DEV_API_TOKEN = (Get-Content "$env:TEMP\karya-dev-token.txt" -Raw).Trim()
    Remove-Item "$env:TEMP\karya-dev-token.txt"
    $env:KARYA_LOCAL_PROXY_ENABLED = "true"
    $env:KARYA_BACKEND_URL = "http://127.0.0.1:8000/api/v1"
    npm run dev -- --hostname 127.0.0.1

## Local URLs

- Workspace: http://localhost:3000
- Backend: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/v1/health

## Google Integration

Optional Google integrations require a Google Cloud project with Gmail and Calendar APIs enabled, an OAuth web client and an authorized test account.

Configure the JavaScript origin:

    http://localhost:3000

Configure the redirect URI:

    http://localhost:8000/api/v1/connections/google/callback

Configure GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI and GOOGLE_TOKEN_ENCRYPTION_KEY in the backend environment.

Generate the encryption key using Fernet:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Connect the Google account through the Karya AI workspace.

## Testing

Backend:

    python -m pytest backend/tests -q
    python -m pip check

Frontend:

    cd frontend
    npx tsc --noEmit
    npx eslint src
    npm audit
    npm run build

## Verified Results

| Check | Result |
| --- | --- |
| Backend tests | 754 passed |
| Subtests | 51 passed |
| Backend dependencies | No broken requirements |
| TypeScript | Passed |
| ESLint | Passed |
| npm audit | Zero vulnerabilities |
| Production build | Passed |
| Artifact download stress test | 30/30 passed |
| Multilingual document generation | Verified |
| Gmail integration | Verified |
| Calendar integration | Verified |
| Backend speech-to-text | Verified |
| Telugu and Hindi speech playback | Verified |

One known dependency deprecation warning remains.

These results represent development verification, not comprehensive production reliability benchmarks.

## Security

- Structured AI output validation.
- Allowlisted tools and validated parameters.
- Explicit approval for external write actions.
- Approval payload integrity verification.
- Encrypted OAuth token storage.
- User ownership checks.
- Duplicate execution prevention.
- Artifact checksum verification.
- Execution audit logs.
- Server-side secret management.

## Current Limitations

- Development-only authentication and API proxy.
- Public multi-user deployment is not yet supported.
- Google OAuth testing-mode restrictions.
- Intermittent artifact download failures previously observed.
- Generated educational content may require review.
- Browser microphone verification is pending.
- Full interface localization is pending.
- Multi-process execution and crash recovery require further work.
- Some Sarvam model versions require specific account access.

## Roadmap

- Production authentication.
- Secure multi-user deployment.
- PostgreSQL and durable artifact storage.
- Workflow recovery and reliability.
- Full multilingual interface localization.
- Additional productivity tools.

## Acknowledgements

Built for the Sarvam Year-End Hackathon 2026.

Powered by Sarvam AI.

- https://www.sarvam.ai
- https://docs.sarvam.ai

## Developer

Namburi Venkata Sai Maruthi Sashank

B.Tech - Computer Science and Engineering (AI & ML)

GitHub: https://github.com/Namburisashank

---

Karya AI - Your words. Real actions.
