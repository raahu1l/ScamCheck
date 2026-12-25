"""Multi-source orchestration around ScamCheck's existing detectors."""

from datetime import datetime
import re

from scamcheck import (
    analyze_input,
    check_structural_pattern,
    check_technical_signals,
    fuse_verdict,
    scrape_generic_page_result,
    scrape_google_form,
    SCAM_TEMPLATE_MARKERS,
)


SOURCE_TYPES = {
    "pasted_text",
    "document",
    "company_website",
    "posting_url",
    "application_form",
}

URL_SOURCE_TYPES = {"company_website", "posting_url", "application_form"}


def _canonical_text(text):
    return " ".join((text or "").split()).casefold()


def _date_key(value):
    value = value.strip()
    for date_format in (
        "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
        "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y",
    ):
        try:
            return datetime.strptime(value, date_format).date().isoformat()
        except ValueError:
            continue
    return _canonical_text(value)


FACT_PATTERNS = {
    "stipend_or_salary": re.compile(
        r"\b(?:stipend|salary|compensation|monthly pay)\b\s*(?:amount\s*)?(?:is|of|:|-)?\s*"
        r"((?:(?:₹|rs\.?|inr|usd|\$)\s*)?\d[\d,]*(?:\s*(?:-|to)\s*(?:(?:₹|rs\.?|inr|usd|\$)\s*)?\d[\d,]*)?"
        r"(?:\s*(?:per|/)\s*(?:month|mo|year|annum))?)",
        re.IGNORECASE,
    ),
    "duration": re.compile(
        r"\b(?:internship\s+)?duration\b\s*(?:is|of|:|-|will be)?\s*"
        r"(\d{1,2}\s*(?:weeks?|months?|years?)|\d{1,2}\s*(?:-|to)\s*\d{1,2}\s*(?:weeks?|months?|years?))",
        re.IGNORECASE,
    ),
    "role": re.compile(
        r"\b(?:job title|role|position)\b\s*(?:is|:|-)\s*([^\n.;]{2,70})",
        re.IGNORECASE,
    ),
    "organization": re.compile(
        r"\b(?:company|organization|organisation|employer)(?:\s+name)?\b\s*(?:is|:|-)\s*([^\n.;]{2,70})",
        re.IGNORECASE,
    ),
    "joining_date": re.compile(
        r"\b(?:joining|start|commencement)\s+date\b\s*(?:is|:|-|on)?\s*"
        r"((?:\d{4}-\d{1,2}-\d{1,2})|(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4})|"
        r"(?:\d{1,2}\s+[A-Za-z]+\s+\d{4})|(?:[A-Za-z]+\s+\d{1,2},?\s+\d{4}))",
        re.IGNORECASE,
    ),
}

# Re-declare the stipend matcher with the rupee code point represented portably.
FACT_PATTERNS["stipend_or_salary"] = re.compile(
    r"\b(?:stipend|salary|compensation|monthly pay)\b\s*(?:amount\s*)?(?:is|of|:|-)?\s*"
    r"((?:(?:\u20b9|rs\.?|inr|usd|\$)\s*)?\d[\d,]*(?:\s*(?:-|to)\s*(?:(?:\u20b9|rs\.?|inr|usd|\$)\s*)?\d[\d,]*)?"
    r"(?:\s*(?:per|/)\s*(?:month|mo|year|annum))?)",
    re.IGNORECASE,
)

PAYMENT_REQUEST = re.compile(
    r"(?:\b(?:must|need to|have to|are required to)\s+pay\b[^\n.;]{0,70}"
    r"|\bpay\b[^\n.;]{0,70}\b(?:fee|fees|registration|application|joining)\b[^\n.;]{0,30}"
    r"|\b(?:registration|application|joining)\s+fee\b[^\n.;]{0,45}\b(?:required|payable|charged|must be paid)\b"
    r"|\b(?:registration|application|joining)\s+fee\b[^\n.;]{0,30}(?:\u20b9|rs\.?|inr|\$)\s*\d[\d,]*"
    r"|(?:\u20b9|rs\.?|inr|\$)\s*\d[\d,]*[^\n.;]{0,30}\b(?:registration|application|joining)\s+fee\b)",
    re.IGNORECASE,
)
PAYMENT_DENIAL = re.compile(
    r"\b(?:no (?:application |registration |joining )?fee|no payment(?: is)? required|free to apply|does not require payment)\b[^\n.;]{0,50}",
    re.IGNORECASE,
)


def _add_findings(source):
    text = source.get("content", "")
    findings = list(source.get("findings", []))
    structural = check_structural_pattern(text)
    for label in structural["matched"]:
        pattern = SCAM_TEMPLATE_MARKERS[label]
        matched = re.search(pattern, text, re.IGNORECASE)
        findings.append({
            "check": "structural",
            "signal": label,
            "evidence": matched.group(0) if matched else label,
            "source_ids": [source["id"]],
        })

    technical = source.get("technical_signal") or check_technical_signals(text)
    if technical.get("flag") and not any(finding.get("check") == "technical" for finding in findings):
        email = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
        findings.append({
            "check": "technical",
            "signal": "Generic contact email",
            "evidence": email.group(0) if email else technical.get("note", "Technical signal detected."),
            "source_ids": [source["id"]],
        })
    source["findings"] = findings
    source["technical_flag"] = bool(technical.get("flag"))


def _source_facts(sources):
    facts = {}
    for source in sources:
        if source["status"] != "complete":
            continue
        text = source.get("content", "")
        for field, pattern in FACT_PATTERNS.items():
            match = pattern.search(text)
            if not match:
                continue
            value = match.group(1).strip()
            key = _date_key(value) if field == "joining_date" else _canonical_text(value)
            facts.setdefault(field, []).append({
                "source_id": source["id"],
                "source_name": source["name"],
                "value": value,
                "key": key,
                "evidence": match.group(0).strip(),
            })
    return facts


def detect_source_contradictions(sources):
    contradictions = []
    for field, facts in _source_facts(sources).items():
        unique_values = {}
        for fact in facts:
            unique_values.setdefault(fact["key"], []).append(fact)
        if len(unique_values) < 2:
            continue
        distinct_sources = {fact["source_id"] for fact in facts}
        if len(distinct_sources) < 2:
            continue
        contradictions.append({
            "type": field,
            "description": f"Sources state different {field.replace('_', ' ')} information.",
            "values": [
                {
                    "value": group[0]["value"],
                    "evidence": group[0]["evidence"],
                    "source_ids": list(dict.fromkeys(f["source_id"] for f in group)),
                }
                for group in unique_values.values()
            ],
            "source_ids": list(dict.fromkeys(fact["source_id"] for fact in facts)),
            "evidence": [fact["evidence"] for fact in facts],
        })

    payment_sources = []
    for source in sources:
        if source["status"] != "complete":
            continue
        text = source.get("content", "")
        request = PAYMENT_REQUEST.search(text)
        denial = PAYMENT_DENIAL.search(text)
        if request and denial and denial.start() <= request.start() and denial.end() >= request.end():
            request = None
        if request:
            payment_sources.append((source, "request", request.group(0).strip()))
        if denial:
            payment_sources.append((source, "denial", denial.group(0).strip()))
    requests = [entry for entry in payment_sources if entry[1] == "request"]
    denials = [entry for entry in payment_sources if entry[1] == "denial"]
    for request_source, _, request_evidence in requests:
        for denial_source, _, denial_evidence in denials:
            if request_source["id"] == denial_source["id"]:
                continue
            contradictions.append({
                "type": "payment_policy",
                "description": "One source requests payment while another explicitly says no payment is required.",
                "values": [
                    {"value": request_evidence, "evidence": request_evidence, "source_ids": [request_source["id"]]},
                    {"value": denial_evidence, "evidence": denial_evidence, "source_ids": [denial_source["id"]]},
                ],
                "source_ids": [request_source["id"], denial_source["id"]],
                "evidence": [request_evidence, denial_evidence],
            })
    return contradictions


def _attribute_contextual_findings(sources, contextual):
    attributions = []
    model_attributions = {
        item.get("finding"): item.get("source_ids", [])
        for item in contextual.get("finding_sources", [])
        if isinstance(item, dict) and isinstance(item.get("source_ids", []), list)
    }
    for reason in contextual.get("flags_triggered", []):
        evidence = reason.split(":", 1)[-1].strip().strip('"\'')
        normalized = _canonical_text(evidence)
        matched_sources = [
            source for source in sources
            if source["status"] == "complete" and normalized and normalized in _canonical_text(source.get("content", ""))
        ]
        candidate_ids = [
            source_id for source_id in model_attributions.get(reason, [])
            if isinstance(source_id, str) and any(
                source["id"] == source_id and source["status"] == "complete" for source in sources
            )
        ]
        for source in matched_sources:
            source["findings"].append({
                "check": "contextual",
                "signal": reason.split(":", 1)[0].strip(),
                "evidence": evidence,
                "source_ids": [source["id"]],
            })
        attributions.append({
            "finding": reason,
            "source_ids": [source["id"] for source in matched_sources],
            "candidate_source_ids": candidate_ids if not matched_sources else [],
            "attribution_status": "verified" if matched_sources else "unverified",
        })
    contextual["finding_attributions"] = attributions


def analyze_sources(request_sources, legacy_content="", legacy_url=None, unavailable_sources=None):
    """Process source records independently, then produce one combined verdict."""
    source_inputs = list(request_sources or [])
    for index, missing in enumerate(unavailable_sources or [], start=1):
        source_inputs.append({
            "id": f"unavailable-{index}",
            "name": missing["filename"],
            "type": "document",
            "status": "error",
            "error": missing["error"],
        })
    if legacy_content.strip():
        source_inputs.append({"id": "legacy-text", "name": "Pasted content", "type": "pasted_text", "content": legacy_content})
    if legacy_url:
        source_inputs.append({"id": "legacy-url", "name": "Application URL", "type": "application_form" if "docs.google.com/forms" in legacy_url else "posting_url", "url": legacy_url})

    sources = []
    combined_parts = []
    seen_text = {}
    for index, item in enumerate(source_inputs, start=1):
        source_id = item.get("id") or f"source-{index}"
        name = item.get("name") or f"Source {index}"
        source_type = item.get("type", "document")
        source = {
            "id": source_id,
            "name": name,
            "type": source_type,
            "status": "unavailable",
            "content": "",
            "findings": [],
            "content_available": False,
            "content_length": 0,
            "extraction_status": "unavailable",
            "analysis_status": "not_started",
        }
        error = item.get("error")
        if item.get("status") == "error" or source_type not in SOURCE_TYPES:
            source["error"] = error or ("Unsupported source type." if source_type not in SOURCE_TYPES else "Source was not extracted successfully.")
            sources.append(source)
            continue

        technical_signal = None
        if source_type in URL_SOURCE_TYPES:
            source_url = item.get("url", "")
            if "docs.google.com/forms" in source_url:
                form = scrape_google_form(source_url)
                if form.get("error"):
                    source["error"] = form["error"]
                    sources.append(source)
                    continue
                question_text = "Google Form fields: " + str(form.get("all_questions", []))
                evidence_text = "Google Form evidence: " + str(form.get("matched_fields", []))
                source["content"] = "\n".join(part for part in (question_text, evidence_text) if part)
                if form.get("matched_fields"):
                    technical_signal = {"flag": True, "matched_fields": form["matched_fields"]}
                    source["form_findings"] = form["matched_fields"]
            else:
                page_result = scrape_generic_page_result(source_url)
                page_text = page_result.get("text")
                if not page_text:
                    source["error"] = page_result.get("error") or "The page did not contain enough readable text."
                    sources.append(source)
                    continue
                source["content"] = page_text
        else:
            source["content"] = item.get("content", "")

        if not source["content"].strip():
            source["error"] = "No usable text was available from this source."
            sources.append(source)
            continue

        source["status"] = "complete"
        source["content_available"] = True
        source["content_length"] = len(source["content"])
        source["extraction_status"] = "complete"
        if technical_signal:
            source["technical_signal"] = technical_signal
            for matched in technical_signal.get("matched_fields", []):
                source["findings"].append({
                    "check": "technical",
                    "signal": matched.get("signal", "Application form field"),
                    "evidence": matched.get("evidence", ""),
                    "source_ids": [source_id],
                })
        _add_findings(source)

        normalized = _canonical_text(source["content"])
        if normalized in seen_text:
            source["duplicate_of"] = seen_text[normalized]
        else:
            seen_text[normalized] = source_id
            combined_parts.append(source["content"])
        sources.append(source)

    usable = [source for source in sources if source["status"] == "complete"]
    failed = [
        {
            "id": source["id"],
            "filename": source["name"],
            "name": source["name"],
            "type": source["type"],
            "error": source.get("error", "Source unavailable."),
        }
        for source in sources if source["status"] != "complete"
    ]
    if not usable:
        unavailable_checks = list(dict.fromkeys(
            "url" if source["type"] in URL_SOURCE_TYPES else "uploaded_files"
            for source in sources if source["status"] != "complete"
        ))
        if not unavailable_checks:
            unavailable_checks = ["content"]
        return {
            "error": "No usable evidence could be extracted from the submitted sources. " + "; ".join(
                f"{source['name']}: {source.get('error', 'Source unavailable.')}"
                for source in sources
            ),
            "sources": sources,
            "contradictions": [],
            "coverage": {
                "status": "insufficient",
                "completed": [],
                "unavailable": unavailable_checks,
                "unavailable_sources": failed,
                "source_count": len(sources),
            },
        }

    combined_text = "\n\n".join(combined_parts)
    if len(combined_text) > 50_000:
        return {"error": "Combined source text is too large. Maximum is 50,000 characters.", "sources": sources}

    unique_context = {}
    for source in usable:
        normalized = _canonical_text(source["content"])
        entry = unique_context.setdefault(normalized, {"content": source["content"], "sources": []})
        entry["sources"].append({"id": source["id"], "name": source["name"], "type": source["type"]})
    contextual_source_text = "\n\n".join(
        "Source records: " + ", ".join(
            f"{item['id']} ({item['name']}; {item['type']})" for item in entry["sources"]
        ) + "\nExact extracted content:\n" + entry["content"]
        for entry in unique_context.values()
    )
    result = analyze_input(
        "multi-source",
        combined_text,
        unavailable_sources=failed,
        source_context=contextual_source_text,
    )
    contradictions = detect_source_contradictions(usable)
    _attribute_contextual_findings(sources, result.get("contextual", {}))

    source_technical_flag = any(source.get("technical_flag", False) for source in usable)
    result["technical"]["flag"] = bool(result["technical"].get("flag") or source_technical_flag)
    result["technical"]["source_signals"] = [
        {"source_id": source["id"], "findings": source["findings"]}
        for source in usable if any(finding["check"] == "technical" for finding in source["findings"])
    ]

    contextual = result.get("contextual", {})
    contextual_available_flag = bool(contextual.get("available") and contextual.get("contextual_flag"))
    contextual_deterministic_flag = bool(contextual.get("deterministic_flag"))
    for source in usable:
        source["analysis_status"] = "complete" if contextual.get("available") else "partial"
    contextual["cross_source_flag"] = bool(contradictions)
    combined_contextual_flag = contextual_available_flag or contextual_deterministic_flag or bool(contradictions)
    verdict = fuse_verdict(
        bool(result["structural"].get("flag")),
        bool(result["technical"].get("flag")),
        combined_contextual_flag,
    )
    if result["coverage"]["status"] != "complete" and verdict != "High Risk":
        verdict = "Caution"

    if contradictions:
        for contradiction in contradictions:
            for source_id in contradiction["source_ids"]:
                source = next((source for source in sources if source["id"] == source_id), None)
                if source:
                    source["findings"].append({
                        "check": "contradiction",
                        "signal": contradiction["type"],
                        "evidence": contradiction["description"],
                        "source_ids": contradiction["source_ids"],
                    })

    has_risk = bool(
        result["structural"].get("flag")
        or result["technical"].get("flag")
        or contextual_available_flag
        or contextual_deterministic_flag
        or contradictions
    )
    result.update({
        "verdict": verdict,
        "verdict_reason": "incomplete_analysis" if result["coverage"]["status"] != "complete" and not has_risk else "risk_signals" if has_risk else "no_risk_signals",
        "sources": sources,
        "contradictions": contradictions,
    })
    result["coverage"]["unavailable_sources"] = failed
    result["coverage"]["source_count"] = len(sources)
    return result
