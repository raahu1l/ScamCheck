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

export default function SkillInput({ onAnalyze, loading, onDemo, onClear, documents, extracting, onFilesSelected, onRemoveFile }) {
  const [content, setContent] = useState("");
  const [url, setUrl] = useState("");
  const [inputError, setInputError] = useState("");
  const failedDocuments = documents.filter((document) => document.status === "error");
  const hasAvailableSource = Boolean(
    content.trim() || url.trim() || documents.some((document) => document.status === "success" && document.text)
  );

  const submit = (continueWithPartial = false) => {
    setInputError("");
    if (documents.some((document) => document.status === "pending")) {
      setInputError("Wait for file extraction to finish before analyzing.");
      return;
    }
    const extractedText = documents.map((document) => document.text).filter(Boolean).join("\n\n");
    const combinedText = [content.trim(), extractedText].filter(Boolean).join("\n\n");
    if (failedDocuments.length && !combinedText.trim() && !url.trim()) {
      setInputError("All selected files failed extraction and no pasted text or URL is available. Remove failed files or add another source.");
      return;
    }
    if (failedDocuments.length && !continueWithPartial) {
      return;
    }
    if (combinedText.length > 20000) {
      setInputError("Pasted and extracted text exceeds the 20,000 character analysis limit. Remove a file or shorten the pasted text.");
      return;
    }
    onAnalyze(combinedText, url, failedDocuments.map(({ filename, error }) => ({ filename, error })));
  };

  const loadDemo = (text) => {
    setContent(text);
    setUrl("");
    setInputError("");
    onClear();
    onDemo(text);
  };

  const clearInputs = () => {
    setContent("");
    setUrl("");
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
            <p>Add pasted text or a URL, or remove the failed files, before analyzing.</p>
          )}
        </div>
      )}
      {inputError && <div className="input-error" role="alert">{inputError}</div>}

      <label>
        Application / Posting Link <span>(optional)</span>
      </label>
      <input
        type="url"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="https://example.com/apply"
        disabled={loading}
      />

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

      {(content || url || documents.length > 0) && !loading && !extracting && (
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
