"""Visual condition scoring for a listing's photos, via CLIP (openai/clip-vit-base-patch32,
a pretrained, zero-shot vision-language model — no training data of our
own needed).

Pilot finding (15 Berlin listings, 2026-07-08): scoring only the FIRST
photo gave ~0 correlation with real price/m² (-0.036) — a single photo can
be anything (exterior, floor plan, even an ad). Averaging the "modern"
score across ALL of a listing's photos gave a real, substantial
correlation (0.653) — condition visible across the full photo set is a
genuine signal that plain structured features (area/rooms/era) don't
capture, and plausibly explains much of the "same size, same rooms, 3-4x
price difference" variance found in phase2/rent_model/model.py's data.

Shown as a supplementary, informational signal (e.g. on Deal Suggestions
candidates) — not fed into the trained rent model itself, which still
needs a larger validated sample (n=15 so far) before this can be trusted
as an actual model feature, not just a "for your information" score.
"""

from __future__ import annotations

import io

import httpx
import numpy as np
from PIL import Image

_MODEL_NAME = "openai/clip-vit-base-patch32"
_PROMPTS = ["a modern renovated apartment interior", "an old worn out apartment interior"]
_USER_AGENT = "Mozilla/5.0"

_model = None
_processor = None


def _get_model():
    global _model, _processor
    if _model is None:
        from transformers import CLIPModel, CLIPProcessor

        _model = CLIPModel.from_pretrained(_MODEL_NAME)
        _processor = CLIPProcessor.from_pretrained(_MODEL_NAME)
    return _model, _processor


def score_photo_modernness(img_url: str) -> float | None:
    """P(the image looks like "a modern renovated apartment interior") vs.
    the "old worn out" alternative, softmax-normalized — None if the image
    can't be fetched/decoded."""
    import torch

    model, processor = _get_model()
    try:
        resp = httpx.get(img_url, timeout=15.0, headers={"User-Agent": _USER_AGENT})
        img = Image.open(io.BytesIO(resp.content)).convert("RGB")
    except Exception:
        return None

    inputs = processor(text=_PROMPTS, images=img, return_tensors="pt", padding=True)
    with torch.no_grad():
        outputs = model(**inputs)
    probs = outputs.logits_per_image.softmax(dim=1)[0].tolist()
    return float(probs[0])


def score_listing_modernness(img_urls: list[str]) -> float | None:
    """Average modernness score across ALL of a listing's photos — see
    module docstring for why averaging (not just the first photo) is what
    actually correlates with price."""
    scores = [s for url in img_urls if (s := score_photo_modernness(url)) is not None]
    if not scores:
        return None
    return round(float(np.mean(scores)), 3)
