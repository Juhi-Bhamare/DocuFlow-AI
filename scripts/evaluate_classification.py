# ==========================================
# DOCUFLOW AI - CLASSIFICATION EVALUATION
# ==========================================

import json
import time

from pathlib import Path
from collections import Counter
from statistics import mean, median

from backend.app.schemas.document_classification import (
    DocumentType
)

from backend.app.services.document_classifier import (
    DocumentClassifier,
    DocumentClassificationError,
    normalize_text
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASET_PATH = (
    PROJECT_ROOT
    / "tests"
    / "fixtures"
    / "classification_dataset.json"
)

CATEGORIES = [
    category.value
    for category in DocumentType
]

PREDICTION_CATEGORIES = CATEGORIES + ["error"]

TARGET_ACCURACY = 95.0


# ==========================================
# 2. SAFE DIVISION
# ==========================================

def safe_divide(
    numerator: float,
    denominator: float
) -> float:
    """Prevent division-by-zero errors."""

    return (
        numerator / denominator
        if denominator != 0
        else 0.0
    )


# ==========================================
# 3. LOAD AND VALIDATE DATASET
# ==========================================

def load_dataset() -> list[dict]:

    if not DATASET_PATH.is_file():
        raise FileNotFoundError(
            f"Classification dataset not found: {DATASET_PATH}"
        )

    dataset = json.loads(
        DATASET_PATH.read_text(
            encoding="utf-8-sig"
        )
    )

    if not isinstance(dataset, list) or not dataset:
        raise ValueError(
            "Dataset must be a non-empty list."
        )

    required_fields = {
        "id",
        "name",
        "expected_type",
        "difficulty",
        "text"
    }

    seen_ids = set()

    for document in dataset:

        if not isinstance(document, dict):
            raise ValueError(
                "Each dataset item must be an object."
            )

        if set(document) != required_fields:
            raise ValueError(
                "Invalid dataset record structure."
            )

        if not all(
            isinstance(value, str)
            and value.strip()
            for value in document.values()
        ):
            raise ValueError(
                "Dataset fields must be non-empty strings."
            )

        if document["id"] in seen_ids:
            raise ValueError(
                f"Duplicate document ID: {document['id']}"
            )

        seen_ids.add(document["id"])

        if document["expected_type"] not in CATEGORIES:
            raise ValueError(
                f"Invalid document category: {document['id']}"
            )

        if document["difficulty"] not in {
            "easy",
            "medium",
            "hard"
        }:
            raise ValueError(
                f"Invalid difficulty: {document['id']}"
            )

        serialized_input = json.dumps(
            {"document_text": document["text"]},
            ensure_ascii=True
        )

        if len(serialized_input.encode("utf-8")) > 2000:
            raise ValueError(
                f"Oversized document: {document['id']}"
            )

    distribution = Counter(
        document["expected_type"]
        for document in dataset
    )

    assert len(dataset) == 24

    assert distribution == {
        category: 6
        for category in CATEGORIES
    }

    print("Dataset Validation: PASSED")
    print("Documents:", len(dataset))
    print("Category Distribution:", dict(distribution))

    return dataset


# ==========================================
# 4. CONFUSION MATRIX
# ==========================================

def build_confusion_matrix(
    results: list[dict]
) -> dict:

    # Rows represent actual categories.
    # Columns represent predicted categories.

    matrix = {
        actual: {
            predicted: 0
            for predicted in PREDICTION_CATEGORIES
        }
        for actual in CATEGORIES
    }

    for result in results:

        actual = result["expected"]
        predicted = result["predicted"]

        matrix[actual][predicted] += 1

    return matrix


# ==========================================
# 5. CALCULATE CATEGORY METRICS
# ==========================================

def calculate_category_metrics(
    matrix: dict,
    category: str
) -> dict:

    # True positives:
    # Actual and predicted category are identical.

    true_positives = matrix[category][category]

    # False positives:
    # Other documents incorrectly predicted
    # as this category.

    false_positives = sum(
        matrix[actual][category]
        for actual in CATEGORIES
        if actual != category
    )

    # False negatives:
    # Actual documents in this category that
    # received another prediction or failed.

    false_negatives = sum(
        matrix[category][predicted]
        for predicted in PREDICTION_CATEGORIES
        if predicted != category
    )

    support = sum(
        matrix[category].values()
    )

    precision = safe_divide(
        true_positives,
        true_positives + false_positives
    )

    recall = safe_divide(
        true_positives,
        true_positives + false_negatives
    )

    f1 = safe_divide(
        2 * precision * recall,
        precision + recall
    )

    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "support": support
    }


# ==========================================
# 6. VERIFY EVALUATION ALGORITHMS
# ==========================================

def test_metric_functions():

    print("\n===== EVALUATION ALGORITHM TESTS =====")

    # TEST 1: Safe division.

    assert safe_divide(5, 10) == 0.5
    assert safe_divide(5, 0) == 0.0

    print("Test 1 - Safe division: PASSED")

    # TEST 2: Perfect classifications.

    perfect_results = [
        {
            "expected": category,
            "predicted": category
        }
        for category in CATEGORIES
    ]

    matrix = build_confusion_matrix(
        perfect_results
    )

    for category in CATEGORIES:

        metrics = calculate_category_metrics(
            matrix,
            category
        )

        assert metrics["precision"] == 1.0
        assert metrics["recall"] == 1.0
        assert metrics["f1"] == 1.0

    print("Test 2 - Perfect predictions: PASSED")

    # TEST 3: Known classification errors.

    imperfect_results = [
        {"expected": "invoice", "predicted": "invoice"},
        {"expected": "invoice", "predicted": "invoice"},
        {"expected": "invoice", "predicted": "receipt"},
        {"expected": "receipt", "predicted": "invoice"}
    ]

    matrix = build_confusion_matrix(
        imperfect_results
    )

    metrics = calculate_category_metrics(
        matrix,
        "invoice"
    )

    assert metrics["true_positives"] == 2
    assert metrics["false_positives"] == 1
    assert metrics["false_negatives"] == 1

    assert abs(
        metrics["precision"] - 2 / 3
    ) < 0.000001

    assert abs(
        metrics["recall"] - 2 / 3
    ) < 0.000001

    assert abs(
        metrics["f1"] - 2 / 3
    ) < 0.000001

    print("Test 3 - Known classification errors: PASSED")

    # TEST 4: Inference errors must count
    # as failed predictions.

    error_results = [
        {
            "expected": "invoice",
            "predicted": "error"
        }
    ]

    matrix = build_confusion_matrix(
        error_results
    )

    metrics = calculate_category_metrics(
        matrix,
        "invoice"
    )

    assert matrix["invoice"]["error"] == 1

    assert metrics["false_negatives"] == 1

    assert metrics["recall"] == 0.0

    print("Test 4 - Inference error accounting: PASSED")

    # TEST 5: No predictions for a category.

    metrics = calculate_category_metrics(
        matrix,
        "receipt"
    )

    assert metrics["precision"] == 0.0
    assert metrics["recall"] == 0.0
    assert metrics["f1"] == 0.0

    print("Test 5 - Missing category predictions: PASSED")

    print("\nALL 5 EVALUATION ALGORITHM TESTS PASSED")


# ==========================================
# 7. VERIFY SUPPORTING EVIDENCE
# ==========================================

def verify_result_evidence(
    classification,
    document_text: str
) -> bool:

    normalized_document = normalize_text(
        document_text
    )

    # A definite prediction must contain evidence.

    if (
        classification.document_type
        != DocumentType.UNKNOWN
        and not classification.evidence
    ):
        return False

    # Verify every excerpt against the source.

    return all(
        normalize_text(excerpt) in normalized_document
        for excerpt in classification.evidence
    )


# ==========================================
# 8. EVALUATE ONE DOCUMENT
# ==========================================

def evaluate_document(
    classifier: DocumentClassifier,
    document: dict
) -> dict:

    print("\n" + "-" * 60)

    print("Document ID:", document["id"])
    print("Document Name:", document["name"])
    print("Difficulty:", document["difficulty"])
    print("Expected Category:", document["expected_type"])

    start_time = time.perf_counter()

    try:

        # Only the actual document text is
        # supplied to the AI classifier.

        classification, metadata = classifier.classify(
            document["text"]
        )

    except DocumentClassificationError as exc:

        elapsed_time = (
            time.perf_counter() - start_time
        )

        print("Inference Error:", str(exc))
        print("Result: FAILED")

        return {
            "id": document["id"],
            "name": document["name"],
            "difficulty": document["difficulty"],
            "expected": document["expected_type"],
            "predicted": "error",
            "correct": False,
            "evidence_valid": False,
            "downgraded": False,
            "reason": str(exc),
            "evidence": [],
            "processing_time": elapsed_time,
            "input_tokens": None,
            "output_tokens": None
        }

    elapsed_time = (
        time.perf_counter() - start_time
    )

    predicted_type = (
        classification.document_type.value
    )

    evidence_valid = verify_result_evidence(
        classification,
        document["text"]
    )

    correct = (
        predicted_type == document["expected_type"]
        and evidence_valid
    )

    print("Predicted Category:", predicted_type)

    print("Reason:", classification.reason)

    print("Evidence:", classification.evidence)

    print("Evidence Valid:", evidence_valid)

    print(
        "Classification Downgraded:",
        metadata.get(
            "classification_downgraded",
            False
        )
    )

    print(
        "Input Tokens:",
        metadata.get("input_tokens")
    )

    print(
        "Output Tokens:",
        metadata.get("output_tokens")
    )

    print(
        f"Processing Time: {elapsed_time:.3f} seconds"
    )

    print(
        "Result:",
        "PASSED" if correct else "FAILED"
    )

    return {
        "id": document["id"],
        "name": document["name"],
        "difficulty": document["difficulty"],
        "expected": document["expected_type"],
        "predicted": predicted_type,
        "correct": correct,
        "evidence_valid": evidence_valid,
        "downgraded": metadata.get(
            "classification_downgraded",
            False
        ),
        "reason": classification.reason,
        "evidence": classification.evidence,
        "processing_time": elapsed_time,
        "input_tokens": metadata.get("input_tokens"),
        "output_tokens": metadata.get("output_tokens")
    }


# ==========================================
# 9. DISPLAY CONFUSION MATRIX
# ==========================================

def display_confusion_matrix(matrix: dict):

    print("\n===== CONFUSION MATRIX =====")

    print("Rows: Actual categories")

    print("Columns: Predicted categories\n")

    header = (
        f"{'Actual':<12}"
        + "".join(
            f"{category:>10}"
            for category in PREDICTION_CATEGORIES
        )
    )

    print(header)

    print("-" * len(header))

    for actual in CATEGORIES:

        row = (
            f"{actual:<12}"
            + "".join(
                f"{matrix[actual][predicted]:>10}"
                for predicted in PREDICTION_CATEGORIES
            )
        )

        print(row)


# ==========================================
# 10. DISPLAY CLASSIFICATION REPORT
# ==========================================

def display_classification_report(
    matrix: dict
):

    print("\n===== CLASSIFICATION REPORT =====\n")

    header = (
        f"{'Category':<12}"
        f"{'Precision':>12}"
        f"{'Recall':>12}"
        f"{'F1-score':>12}"
        f"{'Support':>10}"
    )

    print(header)
    print("-" * len(header))

    all_metrics = []

    for category in CATEGORIES:

        metrics = calculate_category_metrics(
            matrix,
            category
        )

        all_metrics.append(metrics)

        print(
            f"{category:<12}"
            f"{metrics['precision']:>12.4f}"
            f"{metrics['recall']:>12.4f}"
            f"{metrics['f1']:>12.4f}"
            f"{metrics['support']:>10}"
        )

    # Calculate macro averages.
    # Every category receives equal weight.

    macro_precision = mean(
        metrics["precision"]
        for metrics in all_metrics
    )

    macro_recall = mean(
        metrics["recall"]
        for metrics in all_metrics
    )

    macro_f1 = mean(
        metrics["f1"]
        for metrics in all_metrics
    )

    total_support = sum(
        metrics["support"]
        for metrics in all_metrics
    )

    print("-" * len(header))

    print(
        f"{'Macro Avg':<12}"
        f"{macro_precision:>12.4f}"
        f"{macro_recall:>12.4f}"
        f"{macro_f1:>12.4f}"
        f"{total_support:>10}"
    )

    return {
        "macro_precision": macro_precision,
        "macro_recall": macro_recall,
        "macro_f1": macro_f1
    }


# ==========================================
# 11. ACCURACY BY DIFFICULTY
# ==========================================

def display_difficulty_results(
    results: list[dict]
):

    print("\n===== ACCURACY BY DIFFICULTY =====")

    for difficulty in [
        "easy",
        "medium",
        "hard"
    ]:

        selected = [
            result
            for result in results
            if result["difficulty"] == difficulty
        ]

        correct = sum(
            result["correct"]
            for result in selected
        )

        accuracy = safe_divide(
            correct,
            len(selected)
        ) * 100

        print(
            f"{difficulty.capitalize()}: "
            f"{correct}/{len(selected)} "
            f"({accuracy:.2f}%)"
        )


# ==========================================
# 12. DISPLAY FAILED CASES
# ==========================================

def display_failed_cases(
    results: list[dict]
):

    failures = [
        result
        for result in results
        if not result["correct"]
    ]

    print("\n===== FAILED CLASSIFICATION CASES =====")

    if not failures:

        print("No failed classifications.")

        return

    for result in failures:

        print("\nDocument ID:", result["id"])

        print("Name:", result["name"])

        print("Expected:", result["expected"])

        print("Predicted:", result["predicted"])

        print("Reason:", result["reason"])

        print("Evidence:", result["evidence"])

        print("Evidence Valid:", result["evidence_valid"])

        print("Downgraded:", result["downgraded"])


# ==========================================
# 13. COMPLETE DATASET EVALUATION
# ==========================================

def evaluate_classification():

    print("=" * 70)

    print("DOCUFLOW AI - DOCUMENT CLASSIFICATION EVALUATION")

    print("=" * 70)

    # Test the evaluation algorithms first.

    test_metric_functions()

    print("\n===== LOADING DATASET =====")

    dataset = load_dataset()

    classifier = DocumentClassifier()

    results = []

    start_time = time.perf_counter()

    # Process every document, including
    # documents that produce incorrect predictions.

    for document_number, document in enumerate(
        dataset,
        start=1
    ):

        print(
            f"\nEvaluating document "
            f"{document_number}/{len(dataset)}"
        )

        result = evaluate_document(
            classifier,
            document
        )

        results.append(result)

    elapsed_time = (
        time.perf_counter() - start_time
    )

    # --------------------------------------
    # CALCULATE AGGREGATE RESULTS
    # --------------------------------------

    total_documents = len(results)

    correct_predictions = sum(
        result["correct"]
        for result in results
    )

    accuracy = safe_divide(
        correct_predictions,
        total_documents
    ) * 100

    inference_errors = sum(
        result["predicted"] == "error"
        for result in results
    )

    successful_results = [
        result
        for result in results
        if result["predicted"] != "error"
    ]

    evidence_valid_count = sum(
        result["evidence_valid"]
        for result in successful_results
    )

    definite_results = [
        result
        for result in successful_results
        if result["predicted"] != "unknown"
    ]

    definite_evidence_valid_count = sum(
        result["evidence_valid"]
        for result in definite_results
    )

    downgraded_count = sum(
        result["downgraded"]
        for result in results
    )

    processing_times = [
        result["processing_time"]
        for result in successful_results
    ]

    input_token_counts = [
        result["input_tokens"]
        for result in successful_results
        if isinstance(result["input_tokens"], int)
    ]

    output_token_counts = [
        result["output_tokens"]
        for result in successful_results
        if isinstance(result["output_tokens"], int)
    ]

    # --------------------------------------
    # BUILD CONFUSION MATRIX
    # --------------------------------------

    matrix = build_confusion_matrix(
        results
    )

    matrix_total = sum(
        sum(row.values())
        for row in matrix.values()
    )

    assert matrix_total == total_documents

    display_confusion_matrix(matrix)

    # --------------------------------------
    # DISPLAY EVALUATION REPORTS
    # --------------------------------------

    aggregate_metrics = (
        display_classification_report(matrix)
    )

    display_difficulty_results(results)

    display_failed_cases(results)

    # --------------------------------------
    # FINAL SUMMARY
    # --------------------------------------

    print("\n" + "=" * 70)

    print("DOCUMENT CLASSIFICATION EVALUATION SUMMARY")

    print("=" * 70)

    print("Documents Evaluated:", total_documents)

    print(
        "Successful Inference Requests:",
        f"{len(successful_results)}/{total_documents}"
    )

    print(
        "Correct Classifications:",
        f"{correct_predictions}/{total_documents}"
    )

    print(
        "Incorrect Classifications or Errors:",
        total_documents - correct_predictions
    )

    print("Inference Errors:", inference_errors)

    print(f"Classification Accuracy: {accuracy:.2f}%")

    print(
        f"Macro Precision: "
        f"{aggregate_metrics['macro_precision']:.4f}"
    )

    print(
        f"Macro Recall: "
        f"{aggregate_metrics['macro_recall']:.4f}"
    )

    print(
        f"Macro F1-score: "
        f"{aggregate_metrics['macro_f1']:.4f}"
    )

    print(
        "Evidence Validation:",
        f"{evidence_valid_count}/"
        f"{len(successful_results)}"
    )

    print(
        "Definite Predictions With Verified Evidence:",
        f"{definite_evidence_valid_count}/"
        f"{len(definite_results)}"
    )

    print(
        "Downgraded Classifications:",
        downgraded_count
    )

    if processing_times:

        print(
            f"Average Classification Time: "
            f"{mean(processing_times):.3f} seconds"
        )

        print(
            f"Median Classification Time: "
            f"{median(processing_times):.3f} seconds"
        )

        print(
            f"Maximum Classification Time: "
            f"{max(processing_times):.3f} seconds"
        )

    if input_token_counts:

        print(
            f"Average Input Tokens: "
            f"{mean(input_token_counts):.2f}"
        )

        print(
            "Maximum Input Tokens:",
            max(input_token_counts)
        )

    if output_token_counts:

        print(
            f"Average Output Tokens: "
            f"{mean(output_token_counts):.2f}"
        )

        print(
            "Maximum Output Tokens:",
            max(output_token_counts)
        )

    print(
        f"Total Evaluation Time: "
        f"{elapsed_time:.3f} seconds"
    )

    print(
        f"Target Classification Accuracy: "
        f"{TARGET_ACCURACY:.2f}%"
    )

    print(
        "Accuracy Target:",
        "MET"
        if accuracy >= TARGET_ACCURACY
        else "NOT MET"
    )

    print(
        "Production Classifier Changed: False"
    )

    assert total_documents == 24

    print("\nCLASSIFICATION EVALUATION: COMPLETED")

    print("=" * 70)


# ==========================================
# 14. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    evaluate_classification()
