"""Camera-aware reciprocal neighborhoods and local expansion for saved vectors.

Reimplements the re-ranking path from chenyiyuu/CA-Jaccard revision
979a1f09a3f7ff3bcadece6a27ab670f316a9318. See LICENSES/CA-Jaccard.txt
for the upstream MIT notice. Labels identify cameras; identities are not inputs.
"""

import numpy as np
from numpy.typing import NDArray

from .configuration import NeighborMode, RerankingMethod, RerankingSettings

_RANK_BLOCK_SIZE = 128


def _global_rank(distances: np.ndarray, width: int) -> NDArray[np.int32]:
    """Sort independent rows in blocks, retaining only the required prefix."""
    rank = np.empty((len(distances), width), dtype=np.int32)
    for start in range(0, len(distances), _RANK_BLOCK_SIZE):
        block = distances[start:start + _RANK_BLOCK_SIZE]
        rank[start:start + len(block)] = np.argsort(block, axis=1)[:, :width]
    return rank


def _reciprocal(rank: NDArray[np.int32], index: int, size: int) -> np.ndarray:
    forward = rank[index, :size + 1]
    backward = rank[forward, :size + 1]
    return forward[np.where(backward == index)[0]]


def _camera_rank(
    distances: np.ndarray, cameras: np.ndarray, *, within: bool, width: int,
) -> NDArray[np.int32]:
    """Retain the masked ranking prefix used by the reference implementation.

    Parity with the author's unsorted ``argpartition`` is checked at the study
    defaults. For custom ``k2`` values, the selected expansion prefix follows
    this implementation's requested width and is not claimed to match the
    author's partition ordering.
    """
    rank = np.empty((len(cameras), width), dtype=np.int32)
    positions = range(min(width + 1, len(cameras)))
    for start in range(0, len(cameras), _RANK_BLOCK_SIZE):
        stop = min(start + _RANK_BLOCK_SIZE, len(cameras))
        mask = cameras[start:stop, None] == cameras[None, :]
        if within:
            np.logical_not(mask, out=mask)
        masked = distances[start:stop] + np.float32(999.0) * mask
        # Successive kth positions preserve the reference's prefix ordering.
        rank[start:stop] = np.argpartition(masked, positions, axis=1)[:, :width]
    return rank


def camera_aware_distances(
    query_gallery: np.ndarray,
    query_query: np.ndarray,
    gallery_gallery: np.ndarray,
    cameras: np.ndarray,
    settings: RerankingSettings,
) -> NDArray[np.float32]:
    """Return CA-Jaccard query-gallery distances for independently selected components.

    Camera IDs follow query rows then gallery rows. The reference squares and
    column-normalizes input distances before encoding. Camera pools must contain
    enough images for each active neighborhood; scoring exclusions apply later.
    Dense float32 encodings require quadratic memory in the combined image count.

    Raises:
        ValueError: Matrix shapes, values, camera labels, or pool sizes are invalid.
    """
    if settings.method is not RerankingMethod.CA_JACCARD or settings.camera_aware is None:
        raise ValueError("Camera-aware distances require the ca_jaccard method.")
    if query_gallery.ndim != 2 or not all(query_gallery.shape):
        raise ValueError("Re-ranking requires nonempty query and gallery matrices.")
    query_count, gallery_count = query_gallery.shape
    count = query_count + gallery_count
    if query_query.shape != (query_count, query_count) or gallery_gallery.shape != (gallery_count, gallery_count):
        raise ValueError("Re-ranking distance matrix shapes disagree.")
    if cameras.ndim != 1 or len(cameras) != count:
        raise ValueError("Camera labels must align with query and gallery rows.")
    camera = settings.camera_aware
    camera.validate_cameras(cameras.tolist())
    settings.validate_population(count)
    for matrix in (query_gallery, query_query, gallery_gallery):
        if not np.issubdtype(matrix.dtype, np.floating) or not np.isfinite(matrix).all():
            raise ValueError("Re-ranking distances must be finite floating-point values.")

    original = np.block([[query_query, query_gallery], [query_gallery.T, gallery_gallery]])
    with np.errstate(over='raise', invalid='raise', divide='raise'):
        try:
            original = np.square(original).astype(np.float32)
            original /= np.max(original, axis=0)
        except FloatingPointError as error:
            raise ValueError("Re-ranking normalization is undefined or nonfinite.") from error
    original = original.T
    global_rank = None
    if camera.neighbors is NeighborMode.GLOBAL or camera.expansion is NeighborMode.GLOBAL:
        width = max(settings.k1 + 1 if camera.neighbors is NeighborMode.GLOBAL else 0,
                    settings.k2 if camera.expansion is NeighborMode.GLOBAL else 0)
        global_rank = _global_rank(original, width)
    intra_rank = inter_rank = None
    if camera.neighbors is NeighborMode.CAMERA_AWARE or camera.expansion is NeighborMode.CAMERA_AWARE:
        intra_width = max(camera.k1_intra + 1 if camera.neighbors is NeighborMode.CAMERA_AWARE else 0,
                          camera.k2_intra if camera.expansion is NeighborMode.CAMERA_AWARE else 0)
        inter_width = max(camera.k1_inter + 1 if camera.neighbors is NeighborMode.CAMERA_AWARE else 0,
                          camera.k2_inter if camera.expansion is NeighborMode.CAMERA_AWARE else 0)
        intra_rank = _camera_rank(original, cameras, within=True, width=intra_width)
        inter_rank = _camera_rank(original, cameras, within=False, width=inter_width)

    encoding = np.zeros((count, count), dtype=np.float32)
    for index in range(count):
        match camera.neighbors:
            case NeighborMode.CAMERA_AWARE:
                assert intra_rank is not None and inter_rank is not None
                neighbors = np.union1d(_reciprocal(intra_rank, index, camera.k1_intra),
                                       _reciprocal(inter_rank, index, camera.k1_inter))
            case NeighborMode.GLOBAL:
                assert global_rank is not None
                reciprocal = _reciprocal(global_rank, index, settings.k1)
                expanded = [reciprocal]
                for candidate in reciprocal:
                    half = _reciprocal(global_rank, candidate, int(np.around(settings.k1 / 2.0)))
                    if len(np.intersect1d(half, reciprocal)) > 2 / 3 * len(half):
                        expanded.append(half)
                neighbors = np.unique(np.concatenate(expanded))
        weight = np.exp(-original[index, neighbors])
        encoding[index, neighbors] = weight / np.sum(weight)
    input_rows = original[:query_count].copy()
    del original

    # Even one ranked neighbor need not be self when distances tie.
    nonempty_encoding = np.any(encoding, axis=1)
    expanded_encoding = np.empty_like(encoding)
    unit_mass_expansion = np.empty(count, dtype=bool)
    for index in range(count):
        match camera.expansion:
            case NeighborMode.CAMERA_AWARE:
                assert intra_rank is not None and inter_rank is not None
                neighbors = np.concatenate((intra_rank[index, :camera.k2_intra],
                                            inter_rank[index, :camera.k2_inter]))
            case NeighborMode.GLOBAL:
                assert global_rank is not None
                neighbors = global_rank[index, :settings.k2]
        expanded_encoding[index] = np.mean(encoding[neighbors], axis=0)
        unit_mass_expansion[index] = bool(np.all(nonempty_encoding[neighbors]))
    encoding = expanded_encoding
    del global_rank, intra_rank, inter_rank

    # Expanded encodings can have less than unit mass (or be empty) when tied
    # rankings omit self. Keep their actual mass for weighted Jaccard unions.
    row_mass = np.asarray(np.sum(encoding, axis=1, dtype=np.float32))
    inverted = [np.flatnonzero(encoding[:, index]) for index in range(count)]
    contextual = np.empty((query_count, count), dtype=np.float32)
    for index in range(query_count):
        overlap = np.zeros(count, dtype=np.float32)
        for neighbor in np.flatnonzero(encoding[index]):
            shared = inverted[neighbor]
            overlap[shared] += np.minimum(encoding[index, neighbor], encoding[shared, neighbor])
        # Preserve the reference's float32 operation for guaranteed unit-mass
        # averages. Tied neighborhoods can omit empty rows, so use true weighted
        # union for all other pairs. A zero union means no shared evidence and
        # receives maximum contextual distance.
        union = row_mass[index] + row_mass - overlap
        unit_pairs = unit_mass_expansion[index] & unit_mass_expansion
        union[unit_pairs] = 2 - overlap[unit_pairs]
        jaccard = np.zeros(count, dtype=np.float32)
        positive_union = union > 0
        jaccard[positive_union] = overlap[positive_union] / union[positive_union]
        contextual[index] = 1 - jaccard
    contextual *= 1 - settings.lambda_value
    contextual += input_rows * settings.lambda_value
    result = contextual[:, query_count:]
    if not np.isfinite(result).all():
        raise ValueError("CA-Jaccard produced nonfinite distances.")
    return result
