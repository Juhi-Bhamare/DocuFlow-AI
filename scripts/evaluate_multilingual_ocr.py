# ==========================================
# DOCUFLOW AI - MULTILINGUAL OCR EVALUATION
# ==========================================

import os
import re
import time

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from backend.app.services.image_preprocessor import (
    ImagePreprocessor
)

from backend.app.services.ocr_extractor import (
    OCRExtractor
)

from scripts.evaluate_ocr import calculate_metrics


# ==========================================
# 1. CONFIGURATION
# ==========================================

IMAGE_WIDTH = 1800
FONT_SIZE = 52
LINE_SPACING = 100
MARGIN = 80
IMAGE_DPI = 300

FONT_DIRECTORY = (
    Path(os.environ.get("WINDIR", r"C:\Windows"))
    / "Fonts"
)

# Support both TrueType Collection and
# ordinary TrueType font files.

FONT_CANDIDATES = [
    FONT_DIRECTORY / "Nirmala.ttc",
    FONT_DIRECTORY / "Nirmala.ttf",
    FONT_DIRECTORY / "mangal.ttf"
]


# ==========================================
# 2. MULTILINGUAL TEST DATA
# ==========================================

TEST_CASES = [
    {
        "name": "ENGLISH OCR",
        "language": "eng",
        "lines": [
            "INVOICE",
            "Invoice Number: 101",
            "Subtotal: 10000",
            "Tax: 1800",
            "Total Amount: 11800"
        ],
        "expected_numbers": [
            "101", "10000", "1800", "11800"
        ]
    },
    {
        "name": "HINDI OCR",
        "language": "hin",
        "lines": [
            "चालान",
            "चालान संख्या: 102",
            "मूल राशि: 10000",
            "कर: 1800",
            "कुल राशि: 11800"
        ],
        "expected_numbers": [
            "102", "10000", "1800", "11800"
        ]
    },
    {
        "name": "MARATHI OCR",
        "language": "mar",
        "lines": [
            "पावती",
            "पावती क्रमांक: 103",
            "मूळ रक्कम: 10000",
            "कर: 1800",
            "एकूण रक्कम: 11800"
        ],
        "expected_numbers": [
            "103", "10000", "1800", "11800"
        ]
    },
    {
        "name": "MIXED LANGUAGE OCR",
        "language": "eng+hin+mar",
        "lines": [
            "ABC Technologies",
            "Invoice Number: 104",
            "मूल राशि: 10000",
            "कर: 1800",
            "एकूण रक्कम: 11800",
            "Currency: INR"
        ],
        "expected_numbers": [
            "104", "10000", "1800", "11800"
        ]
    }
]


# ==========================================
# 3. FIND A SUITABLE FONT
# ==========================================

def find_font() -> Path:

    for font_path in FONT_CANDIDATES:

        if font_path.is_file():
            return font_path

    raise RuntimeError(
        "No supported Devanagari font was found. "
        "Nirmala UI or Mangal is required."
    )


# ==========================================
# 4. VERIFY TEXT SHAPING
# ==========================================

def verify_text_shaping():

    raqm_available = features.check_feature("raqm")

    print("RAQM Text Shaping:", raqm_available)

    if not raqm_available:
        raise RuntimeError(
            "Pillow RAQM text shaping is unavailable. "
            "Cannot reliably generate Devanagari "
            "test images."
        )


# ==========================================
# 5. GENERATE SYNTHETIC DOCUMENT IMAGE
# ==========================================

def generate_document_image(
    lines: list[str],
    font_path: Path
) -> Image.Image:

    image_height = (
        MARGIN * 2
        + len(lines) * LINE_SPACING
    )

    image = Image.new(
        "RGB",
        (IMAGE_WIDTH, image_height),
        color="white"
    )

    try:

        drawing = ImageDraw.Draw(image)

        # index=0 selects the first font face
        # when loading a TrueType Collection.

        font = ImageFont.truetype(
            str(font_path),
            FONT_SIZE,
            index=0,
            layout_engine=ImageFont.Layout.RAQM
        )

        for line_index, line in enumerate(lines):

            y_position = (
                MARGIN + line_index * LINE_SPACING
            )

            # Make sure the text fits inside the image.

            bounds = drawing.textbbox(
                (MARGIN, y_position),
                line,
                font=font
            )

            if (
                bounds[0] < 0
                or bounds[1] < 0
                or bounds[2] > image.width
                or bounds[3] > image.height
            ):
                raise ValueError(
                    f"Text does not fit: {line}"
                )

            drawing.text(
                (MARGIN, y_position),
                line,
                font=font,
                fill="black"
            )

        image.info["dpi"] = (
            IMAGE_DPI,
            IMAGE_DPI
        )

        return image

    except Exception:

        image.close()

        raise


# ==========================================
# 6. VERIFY NUMERICAL RECOGNITION
# ==========================================

def evaluate_numbers(
    predicted_text: str,
    expected_numbers: list[str]
) -> tuple[int, int]:

    # Extract complete ASCII digit sequences.

    recognized_numbers = set(
        re.findall(r"[0-9]+", predicted_text)
    )

    correct_numbers = 0

    print("\n===== NUMERICAL RECOGNITION =====")

    for expected_number in expected_numbers:

        if expected_number in recognized_numbers:

            correct_numbers += 1

            print(f"[MATCH] {expected_number}")

        else:

            print(f"[MISSING] {expected_number}")

    return correct_numbers, len(expected_numbers)


# ==========================================
# 7. EVALUATE ONE LANGUAGE
# ==========================================

def evaluate_language(
    test_case: dict,
    font_path: Path,
    extractor: OCRExtractor,
    preprocessor: ImagePreprocessor
) -> dict:

    start_time = time.perf_counter()

    # Known ground-truth text.

    reference_text = "\n".join(
        test_case["lines"]
    )

    # Generate, preprocess and recognize the image.

    with generate_document_image(
        test_case["lines"],
        font_path
    ) as original_image:

        with preprocessor.preprocess(
            original_image
        ) as prepared_image:

            result = extractor.extract(
                prepared_image,
                language=test_case["language"],
                psm=6
            )

    # Calculate character and word error rates.

    metrics = calculate_metrics(
        reference_text,
        result.text
    )

    print("\n===== REFERENCE TEXT =====\n")

    print(reference_text)

    print("\n===== RECOGNIZED TEXT =====\n")

    print(result.text or "[NO TEXT RECOGNIZED]")

    correct_numbers, total_numbers = evaluate_numbers(
        result.text,
        test_case["expected_numbers"]
    )

    elapsed_time = (
        time.perf_counter() - start_time
    )

    # Verify result consistency.

    assert result.language == test_case["language"]

    assert result.word_count == len(result.words)

    assert result.character_count == len(result.text)

    assert result.requires_review == bool(
        result.review_reasons
    )

    # Display evaluation metrics.

    print("\n===== LANGUAGE EVALUATION =====")

    print("Language:", result.language)

    print("Recognized Words:", result.word_count)

    print(
        "Reference Characters:",
        metrics["reference_characters"]
    )

    print(
        "Character Edit Operations:",
        metrics["character_errors"]
    )

    print(
        "Word Edit Operations:",
        metrics["word_errors"]
    )

    print(f"CER: {metrics['cer']:.4f}%")

    print(f"WER: {metrics['wer']:.4f}%")

    print(
        "Average OCR Confidence:",
        result.average_confidence
    )

    print(
        "Numbers Recognized:",
        f"{correct_numbers}/{total_numbers}"
    )

    print(
        "OCR Review Required:",
        result.requires_review
    )

    print(
        "Review Reasons:",
        result.review_reasons
    )

    print(
        "OCR Processing Time:",
        result.processing_time_seconds,
        "seconds"
    )

    print(
        f"Total Evaluation Time: "
        f"{elapsed_time:.3f} seconds"
    )

    return {
        "name": test_case["name"],
        "language": test_case["language"],
        "metrics": metrics,
        "confidence": result.average_confidence,
        "correct_numbers": correct_numbers,
        "total_numbers": total_numbers,
        "recognized_text": bool(result.text.strip()),
        "requires_review": result.requires_review,
        "ocr_time": result.processing_time_seconds
    }


# ==========================================
# 8. COMPLETE MULTILINGUAL EVALUATION
# ==========================================

def evaluate_multilingual_dataset():

    print("=" * 60)

    print("DOCUFLOW AI - MULTILINGUAL OCR EVALUATION")

    print("=" * 60)

    verify_text_shaping()

    font_path = find_font()

    print("Selected Font:", font_path.name)

    # Verify that Pillow can actually load the font.

    font = ImageFont.truetype(
        str(font_path),
        FONT_SIZE,
        index=0,
        layout_engine=ImageFont.Layout.RAQM
    )

    print("Font Family:", font.getname()[0])

    print("Font Style:", font.getname()[1])

    print("Font Loading: SUCCESS")

    extractor = OCRExtractor()

    preprocessor = ImagePreprocessor()

    results = []

    # Evaluate all four language configurations.

    for test_number, test_case in enumerate(
        TEST_CASES,
        start=1
    ):

        print("\n" + "-" * 60)

        print(
            f"TEST {test_number}: "
            f"{test_case['name']}"
        )

        print("-" * 60)

        result = evaluate_language(
            test_case,
            font_path,
            extractor,
            preprocessor
        )

        results.append(result)

        print(
            f"\nTEST {test_number}: "
            "EVALUATION COMPLETED"
        )

    # ======================================
    # 9. AGGREGATE DATASET METRICS
    # ======================================

    total_character_errors = sum(
        item["metrics"]["character_errors"]
        for item in results
    )

    total_reference_characters = sum(
        item["metrics"]["reference_characters"]
        for item in results
    )

    total_word_errors = sum(
        item["metrics"]["word_errors"]
        for item in results
    )

    total_reference_words = sum(
        item["metrics"]["reference_words"]
        for item in results
    )

    dataset_cer = (
        total_character_errors
        / total_reference_characters
        * 100
    )

    dataset_wer = (
        total_word_errors
        / total_reference_words
        * 100
    )

    total_correct_numbers = sum(
        item["correct_numbers"]
        for item in results
    )

    total_expected_numbers = sum(
        item["total_numbers"]
        for item in results
    )

    numerical_recognition_rate = (
        total_correct_numbers
        / total_expected_numbers
        * 100
    )

    # ======================================
    # 10. FINAL EVALUATION REPORT
    # ======================================

    print("\n" + "=" * 60)

    print("MULTILINGUAL OCR EVALUATION SUMMARY")

    print("=" * 60)

    for item in results:

        print(
            f"{item['language']}: "
            f"CER={item['metrics']['cer']:.4f}%, "
            f"WER={item['metrics']['wer']:.4f}%, "
            f"Confidence={item['confidence']}, "
            f"Numbers={item['correct_numbers']}/"
            f"{item['total_numbers']}"
        )

    successful_recognition = sum(
        item["recognized_text"]
        for item in results
    )

    print(
        "\nConfigurations Evaluated:",
        len(results)
    )

    print(
        "Configurations Producing Text:",
        f"{successful_recognition}/{len(results)}"
    )

    print(f"Dataset CER: {dataset_cer:.4f}%")

    print(f"Dataset WER: {dataset_wer:.4f}%")

    print(
        "Total Numbers Recognized:",
        f"{total_correct_numbers}/{total_expected_numbers}"
    )

    print(
        f"Numerical Recognition Rate: "
        f"{numerical_recognition_rate:.2f}%"
    )

    assert len(results) == 4

    print("\nMULTILINGUAL OCR EVALUATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 11. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    evaluate_multilingual_dataset()
