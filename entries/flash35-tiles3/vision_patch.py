"""Install-time patch: makes `vision_analyze` usable on engineering drawings.

Five changes to the Hermes tool:

1. Tiles. Gemini gives every image about the same token budget, whatever its
   pixel size, so a 6800 x 4400 drawing sent as one image is shrunk until its
   symbols blur. Full-resolution tiles of a large image now go into the same
   side call. Small images and small crops are sent as before.
2. Reference image. An optional second image, such as a symbol legend, is shown
   in the same call. The tool could only send one image at a time.
3. Direct question. The tool asked the side call to describe the whole image
   before answering. It now asks for the answer, and for a plain statement when
   something cannot be read.
4. Legend reminder. In logged dev runs no agent used the reference image. The
   tool description now names the case, and an answer about a tiled drawing read
   without a reference says so and tells the agent how to ask again.
5. Patience. The side call gave up seconds after a "busy" or rate-limit reply,
   and the agent lost the drawing. It now waits, as the main agent loop does.

Usage: python vision_patch.py <hermes checkout>

Idempotent. Raises `SystemExit` if an anchor is not found exactly once, so a
Hermes upgrade cannot silently skip the patch.
"""

import pathlib
import sys

TOOL = pathlib.Path("tools") / "vision_tools.py"
MARKER = "# vision_patch.py: tiles, reference image, direct question, legend reminder, patience"
# (text in hermes v0.22.2, replacement)
EDITS = (
    (
        '        messages = _media_messages(prompt, "image_url", image_data_url)\n',
        '        messages = _media_messages(prompt, "image_url", image_data_url)\n'
        "        messages = await _run_encode_on_cpu_executor(_add_tiles, messages, prepared.path)\n"
        "        if reference and reference.get('url'):\n"
        "            extra = await _prepare_image(\n"
        "                reference['url'], task_id, reference.get('region'), validate_decode=False)\n"
        "            temp_paths.append(extra.path)\n"
        "            messages[0]['content'] += [\n"
        "                {'type': 'text', 'text': 'Reference image, to compare with (for example a legend):'},\n"
        "                {'type': 'image_url', 'image_url': {'url': await _run_encode_on_cpu_executor(\n"
        "                    _image_to_base64_data_url, extra.path, mime_type=extra.mime)}}]\n",
    ),
    (
        "    task_id: Optional[str] = None, region: Optional[list] = None) -> str:\n"
        '    """Describe an image',
        "    task_id: Optional[str] = None, region: Optional[list] = None,\n"
        "    reference: Optional[dict] = None) -> str:\n"
        '    """Describe an image',
    ),
    (
        '        "Fully describe and explain everything about this image, then answer the "\n'
        '        f"following question:\\n\\n{question}")\n',
        '        "Answer the question about this image. Be exact, and give counts and values as you read "\n'
        '        "them. If something cannot be read or told apart, say so instead of guessing."\n'
        '        f"\\n\\nQuestion: {question}")\n',
    ),
    (
        "    return await vision_analyze_tool(image_url, full_prompt, model, task_id=task_id, region=region)\n",
        "    reference = {'url': args.get('reference_url'), 'region': args.get('reference_region')}\n"
        "    return await vision_analyze_tool(\n"
        "        image_url, full_prompt, model, task_id=task_id, region=region, reference=reference)\n",
    ),
    (
        '        "required": ["image_url", "question"]\n    }\n}\n\n\ndef _configured_aux_model(',
        '        "required": ["image_url", "question"]\n    }\n}\n'
        'VISION_ANALYZE_SCHEMA["parameters"]["properties"].update({\n'
        '    "reference_url": {"type": "string", "description": (\n'
        '        "Optional second image shown in the same call for comparison, such as the sheet with the "\n'
        '        "symbol legend. Use it when the question depends on symbols defined elsewhere.")},\n'
        '    "reference_region": {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4,\n'
        '        "description": "Optional [x1, y1, x2, y2] crop of the reference image, in its own pixels."},\n'
        "})\n\n\ndef _configured_aux_model(",
    ),
)
EDITS += (
    (
        "        try:\n"
        "            response = await async_call_llm(**call_kwargs)\n"
        "        except Exception as _api_err:\n",
        "        try:\n"
        "            response = await _call_patiently(call_kwargs)\n"
        "        except Exception as _api_err:\n",
    ),
    (
        "        return analysis, _build_scale_note(_scale_info or None, prepared.crop_offset or None)\n",
        "        if not (reference and reference.get('url')) and any(\n"
        "                p.get('text', '').startswith('Tile row') for p in messages[0]['content']):\n"
        "            analysis += _NO_REFERENCE\n"
        "        return analysis, _build_scale_note(_scale_info or None, prepared.crop_offset or None)\n",
    ),
    (
        '        "you see."\n    ),\n    "parameters": {\n        "type": "object",\n        "properties": {\n            "image_url": {\n',
        '        "you see. To count or identify symbols on a drawing, also pass the sheet "\n'
        '        "that defines them (the legend) as reference_url."\n    ),\n    "parameters": {\n        "type": "object",\n        "properties": {\n            "image_url": {\n',
    ),
)
ANCHOR = "async def vision_analyze_tool(\n"
HELPER = MARKER + '''
_TILE_PX, _MAX_TILES = 1700, 16
_NO_REFERENCE = (
    "\\n\\n[This drawing was read without a reference image. If the answer depends on symbols defined"
    " on another sheet, ask again with reference_url set to that sheet.]")


async def _call_patiently(call_kwargs: dict):
    """The vision call, waiting out a busy or rate-limited endpoint (about 4 minutes at most)."""
    import asyncio

    for wait in (10, 20, 40, 60, 60, 60, None):
        try:
            return await async_call_llm(**call_kwargs)
        except Exception as exc:
            busy = getattr(exc, "status_code", None) in (429, 500, 502, 503, 504)
            if wait is None or not busy or "PerDay" in str(exc):
                raise
            logger.info("Vision endpoint busy, next try in %d s", wait)
            await asyncio.sleep(wait)


def _add_tiles(messages: list, path) -> list:
    """Appends full-resolution tiles of a large image to the vision request."""
    import base64
    import io
    import math

    try:
        from PIL import Image

        with Image.open(path) as source:
            photo = source.format == "JPEG"
            image = source.convert("RGB")
        width, height = image.size
        if max(width, height) <= _TILE_PX * 1.3:
            return messages
        step = _TILE_PX
        while math.ceil(width / step) * math.ceil(height / step) > _MAX_TILES:
            step += 100
        cols, rows = math.ceil(width / step), math.ceil(height / step)
        parts = [{"type": "text", "text": (
            f"The image above is an overview ({width} x {height} px). The same image follows as"
            f" {cols} x {rows} full-resolution tiles without overlap, row by row from the top"
            " left. Read small text and symbols, and count, from the tiles. Something cut by a"
            " tile edge is one thing.")}]
        for row in range(rows):
            for col in range(cols):
                box = (col * width // cols, row * height // rows,
                       (col + 1) * width // cols, (row + 1) * height // rows)
                buffer = io.BytesIO()
                kind = "JPEG" if photo else "PNG"
                image.crop(box).save(buffer, kind, **({"quality": 92} if photo else {}))
                data = base64.b64encode(buffer.getvalue()).decode()
                parts.append({"type": "text", "text": (
                    f"Tile row {row + 1}, column {col + 1}: x {box[0]}-{box[2]}, y {box[1]}-{box[3]}")})
                parts.append({"type": "image_url", "image_url": {
                    "url": f"data:image/{kind.lower()};base64,{data}"}})
        if sum(len(p["image_url"]["url"]) for p in parts if "image_url" in p) > 15_000_000:
            return messages
        messages[0]["content"].extend(parts)
    except Exception as exc:
        logger.warning("tiles skipped: %s", exc)
    return messages


'''


def patch(checkout: pathlib.Path) -> str:
  """Applies the changes to the checkout's vision tool.

  Args:
    checkout: The Hermes source checkout.

  Returns:
    "patched", or "already patched" when the marker is there.

  Raises:
    SystemExit: If an anchor is not found exactly once.
  """
  path = checkout / TOOL
  text = path.read_text(encoding="utf-8")
  if MARKER in text:
    return "already patched"
  for anchor in (*(old for old, _ in EDITS), ANCHOR):
    if text.count(anchor) != 1:
      raise SystemExit(
          f"vision_patch: {anchor.strip()!r} is in {path} {text.count(anchor)}"
          " times, not once: did Hermes change?"
      )
  for old, new in EDITS:
    text = text.replace(old, new)
  text = text.replace(ANCHOR, HELPER + ANCHOR)
  path.write_text(text, encoding="utf-8")
  return "patched"


if __name__ == "__main__":
  hermes = pathlib.Path(sys.argv[1])
  print(f"vision_patch: {patch(hermes)} {hermes / TOOL}")
