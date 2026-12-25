import re
import json
import os
import requests
import ipaddress
import socket

from urllib.parse import urlparse
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
MAX_URL_RESPONSE_BYTES = 2 * 1024 * 1024

REQUIRED_PAYMENT_PATTERNS = (
    re.compile(
        r"\b(?:must|need to|have to|are required to)\s+pay\b(?!\s+attention\b)[^\n.;]{0,80}"
        r"(?:\b(?:fee|fees|registration|application|joining|administrative|admin|inr|rs\.?|rupees?)\b|₹|\$\s*\d)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bpay\b(?!\s+attention\b)[^\n.;]{0,80}"
        r"\b(?:fee|fees|registration|application|joining|administrative|admin)\b[^\n.;]{0,40}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:registration|application|joining|administrative|admin)\s+fee\b"
        r"[^\n.;]{0,70}\b(?:is\s+)?(?:required|mandatory|payable|charged|must be paid)\b",
        re.IGNORECASE,
    ),
)
OPTIONAL_SERVICE_FEE_CONTEXT = re.compile(
    r"\b(?:optional|if you choose|if desired|if requested)\b[^\n.;]{0,80}"
    r"\b(?:certificate|certification|training|service|fee)\b"
    r"|\b(?:certificate|certification|training|service)\b[^\n.;]{0,80}"
    r"\b(?:optional|if you choose|if desired|if requested)\b",
    re.IGNORECASE,
)
NO_PAYMENT_REQUIRED = re.compile(
    r"\bno\s+(?:(?:application|registration|joining|administrative|admin)\s+)?fee\b"
    r"[^.;]{0,30}\b(?:is\s+)?(?:not\s+)?(?:required|mandatory|payable)\b"
    r"|\bno payment(?: is)? required\b|\bfree to apply\b|\bdoes not require payment\b"
    r"|\b(?:fee|payment)\s+(?:is\s+)?not\s+(?:required|mandatory|payable)\b",
    re.IGNORECASE,
)
UNSUPPORTED_FEE_ADVICE = re.compile(
    r"\b(?:posting|offer|message|document|opportunity|application)\s+"
    r"(?:requests?|requires?|asks? for|demands?)\s+(?:an?\s+)?"
    r"(?:upfront\s+|administrative\s+|registration\s+|application\s+|joining\s+)?fee\b"
    r"|\b(?:mandatory|required|must|need to)\s+pay\b",
    re.IGNORECASE,
)


class URLResponseTooLarge(Exception):
    """Raised when a retrieved page exceeds the in-memory response limit."""


def _read_bounded_response(response):
    """Read a streamed response into Requests' normal text interface, with a byte cap."""
    content_length = response.headers.get("Content-Length", "")
    try:
        if content_length and int(content_length) > MAX_URL_RESPONSE_BYTES:
            raise URLResponseTooLarge
    except ValueError:
        pass

    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_URL_RESPONSE_BYTES:
            raise URLResponseTooLarge
        chunks.append(chunk)

    response._content = b"".join(chunks)
    response._content_consumed = True

SCAM_TEMPLATE_MARKERS = {
    "Welcome letter language": r"welcome letter",
    "Batch code": r"batch code",
    "Annexure A/B": r"annexure\s*[-–]\s*[ab]",
    "Enrolment confirmation request": r"to confirm your enrol?ment",
    "Flexible joining date": r"flexible joining date",
    "Instant selection language": r"selected for the internship program",
    "Referral incentive": r"refer\s+(a\s+)?friend",
    "Referral bonus/reward": r"referral\s+(bonus|reward|code)",
}

def check_structural_pattern(text):
    text_l = text.lower()

    hits = [
        label
        for label, pattern in SCAM_TEMPLATE_MARKERS.items()
        if re.search(pattern, text_l)
    ]

    return {
        "flag": len(hits) >= 2,
        "matched": hits
    }

def check_technical_signals(text):
    email_match = re.search(
        r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+',
        text
    )

    if not email_match:
        return {
            "flag": False,
            "note": "no contact email found in text"
        }

    domain = email_match.group(0).split('@')[-1]

    generic = domain.lower() in [
        "gmail.com",
        "yahoo.com",
        "outlook.com",
        "hotmail.com"
    ]

    return {
        "flag": generic,
        "note": f"contact via {domain}"
    }


def detect_required_payment_evidence(text):
    """Return exact text spans that explicitly require an opportunity-related payment."""
    text = text or ""
    spans = []
    for pattern in REQUIRED_PAYMENT_PATTERNS:
        for match in pattern.finditer(text or ""):
            separators = ".!?;\n"
            left = max((text.rfind(separator, 0, match.start()) for separator in separators), default=-1) + 1
            right_candidates = [text.find(separator, match.end()) for separator in separators]
            right_candidates = [position for position in right_candidates if position >= 0]
            right = min(right_candidates) if right_candidates else len(text)
            sentence = text[left:right]
            if OPTIONAL_SERVICE_FEE_CONTEXT.search(sentence):
                continue
            denial = NO_PAYMENT_REQUIRED.search(sentence)
            if denial and left + denial.start() <= match.start() and left + denial.end() >= match.end():
                continue
            spans.append((match.start(), match.end()))

    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return [text[start:end].strip() for start, end in merged]


def _evidence_overlaps(left, right):
    left = " ".join((left or "").split()).casefold()
    right = " ".join((right or "").split()).casefold()
    if not left or not right:
        return False
    if left in right or right in left:
        return True
    left_words = left.split()
    right_words = right.split()
    left_ngrams = {" ".join(left_words[index:index + 5]) for index in range(len(left_words) - 4)}
    right_ngrams = {" ".join(right_words[index:index + 5]) for index in range(len(right_words) - 4)}
    return bool(left_ngrams & right_ngrams)

def validate_url(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False, "Only HTTP and HTTPS URLs are allowed."

        if not parsed.hostname:
            return False, "Invalid URL."

        hostname = parsed.hostname.lower()

        if hostname in {
            "localhost",
            "localhost.localdomain"
        }:
            return False, "Local URLs are not allowed."

        try:
            addresses = socket.getaddrinfo(
                hostname,
                None,
                type=socket.SOCK_STREAM
            )

            for address in addresses:
                ip = ipaddress.ip_address(address[4][0])

                if (
                    ip.is_private
                    or ip.is_loopback
                    or ip.is_link_local
                    or ip.is_multicast
                    or ip.is_reserved
                    or ip.is_unspecified
                ):
                    return False, "Private or internal network URLs are not allowed."

        except socket.gaierror:
            return False, "Could not resolve the URL."

        return True, ""

    except Exception:
        return False, "Invalid URL."

def safe_get(url, timeout=8):
    valid, error = validate_url(url)

    if not valid:
        raise ValueError(error)

    response = requests.get(
        url,
        timeout=timeout,
        headers={
            "User-Agent": "ScamCheck/1.1 (opportunity risk analysis)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.8",
        },
        allow_redirects=False,
        stream=True,
    )
    # Status and headers are available without consuming the body. Preserve the
    # real HTTP failure even when an error page is oversized or malformed.
    if 300 <= response.status_code < 400 or response.status_code >= 400:
        response.close()
        return response

    try:
        _read_bounded_response(response)
    except Exception:
        response.close()
        raise
    response.close()
    return response


def _http_retrieval_error(response, source_kind="website"):
    status = response.status_code
    if 300 <= status < 400:
        return f"The {source_kind} returned a redirect (HTTP {status}); redirects are not followed for security."
    if status in (401, 403):
        return f"The {source_kind} denied automated access (HTTP {status}). Paste the relevant text or try another URL."
    if status == 429:
        return f"The {source_kind} rate-limited retrieval (HTTP 429). Try again later or paste the relevant text."
    if status >= 400:
        return f"The {source_kind} returned HTTP {status}. Check the URL or paste the relevant text."
    return None


def scrape_generic_page_result(url):
    """Retrieve public HTML without following redirects and report why extraction failed."""
    from bs4 import BeautifulSoup

    try:
        response = safe_get(url)
    except URLResponseTooLarge:
        return {"text": None, "error": "The website response is larger than ScamCheck's 2 MB retrieval limit. Paste the relevant page text instead."}
    except ValueError as exc:
        return {"text": None, "error": f"URL blocked: {exc}"}
    except requests.Timeout:
        return {"text": None, "error": "The website retrieval timed out. Paste the relevant page text or try again later."}
    except requests.RequestException as exc:
        reason = "The website could not be reached. Check the URL or paste the relevant page text."
        if isinstance(exc, requests.ConnectionError):
            reason = "A connection to the website could not be established. Check the URL or paste the relevant page text."
        return {"text": None, "error": reason}

    http_error = _http_retrieval_error(response)
    if http_error:
        return {"text": None, "error": http_error, "http_status": response.status_code}

    content_type = response.headers.get("Content-Type", "").lower()
    if content_type and not any(kind in content_type for kind in ("text/html", "application/xhtml+xml", "text/plain")):
        return {
            "text": None,
            "error": f"The website returned unsupported content ({content_type.split(';', 1)[0]}). Only readable web pages can be checked.",
            "http_status": response.status_code,
        }

    try:
        soup = BeautifulSoup(response.text, "html.parser")
        scripts_present = bool(soup.find("script"))
        page_title = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
        body_text = soup.get_text(separator=" ", strip=True)
        blocked_markers = ("access denied", "request blocked", "verify you are human", "captcha required")
        if any(marker in page_title or marker in body_text[:1000].lower() for marker in blocked_markers):
            return {"text": None, "error": "The website returned an access-blocked or verification page. Paste the relevant text instead."}

        for tag in soup(("script", "style", "nav", "footer", "noscript")):
            tag.decompose()
        extracted = soup.get_text(separator=" ", strip=True)[:5000]
    except Exception:
        return {"text": None, "error": "The website response could not be parsed as readable HTML."}

    if len(extracted.strip()) < 80:
        if scripts_present:
            return {
                "text": None,
                "error": "The page returned too little server-rendered text and may require JavaScript. Paste the relevant text instead.",
                "http_status": response.status_code,
            }
        return {
            "text": None,
            "error": "The page did not contain enough readable text (at least 80 characters are required).",
            "http_status": response.status_code,
        }
    return {"text": extracted, "error": None, "http_status": response.status_code}

def scrape_google_form(url):
    try:
        resp = safe_get(url)
        http_error = _http_retrieval_error(resp, "Google Form")
        if http_error:
            return {
                "flag": False,
                "error": http_error,
                "all_questions": [],
                "matched_fields": []
            }

        content_type = resp.headers.get("Content-Type", "").lower()
        if content_type and not any(kind in content_type for kind in ("text/html", "application/xhtml+xml")):
            return {
                "flag": False,
                "error": f"Google Form returned unsupported content ({content_type.split(';', 1)[0]}).",
                "all_questions": [],
                "matched_fields": [],
            }

        match = re.search(
            r'FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\]);',
            resp.text,
            re.DOTALL
        )

        if not match:
            return {
                "flag": False,
                "error": "Google Form fields could not be extracted. The form may be restricted, require sign-in, or use a format ScamCheck cannot read; paste its questions instead.",
                "all_questions": [],
                "matched_fields": []
            }

        raw = match.group(1)

        questions = re.findall(
            r'"([^"]{5,200})"',
            raw
        )

        questions = list(dict.fromkeys(
            q.strip()
            for q in questions
            if q.strip()
        ))

        if not questions:
            return {"flag": False, "error": "No form questions could be extracted.", "all_questions": [], "matched_fields": []}

        evidence_patterns = {
            "Payment screenshot requested": [
                "payment screenshot",
                "screenshot of payment",
                "payment proof"
            ],
            "Transaction/UTR details requested": [
                "transaction id",
                "transaction number",
                "utr number",
                "utr",
                "transaction details"
            ],
            "Amount paid requested": [
                "amount paid",
                "payment amount",
                "amount you paid"
            ],
            "Bank details requested": [
                "bank account",
                "account number",
                "bank details"
            ],
            "Registration fee requested": [
                "registration fee",
                "registration fees",
                "application fee",
                "joining fee"
            ],
            "Referral code requested": [
                "referral code",
                "refer a friend"
            ]
        }

        matched_fields = []

        for question in questions:
            question_lower = question.lower()

            for label, terms in evidence_patterns.items():
                if any(term in question_lower for term in terms):
                    matched_fields.append({
                        "signal": label,
                        "evidence": question
                    })

        return {
            "flag": len(matched_fields) > 0,
            "matched_fields": matched_fields,
            "all_questions": questions[:15]
        }

    except requests.Timeout:
        return {
            "flag": False,
            "error": "Google Form retrieval timed out. Try again later or provide the form questions as text.",
            "all_questions": [],
            "matched_fields": [],
        }

    except requests.RequestException:
        return {
            "flag": False,
            "error": "Google Form could not be reached. Check the URL or provide the form questions as text.",
            "all_questions": [],
            "matched_fields": []
        }

    except ValueError as e:
        return {
            "flag": False,
            "error": str(e),
            "all_questions": [],
            "matched_fields": []
        }

    except URLResponseTooLarge:
        return {
            "flag": False,
            "error": "The Google Form response is larger than ScamCheck's 2 MB retrieval limit. Paste its questions instead.",
            "all_questions": [],
            "matched_fields": [],
        }

    except Exception:
        return {
            "flag": False,
            "error": "Unexpected error while reading the form.",
            "all_questions": [],
            "matched_fields": []
        }
        
def scrape_generic_page(url):
    """Compatibility helper returning page text or None; use detailed result for UI errors."""
    return scrape_generic_page_result(url).get("text")

def call_groq_contextual(text, a_result, b_result, source_context=None):
    prompt = f"""You are analyzing a job, internship, scholarship, or recruitment posting.

Your job is to identify contextual risk signals using ONLY evidence explicitly present in the provided posting or form evidence.

Do not invent facts.
Do not assume an organization is fraudulent.
Do not treat Gmail, a Google Form, or any single weak signal as proof of fraud.

Pre-computed structural signal:
{json.dumps(a_result)}

Pre-computed technical signal:
{json.dumps(b_result)}

Analyze these contextual dimensions:

1. payment_context:
   - none
   - disclosed-optional-certificate-or-service-fee
   - required-registration-or-administrative-fee
   - reasonable-refundable-official
   - suspicious-personal-account

2. urgency_language:
   - normal
   - artificial-pressure

3. description_specificity:
   - concrete-duties
   - vague-buzzwords

4. recruitment_process:
   - real-interview-mentioned
   - instant-selection-no-process

5. referral_incentive:
   - none
   - present

Evidence rules:

- Every item in flags_triggered MUST include the exact evidence or a faithful short quote from the posting.
- When source records are provided, cite the source IDs that directly contain the quoted evidence. Never infer an ID from source type or name alone.
- Do not create a flag unless the posting contains supporting evidence.
- Treat an explicitly required registration, application, joining, or administrative fee as a warning and quote the exact requirement.
- Do not treat a price list alone, or a fee explicitly tied only to an optional certificate or service, as a required opportunity fee.
- A fee finding alone is a warning for verification; do not call it fraud without other supporting evidence.
- If evidence is insufficient, do not flag it.
- Keep explanations concise.
- The follow_up_question must ask for something the applicant can independently verify.

Return JSON only:

{{
  "contextual_flag": true or false,
  "flags_triggered": [
    "signal: evidence from posting"
  ],
  "finding_sources": [
    {{"finding": "the exact matching flags_triggered item", "source_ids": ["source-id"]}}
  ],
  "follow_up_question": "one specific verification question",
  "advice": "1-2 sentences based only on the available evidence"
}}

Posting and extracted evidence (source IDs and names are evidence labels, not opportunity content):

\"\"\"{source_context or text}\"\"\"
"""

    try:
        resp = client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.2,
        )

        raw = resp.choices[0].message.content.strip()

        raw = re.sub(
            r'^```json\s*|\s*```$',
            '',
            raw
        )

        result = json.loads(raw)
        if not isinstance(result, dict) or not isinstance(result.get("contextual_flag"), bool):
            raise ValueError("Invalid contextual response")
        raw_flags = result.get("flags_triggered", [])
        if not isinstance(raw_flags, list):
            raw_flags = []
        normalized_text = " ".join(text.split()).casefold()
        grounded_flags = []
        for item in raw_flags:
            if not isinstance(item, str) or ":" not in item:
                continue
            evidence = item.split(":", 1)[1].strip().strip("\"'")
            normalized_evidence = " ".join(evidence.split()).casefold()
            if normalized_evidence and normalized_evidence in normalized_text:
                grounded_flags.append(item)

        finding_sources = result.get("finding_sources", [])
        if not isinstance(finding_sources, list):
            finding_sources = []
        finding_sources = [
            item for item in finding_sources
            if isinstance(item, dict) and item.get("finding") in grounded_flags
        ]
        return {
            **result,
            "contextual_flag": bool(result["contextual_flag"] and grounded_flags),
            "flags_triggered": grounded_flags,
            "finding_sources": finding_sources,
            "available": True,
        }

    except (json.JSONDecodeError, ValueError):
        return {
            "contextual_flag": False,
            "flags_triggered": [],
            "follow_up_question": "",
            "advice": "The contextual analysis could not be parsed.",
            "available": False,
            "error": "Contextual analysis response was invalid."
        }

    except Exception as e:
        return {
            "contextual_flag": False,
            "flags_triggered": [],
            "follow_up_question": "Can you verify the opportunity directly through the organization's official website?",
            "advice": "Contextual AI analysis was unavailable, so verify the opportunity independently before proceeding.",
            "available": False,
            "error": "Contextual AI analysis was unavailable."
        }

def fuse_verdict(a_flag, b_flag, c_flag):
    flags = sum(bool(flag) for flag in (a_flag, b_flag, c_flag) if flag is not None)

    if (a_flag and c_flag) or flags >= 2:
        return "High Risk"

    elif flags == 1:
        return "Caution"

    return "Likely Safe"

def analyze_input(input_type, content, url=None, unavailable_sources=None, source_context=None):
    text_parts = []
    unavailable_sources = unavailable_sources or []

    if content:
        text_parts.append(content)

    url_error = None
    if url:
        if "docs.google.com/forms" in url:
            url_result = scrape_google_form(url)
            url_error = url_result.get("error")

            if url_result.get("all_questions"):
                text_parts.append(
                    "Google Form fields: "
                    + str(url_result["all_questions"])
                )

            if url_result.get("matched_fields"):
                text_parts.append(
                    "Google Form evidence: "
                    + str(url_result["matched_fields"])
                )

            url_technical = url_result

        else:
            url_result = scrape_generic_page_result(url)
            scraped_text = url_result.get("text")

            if scraped_text:
                text_parts.append(scraped_text)

            url_error = url_result.get("error")
            url_technical = check_technical_signals(scraped_text or "")

    else:
        url_technical = None

    if not text_parts:
        unavailable = []
        if url_error:
            unavailable.append("url")
        unavailable.extend(_unavailable_categories(unavailable_sources))
        if not unavailable:
            unavailable.append("content")
        missing_details = [
            f"{source['filename']}: {source['error']}"
            for source in unavailable_sources
        ]
        if url_error:
            missing_details.append(f"Application URL: {url_error}")
        error_message = (
            "No usable content remains. " + "; ".join(missing_details)
            if missing_details
            else "Please provide posting text or an application URL."
        )
        return {
            "error": error_message,
            "coverage": {
                "status": "insufficient",
                "completed": [],
                "unavailable": unavailable,
                "unavailable_sources": unavailable_sources,
            }
        }

    text_for_llm = "\n\n".join(text_parts)

    a_result = check_structural_pattern(text_for_llm)

    text_technical = check_technical_signals(text_for_llm)

    b_flag = text_technical["flag"]

    if url_technical:
        b_flag = b_flag or url_technical.get("flag", False)

    b_result = {
        "flag": b_flag,
        "text_signal": text_technical,
        "url_signal": url_technical
    }

    sufficient_content = len(text_for_llm.strip()) >= 80
    c_result = call_groq_contextual(
        text_for_llm,
        a_result,
        b_result,
        source_context=source_context,
    ) if sufficient_content else {"contextual_flag": False, "flags_triggered": [], "follow_up_question": "", "advice": "There was not enough posting content for contextual analysis.", "available": False, "error": "Insufficient extracted content."}

    payment_evidence = detect_required_payment_evidence(text_for_llm)
    c_result["deterministic_flag"] = bool(payment_evidence)
    if payment_evidence:
        c_result["contextual_flag"] = True
        c_result["flags_triggered"] = list(c_result.get("flags_triggered") or [])
        for evidence in payment_evidence:
            reason = f"required payment: {evidence}"
            already_reported = any(
                isinstance(existing, str)
                and ":" in existing
                and _evidence_overlaps(evidence, existing.split(":", 1)[1])
                for existing in c_result["flags_triggered"]
            )
            if reason not in c_result["flags_triggered"] and not already_reported:
                c_result["flags_triggered"].append(reason)
        advice = (c_result.get("advice") or "").strip()
        if not re.search(r"\b(?:fee|payment|pay|paid)\b", advice, re.IGNORECASE):
            c_result["advice"] = (
                f"{advice} The submitted text states that a fee is required. "
                "Verify the requirement and amount through an official channel before paying."
            ).strip()
    else:
        advice = c_result.get("advice") or ""
        if UNSUPPORTED_FEE_ADVICE.search(advice):
            c_result["advice"] = (
                "The submitted text does not contain a confirmed required-fee statement. "
                "Verify any payment request through an official channel before paying."
            )

    contextual_risk_flag = bool(
        c_result.get("contextual_flag")
        and (c_result.get("available") or c_result.get("deterministic_flag"))
    )

    verdict = fuse_verdict(
        a_result["flag"],
        b_result["flag"],
        contextual_risk_flag if (c_result.get("available") or c_result.get("deterministic_flag")) else None
    )

    completed = ["structural", "technical"]
    unavailable = []
    if url_error:
        unavailable.append("url")
    unavailable.extend(_unavailable_categories(unavailable_sources))
    if not c_result.get("available"):
        unavailable.append("contextual")
    else:
        completed.append("contextual")
    if not sufficient_content:
        unavailable.append("content")

    status = "insufficient" if not sufficient_content else "partial" if unavailable else "complete"
    has_risk_evidence = any((a_result["flag"], b_result["flag"], contextual_risk_flag))

    # Missing checks cannot count as negative evidence. Keep High Risk when the
    # completed checks already support it; otherwise incomplete analysis is Caution.
    if status != "complete" and verdict != "High Risk":
        verdict = "Caution"

    verdict_reason = (
        "incomplete_analysis" if status != "complete" and not has_risk_evidence
        else "risk_signals" if has_risk_evidence
        else "no_risk_signals"
    )

    return {
        "verdict": verdict,
        "structural": a_result,
        "technical": b_result,
        "contextual": c_result,
        "coverage": {
            "status": status,
            "completed": completed,
            "unavailable": unavailable,
            "unavailable_sources": unavailable_sources,
        },
        "verdict_reason": verdict_reason
    }


def _unavailable_categories(sources):
    categories = []
    for source in sources or []:
        source_type = source.get("type") or source.get("source_type") or "document"
        category = "url" if source_type in {"company_website", "posting_url", "application_form"} else "uploaded_files"
        if category not in categories:
            categories.append(category)
    return categories
