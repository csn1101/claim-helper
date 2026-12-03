# 🏥 Claim Helper

<p align="center">
  <strong>AI-powered assistance for Indian health insurance claim disputes</strong>
</p>

<p align="center">
  Extract • Explain • Challenge • Escalate
</p>

---

## 🚀 Overview

Claim Helper is an AI-assisted tool designed to help Indian health insurance policyholders understand and respond to claim rejections and partial settlements.

The system analyzes insurer communications, extracts key information, explains decisions in plain language, identifies potential weaknesses in the rejection rationale, and helps users navigate the official escalation process.

> ⚠️ Claim Helper is an assistance and education tool. It does not provide legal advice.

---

## ✨ Features

### Current Features

✅ Rule-based extraction engine

✅ Amazon Bedrock AI extraction engine

✅ Validation layer for AI outputs

✅ Synthetic test datasets

✅ Automated scoring framework

✅ Prompt-injection resistance testing

✅ Regression tests (152 passing)

✅ AWS infrastructure managed with Terraform

### Planned Features

🚧 Hybrid rule + AI extraction

🚧 Escalation eligibility calculator

🚧 Timeline and deadline engine

🚧 Plain-language rejection explanations

🚧 Grievance letter generator

🚧 Policy clause analysis

🚧 Web application

🚧 Real-world validation

---

# 🎯 Problem Statement

Health insurance claim rejections can be confusing and difficult to challenge.

Most policyholders struggle to answer questions such as:

- Why was my claim rejected?
- Which policy clause was used?
- Is the insurer's reason valid?
- What should I do next?
- Is it too late to appeal?
- How do I draft a grievance?

Claim Helper aims to make these answers easier to understand.

---

# 🏗 System Architecture

```text
                     Claim Letter
                           │
                           ▼
                  ┌────────────────┐
                  │ Rule Extractor │
                  └────────────────┘
                           │
                           ▼
                  ┌────────────────┐
                  │  AI Extractor  │
                  │ Amazon Bedrock │
                  └────────────────┘
                           │
                           ▼
                  ┌────────────────┐
                  │  Validation    │
                  │     Layer      │
                  └────────────────┘
                           │
                           ▼
                 Structured Claim Data
                           │
              ┌────────────┴────────────┐
              ▼                         ▼
      Escalation Engine         Letter Generator
```

---

# 🔒 Design Principles

## Rules Where Rules Belong

Deterministic logic such as:

- deadlines
- escalation timelines
- eligibility checks
- calculations

must be implemented in plain Python.

---

## AI Where AI Helps

Large Language Models are used for:

- information extraction
- summarization
- explanation
- drafting letters

---

## Model Proposes, Code Verifies

The AI model is never trusted blindly.

Extracted values are validated before acceptance.

Examples:

- Claim number must appear in the source document.
- Policy number must appear in the source document.
- Clauses must appear in the source document.
- Dates must be valid.
- Decisions must match known values.

---

## Don't Guess

Missing information should return:

```python
None
```

rather than an invented value.

Incorrect extraction is worse than incomplete extraction.

---

# 📊 Current Extraction Fields

| Field | Status |
|---------|----------|
| Claim Number | ✅ |
| Policy Number | ✅ |
| Letter Date | ✅ |
| Admission Date | ✅ |
| Discharge Date | ✅ |
| Claim Amount | ✅ |
| Decision Type | ✅ |
| Clause Cited | ✅ |

Supported decisions:

```text
rejected
partially_settled
closed_pending_documents
```

---

# 🧪 Evaluation Framework

The project includes a scoring framework that compares extraction results against answer keys.

## Sample Dataset

13 synthetic claim letters covering:

1. Pre-existing disease
2. Initial waiting period
3. Cataract waiting period
4. Non-disclosure
5. Room-rent proportionate deduction
6. Non-payable items
7. Late intimation
8. Missing documents
9. Policy lapsed
10. Stay under 24 hours
11. Sub-limit exceeded
12. Cosmetic surgery exclusion
13. Missing justification

---

## Hard Dataset

9 adversarial letters including:

- Prompt injection
- OCR-style corruption
- Hindi content
- Ambiguous dates
- Missing fields
- Tables
- Email-style correspondence
- Scan noise
- "Don't guess" scenarios

---

# 📈 Results

## Rule-Based Extractor

Strong performance on synthetic letters.

Weaknesses:

- Clause specificity
- OCR noise
- Non-standard formats
- Multi-language documents

---

## Bedrock AI Extractor

Current benchmark:

| Dataset | Result |
|----------|----------|
| Standard Set | 100% |
| Hard Set | 100% |

These results should be treated as regression benchmarks rather than real-world accuracy figures.

The next major milestone is testing against real claim letters (with user consent).

---

# ☁️ AWS Infrastructure

## Current AWS Services

- AWS Organizations
- IAM Identity Center
- Amazon S3
- Amazon Bedrock
- AWS Budgets
- Cost Anomaly Detection
- Terraform

Region:

```text
ap-south-1 (Mumbai)
```

---

## Planned AWS Services

- AWS Lambda
- Amazon Textract
- Amazon API Gateway
- Amazon DynamoDB
- Amazon Cognito
- AWS Amplify

---

# 📂 Project Structure

```text
claim_helper/
├── app/
│   ├── extract.py
│   ├── bedrock_extract.py
│   ├── evaluate.py
│   └── __init__.py
│
├── scripts/
│   └── bedrock_hello.py
│
├── tests/
│   ├── test_extract.py
│   ├── test_bedrock_extract.py
│   ├── test_evaluate.py
│   └── test_answer_keys.py
│
├── sample_letters/
│
├── sample_letters_hard/
│
├── infra/
│   ├── bootstrap/
│   └── envs/
│
├── pytest.ini
├── requirements.txt
├── README.md
└── .gitignore
```

---

# 🚀 Quick Start

## Clone Repository

```bash
git clone https://github.com/csn1101/claim-helper.git
cd claim-helper
```

## Create Virtual Environment

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

## Run Tests

```bash
pytest
```

---

# 🤖 Running the Extractors

## Rule-Based Evaluation

```bash
python -m app.evaluate
```

## Hard Dataset

```bash
python -m app.evaluate --letters sample_letters_hard
```

## AI Evaluation

```bash
python -m app.evaluate --ai
```

## AI Evaluation Against Hard Dataset

```bash
python -m app.evaluate --ai --letters sample_letters_hard
```

---

# 🛣 Roadmap

## Phase 1 — Extraction ✅

- Rule-based extraction
- AI extraction
- Validation
- Scoring framework

## Phase 2 — Hybrid Engine 🚧

- Rule + AI comparison
- Confidence scoring
- Disagreement detection

## Phase 3 — Claim Reasoning 🚧

- Escalation timelines
- Next-step guidance
- Deadline calculation

## Phase 4 — User Assistance 🚧

- Rejection explanations
- Policy analysis
- Complaint generation

## Phase 5 — Product 🚧

- API
- Frontend
- Authentication
- Real-user validation

---

# 🔐 Privacy & Security

Guiding principles:

- Minimal data collection
- No personal data committed to git
- Short retention periods
- User consent for real documents
- Compliance with India's DPDP Act
- Health data processed using approved AWS services

Real claim documents should never be committed to the repository.

Use:

```text
private_data/
```

which remains excluded from version control.

---

# ⚖ Disclaimer

Claim Helper is an educational and informational tool.

It is not a law firm, legal advisor, insurance consultant, or financial advisor.

Users remain responsible for reviewing all outputs and making their own decisions regarding claims, grievances, complaints, appeals, and legal proceedings.

---

# 👨‍💻 Author

**Chandan Sengupta**

AI Cloud Engineer • AWS Builder • Generative AI Practitioner

Building practical AI systems that solve real-world problems.

---

⭐ If you find this project interesting, consider starring the repository and following its progress.