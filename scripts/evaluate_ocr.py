# ==========================================
# DOCUFLOW AI - OCR EVALUATION SYSTEM
# ==========================================

import time

from pathlib import Path
from typing import Sequence

from backend.app.services.pdf_text_extractor import (
    PDFTextExtractor
)

from backend.app.services.hybrid_pdf_extractor import (
    HybridPDFExtractor,
    ExtractionMethod
)


# ==========================================
# 1. PROJECT CONFIGURATION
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

INVOICE_FILES = [

    "balanced_invoice.pdf",

    "mismatch_invoice.pdf",

    "incomplete_invoice.pdf",

    "multipage_invoice.pdf"

]


# ==========================================
# 2. TEXT NORMALIZATION
# ==========================================

def normalize_text(text: str) -> str:

    # Normalize whitespace only.
    #
    # Preserve capitalization, numbers,
    # punctuation and original reading order.

    return " ".join(text.split())


# ==========================================
# 3. LEVENSHTEIN EDIT DISTANCE
# ==========================================

def levenshtein_distance(
    reference: Sequence[str],
    prediction: Sequence[str]
) -> int:

    """
    Calculate the minimum number of insertions,
    deletions and substitutions required to
    transform one sequence into another.

    Works with characters and words.
    """

    # Use the shorter sequence for the row
    # to reduce memory requirements.

    if len(reference) < len(prediction):

        reference, prediction = (
            prediction,
            reference
        )


    previous_row = list(
        range(len(prediction) + 1)
    )


    for row_index, reference_item in enumerate(
        reference,
        start=1
    ):

        current_row = [row_index]


        for column_index, predicted_item in enumerate(
            prediction,
            start=1
        ):

            insertion_cost = (
                current_row[column_index - 1] + 1
            )

            deletion_cost = (
                previous_row[column_index] + 1
            )

            substitution_cost = (

                previous_row[column_index - 1]

                + int(reference_item != predicted_item)

            )


            current_row.append(

                min(

                    insertion_cost,

                    deletion_cost,

                    substitution_cost

                )

            )


        previous_row = current_row


    return previous_row[-1]


# ==========================================
# 4. CALCULATE OCR ERROR METRICS
# ==========================================

def calculate_metrics(
    reference_text: str,
    predicted_text: str
) -> dict:

    reference = normalize_text(
        reference_text
    )

    prediction = normalize_text(
        predicted_text
    )


    if not reference:

        raise ValueError(
            "Reference text cannot be empty."
        )


    # Character-level comparison.

    character_errors = levenshtein_distance(

        reference,

        prediction

    )

    reference_characters = len(reference)


    # Word-level comparison.

    reference_words = reference.split()

    predicted_words = prediction.split()


    word_errors = levenshtein_distance(

        reference_words,

        predicted_words

    )


    reference_word_count = len(
        reference_words
    )


    # Calculate error percentages.

    cer = (

        character_errors

        / reference_characters

        * 100

    )

    wer = (

        word_errors

        / reference_word_count

        * 100

    )


    return {

        "character_errors": character_errors,

        "reference_characters": reference_characters,

        "word_errors": word_errors,

        "reference_words": reference_word_count,

        "cer": cer,

        "wer": wer

    }


# ==========================================
# 5. VERIFY THE METRIC ALGORITHM
# ==========================================

def test_metric_functions():

    print("\n===== METRIC ALGORITHM TESTS =====")


    # Test 1: Identical text.

    assert levenshtein_distance(
        "invoice",
        "invoice"
    ) == 0

    print("Test 1 - Identical text: PASSED")


    # Test 2: Character substitution.

    assert levenshtein_distance(
        "AI",
        "Al"
    ) == 1

    print("Test 2 - Substitution: PASSED")


    # Test 3: Character insertion.

    assert levenshtein_distance(
        "tax",
        "taxx"
    ) == 1

    print("Test 3 - Insertion: PASSED")


    # Test 4: Character deletion.

    assert levenshtein_distance(
        "total",
        "tota"
    ) == 1

    print("Test 4 - Deletion: PASSED")


    # Test 5: Multiple edit operations.

    assert levenshtein_distance(
        "kitten",
        "sitting"
    ) == 3

    print("Test 5 - Multiple edits: PASSED")


    # Test 6: Whitespace normalization.

    metrics = calculate_metrics(

        "Invoice\nNumber: 001",

        "Invoice   Number: 001"

    )

    assert metrics["cer"] == 0

    assert metrics["wer"] == 0

    print("Test 6 - Whitespace normalization: PASSED")


    # Test 7: Known character and word error rates.

    metrics = calculate_metrics(
        "AI",
        "Al"
    )

    assert metrics["cer"] == 50.0

    assert metrics["wer"] == 100.0

    print("Test 7 - Known error rates: PASSED")


    # Test 8: Completely missing prediction.

    metrics = calculate_metrics(
        "Invoice total",
        ""
    )

    assert metrics["cer"] == 100.0

    assert metrics["wer"] == 100.0

    print("Test 8 - Empty prediction: PASSED")


    # Test 9: Invalid empty reference.

    try:

        calculate_metrics("", "invoice")

    except ValueError:

        print("Test 9 - Empty reference rejection: PASSED")

    else:

        raise AssertionError(
            "Empty reference was incorrectly accepted."
        )


    print("\nALL 9 METRIC ALGORITHM TESTS PASSED")


# ==========================================
# 6. DISPLAY PAGE EVALUATION RESULTS
# ==========================================

def display_page_metrics(
    page_number: int,
    metrics: dict,
    confidence: float | None
):

    print(f"\nPage: {page_number}")

    print(

        "Reference Characters:",

        metrics["reference_characters"]

    )

    print(

        "Character Edit Operations:",

        metrics["character_errors"]

    )

    print(

        "Reference Words:",

        metrics["reference_words"]

    )

    print(

        "Word Edit Operations:",

        metrics["word_errors"]

    )

    print(
        f"CER: {metrics['cer']:.4f}%"
    )

    print(
        f"WER: {metrics['wer']:.4f}%"
    )

    print(
        "OCR Confidence:",
        confidence
    )


# ==========================================
# 7. EVALUATE THE COMPLETE OCR DATASET
# ==========================================

def evaluate_dataset():

    print("\n" + "=" * 60)

    print("DOCUFLOW AI - OCR DATASET EVALUATION")

    print("=" * 60)


    digital_extractor = PDFTextExtractor()

    hybrid_extractor = HybridPDFExtractor()


    total_documents = 0

    total_pages = 0

    total_character_errors = 0

    total_reference_characters = 0

    total_word_errors = 0

    total_reference_words = 0

    total_extraction_time = 0.0

    confidence_scores = []


    start_time = time.perf_counter()


    # Compare each digital and scanned pair.

    for filename in INVOICE_FILES:

        print("\n" + "-" * 60)

        print("Evaluating:", filename)


        digital_path = (

            DIGITAL_DIRECTORY / filename

        )

        scanned_path = (

            SCANNED_DIRECTORY

            / f"scanned_{filename}"

        )


        # Extract the digital reference text.

        reference_result = (

            digital_extractor.extract(

                digital_path

            )

        )


        # Extract the scanned document using OCR.

        prediction_result = (

            hybrid_extractor.extract(

                scanned_path,

                language="eng"

            )

        )


        # Verify that the comparison is valid.

        assert not reference_result.requires_ocr, (

            "Digital reference contains unreadable pages."

        )

        assert (

            prediction_result.extraction_method

            == ExtractionMethod.OCR

        ), "Scanned reference did not use OCR."


        assert (

            reference_result.page_count

            == prediction_result.page_count

        ), "Document page counts do not match."


        # Initialize per-document totals.

        document_character_errors = 0

        document_reference_characters = 0

        document_word_errors = 0

        document_reference_words = 0


        # Compare corresponding pages.

        for reference_page, predicted_page in zip(

            reference_result.pages,

            prediction_result.pages

        ):

            assert (

                reference_page.page_number

                == predicted_page.page_number

            ), "Page ordering does not match."


            assert predicted_page.ocr_result is not None


            metrics = calculate_metrics(

                reference_page.text,

                predicted_page.text

            )


            confidence = (

                predicted_page.ocr_result.average_confidence

            )


            display_page_metrics(

                reference_page.page_number,

                metrics,

                confidence

            )


            # Accumulate document-level results.

            document_character_errors += (
                metrics["character_errors"]
            )

            document_reference_characters += (
                metrics["reference_characters"]
            )

            document_word_errors += (
                metrics["word_errors"]
            )

            document_reference_words += (
                metrics["reference_words"]
            )


            if confidence is not None:

                confidence_scores.append(
                    confidence
                )


            total_pages += 1


        # Calculate document-level error rates.

        document_cer = (

            document_character_errors

            / document_reference_characters

            * 100

        )

        document_wer = (

            document_word_errors

            / document_reference_words

            * 100

        )


        print("\n===== DOCUMENT SUMMARY =====")

        print(
            f"Document CER: {document_cer:.4f}%"
        )

        print(
            f"Document WER: {document_wer:.4f}%"
        )

        print(

            "Scanned Extraction Time:",

            prediction_result.processing_time_seconds,

            "seconds"

        )


        # Accumulate dataset-level totals.

        total_character_errors += (
            document_character_errors
        )

        total_reference_characters += (
            document_reference_characters
        )

        total_word_errors += (
            document_word_errors
        )

        total_reference_words += (
            document_reference_words
        )

        total_extraction_time += (

            prediction_result.processing_time_seconds

        )

        total_documents += 1


    # ======================================
    # 8. CALCULATE DATASET-LEVEL METRICS
    # ======================================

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


    mean_page_confidence = (

        sum(confidence_scores)

        / len(confidence_scores)

        if confidence_scores

        else None

    )


    average_document_time = (

        total_extraction_time

        / total_documents

    )


    elapsed_time = (

        time.perf_counter() - start_time

    )


    # ======================================
    # 9. FINAL EVALUATION REPORT
    # ======================================

    print("\n" + "=" * 60)

    print("OCR EVALUATION REPORT")

    print("=" * 60)

    print(
        "Documents Evaluated:",
        total_documents
    )

    print(
        "Pages Evaluated:",
        total_pages
    )

    print(
        "Total Reference Characters:",
        total_reference_characters
    )

    print(
        "Total Character Edit Operations:",
        total_character_errors
    )

    print(
        "Total Reference Words:",
        total_reference_words
    )

    print(
        "Total Word Edit Operations:",
        total_word_errors
    )

    print(
        f"Dataset CER: {dataset_cer:.4f}%"
    )

    print(
        f"Dataset WER: {dataset_wer:.4f}%"
    )


    if mean_page_confidence is not None:

        print(

            f"Mean OCR Page Confidence: "

            f"{mean_page_confidence:.2f}"

        )


    print(

        f"Average Scanned Document Time: "

        f"{average_document_time:.3f} seconds"

    )

    print(

        f"Total Evaluation Time: "

        f"{elapsed_time:.3f} seconds"

    )


    assert total_documents == 4

    assert total_pages == 5


    print("\nOCR DATASET EVALUATION: COMPLETED")

    print("=" * 60)


# ==========================================
# 10. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    test_metric_functions()

    evaluate_dataset()
