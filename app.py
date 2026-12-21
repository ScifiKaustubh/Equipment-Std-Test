# ==========================================================================
# app.py  —  STANDALONE AI BACKEND SERVICE (runs OUTSIDE Contact Elements)
# Put this in its own folder, next to Ollama. Run it on its own:
#     python -m pip install flask requests pymupdf pypdf
#     python app.py
# The CE frontend (Home.jsx) calls it at AI_SERVICE_URL + /api/analyze.
# ==========================================================================

from flask import Flask, request, jsonify
from pathlib import Path
from werkzeug.utils import secure_filename
import uuid
import json
import re
import base64
import requests
import fitz  # PyMuPDF
from pypdf import PdfReader

app = Flask(__name__)

# Application settings
BASE_DIR = Path(__file__).resolve().parent

UPLOAD_FOLDER = BASE_DIR / "uploads"
RESULT_FOLDER = BASE_DIR / "results"

UPLOAD_FOLDER.mkdir(exist_ok=True)
RESULT_FOLDER.mkdir(exist_ok=True)

# Maximum total request size: 50 MB
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024


# ------------------------------------------------
# CORS — lets the CE page (http://localhost:8080) call this service (5000).
# Done by hand so no extra package (flask-cors) is needed.
# ------------------------------------------------

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


# ------------------------------------------------
# OLLAMA CONFIGURATION
# ------------------------------------------------

OLLAMA_URL = "http://localhost:11434"

# Exact name from `ollama ls`. This model accepts Text + Image.
MODEL_NAME = "qwen2.5vl:latest"

OLLAMA_CHAT_URL = f"{OLLAMA_URL}/api/chat"


# ------------------------------------------------
# HEALTH CHECK (so hitting "/" does not error)
# ------------------------------------------------

@app.route("/")
def home():
    return jsonify({"service": "equipment-standardization-ai", "status": "ok"})


# ------------------------------------------------
# VALIDATE PDF FILES
# ------------------------------------------------

def validate_pdf(file):

    if not file or not file.filename:
        return False

    filename = secure_filename(file.filename)

    if not filename.lower().endswith(".pdf"):
        return False

    file.stream.seek(0)
    signature = file.stream.read(5)
    file.stream.seek(0)

    return signature == b"%PDF-"


# ------------------------------------------------
# READ TEXT FROM A PDF
# ------------------------------------------------

def extract_pdf_text(pdf_path):

    reader = PdfReader(str(pdf_path))

    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        pages.append(f"\n--- Page {page_number} ---\n{page_text}")

    return "\n".join(pages)


# ------------------------------------------------
# CONVERT PDF PAGES TO IMAGES (base64 JPEG)
# ------------------------------------------------

def convert_pdf_to_images(pdf_path, max_pages=4):

    images = []

    document = fitz.open(str(pdf_path))

    for page_number in range(min(len(document), max_pages)):
        page = document.load_page(page_number)

        pix = page.get_pixmap(
            matrix=fitz.Matrix(2.0, 2.0),
            alpha=False
        )

        image_bytes = pix.tobytes("jpeg")

        encoded = base64.b64encode(image_bytes).decode("utf-8")
        images.append(encoded)

    document.close()

    return images


# ------------------------------------------------
# BUILD THE PROMPT
# ------------------------------------------------

def build_prompt(drawing_text, datasheet_text, job_id):

    return f"""
You are a manufacturing process-planning and equipment-standardisation
assistant for a gear and shaft machining plant.

You are given an engineering drawing (as images) and a data sheet (text below).
Produce a complete engineering report.

Return ONLY a single JSON object. No prose, no markdown, no code fences.

The JSON object must have exactly these keys:

{{
  "process_flow": [
    {{
      "step": 1,
      "operation_code": "OP 10",
      "operation": "short operation title",
      "category": "process category or machine group",
      "capacity_status": "not_assessed",
      "details": "what the operation does, with key dimensions / tolerances if visible",
      "remarks": "short note, or empty string"
    }}
  ],
  "technical_specifications": [
    {{
      "parameter": "name of the dimension / spec",
      "value": "value with unit",
      "status": "documented",
      "remarks": "short note, or empty string"
    }}
  ],
  "items_to_confirm": [
    {{
      "parameter": "item that is unclear or assumed",
      "value": "assumed value, or empty string",
      "remarks": "why it needs confirmation"
    }}
  ],
  "overall_conclusion": "one short paragraph"
}}

Rules:
- "process_flow" must be the full operation routing, in correct sequence,
  numbered in steps of 10 ("OP 10", "OP 20", ...).
- "capacity_status" must be exactly one of:
  "new_machine", "existing_capacity", "not_assessed".
  Use "not_assessed" unless the documents clearly indicate otherwise,
  because existing plant machine capacity is not known to you.
- "status" in technical_specifications must be exactly one of:
  "documented" (clearly stated in the documents),
  "inferred" (reasonably derived), "unspecified" (missing).
- Use only what the documents support. Do not invent operations or values.
- Keep every field present. Use an empty string "" when you have nothing.

==================================================
DATA SHEET TEXT
==================================================

{datasheet_text}

==================================================
DRAWING TEXT (if any was extractable)
==================================================

{drawing_text}

==================================================
JOB ID
==================================================

{job_id}
"""


# ------------------------------------------------
# PARSE THE MODEL OUTPUT INTO THE REPORT OBJECT
# ------------------------------------------------

def parse_report(raw_text):

    text = (raw_text or "").strip()

    # Drop any <think>...</think> block that a thinking model may leak.
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    # Strip markdown code fences if present.
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n", "", text)
        text = re.sub(r"\n```$", "", text).strip()

    # Isolate the JSON object if the model added text around it.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]

    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"AI did not return valid JSON: {error}")

    if not isinstance(data, dict):
        raise RuntimeError("AI response was not a JSON object.")

    report = {
        "process_flow": data.get("process_flow") or [],
        "technical_specifications": data.get("technical_specifications") or [],
        "items_to_confirm": data.get("items_to_confirm") or [],
        "overall_conclusion": data.get("overall_conclusion") or "",
    }

    if not isinstance(report["process_flow"], list):
        report["process_flow"] = []
    if not isinstance(report["technical_specifications"], list):
        report["technical_specifications"] = []
    if not isinstance(report["items_to_confirm"], list):
        report["items_to_confirm"] = []

    return report


# ------------------------------------------------
# RUN AI ANALYSIS USING OLLAMA
# Returns a dict:
#   process_flow, technical_specifications, items_to_confirm, overall_conclusion
# ------------------------------------------------

def run_ai_analysis(drawing_path, datasheet_path, job_id):

    drawing_text = extract_pdf_text(drawing_path)
    datasheet_text = extract_pdf_text(datasheet_path)

    # Drawing is sent as images so the vision model can read the geometry.
    # Data sheet is passed as text (it is a textual document).
    drawing_images = convert_pdf_to_images(drawing_path, max_pages=4)

    prompt = build_prompt(drawing_text, datasheet_text, job_id)

    messages = [
        {
            "role": "user",
            "content": prompt,
            "images": drawing_images
        }
    ]

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0.2,
            "num_ctx": 16384
        }
    }

    response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=1800)
    response.raise_for_status()

    content = (
        response.json()
        .get("message", {})
        .get("content", "")
    )

    if not content:
        raise RuntimeError("Ollama returned an empty result.")

    return parse_report(content)


# ------------------------------------------------
# PDF UPLOAD AND ANALYSIS ENDPOINT
# ------------------------------------------------

@app.route("/api/analyze", methods=["POST", "OPTIONS"])
def analyze():

    # CORS preflight (if the browser sends one).
    if request.method == "OPTIONS":
        return ("", 204)

    try:

        drawing = request.files.get("drawing")
        datasheet = request.files.get("datasheet")

        if not drawing or not datasheet:
            return jsonify({"success": False, "error": "Please upload both PDF files."}), 400

        if not validate_pdf(drawing):
            return jsonify({"success": False, "error": "Invalid engineering drawing PDF."}), 400

        if not validate_pdf(datasheet):
            return jsonify({"success": False, "error": "Invalid data sheet PDF."}), 400

        job_id = str(uuid.uuid4())

        job_folder = UPLOAD_FOLDER / job_id
        job_folder.mkdir(parents=True, exist_ok=True)

        drawing_path = job_folder / "engineering_drawing.pdf"
        datasheet_path = job_folder / "datasheet.pdf"

        drawing.save(drawing_path)
        datasheet.save(datasheet_path)

        print("\n--------------------------------")
        print("PDF UPLOAD SUCCESSFUL")
        print("Job ID:", job_id)
        print("--------------------------------\n")

        try:

            ai_result = run_ai_analysis(drawing_path, datasheet_path, job_id)

            (RESULT_FOLDER / f"{job_id}.json").write_text(
                json.dumps(ai_result, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )

            return jsonify({
                "success": True,
                "job_id": job_id,
                "result": ai_result
            })

        except requests.exceptions.ConnectionError:
            return jsonify({"success": False, "job_id": job_id,
                            "error": "Ollama is not running. Please start Ollama and try again."}), 503

        except requests.exceptions.Timeout:
            return jsonify({"success": False, "job_id": job_id,
                            "error": "AI analysis timed out. Please try again."}), 504

        except Exception as error:
            print("AI analysis error:", error)
            return jsonify({"success": False, "job_id": job_id, "error": str(error)}), 500

    except Exception as error:
        print("Application error:", error)
        return jsonify({"success": False, "error": "An unexpected server error occurred."}), 500


# ------------------------------------------------
# FILE SIZE ERROR HANDLER
# ------------------------------------------------

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({"success": False, "error": "Upload size exceeded the 50 MB limit."}), 413


# ------------------------------------------------
# START APPLICATION
# ------------------------------------------------

if __name__ == "__main__":
    # app.run(host="0.0.0.0", port=5000, debug=False) if the CE page runs on a different machine than this service.
    app.run(host="127.0.0.1", port=5000, debug=False)
