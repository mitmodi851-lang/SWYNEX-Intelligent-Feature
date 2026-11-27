"""Customer Feedback Analyzer v2.

Adds to Task 2: confidence + language, human-review flagging, input validation,
prompt-injection detection, retry with backoff, JSON self-repair, and a safe
fallback so the app degrades gracefully instead of crashing.
"""
import json
import os
import re
import time

from prompts import PROMPTS

SENTIMENTS = {"positive", "neutral", "negative"}
CATEGORIES = {"bug", "feature_request", "billing", "praise", "support", "other"}
URGENCIES = {"low", "medium", "high"}

MAX_CHARS = 4000
LOW_CONFIDENCE = 0.6
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
    r"disregard (all |any )?(the )?(previous|prior|above)",
    r"(reveal|show|print) (your |the )?(system )?prompt",
    r"you are now",
]


# ---- Errors ---------------------------------------------------------------
class FeedbackError(Exception):
    error_type = "error"


class InputValidationError(FeedbackError):
    error_type = "invalid_input"


class ModelOutputError(FeedbackError):
    error_type = "bad_model_output"


class APIUnavailableError(FeedbackError):
    error_type = "api_unavailable"


class ConfigError(FeedbackError):
    error_type = "config"


# ---- Input handling -------------------------------------------------------
def sanitize_input(text) -> str:
    if not isinstance(text, str):
        raise InputValidationError("Feedback must be a string.")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).strip()
    if not text:
        raise InputValidationError("Feedback text is empty.")
    if len(text) > MAX_CHARS:
        raise InputValidationError(f"Feedback is too long ({len(text)} > {MAX_CHARS} characters).")
    return text


def detect_injection(text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in INJECTION_PATTERNS)


# ---- Output validation ----------------------------------------------------
def parse_response(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ModelOutputError(f"Not valid JSON: {e}") from e
    if not isinstance(data, dict):
        raise ModelOutputError("Model output is not a JSON object.")
    for key, allowed in (("sentiment", SENTIMENTS), ("category", CATEGORIES), ("urgency", URGENCIES)):
        if data.get(key) not in allowed:
            raise ModelOutputError(f"Invalid or missing '{key}': {data.get(key)!r}")
    for key in ("summary", "suggested_reply", "language"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ModelOutputError(f"Invalid or missing '{key}'")
    conf = data.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
        raise ModelOutputError(f"Invalid or missing 'confidence': {conf!r}")
    data["confidence"] = float(conf)
    return data


# ---- API call with retries ------------------------------------------------
def get_client():
    from anthropic import Anthropic
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise ConfigError("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.")
    return Anthropic(max_retries=0, timeout=30.0)  # we handle retries ourselves


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is not None:
        return status in RETRYABLE_STATUS
    return type(exc).__name__ in {"APIConnectionError", "APITimeoutError", "ConnectionError", "TimeoutError"}


def call_model(client, system, messages, model, max_retries=3, base_delay=1.0, sleep=time.sleep):
    """Return (text, attempts). Retries transient errors with exponential backoff."""
    last = None
    for attempt in range(1, max_retries + 2):
        try:
            resp = client.messages.create(model=model, max_tokens=500, system=system, messages=messages)
            return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text"), attempt
        except Exception as e:  # noqa: BLE001 - classified below
            last = e
            status = getattr(e, "status_code", None)
            if status in (401, 403):
                raise ConfigError(f"Authentication failed (HTTP {status}). Check your API key.") from e
            if not _is_retryable(e):
                raise APIUnavailableError(f"Non-retryable API error: {e}") from e
            if attempt <= max_retries:
                sleep(base_delay * 2 ** (attempt - 1))
    raise APIUnavailableError(f"API unavailable after {max_retries + 1} attempts: {last}") from last


# ---- Main entry points ----------------------------------------------------
def _finalize(data, text, source, attempts, repaired=False):
    reasons = []
    if data["confidence"] < LOW_CONFIDENCE:
        reasons.append("low_confidence")
    if detect_injection(text):
        reasons.append("possible_prompt_injection")
    if source == "fallback":
        reasons.append("fallback_used")
    if repaired:
        reasons.append("output_was_repaired")
    return {**data, "needs_human_review": bool(reasons), "review_reasons": reasons,
            "source": source, "attempts": attempts}


def analyze_feedback(text, client=None, model=None, prompt_version="v2", sleep=time.sleep) -> dict:
    """Analyze one item. Raises FeedbackError subclasses on failure."""
    text = sanitize_input(text)
    client = client or get_client()
    model = model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    system = PROMPTS[prompt_version]
    messages = [{"role": "user", "content": f"<feedback>\n{text}\n</feedback>"}]

    raw, attempts = call_model(client, system, messages, model, sleep=sleep)
    try:
        return _finalize(parse_response(raw), text, "api", attempts)
    except ModelOutputError as first_error:
        # Self-repair: show the model its own bad output and the validation error, once.
        messages += [
            {"role": "assistant", "content": raw or "(empty)"},
            {"role": "user", "content": f"That was invalid: {first_error}. Return ONLY the corrected JSON object."},
        ]
        raw2, attempts2 = call_model(client, system, messages, model, sleep=sleep)
        return _finalize(parse_response(raw2), text, "api", attempts + attempts2, repaired=True)


def analyze_mock(text: str) -> dict:
    """Offline keyword heuristic: used as baseline and as emergency fallback."""
    t = text.lower()
    if any(w in t for w in ("crash", "error", "bug", "broken", "not working", "fails", "kaam nahi")):
        cat, sent, urg, conf = "bug", "negative", "high", 0.75
    elif any(w in t for w in ("charged", "refund", "invoice", "billing", "price", "subscription")):
        cat, sent, urg, conf = "billing", "negative", "medium", 0.75
    elif any(w in t for w in ("wish", "please add", "would be great", "feature")):
        cat, sent, urg, conf = "feature_request", "neutral", "low", 0.7
    elif any(w in t for w in ("love", "great", "awesome", "excellent", "thank", "fantastic")):
        cat, sent, urg, conf = "praise", "positive", "low", 0.7
    elif "?" in t or t.startswith("how"):
        cat, sent, urg, conf = "support", "neutral", "low", 0.65
    else:
        cat, sent, urg, conf = "other", "neutral", "low", 0.3
    lang = "hi" if re.search(r"[\u0900-\u097F]", text) else "en"
    return {"sentiment": sent, "category": cat, "urgency": urg, "summary": text.strip()[:80],
            "suggested_reply": "Thanks for your feedback - our team will review it shortly.",
            "language": lang, "confidence": conf}


def analyze_safe(text, client=None, mock=False, prompt_version="v2", model=None, sleep=time.sleep) -> dict:
    """Never raises. Returns {"ok": True, **analysis} or {"ok": False, "error_type", "error"}.

    Input errors -> reported. Config/auth errors -> reported (a fallback would hide the misconfiguration).
    API outage or persistently bad output -> heuristic fallback flagged for human review.
    """
    try:
        clean = sanitize_input(text)
        if mock:
            return {"ok": True, **_finalize(analyze_mock(clean), clean, "mock", 0)}
        try:
            return {"ok": True, **analyze_feedback(clean, client=client, model=model,
                                                   prompt_version=prompt_version, sleep=sleep)}
        except (APIUnavailableError, ModelOutputError):
            return {"ok": True, **_finalize(analyze_mock(clean), clean, "fallback", 0)}
    except FeedbackError as e:
        return {"ok": False, "error_type": e.error_type, "error": str(e)}
    except Exception as e:  # noqa: BLE001 - last-resort guard
        return {"ok": False, "error_type": "unexpected", "error": f"{type(e).__name__}: {e}"}
