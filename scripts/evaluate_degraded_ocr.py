# ==========================================
# DOCUFLOW AI - DEGRADED OCR EVALUATION
# ==========================================

from PIL import Image, ImageFilter, ImageEnhance

from backend.app.services.ocr_extractor import OCRExtractor

from backend.app.services.image_preprocessor import (
    ImagePreprocessor
)

from scripts.evaluate_ocr import calculate_metrics

from scripts.evaluate_multilingual_ocr import (
    find_font,
    verify_text_shaping,
    generate_document_image
)

from scripts.evaluate_hindi_configurations import (
    extract_numbers
)

from scripts.validate_multilingual_ocr import (
    VALIDATION_DOCUMENTS
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

OCR_LANGUAGE = "eng+hin+mar"

DEGRADATION_TYPES = [
    "clean",
    "low_resolution",
    "skewed",
    "severely_degraded"
]


# ==========================================
# 2. GENERATE DEGRADED IMAGE
# ==========================================

def degrade_image(
    image: Image.Image,
    degradation: str
) -> Image.Image:

    width, height = image.size

    # Condition 1: Original image.
    if degradation == "clean":

        return image.copy()

    # Condition 2: Reduce image resolution.
    if degradation == "low_resolution":

        resized = image.resize(
            (width // 2, height // 2),
            Image.Resampling.LANCZOS
        )

        resized.info["dpi"] = (150, 150)

        return resized

    # Condition 3: Simulate a tilted scan.
    if degradation == "skewed":

        return image.rotate(
            5,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor="white"
        )

    # Condition 4: Combine several imperfections.
    if degradation == "severely_degraded":

        with image.resize(
            (width // 4, height // 4),
            Image.Resampling.LANCZOS
        ) as resized:

            # Introduce blur.
            with resized.filter(
                ImageFilter.GaussianBlur(radius=1.0)
            ) as blurred:

                # Reduce contrast.
                with ImageEnhance.Contrast(
                    blurred
                ).enhance(0.35) as faded:

                    # Introduce a slight rotation.
                    degraded = faded.rotate(
                        3,
                        resample=Image.Resampling.BICUBIC,
                        expand=True,
                        fillcolor="white"
                    )

        degraded.info["dpi"] = (75, 75)

        return degraded

    raise ValueError(
        f"Unsupported degradation type: {degradation}"
    )


# ==========================================
# 3. EVALUATE ONE DOCUMENT
# ==========================================

def evaluate_document(
    document: dict,
    degradation: str,
    original_image: Image.Image,
    extractor: OCRExtractor,
    preprocessor: ImagePreprocessor
) -> dict:

    reference_text = "\n".join(
        document["lines"]
    )

    # Generate the degraded version.
    with degrade_image(
        original_image,
        degradation
    ) as degraded_image:

        image_dimensions = degraded_image.size

        # Use our existing preprocessing service.
        with preprocessor.preprocess(
            degraded_image
        ) as prepared_image:

            result = extractor.extract(
                prepared_image,
                language=OCR_LANGUAGE,
                psm=6
            )

    # Measure text recognition accuracy.
    metrics = calculate_metrics(
        reference_text,
        result.text
    )

    # Extract numerical values in document order.
    expected_numbers = extract_numbers(
        reference_text
    )

    predicted_numbers = extract_numbers(
        result.text
    )

    correct_numbers = sum(
        index < len(predicted_numbers)
        and predicted_numbers[index] == expected
        for index, expected in enumerate(expected_numbers)
    )

    # Require the entire numerical sequence to match.
    exact_numbers = (
        expected_numbers == predicted_numbers
    )

    # A missed numerical warning occurs when OCR
    # produces incorrect numbers without flagging review.
    missed_warning = (
        not exact_numbers
        and not result.requires_review
    )

    # A detected numerical error occurs when incorrect
    # numbers are accompanied by a review recommendation.
    detected_error = (
        not exact_numbers
        and result.requires_review
    )

    print("\n" + "-" * 60)

    print("Document:", document["name"])

    print("Condition:", degradation)

    print("Image Dimensions:", image_dimensions)

    print(f"CER: {metrics['cer']:.4f}%")

    print(f"WER: {metrics['wer']:.4f}%")

    print("Confidence:", result.average_confidence)

    print(
        "Correct Numbers:",
        f"{correct_numbers}/{len(expected_numbers)}"
    )

    print("Exact Numerical Sequence:", exact_numbers)

    print("Review Required:", result.requires_review)

    print("Review Reasons:", result.review_reasons)

    print("Missed Numerical Warning:", missed_warning)

    print(
        "OCR Time:",
        result.processing_time_seconds,
        "seconds"
    )

    # Display recognition errors for investigation.
    if not exact_numbers:

        print("\nExpected Numbers:", expected_numbers)

        print("Recognized Numbers:", predicted_numbers)

        print("\n===== RECOGNIZED TEXT =====\n")

        print(result.text or "[NO TEXT RECOGNIZED]")

    return {
        "document": document["name"],
        "degradation": degradation,
        "metrics": metrics,
        "correct_numbers": correct_numbers,
        "total_numbers": len(expected_numbers),
        "exact_numbers": exact_numbers,
        "confidence": result.average_confidence,
        "requires_review": result.requires_review,
        "missed_warning": missed_warning,
        "detected_error": detected_error,
        "ocr_time": result.processing_time_seconds
    }


# ==========================================
# 4. SUMMARIZE EACH DEGRADATION CONDITION
# ==========================================

def summarize_condition(
    degradation: str,
    results: list[dict]
):

    total_correct = sum(
        item["correct_numbers"]
        for item in results
    )

    total_numbers = sum(
        item["total_numbers"]
        for item in results
    )

    exact_documents = sum(
        item["exact_numbers"]
        for item in results
    )

    character_errors = sum(
        item["metrics"]["character_errors"]
        for item in results
    )

    reference_characters = sum(
        item["metrics"]["reference_characters"]
        for item in results
    )

    word_errors = sum(
        item["metrics"]["word_errors"]
        for item in results
    )

    reference_words = sum(
        item["metrics"]["reference_words"]
        for item in results
    )

    cer = (
        character_errors / reference_characters * 100
    )

    wer = (
        word_errors / reference_words * 100
    )

    confidence_scores = [
        item["confidence"]
        for item in results
        if item["confidence"] is not None
    ]

    mean_confidence = (
        sum(confidence_scores) / len(confidence_scores)
        if confidence_scores
        else None
    )

    review_count = sum(
        item["requires_review"]
        for item in results
    )

    missed_warnings = sum(
        item["missed_warning"]
        for item in results
    )

    detected_errors = sum(
        item["detected_error"]
        for item in results
    )

    average_time = (
        sum(item["ocr_time"] for item in results)
        / len(results)
    )

    print("\nCondition:", degradation)

    print("Documents Evaluated:", len(results))

    print(
        "Correct Numerical Values:",
        f"{total_correct}/{total_numbers}"
    )

    print(
        "Exact Numerical Documents:",
        f"{exact_documents}/{len(results)}"
    )

    print(f"CER: {cer:.4f}%")

    print(f"WER: {wer:.4f}%")

    print(
        "Mean Confidence:",
        round(mean_confidence, 2)
        if mean_confidence is not None
        else None
    )

    print(
        "Documents Flagged for Review:",
        f"{review_count}/{len(results)}"
    )

    print("Detected Numerical Error Cases:", detected_errors)

    print("Missed Numerical Warnings:", missed_warnings)

    print(f"Average OCR Time: {average_time:.3f} seconds")


# ==========================================
# 5. COMPLETE ROBUSTNESS EXPERIMENT
# ==========================================

def evaluate_degraded_ocr():

    print("=" * 60)

    print("DOCUFLOW AI - DEGRADED OCR EVALUATION")

    print("=" * 60)

    verify_text_shaping()

    font_path = find_font()

    print("Selected Font:", font_path.name)

    print("OCR Language:", OCR_LANGUAGE)

    extractor = OCRExtractor()

    preprocessor = ImagePreprocessor()

    all_results = {
        degradation: []
        for degradation in DEGRADATION_TYPES
    }

    # Generate each document once.
    for document in VALIDATION_DOCUMENTS:

        with generate_document_image(
            document["lines"],
            font_path
        ) as original_image:

            # Test the same document under all conditions.
            for degradation in DEGRADATION_TYPES:

                result = evaluate_document(
                    document,
                    degradation,
                    original_image,
                    extractor,
                    preprocessor
                )

                all_results[degradation].append(result)

    # ======================================
    # 6. COMPARE DEGRADATION CONDITIONS
    # ======================================

    print("\n" + "=" * 60)

    print("DEGRADATION CONDITION COMPARISON")

    print("=" * 60)

    for degradation in DEGRADATION_TYPES:

        summarize_condition(
            degradation,
            all_results[degradation]
        )

    # Combine all evaluation results.
    flattened_results = [
        result
        for results in all_results.values()
        for result in results
    ]

    total_runs = len(flattened_results)

    incorrect_documents = sum(
        not item["exact_numbers"]
        for item in flattened_results
    )

    detected_errors = sum(
        item["detected_error"]
        for item in flattened_results
    )

    missed_warnings = sum(
        item["missed_warning"]
        for item in flattened_results
    )

    # Verify experiment consistency.
    assert total_runs == 20

    assert all(
        len(results) == 5
        for results in all_results.values()
    )

    assert (
        detected_errors + missed_warnings
        == incorrect_documents
    )

    # ======================================
    # 7. FINAL EVALUATION SUMMARY
    # ======================================

    print("\n" + "=" * 60)

    print("DEGRADED OCR EVALUATION SUMMARY")

    print("=" * 60)

    print(
        "Unique Documents:",
        len(VALIDATION_DOCUMENTS)
    )

    print(
        "Degradation Conditions:",
        len(DEGRADATION_TYPES)
    )

    print("Total OCR Runs:", total_runs)

    print(
        "Incorrect Numerical Sequences:",
        incorrect_documents
    )

    print(
        "Numerical Error Cases Flagged:",
        detected_errors
    )

    print(
        "Missed Numerical Warnings:",
        missed_warnings
    )

    if incorrect_documents > 0:

        detection_rate = (
            detected_errors
            / incorrect_documents
            * 100
        )

        print(
            f"Numerical Error Review Detection Rate: "
            f"{detection_rate:.2f}%"
        )

    else:

        print(
            "Numerical Error Review Detection Rate: "
            "Not measurable (no numerical errors)"
        )

    if missed_warnings > 0:

        print(
            "\nWARNING: Some incorrect numerical "
            "sequences were not flagged by OCR review."
        )

    print("Production Configuration Changed: False")

    print("\nDEGRADED OCR EVALUATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 8. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    evaluate_degraded_ocr()
