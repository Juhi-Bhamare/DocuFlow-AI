# ==========================================
# DOCUFLOW AI - OCR EXTRACTION SERVICE
# ==========================================

import math
import time

from pathlib import Path

from PIL import Image

from pydantic import BaseModel, Field

import pytesseract

from pytesseract import Output


# ==========================================
# 1. OCR CONFIGURATION
# ==========================================

DEFAULT_LANGUAGE = "eng"

DEFAULT_PSM = 6

SUPPORTED_PSM = (3, 4, 6, 11)

OCR_TIMEOUT_SECONDS = 30

MAX_IMAGE_PIXELS = 20_000_000

MIN_AVERAGE_CONFIDENCE = 80.0

LOW_WORD_CONFIDENCE = 60.0


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class OCRExtractionError(Exception):
    """Raised when OCR extraction fails."""

    pass


# ==========================================
# 3. INDIVIDUAL OCR WORD MODEL
# ==========================================

class OCRWord(BaseModel):

    text: str

    confidence: float | None = Field(
        ge=0,
        le=100
    )

    left: int

    top: int

    width: int

    height: int

    block_number: int

    paragraph_number: int

    line_number: int


# ==========================================
# 4. COMPLETE OCR RESULT MODEL
# ==========================================

class OCRExtractionResult(BaseModel):

    text: str

    language: str

    page_segmentation_mode: int

    image_width: int

    image_height: int

    words: list[OCRWord]

    word_count: int

    character_count: int

    average_confidence: float | None

    minimum_confidence: float | None

    low_confidence_word_count: int

    unknown_confidence_word_count: int

    requires_review: bool

    review_reasons: list[str]

    processing_time_seconds: float


# ==========================================
# 5. OCR EXTRACTION SERVICE
# ==========================================

class OCRExtractor:

    def extract(
        self,
        image: Image.Image,
        language: str = DEFAULT_LANGUAGE,
        psm: int = DEFAULT_PSM
    ) -> OCRExtractionResult:

        start_time = time.perf_counter()


        # ----------------------------------
        # STAGE 1: VALIDATE INPUT
        # ----------------------------------

        if not isinstance(image, Image.Image):

            raise OCRExtractionError(
                "Input must be a valid Pillow image."
            )

        width, height = image.size

        if width <= 0 or height <= 0:

            raise OCRExtractionError(
                "Invalid image dimensions."
            )

        if width * height > MAX_IMAGE_PIXELS:

            raise OCRExtractionError(
                "Image exceeds the 20-million-pixel limit."
            )

        if not isinstance(language, str) or not language.strip():

            raise OCRExtractionError(
                "A valid OCR language is required."
            )

        if type(psm) is not int or psm not in SUPPORTED_PSM:

            raise OCRExtractionError(
                f"Unsupported page segmentation mode: {psm}."
            )


        # ----------------------------------
        # STAGE 2: VERIFY LANGUAGE MODELS
        # ----------------------------------

        requested_languages = language.split("+")

        try:

            available_languages = (
                pytesseract.get_languages(config="")
            )

            for language_code in requested_languages:

                if (
                    language_code not in available_languages
                    or language_code == "osd"
                ):

                    raise OCRExtractionError(
                        f"Unsupported OCR language: "
                        f"{language_code}"
                    )


            # ----------------------------------
            # STAGE 3: PERFORM OCR
            # ----------------------------------

            configuration = (
                f"--oem 1 --psm {psm}"
            )

            raw_data = pytesseract.image_to_data(

                image,

                lang=language,

                config=configuration,

                output_type=Output.DICT,

                timeout=OCR_TIMEOUT_SECONDS

            )


        except (
            pytesseract.TesseractNotFoundError,
            pytesseract.TesseractError,
            RuntimeError,
            OSError,
            ValueError
        ) as exc:

            raise OCRExtractionError(
                f"OCR execution failed: {exc}"
            ) from exc


        # ----------------------------------
        # STAGE 4: PROCESS RECOGNIZED WORDS
        # ----------------------------------

        recognized_words = []

        confidence_scores = []

        unknown_confidence_count = 0

        low_confidence_count = 0


        # Group recognized words into their
        # original blocks, paragraphs and lines.

        document_lines = {}


        for index, raw_text in enumerate(
            raw_data["text"]
        ):

            word_text = str(raw_text).strip()


            # Ignore empty structural OCR entries.

            if not word_text:

                continue


            # Convert the confidence score.
            # Invalid or unavailable scores become None.

            confidence = None

            try:

                raw_confidence = float(
                    raw_data["conf"][index]
                )

                if (
                    math.isfinite(raw_confidence)
                    and 0 <= raw_confidence <= 100
                ):

                    confidence = raw_confidence

            except (ValueError, TypeError):

                confidence = None


            # Record confidence information.

            if confidence is None:

                unknown_confidence_count += 1

            else:

                confidence_scores.append(confidence)

                if confidence < LOW_WORD_CONFIDENCE:

                    low_confidence_count += 1


            # Retrieve word grouping information.

            block_number = int(
                raw_data["block_num"][index]
            )

            paragraph_number = int(
                raw_data["par_num"][index]
            )

            line_number = int(
                raw_data["line_num"][index]
            )


            # Create the structured word object.

            word = OCRWord(

                text=word_text,

                confidence=(
                    round(confidence, 2)
                    if confidence is not None
                    else None
                ),

                left=int(raw_data["left"][index]),

                top=int(raw_data["top"][index]),

                width=int(raw_data["width"][index]),

                height=int(raw_data["height"][index]),

                block_number=block_number,

                paragraph_number=paragraph_number,

                line_number=line_number

            )

            recognized_words.append(word)


            # Words from the same line share
            # the same grouping identifier.

            line_key = (

                block_number,

                paragraph_number,

                line_number

            )


            document_lines.setdefault(

                line_key,

                []

            ).append(word_text)


        # ----------------------------------
        # STAGE 5: RECONSTRUCT DOCUMENT TEXT
        # ----------------------------------

        extracted_text = "\n".join(

            " ".join(line_words)

            for line_words in document_lines.values()

        ).strip()


        # ----------------------------------
        # STAGE 6: CALCULATE CONFIDENCE
        # ----------------------------------

        average_confidence = None

        minimum_confidence = None


        if confidence_scores:

            average_confidence = (

                sum(confidence_scores)

                / len(confidence_scores)

            )

            minimum_confidence = min(
                confidence_scores
            )


        # ----------------------------------
        # STAGE 7: ASSESS OCR QUALITY
        # ----------------------------------

        review_reasons = []


        if not extracted_text:

            review_reasons.append(
                "No readable text was recognized."
            )


        if average_confidence is None:

            review_reasons.append(
                "OCR confidence is unavailable."
            )

        elif average_confidence < MIN_AVERAGE_CONFIDENCE:

            review_reasons.append(
                "Average OCR confidence is below "
                "the configured threshold."
            )


        if low_confidence_count > 0:

            review_reasons.append(

                f"{low_confidence_count} word(s) "
                "have low recognition confidence."

            )


        if unknown_confidence_count > 0:

            review_reasons.append(

                f"{unknown_confidence_count} word(s) "
                "have unavailable confidence scores."

            )


        # ----------------------------------
        # STAGE 8: CALCULATE PROCESSING TIME
        # ----------------------------------

        elapsed_time = (
            time.perf_counter() - start_time
        )


        # ----------------------------------
        # STAGE 9: RETURN STRUCTURED RESULT
        # ----------------------------------

        return OCRExtractionResult(

            text=extracted_text,

            language=language,

            page_segmentation_mode=psm,

            image_width=width,

            image_height=height,

            words=recognized_words,

            word_count=len(recognized_words),

            character_count=len(extracted_text),

            average_confidence=(

                round(average_confidence, 2)

                if average_confidence is not None

                else None

            ),

            minimum_confidence=(

                round(minimum_confidence, 2)

                if minimum_confidence is not None

                else None

            ),

            low_confidence_word_count=(
                low_confidence_count
            ),

            unknown_confidence_word_count=(
                unknown_confidence_count
            ),

            requires_review=bool(review_reasons),

            review_reasons=review_reasons,

            processing_time_seconds=round(
                elapsed_time, 3
            )

        )


# ==========================================
# 6. DISPLAY OCR RESULTS
# ==========================================

def display_result(
    result: OCRExtractionResult
):

    print("\n===== RECOGNIZED TEXT =====\n")

    print(result.text)

    print("\n===== OCR QUALITY METRICS =====")

    print("Language:", result.language)

    print("Word Count:", result.word_count)

    print("Character Count:", result.character_count)

    print(
        "Average Confidence:",
        result.average_confidence
    )

    print(
        "Minimum Confidence:",
        result.minimum_confidence
    )

    print(
        "Low Confidence Words:",
        result.low_confidence_word_count
    )

    print(
        "Unknown Confidence Words:",
        result.unknown_confidence_word_count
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


    # Display a few recognized word coordinates.

    print("\n===== SAMPLE WORD DATA =====")

    for word in result.words[:3]:

        print(
            word.model_dump_json()
        )


# ==========================================
# 7. SCANNED DOCUMENT TEST HELPER
# ==========================================

def test_scanned_page(
    extractor,
    renderer,
    preprocessor,
    file_path,
    page_number,
    expected_values
):

    with renderer.render_page(

        file_path,

        page_number=page_number,

        dpi=300

    ) as original_image:

        with preprocessor.preprocess(

            original_image

        ) as prepared_image:

            result = extractor.extract(

                prepared_image,

                language="eng",

                psm=6

            )


    display_result(result)


    # Normalize capitalization and whitespace.

    normalized_text = " ".join(
        result.text.casefold().split()
    )


    # Verify important expected values.

    for expected_value in expected_values:

        normalized_expected = " ".join(
            expected_value.casefold().split()
        )

        assert normalized_expected in normalized_text, (
            f"Expected value not recognized: "
            f"{expected_value}"
        )

        print(f"[PASS] {expected_value}")


    # Validate OCR metrics.

    assert result.word_count > 0

    assert result.word_count == len(result.words)

    assert result.character_count == len(result.text)

    assert result.average_confidence is not None

    assert 0 <= result.average_confidence <= 100

    assert result.minimum_confidence is not None

    assert 0 <= result.minimum_confidence <= 100

    assert result.minimum_confidence <= result.average_confidence


    # Validate word coordinates.

    for word in result.words:

        assert word.left >= 0

        assert word.top >= 0

        assert word.width > 0

        assert word.height > 0

        assert (
            word.left + word.width
            <= result.image_width
        )

        assert (
            word.top + word.height
            <= result.image_height
        )


    # Verify confidence accounting.

    assert (

        result.low_confidence_word_count

        + result.unknown_confidence_word_count

        <= result.word_count

    )


    assert result.requires_review == bool(
        result.review_reasons
    )


    return result


# ==========================================
# 8. STANDALONE OCR SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    from .pdf_renderer import PDFRenderer

    from .image_preprocessor import ImagePreprocessor


    print("=" * 60)

    print("DOCUFLOW AI - OCR EXTRACTION SERVICE TEST")

    print("=" * 60)


    extractor = OCRExtractor()

    renderer = PDFRenderer()

    preprocessor = ImagePreprocessor()


    PROJECT_ROOT = (
        Path(__file__).resolve().parents[3]
    )

    SCANNED_DIRECTORY = (

        PROJECT_ROOT

        / "tests"

        / "fixtures"

        / "scanned_invoices"

    )


    # Define known values for all five pages.

    test_cases = [

        {

            "name": "BALANCED SCANNED INVOICE",

            "filename": "scanned_balanced_invoice.pdf",

            "page": 1,

            "expected": [

                "ABC Technologies",

                "INV-PDF-001",

                "10,000.00",

                "1,800.00",

                "11,800.00"

            ]

        },

        {

            "name": "MISMATCH SCANNED INVOICE",

            "filename": "scanned_mismatch_invoice.pdf",

            "page": 1,

            "expected": [

                "INV-PDF-002",

                "10,000.00",

                "1,800.00",

                "12,000.00"

            ]

        },

        {

            "name": "INCOMPLETE SCANNED INVOICE",

            "filename": "scanned_incomplete_invoice.pdf",

            "page": 1,

            "expected": [

                "XYZ Solutions",

                "INV-PDF-003",

                "5,000.00"

            ]

        },

        {

            "name": "MULTIPAGE INVOICE - PAGE 1",

            "filename": "scanned_multipage_invoice.pdf",

            "page": 1,

            "expected": [

                "Global Software Solutions",

                "INV-PDF-004",

                "15,000.00",

                "5,000.00"

            ]

        },

        {

            "name": "MULTIPAGE INVOICE - PAGE 2",

            "filename": "scanned_multipage_invoice.pdf",

            "page": 2,

            "expected": [

                "INV-PDF-004",

                "20,000.00",

                "3,600.00",

                "23,600.00"

            ]

        }

    ]


    page_results = []


    # --------------------------------------
    # TESTS 1-5: SCANNED DOCUMENT OCR
    # --------------------------------------

    for test_number, test_case in enumerate(

        test_cases,

        start=1

    ):

        print(

            f"\n===== TEST {test_number}: "

            f"{test_case['name']} ====="

        )


        result = test_scanned_page(

            extractor,

            renderer,

            preprocessor,

            SCANNED_DIRECTORY / test_case["filename"],

            test_case["page"],

            test_case["expected"]

        )

        page_results.append(result)

        print(f"\nTEST {test_number}: PASSED")


    # --------------------------------------
    # TEST 6: BLANK IMAGE
    # --------------------------------------

    print("\n===== TEST 6: BLANK IMAGE =====")


    with Image.new(

        "L",

        (800, 800),

        color=255

    ) as blank_image:


        result = extractor.extract(
            blank_image
        )

        assert result.text == ""

        assert result.word_count == 0

        assert result.average_confidence is None

        assert result.requires_review is True

        print("Blank image correctly identified.")

        print(
            "Review Reasons:",
            result.review_reasons
        )


    print("TEST 6: PASSED")


    # --------------------------------------
    # TEST 7: INVALID IMAGE INPUT
    # --------------------------------------

    print("\n===== TEST 7: INVALID INPUT =====")


    try:

        extractor.extract("not_an_image")

    except OCRExtractionError as exc:

        print(f"Correctly rejected: {exc}")

    else:

        raise AssertionError(
            "Invalid image input was accepted."
        )


    print("TEST 7: PASSED")


    # --------------------------------------
    # TEST 8: UNSUPPORTED LANGUAGE
    # --------------------------------------

    print("\n===== TEST 8: UNSUPPORTED LANGUAGE =====")


    with Image.new(

        "RGB",

        (100, 100),

        "white"

    ) as image:


        try:

            extractor.extract(

                image,

                language="invalid_language"

            )

        except OCRExtractionError as exc:

            assert "Unsupported OCR language" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Unsupported language was accepted."
            )


    print("TEST 8: PASSED")


    # --------------------------------------
    # FINAL PERFORMANCE SUMMARY
    # --------------------------------------

    average_page_confidence = (

        sum(

            result.average_confidence

            for result in page_results

        )

        / len(page_results)

    )

    average_processing_time = (

        sum(

            result.processing_time_seconds

            for result in page_results

        )

        / len(page_results)

    )

    review_page_count = sum(

        result.requires_review

        for result in page_results

    )


    print("\n" + "=" * 60)

    print("OCR EXTRACTION SERVICE SUMMARY")

    print("=" * 60)

    print("Tests Passed: 8/8")

    print("Scanned Pages Processed:", len(page_results))

    print(

        f"Mean Page Confidence: "

        f"{average_page_confidence:.2f}"

    )

    print(

        f"Average OCR Time Per Page: "

        f"{average_processing_time:.3f} seconds"

    )

    print(

        f"Pages Flagged for Review: "

        f"{review_page_count}/{len(page_results)}"

    )

    print("\nALL 8 OCR EXTRACTION SERVICE TESTS PASSED")

    print("=" * 60)
