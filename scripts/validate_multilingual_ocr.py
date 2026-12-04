# ==========================================
# DOCUFLOW AI - MULTILINGUAL OCR VALIDATION
# ==========================================

from backend.app.services.ocr_extractor import (
    OCRExtractor
)

from backend.app.services.image_preprocessor import (
    ImagePreprocessor
)

from scripts.evaluate_multilingual_ocr import (
    find_font,
    verify_text_shaping,
    generate_document_image
)

from scripts.evaluate_hindi_configurations import (
    evaluate_configuration
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

GENERAL_LANGUAGE = "eng+hin+mar"


# Previously unused synthetic test documents.
# Include different labels, amounts, decimal
# points and comma-separated financial values.

VALIDATION_DOCUMENTS = [
    {
        "name": "English Invoice",
        "preferred_language": "eng",
        "lines": [
            "SUNRISE ENTERPRISES",
            "Invoice Number: 591",
            "Subtotal: 32,500.00",
            "Tax: 5,850.00",
            "Total Amount: 38,350.00",
            "Currency: INR"
        ]
    },
    {
        "name": "Hindi Invoice A",
        "preferred_language": "eng+hin",
        "lines": [
            "प्रिया ट्रेडर्स",
            "बीजक संख्या: 681",
            "उपयोग की गई सेवाएं",
            "कर योग्य राशि: 7500",
            "कर राशि: 1350",
            "देय राशि: 8850"
        ]
    },
    {
        "name": "Hindi Invoice B",
        "preferred_language": "eng+hin",
        "lines": [
            "व्यापार चालान",
            "चालान संख्या: 792",
            "मूल राशि: 12,450.50",
            "कर: 2,241.09",
            "कुल राशि: 14,691.59"
        ]
    },
    {
        "name": "Marathi Invoice",
        "preferred_language": "eng+mar",
        "lines": [
            "श्री गणेश ट्रेडर्स",
            "पावती क्रमांक: 846",
            "मूळ रक्कम: 6250.50",
            "कर: 1125.09",
            "एकूण रक्कम: 7375.59"
        ]
    },
    {
        "name": "Mixed Language Invoice",
        "preferred_language": "eng+hin+mar",
        "lines": [
            "GLOBAL SERVICES",
            "Invoice Number: 937",
            "मूल राशि: 16500",
            "कर: 2970",
            "एकूण रक्कम: 19470",
            "Currency: INR"
        ]
    }
]


# ==========================================
# 2. AGGREGATE VALIDATION RESULTS
# ==========================================

def summarize_results(
    label: str,
    results: list[dict]
) -> dict:

    correct_numbers = sum(
        result["numbers"]["correct_numbers"]
        for result in results
    )

    total_numbers = sum(
        result["numbers"]["total_numbers"]
        for result in results
    )

    exact_documents = sum(
        result["numbers"]["exact_match"]
        for result in results
    )

    character_errors = sum(
        result["metrics"]["character_errors"]
        for result in results
    )

    reference_characters = sum(
        result["metrics"]["reference_characters"]
        for result in results
    )

    word_errors = sum(
        result["metrics"]["word_errors"]
        for result in results
    )

    reference_words = sum(
        result["metrics"]["reference_words"]
        for result in results
    )

    review_count = sum(
        result["requires_review"]
        for result in results
    )

    average_time = (
        sum(
            result["processing_time"]
            for result in results
        )
        / len(results)
    )

    summary = {
        "label": label,
        "correct_numbers": correct_numbers,
        "total_numbers": total_numbers,
        "exact_documents": exact_documents,
        "document_count": len(results),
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
        "review_count": review_count,
        "average_time": average_time
    }

    return summary


# ==========================================
# 3. DISPLAY STRATEGY PERFORMANCE
# ==========================================

def display_summary(summary: dict):

    print("\nStrategy:", summary["label"])

    print(
        "Correct Numerical Values:",
        f"{summary['correct_numbers']}/"
        f"{summary['total_numbers']}"
    )

    print(
        "Exact Numerical Documents:",
        f"{summary['exact_documents']}/"
        f"{summary['document_count']}"
    )

    print(f"CER: {summary['cer']:.4f}%")

    print(f"WER: {summary['wer']:.4f}%")

    print(
        "Documents Flagged for Review:",
        f"{summary['review_count']}/"
        f"{summary['document_count']}"
    )

    print(
        "Average OCR Time:",
        f"{summary['average_time']:.3f} seconds"
    )


# ==========================================
# 4. VALIDATE OCR CONFIGURATIONS
# ==========================================

def validate_multilingual_ocr():

    print("=" * 60)

    print("DOCUFLOW AI - MULTILINGUAL OCR VALIDATION")

    print("=" * 60)

    verify_text_shaping()

    font_path = find_font()

    print("Selected Font:", font_path.name)

    extractor = OCRExtractor()

    preprocessor = ImagePreprocessor()

    preferred_results = []

    general_results = []

    document_comparisons = []

    actual_ocr_runs = 0

    # --------------------------------------
    # PROCESS ALL VALIDATION DOCUMENTS
    # --------------------------------------

    for document_number, document in enumerate(
        VALIDATION_DOCUMENTS,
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

        preferred_language = (
            document["preferred_language"]
        )

        print("\n===== REFERENCE TEXT =====\n")

        print(reference_text)

        # Generate and preprocess the image
        # once for a fair comparison.

        with generate_document_image(
            document["lines"],
            font_path
        ) as original_image:

            with preprocessor.preprocess(
                original_image
            ) as prepared_image:

                # Test language-specific strategy.

                preferred_result = (
                    evaluate_configuration(
                        extractor,
                        prepared_image,
                        reference_text,
                        preferred_language
                    )
                )

                actual_ocr_runs += 1

                # Test general multilingual strategy.

                # If both strategies use the same
                # configuration, reuse the result.

                if preferred_language == GENERAL_LANGUAGE:

                    general_result = preferred_result

                    print(
                        "\nGeneral configuration is identical."
                    )

                    print("Reusing OCR result.")

                else:

                    general_result = (
                        evaluate_configuration(
                            extractor,
                            prepared_image,
                            reference_text,
                            GENERAL_LANGUAGE
                        )
                    )

                    actual_ocr_runs += 1

        preferred_results.append(
            preferred_result
        )

        general_results.append(
            general_result
        )

        document_comparisons.append({
            "name": document["name"],
            "preferred_language": preferred_language,
            "preferred_exact": (
                preferred_result["numbers"]["exact_match"]
            ),
            "general_exact": (
                general_result["numbers"]["exact_match"]
            ),
            "preferred_cer": (
                preferred_result["metrics"]["cer"]
            ),
            "general_cer": (
                general_result["metrics"]["cer"]
            )
        })

    # ======================================
    # 5. COMPARE INDIVIDUAL DOCUMENTS
    # ======================================

    print("\n" + "=" * 60)

    print("DOCUMENT-LEVEL VALIDATION RESULTS")

    print("=" * 60)

    for comparison in document_comparisons:

        print("\nDocument:", comparison["name"])

        print(
            "Preferred Configuration:",
            comparison["preferred_language"]
        )

        print(
            "Preferred Exact Numbers:",
            comparison["preferred_exact"]
        )

        print(
            "General Exact Numbers:",
            comparison["general_exact"]
        )

        print(
            f"Preferred CER: "
            f"{comparison['preferred_cer']:.4f}%"
        )

        print(
            f"General CER: "
            f"{comparison['general_cer']:.4f}%"
        )

    # ======================================
    # 6. COMPARE COMPLETE STRATEGIES
    # ======================================

    preferred_summary = summarize_results(
        "Language-specific OCR",
        preferred_results
    )

    general_summary = summarize_results(
        "General multilingual OCR",
        general_results
    )

    print("\n" + "=" * 60)

    print("MULTILINGUAL STRATEGY COMPARISON")

    print("=" * 60)

    display_summary(preferred_summary)

    display_summary(general_summary)

    # ======================================
    # 7. VERIFY EXPERIMENT COMPLETION
    # ======================================

    assert len(preferred_results) == 5

    assert len(general_results) == 5

    assert actual_ocr_runs == 9

    assert preferred_summary["total_numbers"] == 20

    assert general_summary["total_numbers"] == 20

    # ======================================
    # 8. FINAL VALIDATION SUMMARY
    # ======================================

    print("\n" + "=" * 60)

    print("MULTILINGUAL OCR VALIDATION SUMMARY")

    print("=" * 60)

    print(
        "Validation Documents:",
        len(VALIDATION_DOCUMENTS)
    )

    print("Actual OCR Runs:", actual_ocr_runs)

    print(
        "Language-specific Numerical Recognition:",
        f"{preferred_summary['correct_numbers']}/20"
    )

    print(
        "General Numerical Recognition:",
        f"{general_summary['correct_numbers']}/20"
    )

    print(
        "Language-specific Exact Documents:",
        f"{preferred_summary['exact_documents']}/5"
    )

    print(
        "General Exact Documents:",
        f"{general_summary['exact_documents']}/5"
    )

    preferred_exact = (
        preferred_summary["exact_documents"] == 5
    )

    general_exact = (
        general_summary["exact_documents"] == 5
    )

    if preferred_exact:

        print(
            "Language-specific Numerical Validation: PASSED"
        )

    else:

        print(
            "Language-specific Numerical Validation: "
            "NEEDS IMPROVEMENT"
        )

    if general_exact:

        print(
            "General Numerical Validation: PASSED"
        )

    else:

        print(
            "General Numerical Validation: "
            "NEEDS IMPROVEMENT"
        )

    print("Production Configuration Changed: False")

    print("\nMULTILINGUAL OCR VALIDATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 9. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    validate_multilingual_ocr()
