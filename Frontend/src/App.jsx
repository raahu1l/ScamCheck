import { useState } from "react";
import "./App.css";
import SkillInput from "./components/SkillInput";
import ResultCard from "./components/ResultCard";

const API_URL = "https://scamcheck-abxa.onrender.com/analyze";
const EXTRACT_URL = API_URL.replace(/\/analyze$/, "/extract");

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

function App() {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [documents, setDocuments] = useState([]);
  const [extracting, setExtracting] = useState(false);

  const extractFiles = async (fileList) => {
    const selected = Array.from(fileList);
    const entries = selected.map((file, index) => ({
      id: `${file.name}-${file.size}-${file.lastModified}-${Date.now()}-${index}`,
      filename: file.name,
      mime_type: file.type || "Unknown file type",
      status: "pending",
      text: "",
    }));
    setDocuments((current) => [...current, ...entries]);
    setError("");
    setResult(null);
    setExtracting(true);

    try {
      const body = new FormData();
      selected.forEach((file) => body.append("files", file));
      const response = await fetch(EXTRACT_URL, { method: "POST", body });
      const data = await response.json();
      const results = data.files || selected.map((file) => ({
        filename: file.name,
        status: "error",
        error: data.error || "Extraction failed.",
      }));
      setDocuments((current) => current.map((document) => {
        const index = entries.findIndex((entry) => entry.id === document.id);
        if (index < 0) return document;
        const extracted = results[index] || { status: "error", error: "No extraction result was returned." };
        return { ...document, ...extracted, id: document.id };
      }));
    } catch (err) {
      setDocuments((current) => current.map((document) => (
        entries.some((entry) => entry.id === document.id)
          ? { ...document, status: "error", error: "Could not reach the document extraction service." }
          : document
      )));
      setError(err.message || "File extraction failed.");
    } finally {
      setExtracting(false);
    }
  };

  const analyze = async (sources) => {
    const hasUsableSource = sources.some((source) => (
      source.status !== "error" && (source.content?.trim() || source.url?.trim())
    ));
    if (!hasUsableSource) {
      setError("Paste the posting text or provide an application link.");
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const response = await fetch(API_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          sources,
        }),
      });

      const data = await response.json();

      if (!response.ok || data.error) {
        throw new Error(data.error || "Analysis failed.");
      }

      setResult(data);
    } catch (err) {
      setError(
        err.message.includes("Failed to fetch")
          ? "Could not connect to ScamCheck backend. Make sure Flask is running."
          : err.message
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app">
      <header className="navbar">
        <div className="brand">
          <span className="brand-mark">✓</span>
          ScamCheck
        </div>
        <span className="tagline">Verify before you trust.</span>
      </header>

      <main className="page">
        <section className="hero">
          <div className="eyebrow">AI-ASSISTED SCAM DETECTION</div>
          <h1>Is this opportunity <span>really legitimate?</span></h1>
          <p>
            Analyze internships, jobs and scholarship opportunities using
            multiple independent signals instead of relying on a single AI
            guess.
          </p>
        </section>

        <SkillInput
          onAnalyze={analyze}
          loading={loading}
          documents={documents}
          extracting={extracting}
          onFilesSelected={extractFiles}
          onRemoveFile={(id) => setDocuments((current) => current.filter((file) => file.id !== id))}
          onDemo={(text) => analyze([{
            id: "demo-pasted-content",
            name: "Pasted content",
            type: "pasted_text",
            content: text,
          }])}
          onClear={() => {
            setResult(null);
            setError("");
            setDocuments([]);
          }}
        />

        {error && <div className="error-box">{error}</div>}

        {result && <ResultCard result={result} />}
      </main>

      <footer>
        ScamCheck · Built for HACKDAY 1.0 · Tech for a Better Tomorrow
      </footer>
    </div>
  );
}

export default App;
