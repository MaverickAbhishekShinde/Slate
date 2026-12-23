from __future__ import annotations

from typing import Any

from slate_api.ai.provider import AIResponse, parse_json_response


class GeminiProvider:
    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash-lite") -> None:
        self.api_key = api_key
        self.model_name = model_name
        self._client: Any = None

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate_json(self, system_prompt: str, user_payload: str) -> tuple[dict[str, Any], AIResponse]:
        if not self.is_configured():
            raise RuntimeError("GEMINI_API_KEY is not configured. Set it in .env to enable AI reasoning.")

        from google.genai import types
        import time

        client = self._get_client()
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=user_payload,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                break
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                if ("429" in msg or "503" in msg or "RESOURCE_EXHAUSTED" in msg or "UNAVAILABLE" in msg) and attempt < 3:
                    time.sleep(15 if "429" in msg or "RESOURCE_EXHAUSTED" in msg else 3 * (attempt + 1))
                    continue
                raise
        else:
            assert last_exc is not None
            raise last_exc
        raw_text = response.text or "{}"
        usage = getattr(response, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
        out_tok = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
        meta = AIResponse(text=raw_text, model=self.model_name, input_tokens=in_tok, output_tokens=out_tok)
        return parse_json_response(raw_text), meta
