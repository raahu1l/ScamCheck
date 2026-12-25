<div align="center">

# 🔎 ScamCheck

**Verify before you trust: evidence-based scam-risk analysis for jobs, internships, and scholarships**

[![React](https://img.shields.io/badge/React-Frontend-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-Build-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vitejs.dev/)
[![Python](https://img.shields.io/badge/Python-Backend-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-REST_API-black?style=for-the-badge&logo=flask)](https://flask.palletsprojects.com/)
[![Groq](https://img.shields.io/badge/Groq-LLM_Inference-orange?style=for-the-badge)](https://groq.com/)


</div>

👉 **Live demo:** https://scam-check-zeta.vercel.app/

---

## 📖 Description
ScamCheck is an AI-assisted risk-analysis tool for opportunities that might be scams. You submit messages, documents, screenshots, and links, and it combines deterministic detection rules with contextual AI reasoning to give a verdict backed by evidence from your own sources.

## 🖥️ Screenshots

### Interface
![ScamCheck Interface](./docs/screenshots/interface.png)

### Analysis Results
![ScamCheck Analysis](./docs/screenshots/analysis.png)

## ❗ Problem
Students often meet fake internships, jobs, and scholarships that use disguised registration fees, requests for UPI details or transaction IDs, instant-selection claims, referral schemes, and urgency-based messaging. ScamCheck helps users examine the evidence before they share personal information or make a payment.

## 📱 Features
- **Multi-source input:** paste text, upload PDF, DOCX, TXT, and image files, and analyze multiple URLs in one assessment
- **Extraction and OCR:** reads documents, images, and scanned PDFs, and reports individual extraction failures instead of ignoring them
- **Multi-signal detection:** structural signals (instant selection, referral incentives, batch codes), technical signals (email and domain checks, Google Forms fields, payment, UPI, and UTR requests), and AI contextual analysis using Groq
- **Cross-source verification:** flags conflicting stipend, role, duration, or payment details across sources; missing information is never treated as a contradiction
- **Source attribution:** every finding is linked to the source it came from
- **Honest coverage reporting:** partial analysis is supported, and incomplete checks are shown in the result

## 🧠 How It Works
1. **Input:** text, documents, and multiple URLs are submitted together.
2. **Extraction:** content is extracted from each source (with OCR where needed).
3. **Signal detection:** structural and technical signals are checked.
4. **Cross-source comparison:** details are compared across the submitted sources.
5. **AI reasoning:** Groq adds contextual analysis, and its findings are validated against the submitted evidence.
6. **Risk fusion:** deterministic rules combine everything into a verdict, with evidence and actionable advice.

## 🛠️ Tech Stack
| Layer | Technology |
|------|-----------|
| Frontend | React, Vite, CSS |
| Backend | Python, Flask, Gunicorn |
| AI | Groq API |
| Document Processing | PyMuPDF, python-docx, pytesseract, Tesseract OCR |
| Analysis | BeautifulSoup, regex detection, Google Forms parsing |
| Deployment | Vercel |

## 🏗️ Architecture
```
frontend/    # React + Vite app
backend/     # Flask API, detection rules, extraction, risk fusion
```

## 🚦 Risk Verdicts
- 🟢 **Likely Safe:** no significant warning signals in the completed checks
- 🟡 **Caution:** warning signals or incomplete checks need further verification
- 🔴 **High Risk:** the evidence supports significant scam-related warning signals

## 🔐 Reliability & Security
- File type, upload size, and file-count validation
- URL validation that blocks private and reserved IP addresses (SSRF protection)
- Redirects disabled and response-size limits during URL retrieval
- Error handling for OCR and document extraction
- AI-generated findings checked against submitted evidence

## ⚠️ Disclaimer
ScamCheck is a risk-analysis assistant, not a company-verification service. A **Likely Safe** result does not guarantee an opportunity is legitimate, and **High Risk** is not a legal finding of fraud. Always verify organizations through official sources before sharing personal information or paying anything.

## 🏆 Built for HACKDAY 1.0
Built for **HACKDAY 1.0 (DECODEP)**. Theme: *Tech for a Better Tomorrow*.

## 🧭 How to Use
1. Open the [live app](https://scam-check-zeta.vercel.app/).
2. Add your evidence: paste the offer message, upload files (PDF, DOCX, TXT, or images), and add any links such as the company website or application form.
3. Run the analysis.
4. Read the verdict (Likely Safe, Caution, or High Risk), along with the evidence behind it and the suggested next steps.
5. Verify the organization through official sources before sharing personal details or paying anything.

💡 **Tip:** the more sources you add (offer letter, website, application form), the better the cross-source checks work.

## 📄 License
MIT

---

## 👨‍💻 Author

**Rahul Walawalkar**

GitHub: [@raahu1l](https://github.com/raahu1l)

Developed with curiosity, continuous learning, and the assistance of AI tools throughout implementation and debugging.

Thanks for stopping by! I hope you enjoy exploring this project as much as I enjoyed building it.

⭐ If you like this project or find it useful, consider giving it a star!
