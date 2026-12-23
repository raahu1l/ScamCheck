from flask import Flask, request, jsonify
from flask_cors import CORS
from scamcheck import analyze_input
from document_extraction import extract_document, MAX_FILE_BYTES
import os
from dotenv import load_dotenv
from werkzeug.exceptions import RequestEntityTooLarge

load_dotenv()

app = Flask(__name__)
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 42 * 1024 * 1024


@app.errorhandler(RequestEntityTooLarge)
def upload_too_large(_error):
    return jsonify({"error": "Upload request is too large. Upload up to five files, each no larger than 8 MB."}), 413


@app.route("/extract", methods=["POST"])
def extract_files():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "Choose at least one file to extract."}), 400

    if len(files) > 5:
        return jsonify({
            "files": [{
                "filename": uploaded.filename or "Unnamed file",
                "status": "error",
                "error": "Upload up to five files at a time.",
            } for uploaded in files]
        }), 400

    results = []
    for uploaded in files:
        data = uploaded.stream.read(MAX_FILE_BYTES + 1)
        results.append(extract_document(uploaded.filename, uploaded.mimetype, data))

    return jsonify({"files": results})


@app.route("/analyze", methods=["POST"])
def analyze():
    data = request.get_json(silent=True)

    # Validate JSON body
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request."}), 400

    content = data.get("content") or ""
    url = data.get("url") or ""
    unavailable_sources = data.get("unavailable_sources", [])

    # Validate data types
    if not isinstance(content, str):
        return jsonify({"error": "Content must be text."}), 400

    if not isinstance(url, str):
        return jsonify({"error": "URL must be text."}), 400

    if not isinstance(unavailable_sources, list) or len(unavailable_sources) > 5:
        return jsonify({"error": "Invalid unavailable source details."}), 400

    normalized_sources = []
    for source in unavailable_sources:
        if not isinstance(source, dict) or not isinstance(source.get("filename"), str) or not isinstance(source.get("error"), str):
            return jsonify({"error": "Invalid unavailable source details."}), 400
        normalized_sources.append({
            "filename": source["filename"][:255],
            "error": source["error"][:500],
        })

    # Require at least one input
    if not content.strip() and not url.strip():
        if normalized_sources:
            details = "; ".join(
                f"{source['filename']}: {source['error']}"
                for source in normalized_sources
            )
            return jsonify({
                "error": f"No usable content remains. {details}",
                "coverage": {
                    "status": "insufficient",
                    "completed": [],
                    "unavailable": ["content", "uploaded_files"],
                    "unavailable_sources": normalized_sources,
                },
            }), 400
        return jsonify({
            "error": "Please provide posting text or an application URL."
        }), 400

    # Prevent excessively large input
    if len(content) > 20000:
        return jsonify({
            "error": "Posting text is too large. Maximum 20,000 characters."
        }), 400

    # Prevent excessively long URLs
    if len(url) > 2000:
        return jsonify({
            "error": "URL is too long."
        }), 400

    analysis_args = (data.get("type"), content.strip(), url.strip() or None)
    result = (
        analyze_input(*analysis_args, unavailable_sources=normalized_sources)
        if normalized_sources
        else analyze_input(*analysis_args)
    )

    return jsonify(result)


@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "ScamCheck backend running"})


if __name__ == "__main__":
    app.run(debug=False, port=5000)
