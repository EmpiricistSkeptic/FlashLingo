import requests
import json
import logging
from pydantic import ValidationError

from django.conf import settings

from .prompts import BASE_PROMPT

from .schemas import FlashcardAIResponse


logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {
    "ru": "russian",
    "en": "english",
    "es": "spanish",
    "fr": "french",
    "de": "german",
    "it": "italian",
    "pt": "portuguese",
    "id": "indonesian",
    "ja": "japanese",
    "ko": "korean",
    "zh": "chinese",
    "nl": "dutch",
    "pl": "polish",
    "sv": "swedish",
    "no": "norwegian",
    "da": "danish",
    "fi": "finnish",
    "el": "greek",
    "tr": "turkish",
    "uk": "ukrainian",
    "ro": "romanian",
    "cs": "czech",
    "hu": "hungarian",
}

class AIServiceError(Exception):
    """
    Raised when DeepSeek cannot provide a valid result.
    """
    pass

class DeepSeekService:
    def __init__(self):
        self.api_key = getattr(settings, "DEEPSEEK_API_KEY", None)
        self.api_url = getattr(settings, "DEEPSEEK_API_URL")
        self.model = getattr(settings, "DEEPSEEK_MODEL")
        self.session = requests.Session()

    def _parse_response(self, raw_response: dict) -> dict:
        try:
            content = raw_response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning(
                "Unexpected DeepSeek response structure: %s",
                exc,
            )
            raise AIServiceError(
                "The AI provider returned an unexpected response."
            ) from exc
    
        if not isinstance(content, str) or not content.strip():
            raise AIServiceError(
                "The AI provider returned empty content."
            )
    
        content = content.strip()
    
        if content.startswith("```"):
            content = (
                content
                .replace("```json", "")
                .replace("```", "")
                .strip()
            )
    
        try:
            data = json.loads(content)
    
        except json.JSONDecodeError as exc:
            logger.warning(
                "DeepSeek returned invalid JSON."
            )
            raise AIServiceError(
                "The AI provider returned invalid JSON."
            ) from exc
    
        try:
            validated_data = FlashcardAIResponse.model_validate(data)
    
        except ValidationError as exc:
            logger.warning(
                "DeepSeek response failed Pydantic validation: %s",
                exc,
            )
            raise AIServiceError(
                "The AI provider returned data in an unexpected format."
            ) from exc
    
        result = validated_data.model_dump(exclude_none=True)
        result["corrected_text"] = validated_data.corrected_text

        return result

    def generate_json(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            max_tokens: int = 800,
            temperature: float = 0.4,
    ) -> dict:

        if not self.api_key:
            raise AIServiceError("DeepSeek api key is not configured.")

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                }
            ],
            "response_format": {
                "type": "json_object",
            },
            "max_tokens": max_tokens,
            "temperature": temperature,
            "thinking": {
                "type": "disabled",
            },
        }

        try:
            response = self.session.post(
                self.api_url,
                json=payload,
                headers={
                    "Authorization": (
                        f"Bearer {self.api_key}"
                    ),
                    "Content-Type": (
                        "application/json"
                    ),
                },
                timeout=(5, 30),
            )

            response.raise_for_status()
        except requests.exceptions.Timeout as exc:
            logger.warning(
                "DeepSeek game request timed out"
            )

            raise AIServiceError(
                "DeepSeek request timed out."
            ) from exc

        except requests.exceptions.RequestException as exc:
            logger.warning(
                "DeepSeek game request failed: %s",
                exc,
            )

            raise AIServiceError(
                "Could not reach the AI provider."
            ) from exc

        try:
            raw_response = response.json()
            content = raw_response["choices"][0]["message"]["content"]
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ) as exc:
            logger.warning(
                "Unexpected DeepSeek response "
                "shape: %s",
                exc,
            )

            raise AIServiceError(
                "The AI provider returned "
                "an unexpected response."
            ) from exc

        if not content:
            raise AIServiceError(
                "The AI provider returned empty content."
            )

        content = content.strip()

        # Defensive handling if the model returns
        # a fenced JSON block despite JSON mode.
        if content.startswith("```"):
            content = (
                content
                .replace("```json", "")
                .replace("```", "")
                .strip()
            )

        try:
            data = json.loads(content)

        except json.JSONDecodeError as exc:
            logger.warning(
                "DeepSeek returned invalid game JSON: %r",
                content,
            )

            raise AIServiceError(
                "The AI provider returned invalid JSON."
            ) from exc

        if not isinstance(data, dict):
            raise AIServiceError(
                "The AI provider returned "
                "an invalid JSON object."
            )

        return data



    def build_system_prompt(self, language_pair) -> str:
        native_lang = LANGUAGE_NAMES.get(language_pair.native_language, language_pair.native_language)
        learning_lang = LANGUAGE_NAMES.get(language_pair.learning_language, language_pair.learning_language)

        system_prompt = BASE_PROMPT.format(native_language=native_lang, learning_language=learning_lang)

        return system_prompt

    def translate(self, text: str, language_pair):

        if not self.api_key:
            raise AIServiceError(
                "DeepSeek API key is not configured."
            )
        try:
            system_prompt = self.build_system_prompt(language_pair)
            messages_payload = [{"role": "system", "content": system_prompt},
                                {"role": "user", "content": text}]
            data = {
                "model": self.model,
                "messages": messages_payload,
                "max_tokens": 2500,
                "temperature": 0.3,
                "thinking": {
                    "type": "disabled"
                },
                "response_format": {
                    "type": "json_object",
                },
            }
            logger.info(
                "DeepSeek request: user_id=%s, language_pair_id=%s, text_length=%s",
                language_pair.user_id,
                language_pair.id,
                len(text),
            )

            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            response = self.session.post(
                self.api_url,
                json=data,
                headers=headers,
                timeout=(5, 30)
            )
            response.raise_for_status()
            raw_response = response.json()
            logger.info(
                "DeepSeek response received: user_id=%s, language_pair_id=%s",
                language_pair.user_id,
                language_pair.id,
            )
            result = self._parse_response(raw_response)
            if result["text"] != text.strip():
                logger.warning(
                    "DeepSeek changed original text: user_id=%s, language_pair_id=%s",
                    language_pair.user_id,
                    language_pair.id,
                )
                raise AIServiceError(
                    "The AI provider modified the original text."
                )

            return result
        except requests.exceptions.Timeout:
            logger.error(
                "DeepSeek API timeout for user_id=%s, language_pair_id=%s",
                language_pair.user_id,
                language_pair.id,
            )
            raise
                    
        except requests.exceptions.RequestException as e:
            logger.exception(
                "HTTP error during DeepSeek request: user_id=%s, language_pair_id=%s",
                language_pair.user_id,
                language_pair.id,
            )
            raise
                    
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
            logger.exception(
                "Unexpected DeepSeek response format: user_id=%s, language_pair_id=%s",
                language_pair.user_id,
                language_pair.id,
            )
            raise 
                    




