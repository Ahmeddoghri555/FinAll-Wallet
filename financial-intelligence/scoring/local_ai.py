"""Bounded read-only local inference and experimental offline encoder adapters."""
import os
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Protocol

import httpx

OLLAMA_URL = "http://127.0.0.1:11434"
APPROVED_LOCAL_MODELS = frozenset({"qwen2.5:3b", "ministral-3:3b"})
_PROVIDER_LOCK = Lock()


class InferenceFailure(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class InferenceBudget:
    context: int = 1024
    output: int = 24
    timeout: float = 10

    @classmethod
    def configured(cls):
        def parameter(name, default, low, high):
            try:
                value = int(os.getenv(name, str(default)))
            except ValueError:
                return default
            return min(high, max(low, value))

        return cls(parameter("JISRA_CONTEXT_LIMIT", 1024, 512, 2048),
                   parameter("JISRA_OUTPUT_LIMIT", 24, 12, 64),
                   parameter("JISRA_INFERENCE_TIMEOUT", 10, 1, 36))


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None
    output_tokens: int | None
    load_duration_ms: float | None
    inference_duration_ms: float | None
    latency_ms: float

    @classmethod
    def from_ollama(cls, response, elapsed):
        def observed(key):
            value = response.get(key)
            return value if type(value) is int and value >= 0 else None

        load, evaluation = observed("load_duration"), observed("eval_duration")
        return cls(observed("prompt_eval_count"), observed("eval_count"),
                   load / 1_000_000 if load is not None else None,
                   evaluation / 1_000_000 if evaluation is not None else None, elapsed)


@dataclass(frozen=True)
class Inference:
    content: str
    usage: Usage


class StructuredProvider(Protocol):
    def generate(self, model: str, system: str, user: str, schema: dict, budget: InferenceBudget) -> Inference: ...


class OllamaProvider:
    def generate(self, model: str, system: str, user: str, schema: dict, budget: InferenceBudget) -> Inference:
        if model not in APPROVED_LOCAL_MODELS:
            raise InferenceFailure("model_not_approved")
        # Conservative screening uses bytes plus a framing allowance. Only
        # provider-reported prompt_eval_count is logged as measured tokens.
        if len((system + user).encode("utf-8")) + 96 + budget.output > budget.context:
            raise InferenceFailure("context_budget")
        if not _PROVIDER_LOCK.acquire(blocking=False):
            raise InferenceFailure("provider_busy")
        started = perf_counter()
        try:
            with httpx.Client(timeout=httpx.Timeout(budget.timeout, connect=min(2, budget.timeout)), trust_env=False) as client:
                result = client.post(OLLAMA_URL + "/api/chat", json={
                    "model": model, "stream": False, "format": schema, "keep_alive": 0,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "options": {"temperature": 0, "num_predict": budget.output, "num_ctx": budget.context, "num_thread": 2},
                })
                result.raise_for_status()
            body = result.json()
            usage = Usage.from_ollama(body, round((perf_counter() - started) * 1000, 2))
            content = body["message"]["content"]
            if not isinstance(content, str):
                raise TypeError
            if usage.output_tokens is not None and usage.output_tokens > budget.output:
                raise InferenceFailure("output_budget")
            return Inference(content, usage)
        except httpx.TimeoutException as error:
            raise InferenceFailure("timeout") from error
        except httpx.HTTPStatusError as error:
            raise InferenceFailure("model_unavailable" if error.response.status_code == 404 else "provider_error") from error
        except httpx.HTTPError as error:
            raise InferenceFailure("provider_unavailable") from error
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            if isinstance(error, InferenceFailure):
                raise
            raise InferenceFailure("invalid_response") from error
        finally:
            _PROVIDER_LOCK.release()


class OfflineEncoder:
    """Accepts only a reviewed, local safetensors snapshot. No network or custom Python."""
    def __init__(self, family: str, snapshot: Path):
        if family not in {"tunbert", "multilingual-e5-small"}:
            raise InferenceFailure("unknown_encoder")
        if not snapshot.is_dir() or not (snapshot / "model.safetensors").is_file():
            raise InferenceFailure("encoder_snapshot_missing")
        # Optional dependencies are imported only after explicit offline selection.
        import torch
        from transformers import AutoModel, AutoTokenizer, BertModel

        self.torch = torch
        self.family = family
        self.tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)
        model_class = BertModel if family == "tunbert" else AutoModel
        self.model = model_class.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False,
                                                 use_safetensors=True).eval()

    def embed(self, samples: list[str], *, query: bool) -> list[list[float]]:
        if self.family == "multilingual-e5-small":
            prefix = "query: " if query else "passage: "
            samples = [prefix + sample for sample in samples]
        tokens = self.tokenizer(samples, padding=True, truncation=False, return_tensors="pt")
        if tokens["input_ids"].shape[1] > 192:
            raise InferenceFailure("encoder_context_budget")
        with self.torch.inference_mode():
            sequence = self.model(**tokens).last_hidden_state
            mask = tokens["attention_mask"].unsqueeze(-1)
            means = (sequence * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
            return self.torch.nn.functional.normalize(means, p=2, dim=1).tolist()
