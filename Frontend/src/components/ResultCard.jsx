import { useState } from "react";

function sourceTypeLabel(type, name = "") {
  const labels = { pasted_text: "Pasted text", document: "Uploaded document", company_website: "Company website", posting_url: "Job or internship posting", application_form: "Application form" };
  if (type === "document") {
    const extension = name.match(/\.([^.]+)$/)?.[1]?.toUpperCase();
    if (["PDF", "DOCX", "TXT", "PNG", "JPG", "JPEG"].includes(extension)) return `${extension} document`;
  }
  return labels[type] || "Submitted source";
}

function contradictionTitle(type) {
  const labels = {
    stipend_or_salary: "Stipend discrepancy",
    duration: "Internship duration discrepancy",
    payment_policy: "Payment policy discrepancy",
    joining_date: "Joining date discrepancy",
    role: "Role discrepancy",
    organization: "Organization name discrepancy",
  };
  return labels[type] || `${type.replaceAll("_", " ")} discrepancy`;
}

function contradictionReason(type) {
  const reasons = {
    stipend_or_salary: "The stated compensation differs; confirm the exact amount in writing before accepting.",
    duration: "The time commitment differs; confirm the expected start and end dates before accepting.",
    payment_policy: "The payment instructions conflict; verify through an official channel before paying anything.",
    joining_date: "The stated start dates differ; confirm the date with the organization through an official channel.",
    role: "The described position differs; confirm which role and duties the offer covers.",
    organization: "The named organizations differ; confirm which organization is issuing the offer.",
  };
  return reasons[type] || "Confirm the conflicting details with the organization through an official channel.";
}

export default function ResultCard({ result }) {
  const [open, setOpen] = useState("contextual");
  const verdict = result.verdict || "Caution";
  const verdictClass = verdict === "High Risk" ? "high" : verdict === "Caution" ? "caution" : "safe";
  const contextual = result.contextual || {};
  const structural = result.structural || {};
  const technical = result.technical || {};
  const coverage = result.coverage || { status: "complete", unavailable: [] };
  const unavailable = coverage.unavailable || [];
  const unavailableSources = coverage.unavailable_sources || [];
  const sourceChecksIncomplete = unavailableSources.length > 0 || unavailable.some((item) => ["url", "uploaded_files", "sources", "content"].includes(item));
  const sources = result.sources || [];
  const sourceNameById = Object.fromEntries(sources.map((source) => [source.id, source.name]));
  const findingsFor = (check) => sources.flatMap((source) => (source.findings || [])
    .filter((finding) => finding.check === check)
    .map((finding) => ({ ...finding, sourceName: source.name })));
  const contradictions = result.contradictions || [];
  const incompleteCaution = verdict === "Caution" && result.verdict_reason === "incomplete_analysis";
  const unavailableUrlSource = sources.some((source) => (
    source.status !== "complete" && ["company_website", "posting_url", "application_form"].includes(source.type)
  ));

  const sections = [
    {
      key: "structural",
      title: "Structural signals",
      flag: structural.flag === true ? true : structural.flag === false && !sourceChecksIncomplete ? false : null,
      details: findingsFor("structural").length ? (
        <ul className="reason-list">
          {findingsFor("structural").map((finding, index) => (
            <li key={`${finding.signal}-${index}`}><span className="reason-icon" aria-label="Warning detected">!</span><span><b>{finding.signal}</b><small>&ldquo;{finding.evidence}&rdquo;</small><small className="finding-source">Source: {finding.sourceName}</small></span></li>
          ))}
        </ul>
      ) : structural.matched?.length ? structural.matched.join(", ") : "No suspicious template patterns detected.",
    },
    {
      key: "technical",
      title: "Technical signals",
      flag: technical.flag === true
        ? true
        : technical.flag === false && !sourceChecksIncomplete && !unavailable.includes("url") && !unavailableUrlSource
          ? false
          : null,
      details: findingsFor("technical").length ? (
        <ul className="reason-list">
          {findingsFor("technical").map((finding, index) => (
            <li key={`${finding.signal}-${index}`}><span className="reason-icon" aria-label="Warning detected">!</span><span><b>{finding.signal}</b><small>&ldquo;{finding.evidence}&rdquo;</small><small className="finding-source">Source: {finding.sourceName}</small></span></li>
          ))}
        </ul>
      ) : technical.url_signal?.matched_fields?.length
        ? technical.url_signal.matched_fields.join(", ")
        : technical.text_signal?.note ||
          ((unavailable.includes("url") || unavailableUrlSource)
            ? "A submitted URL could not be retrieved or checked."
            : "No strong technical red flags detected."),
    },
    {
      key: "contextual",
      title: "Contextual reasoning",
      flag: contextual.contextual_flag || contextual.cross_source_flag
        ? true
        : contextual.available === true && !sourceChecksIncomplete ? false : null,
      details: contextual.flags_triggered?.length ? (
        <ul className="reason-list">
          {contextual.flags_triggered.map((reason, index) => {
            const [title, ...evidenceParts] = reason.split(":");
            const attribution = contextual.finding_attributions?.find((item) => item.finding === reason);
            const attributedNames = (attribution?.source_ids || []).map((id) => sourceNameById[id]).filter(Boolean);
            const candidateNames = (attribution?.candidate_source_ids || []).map((id) => sourceNameById[id]).filter(Boolean);
            return (
              <li key={`${title}-${index}`}>
                <span className="reason-icon" aria-hidden="true">!</span>
                <span>
                  <b>{title}</b>
                  {evidenceParts.length > 0 && <small>&ldquo;{evidenceParts.join(":").trim()}&rdquo;</small>}
                  <small className="finding-source">{attributedNames.length
                    ? `Source: ${attributedNames.join(", ")}`
                    : `Source attribution unverified${candidateNames.length ? ` (possible source: ${candidateNames.join(", ")})` : ""}`}</small>
                </span>
              </li>
            );
          })}
        </ul>
      ) : contextual.cross_source_flag ? (
        "Cross-source contradictions are listed above."
      ) : contextual.available === false ? (
        contextual.error || "Contextual analysis could not be completed."
      ) : (
        "No significant contextual red flags detected."
      ),
    },
  ];

  return (
    <section className="result-card">
      <div className={`result-overview result-${verdictClass}`}>
        <div className="result-verdict">
          <span className="result-verdict-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none">
              <path d="M12 3.5 18.5 6v5.5c0 4.2-2.7 7.1-6.5 9-3.8-1.9-6.5-4.8-6.5-9V6L12 3.5Z" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
              {verdict === "High Risk"
                ? <path d="m9.5 9.5 5 5m0-5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
                : verdict === "Caution"
                  ? <path d="M12 8v4m0 3h.01" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
                  : <path d="m8.5 12 2.2 2.2 4.8-5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />}
            </svg>
          </span>
          <div className="result-verdict-copy">
            <div className="verdict-label">{incompleteCaution ? "INCOMPLETE ANALYSIS" : "SCAMCHECK VERDICT"}</div>
            <h2>{verdict}</h2>
          </div>
          <div className={`coverage-pill coverage-pill-${coverage.status || "partial"}`} role="status">
            <span aria-hidden="true">{coverage.status === "complete" ? "✓" : "!"}</span>
            Analysis coverage: {coverage.status || "partial"}.
          </div>
        </div>

        <div className="result-summary">
          <div>
            <p className="result-intro">The verdict combines independent structural, technical and contextual signals.</p>
            {coverage.status !== "complete" && (
              <div className="coverage-detail">
                {incompleteCaution
                  ? "Caution is due to incomplete analysis; no risk signal was detected in the checks that completed."
                  : result.verdict_reason === "risk_signals"
                    ? "Caution reflects detected risk signals. Some checks were incomplete."
                    : "Treat this assessment as provisional because some checks were incomplete."}
                {unavailable.length > 0 && <span> Could not complete: {unavailable.join(", ")}.</span>}
              </div>
            )}
          </div>
        </div>
      </div>

      {sources.length > 0 && (
        <details className="sources-checked">
          <summary><span aria-hidden="true">&#8250;</span> Sources checked ({sources.length})</summary>
          <div className="sources-checked-content">
            <ul>
              {sources.map((source) => (
                <li key={source.id} className={`source-overview-item source-${source.status}`}>
                  <b>{source.name}</b> <span>({sourceTypeLabel(source.type, source.name)})</span>
                </li>
              ))}
            </ul>
          </div>
        </details>
      )}

      {(unavailableSources.length > 0 || contradictions.length > 0) && (
        <div className="result-notices">
          {unavailableSources.length > 0 && (
            <div className="result-notice result-notice-incomplete" role="status">
              <b>Unavailable sources</b>
              <ul className="unavailable-source-list">
                {unavailableSources.map((source, index) => (
                  <li key={`${source.filename}-${index}`}><b>{source.filename}</b>: {source.error}</li>
                ))}
              </ul>
            </div>
          )}
          {contradictions.length > 0 && (
            <div className="result-notice result-notice-conflict">
              <h3>CONTRADICTORY INFORMATION</h3>
              <p>These differences are not proof of fraud, but they should be clarified with the organization before you proceed.</p>
              <div className="contradiction-list">
                {contradictions.map((item, index) => (
                  <section className="contradiction-item" key={`${item.type}-${index}`}>
                    <h4>{contradictionTitle(item.type)}</h4>
                    <ul>
                      {item.values?.map((value, valueIndex) => (
                        <li key={`${item.type}-${valueIndex}`}>
                          <b>{value.source_ids.map((id) => sourceNameById[id] || id).join(", ") || "Unverified source"}:</b> {value.value}
                        </li>
                      ))}
                    </ul>
                    <p>{contradictionReason(item.type)}</p>
                  </section>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="result-analysis">
        <div className="signal-list">
          <div className="signal-legend" role="group" aria-label="Signal indicator meaning">
            <span><i className="legend-dot legend-green" />Green: no warning detected</span>
            <span><i className="legend-dot legend-red" />Red: warning detected</span>
            <span><i className="legend-dot legend-yellow" />Yellow: inconclusive</span>
            <small>ScamCheck is a screening aid for independent verification, not a guarantee of legitimacy.</small>
          </div>
          {sections.map((section) => (
            <div className={`signal${open === section.key ? " signal-open" : ""}`} key={section.key}>
              <button
                className="signal-header"
                onClick={() => setOpen(open === section.key ? null : section.key)}
                aria-expanded={open === section.key}
              >
                <span className="signal-title">
                  <b className={section.flag === null ? "unknown-dot" : section.flag ? "flag-dot" : "safe-dot"} />
                  {section.title}
                </span>
                <span className="signal-toggle" aria-hidden="true">{open === section.key ? "-" : "+"}</span>
              </button>
              {open === section.key && (
                <div className="signal-details">
                  {section.flag === true && !findingsFor(section.key).length && <span className="signal-warning-label">! Warning detected</span>}
                  {section.details}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="result-side">
          <div className="advice-box">
            <div className="result-box-heading"><span aria-hidden="true">♢</span> WHAT TO DO</div>
            <p>{contextual.advice || "Verify the opportunity through the organization's official website before sharing information or making payments."}</p>
          </div>
          {contextual.follow_up_question && (
            <div className="question-box">
              <div className="result-box-heading"><span aria-hidden="true">▤</span> VERIFY THIS</div>
              <p>{contextual.follow_up_question}</p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
