"""Define command inputs and the settings saved with extracted embeddings.

Extraction and evaluation share a batch-size default. Preprocessing settings
describe the image transform used before the vectors are saved.
"""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from numbers import Integral
from pathlib import Path
from typing import Any, Self, assert_never

DEFAULT_BATCH_SIZE = 64
OSNET_EMBEDDING_DIM = 512
BOT_EMBEDDING_DIM = 2048
EMBEDDING_DTYPE = "float32"


class FeatureLayer(StrEnum):
    """Identify the network output saved before optional distance normalization."""

    EMBEDDING = "embedding"
    BNNECK = "bnneck"


class ModelArchitecture(StrEnum):
    """Name the inference architecture matching a checkpoint's parameters.

    OSNet names use Torchreid's registry. BoT uses the original ResNet-50
    last-stride-1 architecture and returns features after BNNeck.
    """

    OSNET_X1_0 = "osnet_x1_0"
    OSNET_IBN_X1_0 = "osnet_ibn_x1_0"
    OSNET_AIN_X1_0 = "osnet_ain_x1_0"
    BOT_RESNET50 = "bot_resnet50"

    @property
    def embedding_dimensions(self) -> int:
        """Return the output width required by this inference architecture."""
        match self:
            case ModelArchitecture.BOT_RESNET50:
                return BOT_EMBEDDING_DIM
            case (
                ModelArchitecture.OSNET_X1_0
                | ModelArchitecture.OSNET_IBN_X1_0
                | ModelArchitecture.OSNET_AIN_X1_0
            ):
                return OSNET_EMBEDDING_DIM
        assert_never(self)

    @property
    def feature_layer(self) -> FeatureLayer:
        """Identify the embedding output used by this architecture."""
        match self:
            case ModelArchitecture.BOT_RESNET50:
                return FeatureLayer.BNNECK
            case (
                ModelArchitecture.OSNET_X1_0
                | ModelArchitecture.OSNET_IBN_X1_0
                | ModelArchitecture.OSNET_AIN_X1_0
            ):
                return FeatureLayer.EMBEDDING
        assert_never(self)


class DistanceMetric(StrEnum):
    """Select how query and gallery embeddings are compared.

    Both measures treat smaller values as better matches. Cosine distance
    normalizes vectors during evaluation; it does not change saved embeddings.
    """

    SQUARED_EUCLIDEAN = "squared_euclidean"
    COSINE = "cosine"


DEFAULT_ARCHITECTURE = ModelArchitecture.OSNET_X1_0
DEFAULT_DISTANCE = DistanceMetric.SQUARED_EUCLIDEAN


class RerankingMethod(StrEnum):
    """Select direct retrieval, ordinary k-reciprocal, or camera-aware re-ranking."""

    NONE = "none"
    K_RECIPROCAL = "k_reciprocal"
    CA_JACCARD = "ca_jaccard"


class NeighborMode(StrEnum):
    """Choose a global ranking or separate within-camera and cross-camera rankings."""

    GLOBAL = "global"
    CAMERA_AWARE = "camera_aware"


@dataclass(frozen=True)
class CameraAwareSettings:
    """Select CA-Jaccard components and their camera-specific neighborhood sizes.

    Chen et al. (CVPR 2024, Secs. 4.2 and 4.6) used the same defaults for
    unsupervised clustering and retrieval re-ranking.

    - Reciprocal cutoffs are k1_intra=5 and k1_inter=20 neighbors.
    - Local query expansion uses k2_intra=2 and k2_inter=4 neighbors.

    The larger cross-camera cutoff gives more candidate slots to other
    cameras. The paper selected these values using mAP sweeps on Market-1501
    and MSMT17. The best split for top-five camera coverage remains open.

    This implementation's reciprocal helper reads k+1 entries. A cross-camera
    list excludes self, so k1_inter=20 examines 21 candidates. Either component
    can use the global ranking for a controlled ablation.
    """

    neighbors: NeighborMode = NeighborMode.CAMERA_AWARE
    expansion: NeighborMode = NeighborMode.CAMERA_AWARE
    k1_intra: int = 5
    k1_inter: int = 20
    k2_intra: int = 2
    k2_inter: int = 4

    def __post_init__(self) -> None:
        object.__setattr__(self, "neighbors", NeighborMode(self.neighbors))
        object.__setattr__(self, "expansion", NeighborMode(self.expansion))
        for name in ("k1_intra", "k1_inter", "k2_intra", "k2_inter"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer.")

    def validate_cameras(self, cameras: Sequence[int]) -> None:
        """Reject invalid camera IDs or pools too small for the active components."""
        if not cameras or any(
            isinstance(camera, bool) or not isinstance(camera, Integral) or camera < 0
            for camera in cameras
        ):
            raise ValueError("Camera labels must be nonnegative integers.")
        intra_required = inter_required = 0
        if self.neighbors is NeighborMode.CAMERA_AWARE:
            # The reference takes k+1 entries from both camera ranking lists.
            intra_required, inter_required = self.k1_intra + 1, self.k1_inter + 1
        if self.expansion is NeighborMode.CAMERA_AWARE:
            intra_required = max(intra_required, self.k2_intra)
            inter_required = max(inter_required, self.k2_inter)
        for camera, count in Counter(cameras).items():
            if count < intra_required or len(cameras) - count < inter_required:
                raise ValueError(
                    f"Camera {camera} has {count} intra-camera and {len(cameras) - count} "
                    f"inter-camera images; requires {intra_required} and {inter_required}."
                )

    @property
    def label(self) -> str:
        """Name the selected components in result tables and CMC legends."""
        match self.neighbors, self.expansion:
            case NeighborMode.CAMERA_AWARE, NeighborMode.CAMERA_AWARE:
                return "CA-Jaccard"
            case NeighborMode.CAMERA_AWARE, NeighborMode.GLOBAL:
                return "camera-aware neighborhoods"
            case NeighborMode.GLOBAL, NeighborMode.CAMERA_AWARE:
                return "camera-aware expansion"
            case NeighborMode.GLOBAL, NeighborMode.GLOBAL:
                return "global neighborhoods and expansion"
        raise AssertionError("Unrecognized camera-aware component combination.")


@dataclass(frozen=True)
class RerankingSettings:
    """Configure reciprocal neighborhoods, local expansion, and distance fusion.

    lambda_value weights the reference's normalized input distance; the
    remaining weight applies to Jaccard distance. For ordinary k-reciprocal,
    k2=1 disables expansion; CA-Jaccard follows its selected ranking even at one.
    """

    method: RerankingMethod = RerankingMethod.NONE
    k1: int = 20
    k2: int = 6
    lambda_value: float = 0.3
    camera_aware: CameraAwareSettings | None = None

    def __post_init__(self) -> None:
        """Reject invalid methods, neighborhood sizes, and fusion weights."""
        object.__setattr__(self, "method", RerankingMethod(self.method))
        match self.method:
            case RerankingMethod.NONE | RerankingMethod.K_RECIPROCAL:
                if self.camera_aware is not None:
                    raise ValueError("Camera-aware settings require the ca_jaccard method.")
            case RerankingMethod.CA_JACCARD:
                camera = self.camera_aware
                if camera is None:
                    camera = CameraAwareSettings()
                elif isinstance(camera, Mapping):
                    camera = CameraAwareSettings(**dict(camera))
                if not isinstance(camera, CameraAwareSettings):
                    raise ValueError("camera_aware must contain CA-Jaccard component settings.")
                object.__setattr__(self, "camera_aware", camera)
        if type(self.k1) is not int or self.k1 < 1:
            raise ValueError("k1 must be a positive integer.")
        if type(self.k2) is not int or self.k2 < 1:
            raise ValueError("k2 must be a positive integer.")
        if (
            isinstance(self.lambda_value, bool)
            or not isinstance(self.lambda_value, (int, float))
            or not math.isfinite(self.lambda_value)
            or not 0 <= self.lambda_value <= 1
        ):
            raise ValueError("lambda_value must be finite and between 0 and 1.")

    def validate_population(self, count: int) -> None:
        """Check neighborhood sizes before allocating the global distance matrices."""
        camera = self.camera_aware
        check_k1 = camera is None or camera.neighbors is NeighborMode.GLOBAL
        check_k2 = camera is None or camera.expansion is NeighborMode.GLOBAL
        if (check_k1 and self.k1 >= count) or (check_k2 and self.k2 > count):
            raise ValueError(f"Re-ranking requires k1 < {count} and k2 <= {count} images.")

    def to_mapping(self) -> dict[str, object]:
        """Serialize active method settings while preserving existing result formats."""
        values: dict[str, object] = {
            "method": self.method, "k1": self.k1, "k2": self.k2,
            "lambda_value": self.lambda_value,
        }
        if self.camera_aware is not None:
            values["camera_aware"] = asdict(self.camera_aware)
        return values

    @property
    def label(self) -> str:
        """Identify the ranking method and selected camera-aware components."""
        match self.method:
            case RerankingMethod.NONE:
                return "direct retrieval"
            case RerankingMethod.K_RECIPROCAL:
                return "k-reciprocal"
            case RerankingMethod.CA_JACCARD:
                assert self.camera_aware is not None
                return self.camera_aware.label
        assert_never(self.method)


class DeviceName(StrEnum):
    """Select where inference runs.

    Values:
        AUTO: Use an available accelerator, otherwise CPU.
        CUDA: Require CUDA; fail if it is unavailable.
        MPS: Require Apple's Metal backend; fail if it is unavailable.
        CPU: Run on the CPU even when an accelerator is available.
    """

    AUTO = "auto"
    CUDA = "cuda"
    MPS = "mps"
    CPU = "cpu"


@dataclass(frozen=True)
class ExtractionOptions:
    """Collect the inputs for a single extraction.

    Attributes:
        dataset_root: Folder containing query/ and bounding_box_test/.
        checkpoint: Local weights; no download is performed.
        output: New directory for the arrays and metadata.
        architecture: Model definition used to interpret the checkpoint.
        device: Requested backend, resolved when extraction starts.
        batch_size: Maximum images per inference batch; the CLI requires at least 1.
    """

    dataset_root: Path
    checkpoint: Path
    output: Path
    architecture: ModelArchitecture = DEFAULT_ARCHITECTURE
    device: DeviceName = DeviceName.AUTO
    batch_size: int = DEFAULT_BATCH_SIZE


@dataclass(frozen=True)
class EmbeddingEvaluationOptions:
    """Choose an existing extraction to evaluate.

    Attributes:
        extraction: Directory containing embeddings, image records, and settings.
        output: New directory for aggregate and per-query JSON results.
        batch_size: Maximum direct-distance query rows per block; re-ranking uses global matrices.
        distance: Measure used to rank gallery embeddings for each query.
        reranking: Optional contextual method applied before gallery filtering.
    """

    extraction: Path
    output: Path
    batch_size: int = DEFAULT_BATCH_SIZE
    distance: DistanceMetric = DEFAULT_DISTANCE
    reranking: RerankingSettings = RerankingSettings()


@dataclass(frozen=True)
class CheckpointSpec:
    """Describe one checkpoint included in a benchmark.

    Attributes:
        path: Local checkpoint file.
        architecture: Model definition used to load its parameters.
        distance: Measure used to rank its saved embeddings.
    """

    path: Path
    architecture: ModelArchitecture = DEFAULT_ARCHITECTURE
    distance: DistanceMetric = DEFAULT_DISTANCE


@dataclass(frozen=True)
class BenchmarkOptions:
    """Collect inputs shared by a multi-checkpoint benchmark.

    Attributes:
        dataset_root: Market-1501 directory used for every checkpoint.
        checkpoints: Models evaluated in command-line order.
        output: New directory containing one subdirectory per checkpoint.
        device: Inference backend shared by all checkpoints.
        batch_size: Maximum images or queries processed in one batch.
    """

    dataset_root: Path
    checkpoints: tuple[CheckpointSpec, ...]
    output: Path
    device: DeviceName = DeviceName.AUTO
    batch_size: int = DEFAULT_BATCH_SIZE


@dataclass(frozen=True)
class PreprocessingSettings:
    """Describe the reference resize and channel normalization.

    Attributes:
        height: Image height after resizing, in pixels.
        width: Image width after resizing, in pixels.
        color: Channel order expected by the transform.
        mean: ImageNet RGB means subtracted from pixels scaled to [0, 1].
        std: ImageNet RGB standard deviations used to scale the centered values.
        interpolation: Resize method recorded in the saved settings.
    """

    mean: tuple[float, float, float] = (0.485, 0.456, 0.406)
    std: tuple[float, float, float] = (0.229, 0.224, 0.225)
    color: str = "RGB"
    height: int = 256
    width: int = 128
    interpolation: str = "bilinear"


PREPROCESSING = PreprocessingSettings()


@dataclass(frozen=True)
class ExtractionSettings:
    """Record how a pair of embedding arrays was produced.

    Attributes:
        checkpoint: Resolved path to the weight file.
        checkpoint_sha256: SHA-256 hash of that file.
        device: Backend used for inference.
        batch_size: Maximum images processed in one batch.
        extraction_seconds: Elapsed time through input loading and extraction;
            excludes writing the output files.
        preprocessing: Resize and normalization settings shared with the transform.
        model: Architecture used to load the checkpoint.
        dtype: Numeric type of the saved vectors.
        embedding_dimensions: Number of values in each vector.
        feature_normalization: Whether vectors were normalized after extraction.
        feature_layer: Network output saved before distance calculation.
    """

    checkpoint: str
    checkpoint_sha256: str
    device: str
    batch_size: int
    extraction_seconds: float
    preprocessing: PreprocessingSettings = PREPROCESSING
    model: ModelArchitecture = DEFAULT_ARCHITECTURE
    dtype: str = EMBEDDING_DTYPE
    embedding_dimensions: int = DEFAULT_ARCHITECTURE.embedding_dimensions
    feature_normalization: bool = False
    feature_layer: FeatureLayer = DEFAULT_ARCHITECTURE.feature_layer

    def validate_format(self) -> None:
        """Require raw float32 vectors from the selected architecture's output.

        Raises:
            ValueError: The width, dtype, normalization, or feature layer disagrees
                with the supported extraction format.
        """
        model = ModelArchitecture(self.model)
        if (
            self.dtype != EMBEDDING_DTYPE
            or type(self.embedding_dimensions) is not int
            or self.embedding_dimensions != model.embedding_dimensions
            or self.feature_normalization is not False
            or FeatureLayer(self.feature_layer) is not model.feature_layer
        ):
            raise ValueError(
                f"Expected raw float32 {model} features from {model.feature_layer} "
                f"with {model.embedding_dimensions} dimensions."
            )

    @classmethod
    def from_mapping(cls, values: Mapping[str, object]) -> Self:
        """Convert decoded JSON into typed extraction settings.

        The JSON boundary is handled here so consumers can use named attributes
        instead of repeatedly looking up string keys. Missing, extra, or malformed
        preprocessing fields raise ``TypeError``.
        """
        settings: dict[str, Any] = dict(values)
        preprocessing = settings.pop("preprocessing")
        if not isinstance(preprocessing, Mapping):
            raise TypeError("preprocessing must be a JSON object")

        settings["preprocessing"] = PreprocessingSettings(**dict(preprocessing))
        settings["model"] = ModelArchitecture(settings["model"])
        if "feature_layer" in settings:
            settings["feature_layer"] = FeatureLayer(settings["feature_layer"])
        return cls(**settings)
