#registry.py
import json
from pathlib import Path


def normalize_model_name(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def load_model_map(json_path: str | Path) -> dict[str, list[dict[str, object]]]:
    """
    Expected deploy-map.json format (object):
    {
      "ModelA": ["http://host1/api/v1", "http://host2/api/v1"],
      "ModelB": ["http://host3/api/v1"]
    }

    In-memory:
    {
      "modela": [{"url": "...", "weight": 0}, ...],
      "modelb": [{"url": "...", "weight": 0}]
    }
    """
    path = Path(json_path)
    if not path.exists():
        raise FileNotFoundError(f"deploy map not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("deploy-map.json must be a non-empty object: {model: [urls]}")

    model_map: dict[str, list[dict[str, object]]] = {}

    for model, urls in data.items():
        if not isinstance(model, str) or not model.strip():
            raise ValueError("deploy-map keys must be non-empty model strings")

        if isinstance(urls, str):
            urls = [urls]

        if not isinstance(urls, list) or not urls:
            raise ValueError(f"urls for '{model}' must be a non-empty list")

        clean_urls = [str(u).rstrip("/") for u in urls]

        weighted_backends = [{"url": u, "weight": 0, "order": i} for i, u in enumerate(clean_urls)]
        model_map[normalize_model_name(model)] = weighted_backends

    return model_map
