# ==========================================
# DOCUFLOW AI - OCR REGRESSION VALIDATION
# ==========================================

from pathlib import Path

from backend.app.services.pdf_text_extractor import (
    PDFTextExtractor
)

from backend.app.services.hybrid_pdf_extractor import (
    HybridPDFExtractor,
    ExtractionMethod,
    OCR_REVIEW_REASON
)

from scripts.evaluate_ocr import (
    calculate_metrics,
    normalize_text
)

from scripts.evaluate_hindi_configurations import (
    extract_numbers
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DIGITAL_DIRECTORY = (
    PROJECT_ROOT
    / "tests"
    / "fixtures"
    / "invoices"
)

SCANNED_DIRECTORY = (
    PROJECT_ROOT
    / "tests"
    / "fixtures"
    / "scanned_invoices"
)

LANGUAGE_CONFIGURATIONS = [
    "eng",
    "eng+hin+mar"
]

INVOICE_FILES = [
    "balanced_invoice.pdf",
    "mismatch_invoice.pdf",
    "incomplete_invoice.pdf",
    "multipage_invoice.pdf"
]


# ==========================================
# 2. EVALUATE ONE PAGE
# ==========================================

def evaluate_page(
    reference_page,
    predicted_page,
    language: str
) -> dict:

    # Verify that OCR was actually performed.

    assert predicted_page.extraction_method == (
        ExtractionMethod.OCR
    )

    assert predicted_page.ocr_result is not None

    assert predicted_page.ocr_result.language == language

    # Verify the mandatory review policy.

    assert predicted_page.requires_review is True

    assert OCR_REVIEW_REASON in predicted_page.review_reasons

    # Compare recognized text against digital reference.

    metrics = calculate_metrics(
        reference_page.text,
        predicted_page.text
    )

    # Compare all numerical sequences.

    expected_numbers = extract_numbers(
        reference_page.text
    )

    predicted_numbers = extract_numbers(
        predicted_page.text
    )

    exact_numbers = (
        expected_numbers == predicted_numbers
    )

    # Compare matching numerical positions.

    correct_numbers = sum(
        index < len(predicted_numbers)
        and predicted_numbers[index] == expected
        for index, expected in enumerate(expected_numbers)
    )

    print(f"\nPage: {reference_page.page_number}")

    print("Language:", language)

    print(f"CER: {metrics['cer']:.4f}%")

    print(f"WER: {metrics['wer']:.4f}%")

    print(
        "Average Confidence:",
        predicted_page.ocr_result.average_confidence
    )

    print(
        "Correct Numerical Values:",
        f"{correct_numbers}/{len(expected_numbers)}"
    )

    print("Exact Numerical Sequence:", exact_numbers)

    print(
        "OCR Quality Warning:",
        predicted_page.ocr_result.requires_review
    )

    print(
        "Mandatory Review:",
        predicted_page.requires_review
    )

    if not exact_numbers:

        print("Expected Numbers:", expected_numbers)

        print("Recognized Numbers:", predicted_numbers)

    return {
        "page_number": reference_page.page_number,
        "metrics": metrics,
        "correct_numbers": correct_numbers,
        "total_numbers": len(expected_numbers),
        "exact_numbers": exact_numbers,
        "predicted_numbers": predicted_numbers,
        "text": normalize_text(predicted_page.text),
        "ocr_time": (
            predicted_page.ocr_result.processing_time_seconds
        )
    }


# ==========================================
# 3. SUMMARIZE CONFIGURATION
# ==========================================

def summarize(
    language: str,
    results: list[dict]
) -> dict:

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

    correct_numbers = sum(
        item["correct_numbers"]
        for item in results
    )

    total_numbers = sum(
        item["total_numbers"]
        for item in results
    )

    exact_pages = sum(
        item["exact_numbers"]
        for item in results
    )

    average_time = (
        sum(item["ocr_time"] for item in results)
        / len(results)
    )

    return {
        "language": language,
        "page_count": len(results),
        "character_errors": character_errors,
        "word_errors": word_errors,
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
        "correct_numbers": correct_numbers,
        "total_numbers": total_numbers,
        "exact_pages": exact_pages,
        "average_time": average_time
    }


# ==========================================
# 4. DISPLAY SUMMARY
# ==========================================

def display_summary(summary: dict):

    print("\nConfiguration:", summary["language"])

    print("Pages Evaluated:", summary["page_count"])

    print(f"CER: {summary['cer']:.4f}%")

    print(f"WER: {summary['wer']:.4f}%")

    print(
        "Correct Numerical Values:",
        f"{summary['correct_numbers']}/"
        f"{summary['total_numbers']}"
    )

    print(
        "Exact Numerical Pages:",
        f"{summary['exact_pages']}/"
        f"{summary['page_count']}"
    )

    print(
        "Average OCR Time:",
        f"{summary['average_time']:.3f} seconds"
    )


# ==========================================
# 5. COMPLETE REGRESSION EXPERIMENT
# ==========================================

def validate_ocr_regression():

    print("=" * 60)

    print("DOCUFLOW AI - OCR REGRESSION VALIDATION")

    print("=" * 60)

    digital_extractor = PDFTextExtractor()

    hybrid_extractor = HybridPDFExtractor()

    all_results = {
        language: []
        for language in LANGUAGE_CONFIGURATIONS
    }

    # --------------------------------------
    # PROCESS THE EXISTING PDF DATASET
    # --------------------------------------

    for filename in INVOICE_FILES:

        print("\n" + "=" * 60)

        print("Document:", filename)

        print("=" * 60)

        reference = digital_extractor.extract(
            DIGITAL_DIRECTORY / filename
        )

        assert not reference.requires_ocr

        scanned_path = (
            SCANNED_DIRECTORY
            / f"scanned_{filename}"
        )

        # Test both language configurations.

        for language in LANGUAGE_CONFIGURATIONS:

            print("\n" + "-" * 60)

            print("Testing Configuration:", language)

            prediction = hybrid_extractor.extract(
                scanned_path,
                language=language
            )

            assert prediction.extraction_method == (
                ExtractionMethod.OCR
            )

            assert prediction.page_count == reference.page_count

            assert len(prediction.pages) == len(reference.pages)

            assert prediction.requires_review is True

            assert prediction.ocr_language == language

            # Compare matching pages.

            for reference_page, predicted_page in zip(
                reference.pages,
                prediction.pages
            ):

                assert (
                    reference_page.page_number
                    == predicted_page.page_number
                )

                metrics = evaluate_page(
                    reference_page,
                    predicted_page,
                    language
                )

                all_results[language].append(metrics)

    # ======================================
    # 6. COMPARE CONFIGURATIONS
    # ======================================

    baseline = summarize(
        "eng",
        all_results["eng"]
    )

    candidate = summarize(
        "eng+hin+mar",
        all_results["eng+hin+mar"]
    )

    assert baseline["page_count"] == 5

    assert candidate["page_count"] == 5

    assert (
        baseline["total_numbers"]
        == candidate["total_numbers"]
    )

    print("\n" + "=" * 60)

    print("OCR CONFIGURATION COMPARISON")

    print("=" * 60)

    display_summary(baseline)

    display_summary(candidate)

    # ======================================
    # 7. CHECK FOR PAGE-LEVEL REGRESSIONS
    # ======================================

    print("\n===== PAGE-LEVEL REGRESSION CHECK =====")

    numerical_regressions = 0

    numerical_differences = 0

    changed_text_pages = 0

    identical_text_pages = 0

    for index, (old, new) in enumerate(
        zip(
            all_results["eng"],
            all_results["eng+hin+mar"]
        ),
        start=1
    ):

        if (
            old["exact_numbers"]
            and not new["exact_numbers"]
        ):

            numerical_regressions += 1

        if (
            old["predicted_numbers"]
            != new["predicted_numbers"]
        ):

            numerical_differences += 1

        if old["text"] == new["text"]:

            identical_text_pages += 1

            print(f"Dataset Page {index}: Identical text")

        else:

            changed_text_pages += 1

            print(f"Dataset Page {index}: Text differs")

            print("English OCR:", old["text"])

            print("Multilingual OCR:", new["text"])

    # ======================================
    # 8. FINAL REGRESSION DECISION
    # ======================================

    numerical_validation_passed = (
        candidate["correct_numbers"]
        == candidate["total_numbers"]
        and candidate["exact_pages"]
        == candidate["page_count"]
        and numerical_regressions == 0
    )

    text_validation_passed = (
        candidate["character_errors"]
        <= baseline["character_errors"]
        and candidate["word_errors"]
        <= baseline["word_errors"]
    )

    regression_passed = (
        numerical_validation_passed
        and text_validation_passed
    )

    print("\n" + "=" * 60)

    print("OCR REGRESSION VALIDATION SUMMARY")

    print("=" * 60)

    print("Documents Evaluated:", len(INVOICE_FILES))

    print("Pages Per Configuration:", 5)

    print("Total OCR Page Evaluations:", 10)

    print("Identical Text Pages:", identical_text_pages)

    print("Changed Text Pages:", changed_text_pages)

    print("Numerical Regressions:", numerical_regressions)

    print("Numerical Differences:", numerical_differences)

    print(
        "Numerical Validation:",
        "PASSED"
        if numerical_validation_passed
        else "NEEDS IMPROVEMENT"
    )

    print(
        "Text Recognition Validation:",
        "PASSED"
        if text_validation_passed
        else "NEEDS IMPROVEMENT"
    )

    print("Mandatory OCR Review: PASSED")

    print(
        "Overall Regression Validation:",
        "PASSED"
        if regression_passed
        else "NEEDS IMPROVEMENT"
    )

    print("Production Configuration Changed: False")

    print("\nOCR REGRESSION EVALUATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 9. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    validate_ocr_regression()
