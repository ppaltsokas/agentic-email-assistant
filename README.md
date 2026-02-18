# Agentic Email Assistant

A Gradio app that drafts outbound emails with an agentic workflow and sends them via SendGrid after human review.

## What This Project Demonstrates

Following the core ideas from Ed Donner's *AI Engineer Agentic Track*:

- **Agent orchestration:** a manager agent coordinates specialized writer agents.
- **Tool use:** function tools generate a subject and convert text to HTML.
- **Handoff pattern:** the manager hands off to a formatter agent for final packaging.
- **Human-in-the-loop:** two-step UX (`Generate Draft` -> review -> `Send it`).
- **Operational guardrails:** strict JSON parsing, output sanitization, and deterministic HTML theming.

## App Flow

1. You enter context, recipient, and signature text (`Sign as [Insert your name]`).
2. `Generate Draft` runs:
   - Professional writer + casual writer
   - Manager selects best draft
   - Formatter generates subject + HTML
3. You review plain text and HTML preview.
4. `Send it` triggers SendGrid delivery only after manual confirmation.

## Security Notes

- `.env` is excluded from git.
- Use `.env.example` as the template for environment variables.
- Never commit real API keys.
- Rotate keys immediately if they were ever exposed in logs, screenshots, or chat history.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill `.env` with valid values:

- `OPENAI_API_KEY`
- `SENDGRID_API_KEY`
- `SENDER_EMAIL` (must be verified in SendGrid)

## Run

```bash
python email_assistant_app.py
```

Open `http://127.0.0.1:7860`.

## File Overview

- `email_assistant_app.py`: app, agents, tools, orchestration, and send flow.
- `.env.example`: environment template (safe for git).
- `requirements.txt`: Python dependencies.
