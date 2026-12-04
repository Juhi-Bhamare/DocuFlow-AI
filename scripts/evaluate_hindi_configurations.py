# ==========================================
# DOCUFLOW AI - HINDI OCR OPTIMIZATION
# ==========================================

import re

from backend.app.services.ocr_extractor import (
    OCRExtractor
)

from backend.app.services.image_preprocessor import (
    ImagePreprocessor
)

from scripts.evaluate_ocr import calculate_metrics

from scripts.evaluate_multilingual_ocr import (
    find_font,
    verify_text_shaping,
    generate_document_image
)


# ==========================================
# 1. LANGUAGE CONFIGURATIONS
# ==========================================

LANGUAGE_CONFIGURATIONS = [
    "hin",
    "hin+eng",
    "eng+hin",
    "eng+hin+mar"
]


# ==========================================
# 2. HINDI TEST DOCUMENTS
# ==========================================

TEST_DOCUMENTS = [
    {
        "name": "Original Hindi Invoice",
        "lines": [
            "चालान",
            "चालान संख्या: 102",
            "मूल राशि: 10000",
            "कर: 1800",
            "कुल राशि: 11800"
        ]
    },
    {
        "name": "New Hindi Invoice",
        "lines": [
            "चालान",
            "चालान संख्या: 257",
            "मूल राशि: 24500",
            "कर: 4410",
            "कुल राशि: 28910"
        ]
    },
    {
        "name": "Hindi Invoice With Decimal Amounts",
        "lines": [
            "चालान",
            "चालान संख्या: 389",
            "मूल राशि: 1250.50",
            "कर: 225.09",
            "कुल राशि: 1475.59"
        ]
    }
]


# ==========================================
# 3. EXTRACT NUMERICAL VALUES
# ==========================================

def extract_numbers(text: str) -> list[str]:

    # Preserve complete numbers, including
    # decimal points and comma separators.

    return re.findall(
        r"[0-9]+(?:[.,][0-9]+)*",
        text
    )


# ==========================================
# 4. EVALUATE NUMERICAL RECOGNITION
# ==========================================

def evaluate_numbers(
    reference_text: str,
    predicted_text: str
) -> dict:

    expected = extract_numbers(reference_text)

    predicted = extract_numbers(predicted_text)

    correct = 0

    # Compare numbers in their original order.
    # Missing or misplaced values are not
    # automatically treated as correct.

    for index, expected_number in enumerate(expected):

        actual_number = (
            predicted[index]
            if index < len(predicted)
            else None
        )

        if actual_number == expected_number:

            correct += 1

            print(f"[MATCH] {expected_number}")

        else:

            print(
                f"[ERROR] Expected: {expected_number}, "
                f"Recognized: {actual_number}"
            )

    extra_numbers = max(
        0,
        len(predicted) - len(expected)
    )

    if extra_numbers:

        print(
            "Unexpected Additional Numbers:",
            predicted[len(expected):]
        )

    return {
        "expected_numbers": expected,
        "predicted_numbers": predicted,
        "correct_numbers": correct,
        "total_numbers": len(expected),
        "extra_numbers": extra_numbers,
        "exact_match": expected == predicted
    }


# ==========================================
# 5. EVALUATE ONE OCR CONFIGURATION
# ==========================================

def evaluate_configuration(
    extractor: OCRExtractor,
    image,
    reference_text: str,
    language: str
) -> dict:

    print("\n" + "-" * 60)

    print("Language Configuration:", language)

    # Keep the same image and page segmentation
    # mode for every configuration.

    result = extractor.extract(
        image,
        language=language,
        psm=6
    )

    metrics = calculate_metrics(
        reference_text,
        result.text
    )

    print("\n===== RECOGNIZED TEXT =====\n")

    print(result.text or "[NO TEXT RECOGNIZED]")

    print("\n===== NUMERICAL COMPARISON =====")

    numerical_result = evaluate_numbers(
        reference_text,
        result.text
    )

    print("\n===== PERFORMANCE =====")

    print(f"CER: {metrics['cer']:.4f}%")

    print(f"WER: {metrics['wer']:.4f}%")

    print(
        "Average Confidence:",
        result.average_confidence
    )

    print(
        "Numbers Recognized:",
        f"{numerical_result['correct_numbers']}/"
        f"{numerical_result['total_numbers']}"
    )

    print(
        "Exact Numerical Sequence:",
        numerical_result["exact_match"]
    )

    print(
        "Review Required:",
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

    return {
        "language": language,
        "metrics": metrics,
        "numbers": numerical_result,
        "confidence": result.average_confidence,
        "requires_review": result.requires_review,
        "processing_time": result.processing_time_seconds
    }


# ==========================================
# 6. SUMMARIZE EACH CONFIGURATION
# ==========================================

def summarize_configuration(
    language: str,
    results: list[dict]
) -> dict:

    total_correct_numbers = sum(
        item["numbers"]["correct_numbers"]
        for item in results
    )

    total_expected_numbers = sum(
        item["numbers"]["total_numbers"]
        for item in results
    )

    exact_documents = sum(
        item["numbers"]["exact_match"]
        for item in results
    )

    extra_numbers = sum(
        item["numbers"]["extra_numbers"]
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

    average_time = (
        sum(
            item["processing_time"]
            for item in results
        )
        / len(results)
    )

    return {
        "language": language,
        "correct_numbers": total_correct_numbers,
        "total_numbers": total_expected_numbers,
        "exact_documents": exact_documents,
        "document_count": len(results),
        "extra_numbers": extra_numbers,
        "cer": (
            character_errors
            / reference_characters
            * 100
        ),
        "wer": (
            word_errors
            / reference_words
            * 100
        ),
        "mean_confidence": mean_confidence,
        "review_count": review_count,
        "average_time": average_time
    }


# ==========================================
# 7. DISPLAY CONFIGURATION SUMMARY
# ==========================================

def display_summary(summary: dict):

    print("\nConfiguration:", summary["language"])

    print(
        "Numbers Recognized:",
        f"{summary['correct_numbers']}/"
        f"{summary['total_numbers']}"
    )

    print(
        "Exact Numerical Documents:",
        f"{summary['exact_documents']}/"
        f"{summary['document_count']}"
    )

    print(
        "Extra Numbers:",
        summary["extra_numbers"]
    )

    print(f"CER: {summary['cer']:.4f}%")

    print(f"WER: {summary['wer']:.4f}%")

    confidence = summary["mean_confidence"]

    print(
        "Mean Confidence:",
        round(confidence, 2)
        if confidence is not None
        else None
    )

    print(
        "Documents Requiring Review:",
        f"{summary['review_count']}/"
        f"{summary['document_count']}"
    )

    print(
        "Average OCR Time:",
        f"{summary['average_time']:.3f} seconds"
    )


# ==========================================
# 8. COMPLETE OPTIMIZATION EXPERIMENT
# ==========================================

def evaluate_hindi_configurations():

    print("=" * 60)

    print("DOCUFLOW AI - HINDI OCR OPTIMIZATION")

    print("=" * 60)

    verify_text_shaping()

    font_path = find_font()

    print("Selected Font:", font_path.name)

    extractor = OCRExtractor()

    preprocessor = ImagePreprocessor()

    all_results = {
        language: []
        for language in LANGUAGE_CONFIGURATIONS
    }

    # --------------------------------------
    # EVALUATE EVERY TEST DOCUMENT
    # --------------------------------------

    for document_number, document in enumerate(
        TEST_DOCUMENTS,
        start=1
    ):

        print("\n" + "=" * 60)

        print(
            f"DOCUMENT {document_number}: "
            f"{document['name']}"
        )

        print("=" * 60)

        reference_text = "\n".join(
            document["lines"]
        )

        print("\n===== REFERENCE TEXT =====\n")

        print(reference_text)

        # Generate and preprocess the image once.
        # Reuse it for all language configurations
        # to ensure a fair comparison.

        with generate_document_image(
            document["lines"],
            font_path
        ) as original_image:

            with preprocessor.preprocess(
                original_image
            ) as prepared_image:

                for language in LANGUAGE_CONFIGURATIONS:

                    result = evaluate_configuration(
                        extractor,
                        prepared_image,
                        reference_text,
                        language
                    )

                    all_results[language].append(
                        result
                    )

    # --------------------------------------
    # BUILD FINAL CONFIGURATION SUMMARIES
    # --------------------------------------

    summaries = []

    for language in LANGUAGE_CONFIGURATIONS:

        summary = summarize_configuration(
            language,
            all_results[language]
        )

        summaries.append(summary)

    # Rank configurations by:
    #
    # 1. Most exact numerical documents.
    # 2. Most correct numerical values.
    # 3. Fewest unexpected numerical values.
    # 4. Lowest character error rate.
    # 5. Lowest word error rate.

    ranked_summaries = sorted(
        summaries,
        key=lambda item: (
            -item["exact_documents"],
            -item["correct_numbers"],
            item["extra_numbers"],
            item["cer"],
            item["wer"]
        )
    )

    print("\n" + "=" * 60)

    print("HINDI OCR CONFIGURATION COMPARISON")

    print("=" * 60)

    for rank, summary in enumerate(
        ranked_summaries,
        start=1
    ):

        print(f"\n===== RANK {rank} =====")

        display_summary(summary)

    # --------------------------------------
    # VERIFY EXPERIMENT COMPLETION
    # --------------------------------------

    total_runs = sum(
        len(results)
        for results in all_results.values()
    )

    assert len(summaries) == 4

    assert total_runs == 12

    assert all(
        summary["total_numbers"] == 12
        for summary in summaries
    )

    # --------------------------------------
    # IDENTIFY BEST OBSERVED CONFIGURATION
    # --------------------------------------

    best = ranked_summaries[0]

    print("\n" + "=" * 60)

    print("HINDI OCR OPTIMIZATION SUMMARY")

    print("=" * 60)

    print(
        "Configurations Evaluated:",
        len(summaries)
    )

    print(
        "Test Documents:",
        len(TEST_DOCUMENTS)
    )

    print("Total OCR Runs:", total_runs)

    print(
        "Best Observed Configuration:",
        best["language"]
    )

    print(
        "Best Numerical Recognition:",
        f"{best['correct_numbers']}/"
        f"{best['total_numbers']}"
    )

    print(
        "Best Exact Numerical Documents:",
        f"{best['exact_documents']}/"
        f"{best['document_count']}"
    )

    print(f"Best Configuration CER: {best['cer']:.4f}%")

    print(f"Best Configuration WER: {best['wer']:.4f}%")

    if (
        best["exact_documents"] == len(TEST_DOCUMENTS)
        and best["extra_numbers"] == 0
    ):

        print(
            "\nAll numerical sequences were "
            "recognized correctly by the best "
            "configuration on this dataset."
        )

    else:

        print(
            "\nWARNING: No configuration achieved "
            "complete numerical recognition."
        )

    print(
        "\nProduction Configuration Changed: False"
    )

    print("Further Validation Required: True")

    print("\nHINDI OCR OPTIMIZATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 9. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    evaluate_hindi_configurations()
