from flask import Flask, request, jsonify
from flask_cors import CORS
from scamcheck import analyze_input
from document_extraction import extract_document, MAX_FILE_BYTES
from source_analysis import analyze_sources, SOURCE_TYPES, URL_SOURCE_TYPES
import os
from dotenv import load_dotenv
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

load_dotenv()

app = Flask(__name__)
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 42 * 1024 * 1024


@app.errorhandler(RequestEntityTooLarge)
def upload_too_large(_error):
    return jsonify({"error": "Upload request is too large. Upload up to five files, each no larger than 8 MB."}), 413


@app.errorhandler(HTTPException)
def json_http_error(error):
    return jsonify({"error": error.description}), error.code


@app.errorhandler(Exception)
def json_unexpected_error(error):
    app.logger.error("Unhandled ScamCheck API error: %s", error, exc_info=True)
    return jsonify({"error": "The backend encountered an unexpected error. Please try again."}), 500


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
    sources = data.get("sources")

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

    if sources is not None:
        if not isinstance(sources, list) or len(sources) > 12:
            return jsonify({"error": "Submit up to 12 sources at a time."}), 400
        normalized_multi_sources = []
        seen_ids = set()
        total_text_chars = 0
        for index, source in enumerate(sources, start=1):
            if not isinstance(source, dict):
                return jsonify({"error": "Each source must be an object."}), 400
            source_id = source.get("id") or f"source-{index}"
            name = source.get("name") or f"Source {index}"
            source_type = source.get("type")
            content_value = source.get("content", "")
            url_value = source.get("url", "")
            source_status = source.get("status", "ready")
            source_error = source.get("error", "")
            if not all(isinstance(value, str) for value in (source_id, name, source_type, content_value, url_value, source_status, source_error)):
                return jsonify({"error": "Source fields must be text."}), 400
            if len(source_id) > 100 or len(name) > 255 or source_id in seen_ids:
                return jsonify({"error": "Source identifiers or names are invalid."}), 400
            if source_type not in SOURCE_TYPES:
                return jsonify({"error": f"Unsupported source type: {source_type}"}), 400
            if source_status not in {"ready", "success", "error"}:
                return jsonify({"error": "Invalid source status."}), 400
            if source_type in URL_SOURCE_TYPES and len(url_value) > 2000:
                return jsonify({"error": "A source URL is too long. Maximum 2,000 characters."}), 400
            if source_type not in URL_SOURCE_TYPES and len(content_value) > 20000:
                return jsonify({"error": f"Source {name} exceeds the 20,000 character limit."}), 400
            total_text_chars += len(content_value)
            seen_ids.add(source_id)
            normalized_multi_sources.append({
                "id": source_id,
                "name": name,
                "type": source_type,
                "content": content_value,
                "url": url_value,
                "status": source_status,
                "error": source_error[:500],
            })

        if total_text_chars > 50000:
            return jsonify({"error": "Combined source text is too large. Maximum is 50,000 characters."}), 400

        result = analyze_sources(
            normalized_multi_sources,
            legacy_content=content.strip(),
            legacy_url=url.strip() or None,
            unavailable_sources=normalized_sources,
        )
        return jsonify(result), 400 if result.get("error") else 200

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
