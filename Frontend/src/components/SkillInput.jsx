import { useState } from "react";

const LINK_TYPES = {
  company_website: "Company / organization website",
  posting_url: "Job / internship posting",
  application_form: "Application form",
  other_url: "Other link",
};

const defaultLinks = () => [
  { id: "company-link", type: "company_website", name: "", url: "", removable: false },
  { id: "application-link", type: "application_form", name: "", url: "", removable: false },
];

export default function SkillInput({ onAnalyze, loading, onClear, documents, extracting, onFilesSelected, onRemoveFile, pendingPartial, onAcceptPartial, onRemoveFailedSources }) {
  const [content, setContent] = useState("");
  const [links, setLinks] = useState(defaultLinks);
  const [inputError, setInputError] = useState("");
  const failedDocuments = documents.filter((document) => document.status === "error");
  const hasAvailableSource = Boolean(
    content.trim() || links.some((link) => link.url.trim()) || documents.some((document) => document.status === "success" && document.text)
  );

  const submit = (continueWithPartial = false) => {
    setInputError("");
    if (documents.some((document) => document.status === "pending")) {
      setInputError("Wait for file extraction to finish before analyzing.");
      return;
    }
    const extractedText = documents.map((document) => document.text).filter(Boolean).join("\n\n");
    const selectedLinks = links.filter((link) => link.url.trim());
    if (failedDocuments.length && !content.trim() && !extractedText && !selectedLinks.length) {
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
    sources.push(...selectedLinks.map((link) => ({
      id: link.id,
      name: link.name.trim() || `${LINK_TYPES[link.type]} ${selectedLinks.indexOf(link) + 1}`,
      type: link.type,
      url: link.url.trim(),
      status: "ready",
    })));
    if (sources.length > 12) {
      setInputError("Submit up to 12 sources at a time. Remove a source before continuing.");
      return;
    }
    onAnalyze(sources, continueWithPartial);
  };

  const updateLink = (id, key, value) => {
    setLinks((current) => current.map((link) => link.id === id ? { ...link, [key]: value } : link));
  };

  const addLink = () => {
    if (links.filter((link) => link.url.trim()).length + documents.length + (content.trim() ? 1 : 0) >= 12) {
      setInputError("Submit up to 12 sources at a time. Remove a source before adding another.");
      return;
    }
    setLinks((current) => [...current, {
      id: `link-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
      name: "",
      type: "other_url",
      url: "",
      removable: true,
    }]);
    setInputError("");
  };

  const clearInputs = () => {
    setContent("");
    setLinks(defaultLinks());
    setInputError("");
    onClear();
  };

  const removeFailedSources = () => {
    const failedIds = new Set((pendingPartial?.sources || [])
      .filter((source) => source.status !== "complete")
      .map((source) => source.id));
    for (const document of documents) {
      if (failedIds.has(document.id)) onRemoveFile(document.id);
    }
    setLinks((current) => current.map((link) => (
      failedIds.has(link.id) ? { ...link, url: "" } : link
    )).filter((link) => !link.removable || link.url.trim()));
    onRemoveFailedSources();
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
      <div className="form-heading">
        <h2>Check an opportunity</h2>
        <p>Submit any information you have about a job, internship or scholarship. You don't need every input.</p>
      </div>

      <div className="form-columns">
        <div className="form-left-column">
          <label className="column-label" htmlFor="opportunity-message">Opportunity message</label>
          <textarea
            id="opportunity-message"
            value={content}
            onChange={(event) => setContent(event.target.value)}
            placeholder="Paste an offer letter message, job posting, email or WhatsApp message..."
            rows={6}
            disabled={loading}
          />

          <div className="evidence-section">
            <div className="column-label">Add supporting evidence</div>
            <label className="upload-button" htmlFor="opportunity-files">
              <span className="upload-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none">
                  <path d="M8 4.5h6l3.5 3.5v10.5a1.5 1.5 0 0 1-1.5 1.5h-8A1.5 1.5 0 0 1 6.5 18V6A1.5 1.5 0 0 1 8 4.5Z" stroke="currentColor" strokeWidth="1.5" />
                  <path d="M14 4.5V8h3.5M12 16V11m0 0-2 2m2-2 2 2" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </span>
              <span className="upload-copy">
                <strong>Upload files</strong>
                <small>PDF, DOCX, TXT, PNG, JPG &middot; Up to 8 MB each</small>
              </span>
            </label>
            <input
              id="opportunity-files"
              className="visually-hidden"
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
                        {document.status === "pending" || document.status === "waiting"
                          ? "Waiting"
                          : document.status === "extracting"
                            ? "Extracting text..."
                            : document.status === "ocr_progress"
                              ? "OCR in progress..."
                              : document.status === "success"
                                ? `Extracted successfully${document.ocr_used ? " with OCR" : ""} - ${document.char_count?.toLocaleString() || 0} characters${document.truncated ? " (shortened)" : ""}`
                                : document.error || "Extraction failed."}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="remove-file-btn"
                      onClick={() => onRemoveFile(document.id)}
                      disabled={extracting || loading}
                      aria-label={`Remove ${document.filename}`}
                    >Remove</button>
                  </li>
                ))}
              </ul>
            )}
            {failedDocuments.length > 0 && (
              <div className="source-warning" role="alert">
                <p>Some uploaded sources are unavailable. Review each file's error above.</p>
                {hasAvailableSource ? (
                  <button type="button" className="continue-partial-btn" onClick={() => submit(true)} disabled={loading || extracting}>
                    Continue with available sources
                  </button>
                ) : (
                  <p>Add pasted text or a link, or remove the failed files, before analyzing.</p>
                )}
              </div>
            )}
            {inputError && <div className="input-error" role="alert">{inputError}</div>}
          </div>
        </div>

        <div className="form-column-divider" aria-hidden="true" />

        <div className="form-right-column">
          <div className="column-label">Links added</div>
          <div className="link-list">
            {links.map((link) => (
              <div className={`link-source${link.removable ? " additional-link" : ""}`} key={link.id}>
                {link.removable ? (
                  <div className="additional-link-heading">
                    <label htmlFor={`${link.id}-type`}>Link type</label>
                    <select
                      id={`${link.id}-type`}
                      value={link.type}
                      onChange={(event) => updateLink(link.id, "type", event.target.value)}
                      disabled={loading}
                    >
                      {Object.entries(LINK_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                    <button
                      type="button"
                      className="remove-file-btn"
                      onClick={() => setLinks((current) => current.filter((item) => item.id !== link.id))}
                      disabled={loading}
                      aria-label="Remove additional link"
                    >Remove</button>
                  </div>
                ) : (
                  <label className="link-name" htmlFor={`${link.id}-url`}>
                    {link.type === "company_website" ? "Company website" : "Application form"}
                  </label>
                )}
                <p>{link.type === "company_website"
                  ? "Your organization's official website, if known."
                  : link.type === "application_form"
                    ? "Where you were asked to apply or submit details."
                    : link.type === "posting_url"
                      ? "The page describing this job or internship."
                      : "Another page related to this opportunity."}</p>
                <div className="link-url-field">
                  <svg aria-hidden="true" viewBox="0 0 24 24" fill="none">
                    {link.type === "company_website"
                      ? <><circle cx="12" cy="12" r="8" stroke="currentColor" strokeWidth="1.6" /><path d="M4.5 12h15M12 4c2 2.3 3 4.9 3 8s-1 5.7-3 8c-2-2.3-3-4.9-3-8s1-5.7 3-8Z" stroke="currentColor" strokeWidth="1.4" /></>
                      : <path d="M9.5 14.5 14.5 9.5m-7 2.2-1.2 1.2a3.2 3.2 0 0 0 4.5 4.5l2-2m1.7-1.6 1.2-1.2a3.2 3.2 0 0 0-4.5-4.5l-2 2" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />}
                  </svg>
                  <input
                    id={`${link.id}-url`}
                    type="url"
                    value={link.url}
                    onChange={(event) => updateLink(link.id, "url", event.target.value)}
                    placeholder={link.type === "company_website" ? "https://company.com" : link.type === "application_form" ? "https://forms.gle/..." : "https://example.com/opportunity"}
                    disabled={loading}
                    maxLength={2000}
                  />
                </div>
              </div>
            ))}
          </div>
          <button type="button" className="add-link-btn" onClick={addLink} disabled={loading || extracting}>
            <span aria-hidden="true">+</span> Add another link
          </button>
        </div>
      </div>

      {pendingPartial && (
        <div className="source-warning partial-review-warning" role="alert">
          <strong>Some submitted sources could not be checked.</strong>
          <ul>
            {pendingPartial.sources.filter((source) => source.status !== "complete").map((source) => (
              <li key={source.id}><b>{source.name}</b>: {source.error || "Unavailable."}</li>
            ))}
          </ul>
          <p>Choose whether to continue with the sources that were available or remove the failed sources and review the remaining inputs again.</p>
          <div className="partial-review-actions">
            <button type="button" className="continue-partial-btn" onClick={onAcceptPartial}>Continue with available sources</button>
            <button type="button" className="remove-failed-sources-btn" onClick={removeFailedSources}>Remove failed sources</button>
          </div>
        </div>
      )}

      <div className="form-actions">
        {(content || links.some((link) => link.url) || documents.length > 0) && !loading && !extracting && (
          <button className="clear-btn" onClick={clearInputs}>Clear</button>
        )}
        <button className="analyze-btn" onClick={submit} disabled={loading || extracting}>
          {loading ? "Analyzing..." : "Analyze Opportunity"}
          {!loading && <span aria-hidden="true">→</span>}
        </button>
      </div>
    </section>
  );
}
