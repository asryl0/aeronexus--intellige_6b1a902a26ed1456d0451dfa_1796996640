"""AeroNexus External API Integrations Module.

Provides isolated, normalized clients for:
- OpenSky Network (aircraft state vectors)
- Weather APIs (OpenWeatherMap / WeatherAPI)
- Generative AI LLMs (Groq and Google Gemini with fallback)
- Twilio (SMS / WhatsApp passenger notifications)
"""

from .adapters import ExternalIntegrationsFacade
from .config import IntegrationConfig
from .exceptions import (
    ConfigurationError,
    IntegrationError,
    UpstreamAPIError,
    ValidationError,
)
from .llm import LLMClient
from .models import (
    FlightState,
    LLMMessage,
    LLMResponse,
    OpenSkyResponse,
    SMSNotificationResult,
    WeatherCondition,
)
from .opensky import OpenSkyClient
from .twilio_client import TwilioClient
from .weather import WeatherClient, classify_weather_severity

__all__ = [
    "ConfigurationError",
    "ExternalIntegrationsFacade",
    "FlightState",
    "IntegrationConfig",
    "IntegrationError",
    "LLMClient",
    "LLMMessage",
    "LLMResponse",
    "OpenSkyClient",
    "OpenSkyResponse",
    "SMSNotificationResult",
    "TwilioClient",
    "UpstreamAPIError",
    "ValidationError",
    "WeatherClient",
    "WeatherCondition",
    "classify_weather_severity",
]
