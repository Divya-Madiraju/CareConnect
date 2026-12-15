# AI/ML Safety & Clinical Governance

All models in `ai_engine/` are strictly **advisory decision-support tools**. They must never autonomously diagnose conditions, prescribe medications, deny appointments, or determine discharge eligibility.

## Model Registry (`GET /api/v1/ai/models`)

1. **`appointment-no-show-v1`** (`ai_engine/appointment_prediction/model.py`)
   - **Algorithm**: `StandardScaler` + `LogisticRegression` trained on synthetic cohort (`n=600`).
   - **Features**: `lead_time_days`, `prior_no_shows`, `prior_completed`, `day_of_week`, `hour_of_day`, `sms_reminder_enabled`.
   - **Governance**: Excludes demographic/protected attributes; used solely to trigger proactive reminders.
2. **`readmission-risk-v1`** (`ai_engine/readmission_analytics/model.py`)
   - **Algorithm**: `StandardScaler` + `LogisticRegression` with ROC-AUC and Brier calibration reporting.
   - **Governance**: Research & care-coordination prioritization only; attending physicians retain sole discharge authority.
3. **`demand-forecast-v1`** (`ai_engine/demand_forecasting/model.py`)
   - **Algorithm**: `Ridge` regression with weekly Fourier seasonal terms and 90% residual intervals.
4. **NLP & Administrative Helpers (`ai_engine/nlp/clinical_helpers.py`)**
   - **Extractive Summarizer**: Selects key sentences verbatim from source text (`AI-GENERATED` label, preserves original record).
   - **Administrative Chatbot**: Navigation, visiting hours, and billing FAQs; immediately escalates urgent symptom keywords (`chest pain`, `shortness of breath`, `stroke`, etc.) to emergency services and refuses diagnostic/prescribing queries.
   - **ICD-10 Coding Assistant**: Suggests candidate codes (`finalized=False`), requiring authorized human review.
