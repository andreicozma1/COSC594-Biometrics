"""Apply the pinned Torchreid k-reciprocal reference to pairwise distances."""

import numpy as np
from torchreid.utils import re_ranking

from .configuration import RerankingMethod, RerankingSettings


def k_reciprocal_distances(
    query_gallery: np.ndarray,
    query_query: np.ndarray,
    gallery_gallery: np.ndarray,
    settings: RerankingSettings,
) -> np.ndarray:
    """Return contextual query-gallery distances over the combined collection.

    The reference squares and column-normalizes the supplied distance matrices,
    then combines reciprocal Jaccard distance with the normalized input distance.
    It uses float32 arithmetic and dense quadratic storage. Identity and camera
    labels are used later by the scorer, never by neighborhood construction.

    Raises:
        ValueError: Matrices are invalid, neighborhood sizes exceed the collection,
            or normalization produces undefined/nonfinite distances.
    """
    if settings.method is not RerankingMethod.K_RECIPROCAL:
        raise ValueError("K-reciprocal distances require the k_reciprocal method.")
    if query_gallery.ndim != 2 or not all(query_gallery.shape):
        raise ValueError("Re-ranking requires nonempty query and gallery matrices.")
    query_count, gallery_count = query_gallery.shape
    if query_query.shape != (query_count, query_count) or gallery_gallery.shape != (
        gallery_count, gallery_count
    ):
        raise ValueError("Re-ranking distance matrix shapes disagree.")
    settings.validate_population(query_count + gallery_count)
    for matrix in (query_gallery, query_query, gallery_gallery):
        if not np.issubdtype(matrix.dtype, np.floating) or not np.isfinite(matrix).all():
            raise ValueError("Re-ranking distances must be finite floating-point values.")
    try:
        with np.errstate(divide="raise", invalid="raise", over="raise"):
            result = re_ranking(
                query_gallery, query_query, gallery_gallery,
                k1=settings.k1, k2=settings.k2, lambda_value=settings.lambda_value,
            )
    except FloatingPointError as error:
        raise ValueError("Re-ranking normalization is undefined or nonfinite.") from error
    if not np.isfinite(result).all():
        raise ValueError("Re-ranking produced nonfinite distances.")
    return result
