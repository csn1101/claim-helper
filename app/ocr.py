"""Read the text of a photo or scan of a letter with Amazon Textract (DetectDocumentText, synchronous).

The result is plain text plus a rough measure of how well the page could be read, so that the rest of the
system can be more careful with a poor scan. Nothing here writes the text to a log.

Limits of the synchronous Textract call: images (JPEG, PNG) and single-page PDF or TIFF files.
A multi-page PDF needs the asynchronous API and an S3 upload, which is not built yet.
"""
import logging

REGION = "ap-south-1"

# The Lambda function receives the file inside a JSON request (limit 6 MB, and base64 adds about a third),
# so the file itself must stay below about 4 MB.
MAX_BYTES = 4_000_000

# Textract gives every line a confidence from 0 to 100. These thresholds are starting guesses:
# tune them on real scans once there are some.
LOW_LINE_CONFIDENCE = 80.0
GOOD_MEAN, GOOD_LOW_SHARE = 92.0, 0.10
POOR_MEAN, POOR_LOW_SHARE = 80.0, 0.30

log = logging.getLogger(__name__)

# Textract error codes that mean "this file is the problem" rather than "the service is broken"
FILE_PROBLEMS = {
    "UnsupportedDocumentException": (
        "This file can't be read. Upload a photo (JPEG or PNG) of each page, or a single-page PDF. "
        "Multi-page PDFs are not supported yet."
    ),
    "BadDocumentException": "This file looks damaged or unreadable. Try taking the photo again.",
    "DocumentTooLargeException": "This file is too large. Use a smaller photo.",
    "InvalidParameterException": "This file can't be read. Try a JPEG or PNG photo.",
}


def detect_kind(data: bytes) -> str:
    """Recognise the file type from its first bytes (not from its name, which anyone can fake)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    raise ValueError("Unsupported file type. Upload a JPEG or PNG photo, or a single-page PDF.")


def _default_client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "textract",
        region_name=REGION,
        config=Config(retries={"max_attempts": 3, "mode": "standard"}, read_timeout=60),
    )


def lines_from_blocks(blocks: list) -> list:
    """Keep the LINE blocks, page by page, in the order Textract returned them (its reading order)."""
    lines = [
        (block.get("Page", 1), index, block)
        for index, block in enumerate(blocks)
        if block.get("BlockType") == "LINE" and block.get("Text", "").strip()
    ]
    lines.sort(key=lambda item: (item[0], item[1]))
    return [block for _, _, block in lines]


def assess(lines: list) -> dict:
    """Mean confidence, the share of weak lines, and a verdict: good, fair or poor."""
    if not lines:
        return {"mean_confidence": 0.0, "low_confidence_lines": 0, "quality": "poor"}
    confidences = [float(line.get("Confidence", 0)) for line in lines]
    mean = sum(confidences) / len(confidences)
    low = sum(1 for value in confidences if value < LOW_LINE_CONFIDENCE)
    share = low / len(confidences)
    if mean >= GOOD_MEAN and share <= GOOD_LOW_SHARE:
        quality = "good"
    elif mean < POOR_MEAN or share > POOR_LOW_SHARE:
        quality = "poor"
    else:
        quality = "fair"
    return {"mean_confidence": round(mean, 1), "low_confidence_lines": low, "quality": quality}


def extract_text(data: bytes, client=None) -> dict:
    """Read one image or single-page document.

    Returns {"text", "line_count", "mean_confidence", "low_confidence_lines", "quality", "warnings"}.
    Raises ValueError, with a message fit to show the person, when the file itself is the problem.
    Other AWS errors (expired login, access denied) are not hidden.
    """
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError(f"The file is too large ({len(data) // 1_000_000} MB). Use a photo under {MAX_BYTES // 1_000_000} MB.")
    detect_kind(data)

    client = client or _default_client()
    try:
        response = client.detect_document_text(Document={"Bytes": data})
    except Exception as problem:
        code = getattr(problem, "response", {}).get("Error", {}).get("Code", "")
        if code in FILE_PROBLEMS:
            raise ValueError(FILE_PROBLEMS[code]) from None
        raise

    lines = lines_from_blocks(response.get("Blocks", []))
    result = assess(lines)
    result["text"] = "\n".join(line["Text"] for line in lines)
    result["line_count"] = len(lines)
    result["warnings"] = []
    if not lines:
        result["warnings"].append("No text was found. Is the photo of the letter, and is it in focus?")
    elif result["quality"] == "poor":
        result["warnings"].append("The scan is hard to read. Take a clearer photo, and check every field carefully.")
    elif result["quality"] == "fair":
        result["warnings"].append("The scan is a little unclear. Check the highlighted fields carefully.")
    log.info("Read a %s of %s bytes: %s lines, quality %s", detect_kind(data), len(data), len(lines), result["quality"])
    return result


def main(args: list | None = None) -> None:
    """python -m app.ocr <picture>   (one Textract call; prints what was read)"""
    import sys
    from pathlib import Path

    args = sys.argv[1:] if args is None else args
    if not args:
        print(main.__doc__)
        return
    result = extract_text(Path(args[0]).read_bytes())
    print(f"Quality: {result['quality']}   mean confidence: {result['mean_confidence']}   "
          f"lines: {result['line_count']}   weak lines: {result['low_confidence_lines']}")
    for warning in result["warnings"]:
        print(f"WARNING: {warning}")
    print("\n" + result["text"])


if __name__ == "__main__":
    main()