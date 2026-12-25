
# Karya AI

### Your words. Real actions.

A multilingual, action-oriented AI agent that helps people
overcome procrastination by transforming everyday intentions
into executable workflows.

![Status](https://img.shields.io/badge/Status-In%20Development-orange)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![Sarvam](https://img.shields.io/badge/AI-Sarvam%20105B-purple)
![Tests](https://img.shields.io/badge/Tests-230%20Passed-brightgreen)
![Languages](https://img.shields.io/badge/Languages-English%20%7C%20Telugu%20%7C%20Hindi-blue)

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
| Native JSON schema generation | Implemented |
| Action dependency validation | Implemented |
| Multilingual Agent Planner | Implemented |
| English live planning | Verified |
| Telugu live planning | Verified |
| Hindi live planning | Verified |
| Clarification context | Implemented |
| Timezone-aware planning | Implemented |
| Email recipient safety guard | Implemented |
| Partial planning with missing information | Implemented |
| Database and workflow models | Implemented |
| Database migrations | Implemented |
| Automated backend tests | 230 passed |
| Tool Registry | Planned |
| FirstMove Engine | Planned |
| Workflow execution | Planned |
| DOCX document generation | Planned |
| Gmail integration | Planned |
| Google Calendar integration | Planned |
| Multilingual speech-to-text | Planned |
| Multilingual text-to-speech | Planned |
| Responsive web interface | Planned |

## Agent Intelligence

Karya AI uses Sarvam 105B to transform natural language
requests into structured execution plans.

The planning pipeline includes:

- Natural language intent understanding
- Native JSON schema-constrained generation
- Pydantic response validation
- Supported action validation
- Action dependency validation
- Timezone-aware context
- Clarification handling
- Multilingual planning
- Email recipient safety validation

The AI proposes actions rather than directly executing them.

Execution authorization and tool-level validation will
be controlled by the backend.

## FirstMove Engine

The planned FirstMove Engine is a core feature of Karya AI.

It is designed to identify and execute the earliest safe,
meaningful action in a workflow, helping users overcome
the initial barrier of procrastination.

The current planner already supports independent actions
when other parts of a request require clarification.

For example, if a user asks to prepare interview notes
and email them to a friend without providing an email
address, the planner can propose document generation
while requesting the missing recipient information.

Actual execution of these actions is under development.

## Example Use Case

A user asks:

"Prepare Python interview notes, schedule a practice
session tomorrow, and email the notes to my friend."

The intended workflow is:

1. Understand the user's intention.
2. Generate a structured execution plan.
3. Identify missing essential information.
4. Create an interview preparation document.
5. Check calendar availability.
6. Request approval before creating a calendar event.
7. Prepare an email.
8. Request approval before sending the email.
9. Present verified results and downloadable artifacts.

This is the target product experience. Tool execution
and external integrations are currently under development.

## Supported Languages

- English (en-IN)
- Telugu (te-IN)
- Hindi (hi-IN)

Live multilingual planning has been successfully verified
using Sarvam 105B.

User-facing plan content supports the requested language
while preserving important technical terms and identifiers.

Voice integration is an upcoming milestone.

## Live Verification Results

Planner prompt version: 1.2.0

Model: sarvam-105b

| Language | Validation checks | Observed latency | Result |
| --- | --- | --- | --- |
| English | 10/10 | 3592 ms | Passed |
| Telugu | 8/8 | 793 ms | Passed |
| Hindi | 8/8 | 965 ms | Passed |

The English scenario verified document and email planning,
dependency preservation and respect for the instruction
not to send an email.

The Telugu scenario verified native-language planning
and document-generation intent.

The Hindi scenario verified native-language planning,
missing recipient clarification and preservation of
independent document-generation actions.

No generated actions were executed during these tests.

These results represent specific verification scenarios,
not comprehensive multilingual performance benchmarks.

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

- Sarvam 105B - structured multilingual planning
- Sarvam Python SDK
- Native JSON schema response generation
- Saaras - planned speech-to-text
- Bulbul - planned text-to-speech

### Planned Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui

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

    git clone https://github.com/Namburisashank/karya-ai.git
    cd karya-ai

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

Windows PowerShell:

    Copy-Item .env.example .env

Linux or macOS:

    cp .env.example .env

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
- ReDoc: http://127.0.0.1:8000/redoc
- Health: http://127.0.0.1:8000/api/v1/health

## Testing

Run the automated test suite:

    python -m pytest -q

Latest verified result:

    230 passed in 6.32s

Automated tests cover:

- Application schemas
- Database models and constraints
- Sarvam client configuration
- Provider error handling
- LLM response validation
- Structured JSON parsing
- Native JSON schema configuration
- Agent planning
- Multilingual prompt handling
- Clarification context
- Action dependencies
- Email recipient safety
- Invalid and truncated AI responses

## Sarvam Integration Verification

To verify the Sarvam integration without making
a live inference request:

    python -m backend.scripts.verify_sarvam

To explicitly run a live inference request:

    python -m backend.scripts.verify_sarvam --live

## Multilingual Planner Verification

Dry run:

    python -m backend.scripts.verify_agent_planner --scenario english

Live English verification:

    python -m backend.scripts.verify_agent_planner --scenario english --live

Live Telugu verification:

    python -m backend.scripts.verify_agent_planner --scenario telugu --live

Live Hindi verification:

    python -m backend.scripts.verify_agent_planner --scenario hindi --live

Live requests require a valid API key and may consume
Sarvam API credits.

Verification scripts generate and validate execution plans.
They do not execute the proposed actions.

## Security and Responsible AI

### Implemented Controls

- Environment-based secret management
- Structured AI output validation
- Supported action validation
- Action dependency validation
- Rejection of invalid and incomplete AI responses
- Email recipient safety validation
- Separation of planning and execution

### Planned Execution Controls

- Backend-controlled tool authorization
- Tool-specific parameter validation
- Explicit approval for external write operations
- Approval payload verification
- Encrypted OAuth token storage
- Idempotent execution
- User data isolation
- Verified execution results
- Execution audit logs
- Secure artifact downloads

The current application is a local development prototype.

Authentication, execution authorization, external integration
security and production deployment are still under development.

Karya AI is not ready for unrestricted public use.

## Development Roadmap

### Day 1 - Backend Foundation and Agent Intelligence

- [x] Project environment setup
- [x] Backend project structure
- [x] Application configuration
- [x] FastAPI foundation
- [x] Database connection
- [x] Database models, migrations and schemas
- [x] Sarvam AI integration
- [x] Multilingual Agent Planner
- [ ] Tool Registry
- [ ] FirstMove Engine
- [ ] Workflow Execution Engine
- [ ] DOCX document generation
- [ ] Final Day 1 backend verification

### Day 2 - Real-World Integrations

- [ ] Google OAuth
- [ ] Gmail integration
- [ ] Google Calendar integration
- [ ] Approval-controlled external actions

### Day 3 - Frontend and Voice

- [ ] Responsive web interface
- [ ] Workflow visualization
- [ ] Artifact downloads
- [ ] Multilingual speech-to-text
- [ ] Multilingual text-to-speech

### Day 4 - Testing and Deployment

- [ ] End-to-end testing
- [ ] Security verification
- [ ] Backend deployment
- [ ] Frontend deployment

### Day 5 - Demo and Final Submission

- [ ] Demo workflow verification
- [ ] Demo video
- [ ] Final documentation
- [ ] Hackathon submission

## Acknowledgements

Built for the Sarvam Year-End Hackathon 2026.

Powered by Sarvam AI.

- Website: https://www.sarvam.ai
- Documentation: https://docs.sarvam.ai

---

Karya AI - Your words. Real actions.
