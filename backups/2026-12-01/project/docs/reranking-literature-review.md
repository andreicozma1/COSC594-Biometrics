# Re-ranking methods for person retrieval

Re-ranking refines an initial retrieval ranking using relationships among
images. Methods can aggregate neighboring embeddings, compare neighborhood
overlap, or propagate similarity through a graph. This review covers selected
foundational papers and subsequent extensions published between 2007 and 2025.

## Contents

1. [Scope and terminology](#1-scope-and-terminology)
2. [Papers and mechanisms](#2-papers-and-mechanisms)
3. [Comparison conditions](#3-comparison-conditions)
4. [Experimental settings and interpretation](#4-experimental-settings-and-interpretation)
5. [Implementation and resource considerations](#5-implementation-and-resource-considerations)

## 1. Scope and terminology

In person re-identification, a query image is compared with a gallery of person
images. Direct ranking orders gallery images using their feature distance from
the query. Contextual re-ranking also considers relationships among other
samples in the collection.

The term **training-free** describes a postprocessor that does not require
additional parameter training. Its inputs can still come from a pretrained
feature extractor. Some methods estimate query representations or construct
graphs from the collection being searched.

The literature contains several related mechanisms:

| Family | Operation | Representation affected |
| --- | --- | --- |
| Query expansion | Aggregate initially retrieved neighbors | Query features; some variants also update gallery features |
| Reciprocal-neighbor encoding | Compare mutually supported neighborhoods | Contextual distance |
| Expanded-neighborhood comparison | Aggregate distances across neighboring samples | Pairwise distance |
| Diffusion | Propagate affinities through a graph | Similarity scores |
| Graph propagation | Aggregate weighted messages between neighboring nodes | Node representations |
| Camera-aware context | Use camera relationships during neighborhood construction or expansion | Neighborhoods and contextual distance |

These families overlap. For example, a reciprocal-neighbor method can include
local expansion, and a graph method can express feature aggregation through
message propagation.

## 2. Papers and mechanisms

### 2.1. Automatic and average query expansion

**Paper:** Chum, Philbin, Sivic, Isard, and Zisserman,
[*Total Recall: Automatic Query Expansion with a Generative Feature Model for
Object Retrieval*](https://robots.ox.ac.uk/~vgg/publications/2007/Chum07b/),
ICCV 2007.

Query expansion uses initial retrieval results to construct an expanded query.
The original paper combines geometric verification with a generative feature
model estimated from verified returns. Its geometric verification relies on
information beyond a single global image embedding.

**Average query expansion (AQE)** is a simpler descriptor-based operation that
averages neighboring representations. **Alpha query expansion**, or alpha-QE,
weights neighbors by similarity. Radenovic, Tolias, and Chum describe alpha-QE
and its reduction to AQE when the exponent is zero in
[*Fine-tuning CNN Image Retrieval with No Human Annotation*](https://arxiv.org/abs/1711.02512).
That expansion operation is distinct from the paper's CNN training procedure.

- **Strength:** aggregation can operate directly on existing embeddings.
- **Limitation:** incorrect neighbors can move the expanded query toward another identity.
- **Inputs:** query features, initial neighbors, and their representations.
- **Note:** mean-vector AQE differs from the complete geometrically verified method in the 2007 paper.

Query-only expansion and expansion of both query and gallery representations
produce different experimental conditions.

### 2.2. Graph diffusion

**Paper:** Donoser and Bischof,
[*Diffusion Processes for Retrieval Revisited*](https://openaccess.thecvf.com/content_cvpr_2013/html/Donoser_Diffusion_Processes_for_2013_CVPR_paper.html),
CVPR 2013.

Diffusion represents samples as nodes connected by affinity weights. It
propagates similarity through the graph, allowing intermediate samples to
influence retrieval. This captures relationships beyond independent
query-to-image comparisons.

- **Strength:** multi-step propagation incorporates indirect relationships between samples.
- **Limitation:** graph construction and propagation introduce computational and memory costs.
- **Inputs:** pairwise affinities or a neighborhood graph.
- **Note:** affinity functions, sparsification, propagation rules, and stopping criteria define different diffusion procedures.

Sparse graphs restrict the connections through which information propagates.
Changing sparsity therefore changes both computation and available context.

### 2.3. k-reciprocal encoding

**Paper:** Zhong, Zheng, Cao, and Li,
[*Re-Ranking Person Re-Identification with k-Reciprocal Encoding*](https://openaccess.thecvf.com/content_cvpr_2017/html/Zhong_Re-Ranking_Person_Re-Identification_CVPR_2017_paper.html),
CVPR 2017. The [authors' implementation](https://github.com/zhunzhong07/person-re-ranking)
includes feature-based and distance-based versions.

Two samples are reciprocal neighbors when each appears in the other's
nearest-neighbor list. The method expands reciprocal neighborhoods, encodes
their membership and weights, and compares the encodings using Jaccard
distance. Its final score combines contextual and original feature distances.

The method also includes **local query expansion (LQE)**, which averages
neighborhood encodings. This differs from standalone AQE applied directly to
image embeddings.

- **Strength:** mutual-neighbor evidence adds context without additional identity-label training.
- **Limitation:** neighborhood errors can affect encodings and the resulting contextual distance.
- **Inputs:** query–gallery, query–query, and gallery–gallery relationships.
- **Note:** neighborhood sizes, LQE, and distance fusion are separate algorithm components.

The reference implementation forms contextual neighborhoods from the combined
query and gallery population. Its
[distance-based version](https://github.com/zhunzhong07/person-re-ranking/blob/master/python-version/re_ranking_ranklist.py)
squares supplied distances before subsequent processing.

### 2.4. Expanded Cross Neighborhood

**Paper:** M. Saquib Sarfraz, Schumann, Eberle, and Stiefelhagen,
[*A Pose-Sensitive Embedding for Person Re-Identification with Expanded Cross
Neighborhood Re-Ranking*](https://openaccess.thecvf.com/content_cvpr_2018/html/Sarfraz_A_Pose-Sensitive_Embedding_CVPR_2018_paper.html),
CVPR 2018. The [authors' ECN code](https://github.com/pse-ecn/expanded-cross-neighborhood)
provides the re-ranking procedure.

**Expanded Cross Neighborhood (ECN)** compares expanded neighborhoods containing
immediate neighbors and their neighbors. It can aggregate original distances
or use rank-list relationships. The re-ranking procedure is automatic and
unsupervised.

- **Strength:** contextual comparison can use already-computed distances.
- **Limitation:** neighborhood size, expansion, and distance definitions affect the resulting ranking.
- **Inputs:** query/gallery distances and neighborhood rankings.
- **Note:** the paper also introduces a separately trained pose-sensitive embedding.

Evaluating ECN on another fixed representation measures its postprocessing
behavior separately from that pose-sensitive embedding.

### 2.5. Re-ranking as graph propagation

**Paper:** Xuanmeng Zhang, Jiang, Zheng, Tan, Ding, and Yang,
[*Understanding Image Retrieval Re-Ranking: A Graph Neural Network Perspective*](https://arxiv.org/abs/2012.07620),
2020 arXiv preprint. The [authors' repository](https://github.com/Xuanmeng-Zhang/gnn-re-ranking)
links implementations.

The method constructs a nearest-neighbor graph over query and gallery features.
Weighted message propagation updates node representations, after which
similarities between the refined representations determine the ranking. The
described postprocessing procedure does not introduce a learned training stage.

- **Strength:** graph operations express contextual refinement in a parallelizable form.
- **Limitation:** acceleration depends on the implementation, execution platform, and graph operations.
- **Inputs:** query and gallery features and neighborhood settings.
- **Note:** the term graph neural network does not itself imply additional parameter training.

The paper's GPU timing results describe its hardware and measurement setup.
They do not establish runtime on another platform or implementation.

### 2.6. Camera-aware Jaccard distance

**Paper:** Yiyu Chen, Zheyi Fan, Zhaoru Chen, and Yixuan Zhu,
[*CA-Jaccard: Camera-aware Jaccard Distance for Person Re-identification*](https://openaccess.thecvf.com/content/CVPR2024/html/Chen_CA-Jaccard_Camera-aware_Jaccard_Distance_for_Person_Re-identification_CVPR_2024_paper.html),
CVPR 2024. The [authors' implementation](https://github.com/chenyiyuu/CA-Jaccard)
contains a re-ranking evaluation path and a separate clustering/training workflow.

CA-Jaccard incorporates camera information into reciprocal-neighbor re-ranking.
Its two main components are:

- **Camera-aware reciprocal neighborhoods:** construct intra-camera and inter-camera neighbor lists.
- **Camera-aware local query expansion:** weight neighborhood evidence using camera relationships.

The paper identifies same-camera dominance as a source of unreliable
neighborhood evidence. Its camera-conditioned construction changes which
neighbors contribute and how their evidence is weighted.

- **Strength:** camera relationships explicitly influence contextual comparison.
- **Limitation:** the procedure requires camera IDs and camera-conditioned neighborhood settings.
- **Inputs:** feature relationships, neighborhood settings, and camera IDs.
- **Note:** re-ranking and clustering/training are separate uses of the proposed distance.

### 2.7. Chebyshev-guided graph re-ranking

**Paper:** Jinxi Yang, He Li, Bo Du, and Mang Ye,
[*Cheb-GR: Rethinking K-nearest Neighbor Search in Re-ranking for Person
Re-identification*](https://openaccess.thecvf.com/content/CVPR2025/papers/Yang_Cheb-GR_Rethinking_K-nearest_Neighbor_Search_in_Re-ranking_for_Person_Re-identification_CVPR_2025_paper.pdf),
CVPR 2025. The paper links a
[code repository](https://github.com/Jinxi-Yang-WHU/Fast-GCR).

Cheb-GR uses adaptive neighbor selection guided by Chebyshev's theorem,
followed by graph-convolution refinement. The paper examines reducing the cost
of conventional nearest-neighbor selection while retaining retrieval accuracy.

- **Strength:** the method explicitly addresses neighbor-selection overhead.
- **Limitation:** published efficiency results depend on the evaluated implementation and hardware.
- **Inputs:** image features, pairwise relationships, and graph-refinement settings.
- **Note:** adaptive neighbor selection changes graph construction as well as subsequent feature refinement.

### 2.8. Cluster-Aware Similarity diffusion

**CAS means Cluster-Aware Similarity diffusion**, from Luo, Yao, and Xu’s **ICML 2024** paper, [*Cluster-Aware Similarity Diffusion for Instance Retrieval*](https://arxiv.org/abs/2406.02343).

It is a **re-ranking method** applied after extracting image embeddings:

1. Build neighborhoods of visually similar images.
2. Propagate similarity within local clusters.
3. Smooth neighboring similarity estimates and reorder retrieval results.

The motivation is that direct feature distances miss relationships between images. Ordinary diffusion can also spread incorrect similarities through misleading neighbors; CAS restricts propagation using local cluster structure.

Its two main components are:

- **Bidirectional Similarity Diffusion:** encourages consistent, symmetric similarity relationships.
- **Neighbor-guided Similarity Smoothing:** makes nearby similarity estimates more consistent.

## 3. Comparison conditions

Different conditions expose different parts of a retrieval pipeline. The table
summarizes the mechanisms measured by each comparison.

| Condition | Effect measured |
| --- | --- |
| Direct distance ranking | Retrieval from the original feature distance |
| Standalone AQE | Aggregation of initially retrieved image embeddings |
| k-reciprocal with LQE | Reciprocal encoding, local expansion, and distance fusion |
| k-reciprocal without LQE | Reciprocal encoding and fusion without local expansion |
| ECN | Expanded-neighborhood distance comparison |
| CA-Jaccard component variants | Camera-aware neighborhood selection and expansion |
| Graph propagation variants | Graph construction and representation refinement |

A comparison with fixed embeddings holds the feature extractor constant.
Matching normalization and starting distance separates those choices from the
effect of the postprocessor. Component ablations change a defined part of a
method while retaining the remaining settings.

## 4. Experimental settings and interpretation

### 4.1. Neighborhood population and metadata

Gallery-only graphs and joint query/gallery graphs use different contextual
information. In a joint graph, one query can influence another query's
neighborhood or representation. This differs from processing each query
independently against a fixed gallery.

Camera-aware methods use camera IDs as observable inputs. Person identity
labels serve a different role in benchmark scoring and identity-based protocol
exclusions. Parameter selection using reported test outcomes changes the
interpretation of those outcomes.

### 4.2. Component distinctions

Standalone AQE aggregates image embeddings. LQE in k-reciprocal re-ranking
aggregates neighborhood encodings. Comparing either operation with its disabled
condition measures a different component effect.

CA-Jaccard separates camera-aware reciprocal selection from camera-aware local
expansion. Their individual and combined variants distinguish the contributions
of neighborhood construction and evidence weighting.

### 4.3. Accuracy and resource measurements

- **AP:** averages precision at the ranks occupied by relevant matches for one query.
- **mAP:** mean average precision across evaluated queries, reflecting ranks of all relevant matches.
- **Rank-k:** measures queries with a correct match among the first k results.
- **CMC:** cumulative matching characteristic; Rank-k plotted across a range of ranks.
- **Camera breakdowns:** summarize results for defined camera groups and their query counts.
- **Paired query differences:** expose improvements and regressions hidden by aggregate means.
- **Runtime and peak memory:** describe computational costs under a stated execution setup.

Metric denominators depend on the protocol's eligible queries and gallery
filtering. Queries without eligible positive matches are commonly excluded from
retrieval averages and counted separately. mAP can increase while Rank-1
decreases because the two metrics summarize different parts of a ranking.

## 5. Implementation and resource considerations

### 5.1. Distance conventions

Euclidean and squared Euclidean distances have the same initial ordering, but
they contain different numeric values. For unit-normalized vectors, squared
Euclidean distance equals twice cosine distance:

```text
||x - y||² = 2(1 - x·y), when ||x|| = ||y|| = 1.
```

These ordering equivalences do not imply identical results after arbitrary
weighting, normalization, or distance fusion. Re-ranking procedures can depend
on score magnitudes as well as neighbor order.

The referenced
[k-reciprocal distance implementation](https://github.com/zhunzhong07/person-re-ranking/blob/master/python-version/re_ranking_ranklist.py)
squares incoming distances. Passing already-squared Euclidean distances into
that operation produces fourth powers. The initial order can remain unchanged
while neighborhood weights and final fused scores change.

### 5.2. Dense and sparse storage

A dense pairwise matrix over N samples contains N² entries. A float32 matrix
requires approximately 4N² bytes, before other arrays or temporary storage.
Dense re-ranking implementations can retain additional distance matrices,
neighbor encodings, and ranking indices simultaneously.

Sparse graphs store selected connections. Their memory and computation depend
on graph degree, representation, and propagation rules. Sparse graph storage
does not necessarily eliminate a dense intermediate used during neighbor search.
