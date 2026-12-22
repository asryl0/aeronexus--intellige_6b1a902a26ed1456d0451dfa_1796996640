# AeroNexus — External API Integrations Module

Isolated Python module providing normalized, resilient clients for all external services required by AeroNexus:

1. **OpenSky Network** (`OpenSkyClient`): Live aircraft state vectors (`/states/all`) with bounding-box and ICAO24 filtering.
2. **Weather API** (`WeatherClient`): Current airport weather via OpenWeatherMap or WeatherAPI, including operational severity classification (`normal`, `advisory`, `warning`, `severe`).
3. **LLM Providers** (`LLMClient`): Unified Groq + Google Gemini chat/JSON completion client with automatic primary-to-secondary fallback.
4. **Twilio** (`TwilioClient`): Passenger SMS and WhatsApp notifications with E.164 validation and PII masking.

---

## Setup & Local Execution

```bash
pip install -r external_integrations/requirements.txt
cp external_integrations/.env.example .env
```

Run the module test suite from the repository root:

```bash
python -m pytest external_integrations/tests -v
```

### Offline / Mock Mode

Set `AERONEXUS_MOCK_MODE=true` (or pass `IntegrationConfig(mock_mode=True)`) so downstream modules (Digital Twin, LangGraph agents, Flask backend) can run end-to-end without live API keys or internet access.

---

## Integration Contracts for Other AeroNexus Modules

All responses are returned as Pydantic v2 models (`external_integrations/models.py`) and can be serialized cleanly via `.model_dump()`.

### 1. Airport Digital Twin & Disruption Engine
- `facade.opensky.get_states(bbox=(lamin, lomin, lamax, lomax), icao24=[...])` -> `OpenSkyResponse`
- `facade.weather.get_current_weather(location="JFK")` or `(lat=40.6413, lon=-73.7781)` -> `WeatherCondition`

### 2. Multi-Agent Orchestration (LangGraph)
- `facade.llm.generate(messages=[{"role": "user", "content": "..."}], json_mode=False)` -> `LLMResponse`
- `facade.llm.generate_json(messages=[...])` -> `dict`

### 3. Passenger Communication & Flask Backend
- `facade.twilio.send_sms(to_number="+14155552671", body="Flight delayed 30m", channel="sms")` -> `SMSNotificationResult`
- `facade.health_summary()` -> non-sensitive configuration readiness dictionary for `/health` endpoints.

### Error Handling Convention
All errors inherit from `IntegrationError` (`ConfigurationError`, `ValidationError`, `UpstreamAPIError`) and implement `.to_dict()` for consistent Flask JSON error responses.

---

## Architectural Notes & Assumptions
- At the time of module creation, the repository `main` branch contained only `README.md`, `.gitignore`, and deliverable placeholder folders (no shared Flask app, LangGraph graph, or DB schema yet).
- This module is intentionally self-contained under `external_integrations/` so it introduces zero file conflicts with the other five modules.
- Direct REST calls via `httpx` are used instead of heavy vendor SDKs to keep dependencies minimal and transport mocking deterministic.
