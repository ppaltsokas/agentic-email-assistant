import os
import json
import re

import gradio as gr
import sendgrid
from dotenv import load_dotenv
from openai import OpenAI
from agents import Agent, Runner, function_tool
from sendgrid.helpers.mail import Mail, Email, To, Content


# ---------- Setup ----------
load_dotenv(override=True)

OPENAI_MODEL = "gpt-4o-mini"
client = OpenAI()


def _strip_code_fence(text: str) -> str:
    """Remove a surrounding markdown code fence if present."""
    stripped = (text or "").strip()
    if not stripped.startswith("```"):
        return stripped

    match = re.match(r"^```[a-zA-Z0-9_-]*\n([\s\S]*?)\n```$", stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _resolve_signature(custom_signature: str) -> str:
    """Resolve signature text from the custom UI field."""
    custom = (custom_signature or "").strip()
    return custom or "[Your Name]"


def _apply_signature(text: str, html: str, signature: str) -> tuple[str, str]:
    """Replace placeholder signature tokens in text and html output."""
    sig = signature or "[Your Name]"
    updated_text = (text or "").replace("[Your Name]", sig)
    updated_html = (html or "").replace("[Your Name]", sig)
    return updated_text, updated_html


def _extract_body_inner(html: str) -> str:
    """Extract inner HTML from body if full HTML is provided."""
    match = re.search(r"<body[^>]*>([\s\S]*?)</body>", html, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return html.strip()


def _sanitize_inner_html(inner_html: str) -> str:
    """Remove conflicting inline color/style attrs from model HTML."""
    cleaned = inner_html or ""
    # Strip attributes that frequently override readability in previews/clients.
    cleaned = re.sub(r'\sstyle\s*=\s*(".*?"|\'.*?\')', "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'\scolor\s*=\s*(".*?"|\'.*?\')', "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'\sbgcolor\s*=\s*(".*?"|\'.*?\')', "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'\sclass\s*=\s*(".*?"|\'.*?\')', "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    return cleaned.strip()


def _build_engaging_html(inner_html: str) -> str:
    """Apply a deterministic, accessible color theme for email HTML."""
    safe_inner = inner_html or "<p></p>"
    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"UTF-8\">\n"
        "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">\n"
        "  <title>Email</title>\n"
        "</head>\n"
        "<body style=\"margin:0;padding:24px;background-color:#f4f7fb;color:#1f2937;font-family:Arial,sans-serif;line-height:1.6;\">\n"
        "  <div style=\"max-width:640px;margin:0 auto;background-color:#ffffff;border:1px solid #dbe4f0;border-radius:12px;padding:24px;\">\n"
        f"{safe_inner}\n"
        "  </div>\n"
        "</body>\n"
        "</html>"
    )


def _normalize_email_html(raw_html: str) -> str:
    """Normalize model HTML into a consistent engaging template."""
    cleaned = _strip_code_fence(raw_html)
    inner = _sanitize_inner_html(_extract_body_inner(cleaned))
    return _build_engaging_html(inner)


def _send_html_email_impl(recipient_email: str, subject: str, html_body: str) -> dict[str, str]:
    """Send an HTML email via SendGrid to a specific recipient."""
    api_key = os.environ.get("SENDGRID_API_KEY")
    if not api_key:
        return {"status": "error", "message": "Missing SENDGRID_API_KEY in environment"}

    sender = os.environ.get("SENDER_EMAIL", "").strip()
    if not sender:
        return {"status": "error", "message": "Missing SENDER_EMAIL in environment"}

    try:
        sg = sendgrid.SendGridAPIClient(api_key=api_key)
        from_email = Email(sender)
        to_email = To(recipient_email)
        content = Content("text/html", html_body)
        mail = Mail(from_email, to_email, subject, content).get()
        response = sg.client.mail.send.post(request_body=mail)
        return {"status": "success", "status_code": str(response.status_code)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ---------- Function tools ----------
@function_tool
def write_engaging_subject(email_body: str) -> dict[str, str]:
    """Generate a compelling email subject line for the provided email body."""
    prompt = (
        "Create ONE engaging subject line for this outbound email. "
        "Keep it specific, concise, and professional. Return plain text only.\n\n"
        f"Email body:\n{email_body}"
    )
    resp = client.responses.create(model=OPENAI_MODEL, input=prompt)
    subject = (resp.output_text or "").strip()
    return {"subject": subject}


@function_tool
def convert_to_engaging_html(email_body: str) -> dict[str, str]:
    """Convert plain text email body into clean, engaging HTML email."""
    prompt = (
        "Convert the following email body into clean semantic HTML for an email body. "
        "Do not include <html>, <head>, or <body> tags. "
        "Do not include background colors, random color choices, classes, scripts, or external CSS. "
        "Use only simple tags like <p>, <strong>, <em>, <ul>, <li>, and <br>. Return HTML only.\n\n"
        f"Email body:\n{email_body}"
    )
    resp = client.responses.create(model=OPENAI_MODEL, input=prompt)
    html_body = _normalize_email_html((resp.output_text or "").strip())
    return {"html_body": html_body}


@function_tool
def send_html_email(recipient_email: str, subject: str, html_body: str) -> dict[str, str]:
    """Send an HTML email via SendGrid to a specific recipient."""
    return _send_html_email_impl(recipient_email, subject, html_body)


# ---------- Writer agents ----------
email_assistant1 = Agent(
    name="Professional Email Assistant",
    instructions=(
        "You write highly professional, polished outbound emails. "
        "Clear structure, strong value proposition, credible and concise tone."
    ),
    model=OPENAI_MODEL,
)

email_assistant2 = Agent(
    name="Casual Witty Email Assistant",
    instructions=(
        "You write casual, friendly, witty outbound emails while staying respectful and useful. "
        "Keep it human and engaging, but still goal-oriented."
    ),
    model=OPENAI_MODEL,
)

assistant_tool1 = email_assistant1.as_tool(
    tool_name="email_assistant1",
    tool_description="Write a professional outbound email draft based on user context."
)
assistant_tool2 = email_assistant2.as_tool(
    tool_name="email_assistant2",
    tool_description="Write a casual and witty outbound email draft based on user context."
)


# ---------- Formatter/sender handoff agent ----------
formatter_sender_agent = Agent(
    name="EmailFormatterSender",
    instructions=(
        "You receive a winning plain-text email draft plus send preferences.\n"
        "Steps:\n"
        "1) Call write_engaging_subject on the plain-text draft.\n"
        "2) Call convert_to_engaging_html on the plain-text draft.\n"
        "3) Return STRICT JSON only with keys:\n"
        "   selected_email_text, subject, html_body, send_status, send_message\n"
        "Rules:\n"
        "- Return ONLY a raw JSON object (no markdown fences, no prose).\n"
        "- Do not invent missing values.\n"
        "- This stage drafts only, never send email.\n"
        "- Set send_status='draft_ready' and a short send_message."
    ),
    tools=[write_engaging_subject, convert_to_engaging_html],
    model=OPENAI_MODEL,
    handoff_description="Formats winning email and optionally sends it."
)


# ---------- Manager agent ----------
email_manager = Agent(
    name="EmailManager",
    instructions=(
        "You are an Email Manager.\n"
        "Goal: produce the best final email from user context.\n"
        "Workflow:\n"
        "1) Generate two drafts by calling BOTH tools: email_assistant1 and email_assistant2.\n"
        "2) Evaluate both drafts and select the better one for conversion/usage.\n"
        "3) Handoff ONLY the winning draft and runtime settings to EmailFormatterSender.\n"
        "Rules:\n"
        "- Call each assistant tool exactly once.\n"
        "- Do not call the same assistant tool more than once.\n"
        "- Return control via handoff immediately after selecting one winner."
    ),
    tools=[assistant_tool1, assistant_tool2],
    handoffs=[formatter_sender_agent],
    model=OPENAI_MODEL,
)


def _safe_parse_json(text: str) -> dict[str, str]:
    cleaned = _strip_code_fence(text)
    try:
        return json.loads(cleaned)
    except Exception:
        # Fallback: extract first JSON object from mixed content.
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except Exception:
                pass
        return {
            "selected_email_text": cleaned,
            "subject": "",
            "html_body": "",
            "send_status": "unknown",
            "send_message": "Could not parse strict JSON from agent output."
        }


async def run_email_pipeline(
    user_context: str,
    recipient_email: str,
    custom_signature: str,
) -> tuple[str, str, str, str, str, str, str]:
    recipient_email = (recipient_email or "").strip()
    signature = _resolve_signature(custom_signature)

    manager_input = (
        f"User context/instructions:\n{user_context}\n\n"
        "send_directly=false\n"
        f"recipient_email={recipient_email if recipient_email else '(none)'}\n\n"
        f"Signature requirement: end the email with this exact signature text: {signature}\n\n"
        "Important: final response must come from the handoff agent in strict JSON."
    )

    result = await Runner.run(email_manager, manager_input, max_turns=6)
    raw = result.final_output if isinstance(result.final_output, str) else str(result.final_output)
    parsed = _safe_parse_json(raw)

    selected_email_text = parsed.get("selected_email_text", "")
    subject = parsed.get("subject", "")
    html_body = parsed.get("html_body", "")
    selected_email_text, html_body = _apply_signature(selected_email_text, html_body, signature)
    send_status = parsed.get("send_status", "unknown")
    send_message = parsed.get("send_message", "")

    status_line = f"{send_status}: {send_message}".strip(": ")
    return subject, selected_email_text, html_body, status_line, raw, subject, html_body


def send_final_email(recipient_email: str, subject: str, html_body: str) -> tuple[str, str]:
    recipient = (recipient_email or "").strip()
    if not recipient:
        return "error: Missing recipient email.", "Missing recipient email."
    if not subject.strip():
        return "error: Missing subject. Generate a draft first.", "Missing subject."
    if not html_body.strip():
        return "error: Missing HTML body. Generate a draft first.", "Missing HTML body."

    send_result = _send_html_email_impl(recipient, subject, html_body)
    status = (send_result.get("status") or "unknown").strip()
    message = (
        send_result.get("message")
        or send_result.get("status_code")
        or "No message returned from SendGrid."
    )
    return f"{status}: {message}", json.dumps(send_result)


# ---------- Gradio app ----------
with gr.Blocks(title="Agentic Email Assistant") as demo:
    gr.Markdown("## Agentic Email Assistant (Manager + Tools + Handoff)")

    context_input = gr.Textbox(
        label="Context / Instructions",
        lines=8,
        placeholder="Example: Write a follow-up email to a SaaS CTO about SOC2 automation benefits..."
    )

    with gr.Row():
        recipient_input = gr.Textbox(
            label="Recipient Email (optional)",
            placeholder="name@company.com"
        )
        custom_signature_input = gr.Textbox(
            label="Sign as [Insert your name]",
            placeholder="Your Name"
        )

    run_btn = gr.Button("Generate Draft", variant="primary")
    send_btn = gr.Button("Send it", variant="secondary")

    subject_output = gr.Textbox(label="Final Subject")
    text_output = gr.Textbox(label="Final Plain-Text Email", lines=12)
    html_output = gr.HTML(label="Final HTML Preview")
    status_output = gr.Textbox(label="Send Status")
    raw_output = gr.Textbox(label="Raw Agent Output (debug)", lines=6)
    subject_state = gr.State("")
    html_state = gr.State("")

    run_btn.click(
        fn=run_email_pipeline,
        inputs=[context_input, recipient_input, custom_signature_input],
        outputs=[subject_output, text_output, html_output, status_output, raw_output, subject_state, html_state]
    )

    send_btn.click(
        fn=send_final_email,
        inputs=[recipient_input, subject_state, html_state],
        outputs=[status_output, raw_output]
    )


if __name__ == "__main__":
    demo.launch()