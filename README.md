
# Karya AI

### Your words. Real actions.

A multilingual, action-oriented AI agent that helps people
overcome procrastination by transforming everyday intentions
into executable workflows.

![Status](https://img.shields.io/badge/Status-In%20Development-orange)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![Sarvam](https://img.shields.io/badge/AI-Sarvam%20105B-purple)
![Tests](https://img.shields.io/badge/Tests-153%20Passed-brightgreen)

## Hackathon

- Event: Sarvam Year-End Hackathon 2026
- Track: Resolution - Stop Procrastinating
- Project: Karya AI
- Developer: Namburi Venkata Sai Maruthi Sashank

## The Problem

People often know what they need to do but struggle to
take the first step.

Traditional productivity applications organize tasks,
send reminders and provide suggestions, but users
still need to perform the work themselves.

Karya AI aims to bridge the gap between intention
and action.

## Our Solution

Karya AI is designed to understand everyday requests,
create structured execution plans and perform supported
tasks with appropriate safety controls and user approvals.

Instead of simply telling users what to do, Karya AI
aims to help them get started and complete meaningful work.

## Key Features

| Feature | Status |
| --- | --- |
| Sarvam 105B integration | Implemented |
| Structured AI planning | Implemented |
| Action dependency validation | Implemented |
| Multilingual text preservation | Implemented |
| Clarification context | Implemented |
| Timezone-aware planning | Implemented |
| Database and workflow models | Implemented |
| Automated backend tests | 153 passed |
| Tool Registry | Planned |
| FirstMove Engine | Planned |
| Workflow execution | Planned |
| DOCX document generation | Planned |
| Gmail integration | Planned |
| Google Calendar integration | Planned |
| Multilingual speech-to-text | Planned |
| Multilingual text-to-speech | Planned |
| Responsive web interface | Planned |

## FirstMove Engine

The planned FirstMove Engine is a core feature of Karya AI.

It is designed to identify and execute the earliest safe,
meaningful action in a workflow, helping users overcome
the initial barrier of procrastination.

External actions will require appropriate user approval.

## Example Use Case

A user asks:

"Prepare Python interview notes, schedule a practice
session tomorrow, and email the notes to my friend."

The intended workflow is:

1. Understand the user's intention.
2. Generate a structured execution plan.
3. Create an interview preparation document.
4. Check calendar availability.
5. Request approval before creating a calendar event.
6. Prepare an email.
7. Request approval before sending the email.
8. Present verified results and downloadable artifacts.

This is the target product experience. Tool execution
and external integrations are currently under development.

## Supported Languages

- English
- Telugu
- Hindi

Multilingual text preservation has been tested.
Live multilingual planning and voice integration
are upcoming milestones.

## Technology Stack

### Backend

- Python 3.11
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- SQLite
- Pytest

### Artificial Intelligence

- Sarvam 105B - structured planning
- Saaras - planned speech-to-text
- Bulbul - planned text-to-speech

### Planned Frontend

- Next.js
- TypeScript
- Tailwind CSS

### Planned Integrations

- Gmail API
- Google Calendar API
- Google OAuth
- Python DOCX

## Project Structure

    karya-ai/
    |-- backend/
    |   |-- alembic/
    |   |-- app/
    |   |   |-- agent/
    |   |   |-- api/
    |   |   |-- core/
    |   |   |-- db/
    |   |   |-- models/
    |   |   |-- schemas/
    |   |   |-- services/
    |   |   |-- tools/
    |   |   `-- main.py
    |   |-- scripts/
    |   `-- tests/
    |-- .env.example
    |-- .gitignore
    |-- alembic.ini
    |-- pytest.ini
    |-- requirements.txt
    `-- README.md

## Getting Started

### Prerequisites

- Python 3.11
- Git
- Sarvam API key

### 1. Clone the repository

Clone this repository using its GitHub URL and
open the project directory.

### 2. Create a virtual environment

    python -m venv venv

Activate on Windows PowerShell:

    .\venv\Scripts\Activate.ps1

Activate on Linux or macOS:

    source venv/bin/activate

### 3. Install dependencies

    python -m pip install -r requirements.txt

### 4. Configure environment variables

Copy .env.example to .env.

Add your own Sarvam API key:

    SARVAM_API_KEY=your_sarvam_api_key

Never commit your actual API key.

### 5. Initialize the database

    python -m alembic upgrade head

### 6. Start the backend

    python -m uvicorn backend.app.main:app --reload

### 7. Access the API

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/v1/health

## Testing

Run the automated test suite:

    python -m pytest -q

Current verified result:

    153 passed

To verify the Sarvam integration without making
a live inference request:

    python -m backend.scripts.verify_sarvam

To explicitly run a live inference request:

    python -m backend.scripts.verify_sarvam --live

Live requests require a valid API key and may consume
Sarvam API credits.

## Security and Responsible AI

Karya AI is being developed with the following principles:

- Environment-based secret management
- Structured AI output validation
- Explicit action allowlisting
- Dependency-aware execution
- User approval for external actions
- Verified execution results
- User data isolation
- Protection against unauthorized actions

Execution authorization and external integration security
are still under development.

The current application is a local development prototype
and is not ready for unrestricted public use.

## Development Roadmap

- Day 1: Backend foundation and agent intelligence
- Day 2: Real-world tool integrations
- Day 3: Frontend and multilingual voice
- Day 4: Testing and deployment
- Day 5: Demo and final submission

## Acknowledgements

Built for the Sarvam Year-End Hackathon 2026.

Powered by Sarvam AI.

https://www.sarvam.ai

https://docs.sarvam.ai

---

Karya AI - Your words. Real actions.
