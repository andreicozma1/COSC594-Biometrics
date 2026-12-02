"""Filename and split rules, including suffixes observed in the local download."""

import pytest

from reid_baseline.data import load_market1501, parse_filename


@pytest.mark.parametrize("name,expected", [
    ("0001_c1s1_001051_00.jpg", (1, 1)),
    ("-1_c6s3_000001_01.jpg", (-1, 6)),
    ("0000_c2s1_000001_00.jpg", (0, 2)),
    ("1488_c1s6_023021_00.jpg.jpg", (1488, 1)),
])
def test_parse_filename(name, expected):
    assert parse_filename(name) == expected


@pytest.mark.parametrize("name", ["person.jpg", "0001_c7s1_001051_00.jpg", "x0001_c1s1_001051_00.jpg", "0001_c1s1_001051_00.jpg.extra"])
def test_malformed_filename(name):
    with pytest.raises(ValueError, match="Malformed"):
        parse_filename(name)


def test_sorted_splits_drop_junk_keep_distractors(dataset_root):
    dataset = load_market1501(dataset_root)
    assert dataset.raw_query_count == 3
    assert dataset.raw_gallery_count == 12
    assert len(dataset.gallery) == 11
    assert 0 in {item.pid for item in dataset.gallery}
    assert -1 not in {item.pid for item in dataset.gallery}
    assert [item.filename for item in dataset.gallery] == sorted(item.filename for item in dataset.gallery)
    assert not dataset.has_standard_counts


def test_missing_split(tmp_path):
    with pytest.raises(FileNotFoundError, match="query"):
        load_market1501(tmp_path)


def test_malformed_image_is_not_silently_skipped(dataset_root):
    (dataset_root / "query" / "bad.jpg").touch()
    with pytest.raises(ValueError, match="bad.jpg"):
        load_market1501(dataset_root)
