"""
LLM Provider abstraction — supports Anthropic, Google Gemini (free), and Ollama (free local).
Each provider handles its own tool-calling format and conversation loop.
"""

import json
import logging
import os
import urllib.request
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

ToolHandler = Callable[[str, dict], str]  # (tool_name, tool_input) -> result_text


@dataclass
class LLMResult:
    """Normalized result from any provider."""
    text_responses: list[str] = field(default_factory=list)
    tool_calls_made: list[str] = field(default_factory=list)
    error: str | None = None


# ---------------------------------------------------------------------------
# Tool format converters
# ---------------------------------------------------------------------------

def _anthropic_tools(tools: list[dict]) -> list[dict]:
    """Tools are already in Anthropic format."""
    return tools



def _ollama_tools(tools: list[dict]) -> list[dict]:
    """Convert Anthropic tool format to OpenAI/Ollama format."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool.get("input_schema", {}),
            },
        }
        for tool in tools
    ]


# ---------------------------------------------------------------------------
# Anthropic Provider (paid — needs ANTHROPIC_API_KEY)
# ---------------------------------------------------------------------------

class AnthropicProvider:
    """Uses the Anthropic Messages API with native tool-use."""

    def __init__(self, model: str = "claude-sonnet-4-5-20250929"):
        from anthropic import Anthropic
        self.client = Anthropic()
        self.model = model
        logger.info(f"Anthropic provider: model={model}")

    def reason(
        self,
        system_prompt: str,
        user_message: str,
        tools: list[dict],
        tool_handler: ToolHandler,
        max_turns: int = 10,
    ) -> LLMResult:
        result = LLMResult()
        messages: list[dict] = [{"role": "user", "content": user_message}]

        for _ in range(max_turns):
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system_prompt,
                tools=_anthropic_tools(tools),
                messages=messages,
            )

            tool_calls = [b for b in response.content if b.type == "tool_use"]
            text_blocks = [b for b in response.content if b.type == "text"]

            for tb in text_blocks:
                result.text_responses.append(tb.text)

            if not tool_calls:
                break

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for tc in tool_calls:
                res = tool_handler(tc.name, tc.input)
                result.tool_calls_made.append(f"{tc.name}: {res}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tc.id,
                    "content": res,
                })
            messages.append({"role": "user", "content": tool_results})

        return result


# ---------------------------------------------------------------------------
# Google Gemini Provider (FREE — needs GOOGLE_API_KEY)
# Uses the new google.genai SDK with gemini-2.5-flash (free tier)
# ---------------------------------------------------------------------------

class GeminiProvider:
    """Uses Google Gemini API with function calling via google.genai SDK."""

    def __init__(self, model: str = "gemini-2.5-flash"):
        from google import genai
        from google.genai import types
        self.genai = genai
        self.types = types
        api_key = os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            raise ValueError(
                "GOOGLE_API_KEY not set. Get a free key at: https://aistudio.google.com/apikey"
            )
        self.client = genai.Client(api_key=api_key)
        self.model_name = model
        logger.info(f"Gemini provider: model={model} (google.genai SDK)")

    def _schema_from_dict(self, d: dict):
        """Convert a JSON Schema dict to a google.genai Schema object."""
        types = self.types
        type_map = {
            "object": types.Type.OBJECT,
            "string": types.Type.STRING,
            "array": types.Type.ARRAY,
            "boolean": types.Type.BOOLEAN,
            "integer": types.Type.INTEGER,
            "number": types.Type.NUMBER,
        }
        kwargs: dict = {}
        if "type" in d:
            kwargs["type"] = type_map.get(d["type"], types.Type.STRING)
        if "description" in d:
            kwargs["description"] = d["description"]
        if "enum" in d:
            kwargs["enum"] = d["enum"]
        if "properties" in d:
            kwargs["properties"] = {
                k: self._schema_from_dict(v) for k, v in d["properties"].items()
            }
        if "required" in d:
            kwargs["required"] = d["required"]
        if "items" in d:
            kwargs["items"] = self._schema_from_dict(d["items"])
        return types.Schema(**kwargs)

    def _build_tools(self, tools: list[dict]):
        """Build Gemini Tool from Anthropic-format tool defs."""
        types = self.types
        declarations = []
        for tool in tools:
            params = tool.get("input_schema", {})
            fd = types.FunctionDeclaration(
                name=tool["name"],
                description=tool["description"],
                parameters=self._schema_from_dict(params),
            )
            declarations.append(fd)
        return types.Tool(function_declarations=declarations)

    def reason(
        self,
        system_prompt: str,
        user_message: str,
        tools: list[dict],
        tool_handler: ToolHandler,
        max_turns: int = 10,
    ) -> LLMResult:
        result = LLMResult()
        types = self.types

        gemini_tools = self._build_tools(tools)
        config = types.GenerateContentConfig(
            tools=[gemini_tools],
            system_instruction=system_prompt,
        )

        # Build conversation history
        contents = [types.Content(role="user", parts=[types.Part(text=user_message)])]

        for _ in range(max_turns):
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )

            # Check for function calls vs text
            fn_calls = []
            for part in response.candidates[0].content.parts:
                if part.function_call and part.function_call.name:
                    fn_calls.append(part)
                elif part.text:
                    result.text_responses.append(part.text)

            if not fn_calls:
                break

            # Add assistant response to history
            contents.append(response.candidates[0].content)

            # Execute tool calls and build function responses
            fn_response_parts = []
            for fc_part in fn_calls:
                fc = fc_part.function_call
                args = dict(fc.args) if fc.args else {}

                res = tool_handler(fc.name, args)
                result.tool_calls_made.append(f"{fc.name}: {res}")
                fn_response_parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name=fc.name,
                            response={"result": res},
                        )
                    )
                )

            # Add function responses as user turn
            contents.append(types.Content(role="user", parts=fn_response_parts))

        return result


# ---------------------------------------------------------------------------
# Ollama Provider (FREE + LOCAL — needs Ollama running)
# ---------------------------------------------------------------------------

class OllamaProvider:
    """Uses Ollama local API with tool calling. Completely free, no API key."""

    def __init__(
        self,
        model: str = "llama3.1",
        base_url: str = "http://localhost:11434",
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        # Verify Ollama is running
        try:
            urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=3)
        except Exception:
            raise ConnectionError(
                f"Cannot reach Ollama at {self.base_url}. "
                "Install from https://ollama.com and run: ollama serve"
            )
        logger.info(f"Ollama provider: model={model} url={self.base_url}")

    def _chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Call Ollama /api/chat endpoint."""
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def reason(
        self,
        system_prompt: str,
        user_message: str,
        tools: list[dict],
        tool_handler: ToolHandler,
        max_turns: int = 10,
    ) -> LLMResult:
        result = LLMResult()
        ollama_tools = _ollama_tools(tools)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        for _ in range(max_turns):
            response = self._chat(messages, ollama_tools)
            msg = response.get("message", {})
            content = msg.get("content", "")
            tool_calls = msg.get("tool_calls", [])

            if content:
                result.text_responses.append(content)

            if not tool_calls:
                break

            # Add assistant message
            messages.append(msg)

            # Execute each tool call
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}

                res = tool_handler(name, args)
                result.tool_calls_made.append(f"{name}: {res}")
                messages.append({
                    "role": "tool",
                    "content": res,
                })

        return result


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_provider(provider_name: str, config: dict) -> Any:
    """Create an LLM provider by name.

    Supported: 'anthropic', 'gemini', 'ollama'
    """
    orch_config = config.get("orchestrator", {})

    if provider_name == "anthropic":
        model = orch_config.get("model", "claude-sonnet-4-5-20250929")
        return AnthropicProvider(model=model)

    if provider_name == "gemini":
        model = orch_config.get("model", "gemini-2.5-flash")
        return GeminiProvider(model=model)

    if provider_name == "ollama":
        model = orch_config.get("model", "llama3.1")
        base_url = orch_config.get("ollama_url", "http://localhost:11434")
        return OllamaProvider(model=model, base_url=base_url)

    raise ValueError(
        f"Unknown provider: {provider_name}. Use: anthropic, gemini, ollama"
    )
