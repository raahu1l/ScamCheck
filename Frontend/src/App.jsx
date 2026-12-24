import { useState } from "react";
import { useEffect, useRef } from "react";
import "./App.css";
import SkillInput from "./components/SkillInput";
import ResultCard from "./components/ResultCard";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ||
  (import.meta.env.DEV ? "http://127.0.0.1:5000" : "https://scamcheck-abxa.onrender.com")
).replace(/\/+$/, "");
const API_URL = `${API_BASE_URL}/analyze`;
const EXTRACT_URL = `${API_BASE_URL}/extract`;
const API_TIMEOUT_MS = 180_000;

async function requestApiJson(url, options, operation) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), API_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(url, { ...options, signal: controller.signal });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error(`${operation} timed out. Try a smaller document or image.`, { cause: error });
    }
    throw new Error(`Could not reach the ScamCheck backend for ${operation}. Check the backend URL and connection.`, { cause: error });
  } finally {
    window.clearTimeout(timeoutId);
  }

  const contentType = response.headers.get("content-type") || "";
  if (!contentType.toLowerCase().includes("json")) {
    const error = response.status === 404
      ? operation === "document extraction"
        ? "The document extraction endpoint is not available on the configured backend. Deploy the updated ScamCheck backend, or check VITE_API_BASE_URL."
        : "The ScamCheck API endpoint was not found. Check VITE_API_BASE_URL."
      : response.status === 405
        ? `The backend rejected the request method for ${operation}. Check the API route configuration.`
        : `The backend returned a non-JSON response for ${operation} (HTTP ${response.status}).`;
    const apiError = new Error(error);
    apiError.status = response.status;
    throw apiError;
  }

  let data;
  try {
    data = await response.json();
  } catch (error) {
    throw new Error(`The backend returned invalid JSON for ${operation}.`, { cause: error });
  }
  if (!response.ok) {
    const apiError = new Error(data.error || `${operation} failed (HTTP ${response.status}).`);
    apiError.status = response.status;
    throw apiError;
  }
  return data;
}

function App() {
  const [result, setResult] = useState(null);
  const [pendingPartial, setPendingPartial] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [documents, setDocuments] = useState([]);
  const [extracting, setExtracting] = useState(false);
  const resultsRef = useRef(null);

  useEffect(() => {
    if (!result) return undefined;
    let secondFrame;
    const firstFrame = window.requestAnimationFrame(() => {
      secondFrame = window.requestAnimationFrame(() => {
        const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
        resultsRef.current?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      });
    });
    return () => {
      window.cancelAnimationFrame(firstFrame);
      if (secondFrame !== undefined) window.cancelAnimationFrame(secondFrame);
    };
  }, [result]);

  const extractFiles = async (fileList) => {
    const selected = Array.from(fileList);
    const entries = selected.map((file, index) => ({
      id: `${file.name}-${file.size}-${file.lastModified}-${Date.now()}-${index}`,
      filename: file.name,
      mime_type: file.type || "Unknown file type",
      status: "waiting",
      text: "",
    }));
    setDocuments((current) => [...current, ...entries]);
    setError("");
    setResult(null);
    setPendingPartial(null);
    setExtracting(true);

    try {
      for (let index = 0; index < selected.length; index += 1) {
        const file = selected[index];
        const entry = entries[index];
        const isImage = /\.(png|jpe?g)$/i.test(file.name);
        setDocuments((current) => current.map((document) => document.id === entry.id
          ? { ...document, status: isImage ? "ocr_progress" : "extracting" }
          : document));

        try {
          const body = new FormData();
          body.append("files", file);
          const data = await requestApiJson(EXTRACT_URL, { method: "POST", body }, "document extraction");
          const extracted = data.files?.[0];
          if (!extracted) throw new Error("The backend returned no extraction result for this file.");
          setDocuments((current) => current.map((document) => document.id === entry.id
            ? { ...document, ...extracted, id: document.id }
            : document));
        } catch (error) {
          setDocuments((current) => current.map((document) => document.id === entry.id
            ? { ...document, status: "error", error: error.message }
            : document));
          if (error.status === 404 || error.status === 405) {
            for (const remaining of entries.slice(index + 1)) {
              setDocuments((current) => current.map((document) => document.id === remaining.id
                ? { ...document, status: "error", error: error.message }
                : document));
            }
            break;
          }
        }
      }
    } finally {
      setExtracting(false);
    }
  };

  const analyze = async (sources, userContinued = false) => {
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
    setPendingPartial(null);

    try {
      const data = await requestApiJson(API_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          sources,
        }),
      }, "analysis");
      if (data.error) {
        throw new Error(data.error || "Analysis failed.");
      }

      const failedSources = (data.sources || []).filter((source) => source.status !== "complete");
      const failedUrlSources = failedSources.filter((source) => ["company_website", "posting_url", "application_form"].includes(source.type));
      const unconfirmedFileFailure = failedSources.some((source) => source.type === "document") && !userContinued;
      if (failedSources.length && (failedUrlSources.length || unconfirmedFileFailure)) {
        setPendingPartial(data);
      } else {
        setResult(data);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app">
      <header className="navbar">
        <div className="navbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none">
                <path d="M12 3.5 18.5 6v5.5c0 4.2-2.7 7.1-6.5 9-3.8-1.9-6.5-4.8-6.5-9V6L12 3.5Z" fill="white" />
                <path d="m9.3 11.8 1.8 1.8 3.7-4" stroke="#00543f" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            ScamCheck
          </div>
        </div>
      </header>

      <main className="page">
        <section className="hero">
          <div className="eyebrow">AI-ASSISTED SCAM DETECTION</div>
          <h1>Is this opportunity really legitimate?</h1>
          <p>Analyze internships, jobs and scholarship opportunities using multiple independent signals instead of relying on a single AI guess.</p>
        </section>
        <SkillInput
          onAnalyze={analyze}
          loading={loading}
          documents={documents}
          extracting={extracting}
          onFilesSelected={extractFiles}
          onRemoveFile={(id) => setDocuments((current) => current.filter((file) => file.id !== id))}
          onClear={() => {
            setResult(null);
            setPendingPartial(null);
            setError("");
            setDocuments([]);
          }}
          pendingPartial={pendingPartial}
          onAcceptPartial={() => {
            setResult(pendingPartial);
            setPendingPartial(null);
          }}
          onRemoveFailedSources={() => {
            setPendingPartial(null);
            setResult(null);
          }}
        />

        {error && <div className="error-box">{error}</div>}

        {result && <div className="results-anchor" ref={resultsRef}><ResultCard result={result} /></div>}
      </main>

      <footer>
        ScamCheck · Built for HACKDAY 1.0 · Tech for a Better Tomorrow
      </footer>
    </div>
  );
}

export default App;
