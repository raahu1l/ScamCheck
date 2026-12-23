import { useState } from "react";

export default function ResultCard({ result }) {
  const [open, setOpen] = useState(null);

  const verdict = result.verdict || "Caution";

  const verdictClass =
    verdict === "High Risk"
      ? "high"
      : verdict === "Caution"
        ? "caution"
        : "safe";

  const contextual = result.contextual || {};
  const structural = result.structural || {};
  const technical = result.technical || {};
  const coverage = result.coverage || { status: "complete", unavailable: [] };
  const unavailable = coverage.unavailable || [];
  const unavailableSources = coverage.unavailable_sources || [];
  const incompleteCaution = verdict === "Caution" && result.verdict_reason === "incomplete_analysis";

  const sections = [
    {
      key: "structural",
      title: "Structural signals",
      flag: structural.flag,
      details:
        structural.matched?.length
          ? structural.matched.map((x) => x.replace(/\\s\+/g, " ")).join(", ")
          : "No suspicious template patterns detected.",
    },
    {
      key: "technical",
      title: "Technical signals",
      flag: unavailable.includes("url") && !technical.text_signal?.flag ? null : technical.flag,
      details:
        technical.url_signal?.matched_fields?.length
          ? technical.url_signal.matched_fields.join(", ")
          : technical.text_signal?.note ||
            (unavailable.includes("url") ? "URL could not be retrieved or checked." : "No strong technical red flags detected."),
    },
    {
      key: "contextual",
      title: "Contextual reasoning",
      flag: contextual.available === false ? null : contextual.contextual_flag,
      details:
  contextual.flags_triggered?.length ? (
    <ul className="reason-list">
      {contextual.flags_triggered.map((reason, index) => (
        <li key={index}>{reason}</li>
      ))}
    </ul>
      ) : contextual.available === false ? (
    contextual.error || "Contextual analysis could not be completed."
  ) : (
    "No significant contextual red flags detected."
  ),
    },
  ];

  return (
    <section className="result-card">
      <div className={`verdict ${verdictClass}`}>
    <div className="verdict-icon">
          {verdict === "High Risk" ? "!" : verdict === "Caution" ? "?" : "✓"}
        </div>
        <div>
          <div className="verdict-label">
            {incompleteCaution ? "INCOMPLETE ANALYSIS" : "SCAMCHECK VERDICT"}
          </div>
          <h2>{verdict}</h2>
        </div>
      </div>

      <p className="result-intro">
        The verdict combines independent structural, technical and contextual
        signals.
      </p>

      <div className={`coverage-note coverage-${coverage.status}`} role="status">
        Analysis coverage: <b>{coverage.status || "partial"}</b>.
        {unavailable.length > 0 && ` Could not complete: ${unavailable.join(", ")}.`}
        {incompleteCaution && " Caution is due to incomplete analysis; no risk signal was detected in the checks that completed."}
        {verdict === "Caution" && result.verdict_reason === "risk_signals" && " Caution is based on a detected risk signal."}
        {coverage.status !== "complete" && " Treat this verdict as provisional and verify the opportunity independently."}
      </div>
      {unavailableSources.length > 0 && (
        <ul className="unavailable-source-list" aria-label="Sources that could not be analyzed">
          {unavailableSources.map((source, index) => (
            <li key={`${source.filename}-${index}`}>
              <b>{source.filename}</b>: {source.error}
            </li>
          ))}
        </ul>
      )}

      <div className="signal-list">
        {sections.map((section) => (
          <div className="signal" key={section.key}>
            <button
              className="signal-header"
              onClick={() =>
                setOpen(open === section.key ? null : section.key)
              }
            >
              <span>
              <b className={section.flag === null ? "unknown-dot" : section.flag ? "flag-dot" : "safe-dot"} />
                {section.title}
              </span>
              <span>{open === section.key ? "−" : "+"}</span>
            </button>

            {open === section.key && (
              <div className="signal-details">{section.details}</div>
            )}
          </div>
        ))}
      </div>

      {contextual.follow_up_question && (
        <div className="question-box">
          <div className="box-label">VERIFY THIS</div>
          <p>{contextual.follow_up_question}</p>
        </div>
      )}

      {contextual.advice && (
        <div className="advice-box">
          <div className="box-label">WHAT TO DO</div>
          <p>{contextual.advice}</p>
        </div>
      )}
    </section>
  );
}
