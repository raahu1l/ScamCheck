import { useState } from "react";

const WELLBRIDGE_SAMPLE = `Welcome Letter

Congratulations! You have been selected for the internship program.

Batch Code: WT-2026
To confirm your enrolment, complete the required process.
Flexible joining date available.
Selected candidates can refer a friend for additional benefits.`;

const MEDINEX_SAMPLE = `MediNex is looking for a Software Engineering Intern to join our product engineering team. The intern will work with experienced engineers on internal tools and customer-facing web applications.

Responsibilities include implementing frontend components, writing and testing REST API endpoints, fixing bugs, participating in code reviews, and documenting technical changes.

Candidates should have familiarity with JavaScript or TypeScript, basic knowledge of React, Git, and REST APIs, and a willingness to learn.

The internship includes a structured onboarding process and regular mentorship from the engineering team. Candidates will be shortlisted based on their application and may be invited to a technical discussion before selection.

The internship is remote and will run for 8 weeks. Interested candidates can apply through the official company application process. There is no application fee or payment required to apply.`;

const LINK_TYPES = {
  company_website: "Company / organization website",
  posting_url: "Job / internship posting",
  application_form: "Application form",
};

export default function SkillInput({ onAnalyze, loading, onDemo, onClear, documents, extracting, onFilesSelected, onRemoveFile }) {
  const [content, setContent] = useState("");
  const [links, setLinks] = useState([]);
  const [linkType, setLinkType] = useState("company_website");
  const [linkName, setLinkName] = useState("");
  const [linkUrl, setLinkUrl] = useState("");
  const [inputError, setInputError] = useState("");
  const failedDocuments = documents.filter((document) => document.status === "error");
  const hasAvailableSource = Boolean(
    content.trim() || links.length || documents.some((document) => document.status === "success" && document.text)
  );

  const submit = (continueWithPartial = false) => {
    setInputError("");
    if (documents.some((document) => document.status === "pending")) {
      setInputError("Wait for file extraction to finish before analyzing.");
      return;
    }
    const extractedText = documents.map((document) => document.text).filter(Boolean).join("\n\n");
    if (failedDocuments.length && !content.trim() && !extractedText && !links.length) {
      setInputError("All selected files failed extraction and no other source is available. Remove failed files or add text or a link.");
      return;
    }
    if (failedDocuments.length && !continueWithPartial) {
      return;
    }
    if (content.length + extractedText.length > 50000) {
      setInputError("Combined pasted and extracted text exceeds the 50,000 character limit. Remove a file or shorten the text.");
      return;
    }
    const sources = [];
    if (content.trim()) {
      sources.push({ id: "pasted-content", name: "Pasted content", type: "pasted_text", content: content.trim() });
    }
    for (const document of documents) {
      sources.push({
        id: document.id,
        name: document.filename,
        type: "document",
        status: document.status === "error" ? "error" : "success",
        content: document.text || "",
        error: document.error || "",
      });
    }
    sources.push(...links.map((link) => ({ ...link })));
    if (sources.length > 12) {
      setInputError("Submit up to 12 sources at a time. Remove a source before continuing.");
      return;
    }
    onAnalyze(sources);
  };

  const addLink = (event) => {
    event.preventDefault();
    if (!linkUrl.trim()) {
      setInputError("Enter a link before adding it.");
      return;
    }
    if (links.length + documents.length + (content.trim() ? 1 : 0) >= 12) {
      setInputError("Submit up to 12 sources at a time. Remove a source before adding another.");
      return;
    }
    setLinks((current) => [...current, {
      id: `link-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
      name: linkName.trim() || `${LINK_TYPES[linkType]} ${current.length + 1}`,
      type: linkType,
      url: linkUrl.trim(),
      status: "ready",
    }]);
    setLinkName("");
    setLinkUrl("");
    setInputError("");
  };

  const loadDemo = (text) => {
    setContent(text);
    setLinks([]);
    setLinkName("");
    setLinkUrl("");
    setInputError("");
    onClear();
    onDemo(text);
  };

  const clearInputs = () => {
    setContent("");
    setLinks([]);
    setLinkName("");
    setLinkUrl("");
    setInputError("");
    onClear();
  };

  const handleFileSelection = (event) => {
    if (event.target.files?.length) {
      if (documents.length + event.target.files.length > 5) {
        setInputError("You can select up to five files at a time. Remove a selected file before adding another.");
      } else {
        setInputError("");
        onFilesSelected(event.target.files);
      }
    }
    event.target.value = "";
  };

  return (
    <section className="input-card">
      <div className="section-label">CHECK AN OPPORTUNITY</div>

      <label>Job / Internship / Scholarship Content</label>
      <textarea
        value={content}
        onChange={(e) => setContent(e.target.value)}
        placeholder="Paste the complete opportunity message here..."
        rows={9}
        disabled={loading}
      />

      <label>
        Upload documents <span>(PDF, DOCX, TXT, PNG, JPG, JPEG; up to 8 MB each)</span>
      </label>
      <input
        className="file-picker"
        type="file"
        accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,image/png,image/jpeg"
        multiple
        onChange={handleFileSelection}
        disabled={loading || extracting}
      />
      {documents.length > 0 && (
        <ul className="uploaded-files" aria-live="polite">
          {documents.map((document) => (
            <li className={`uploaded-file file-${document.status}`} key={document.id}>
              <div className="uploaded-file-info">
                <strong>{document.filename}</strong>
                <span>{document.mime_type}</span>
                <span className="file-status">
                  {document.status === "pending"
                    ? "Extracting..."
                    : document.status === "success"
                      ? `Extracted ${document.char_count?.toLocaleString() || 0} characters${document.truncated ? " (shortened)" : ""}`
                      : document.error || "Extraction failed."}
                </span>
              </div>
              <button
                type="button"
                className="remove-file-btn"
                onClick={() => onRemoveFile(document.id)}
                disabled={extracting || loading}
                aria-label={`Remove ${document.filename}`}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      {failedDocuments.length > 0 && (
        <div className="source-warning" role="alert">
          <p>Some uploaded sources are unavailable. Review each file's error above.</p>
          {hasAvailableSource ? (
            <button
              type="button"
              className="continue-partial-btn"
              onClick={() => submit(true)}
              disabled={loading || extracting}
            >
              Continue with available sources
            </button>
          ) : (
            <p>Add pasted text or a link, or remove the failed files, before analyzing.</p>
          )}
        </div>
      )}
      {inputError && <div className="input-error" role="alert">{inputError}</div>}

      <label>Opportunity links <span>(add company, posting, and application links)</span></label>
      <form className="link-entry" onSubmit={addLink}>
        <select value={linkType} onChange={(event) => setLinkType(event.target.value)} disabled={loading}>
          {Object.entries(LINK_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <input
          type="text"
          value={linkName}
          onChange={(event) => setLinkName(event.target.value)}
          placeholder="Source name (optional)"
          disabled={loading}
          maxLength={255}
        />
        <input
          type="url"
          value={linkUrl}
          onChange={(event) => setLinkUrl(event.target.value)}
          placeholder="https://example.com/opportunity"
          disabled={loading}
          maxLength={2000}
        />
        <button type="submit" className="add-link-btn" disabled={loading || extracting}>Add link</button>
      </form>
      {links.length > 0 && (
        <ul className="uploaded-files source-links" aria-label="Added links">
          {links.map((link) => (
            <li className="uploaded-file file-pending" key={link.id}>
              <div className="uploaded-file-info">
                <strong>{link.name}</strong>
                <span>{LINK_TYPES[link.type]}</span>
                <span>{link.url}</span>
                <span className="file-status">Ready to check</span>
              </div>
              <button
                type="button"
                className="remove-file-btn"
                onClick={() => setLinks((current) => current.filter((item) => item.id !== link.id))}
                disabled={loading}
                aria-label={`Remove ${link.name}`}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}

      <button className="analyze-btn" onClick={submit} disabled={loading || extracting}>
        {loading ? "Analyzing..." : "Analyze Opportunity →"}
      </button>

      <div className="demo-divider">
        <span>OR TRY A REAL SAMPLE</span>
      </div>

      <div className="demo-buttons">
        <button
          onClick={() => loadDemo(WELLBRIDGE_SAMPLE)}
          disabled={loading}
        >
          🚩 Reported Scam
        </button>

        <button
          onClick={() => loadDemo(MEDINEX_SAMPLE)}
          disabled={loading}
        >
          ✓ Legitimate Posting
        </button>
      </div>

      {(content || links.length > 0 || documents.length > 0) && !loading && !extracting && (
        <button
          className="clear-btn"
          onClick={clearInputs}
        >
          Clear
        </button>
      )}
    </section>
  );
}
