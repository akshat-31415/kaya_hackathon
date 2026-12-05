# Spec and submittal compliance (#21)

The model reads the submittal and quotes it; Python compares numbers (`compare.py`: eq, min, max, range, with unit conversion). `complies` and `deviates` cite spec and submittal; `missing` cites the spec only. A submittal for another kind of product ends in `needs_review` with `wrong_product` true and no items. With no requirements given, #1's logic extracts them from the spec document.

Limits: image-only submittals (PNG, scans) have no extractable text and are not used; the spec-only route inherits #1's recall.
