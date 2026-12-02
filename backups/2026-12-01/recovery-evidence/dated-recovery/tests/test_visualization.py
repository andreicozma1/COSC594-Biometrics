"""Verify ranking semantics, readable labels, and PNG output independently of font files."""


import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.text import Text
from PIL import Image

from reid_baseline.data import ImageRecord, load_market1501
from reid_baseline.visualization import (
    MATCH_COLOR,
    OTHER_COLOR,
    QUERY_COLOR,
    save_match_grid,
)


@pytest.fixture
def rendered(monkeypatch):
    """Inspect Matplotlib artists immediately before export, without screenshots."""
    captures = []
    savefig = Figure.savefig

    def capture(figure, *args, **kwargs):
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        captures.append({
            'texts': [(text.get_text(), text.get_color(), text.get_fontweight(),
                       text.get_window_extent(renderer).bounds)
                      for text in figure.findobj(Text) if text.get_visible() and text.get_text()],
            'tiles': [dict(rank=ax.get_title(loc='left'), identity=ax.get_title(loc='right'),
                           title_color=ax._left_title.get_color(),
                           filename=ax.texts[0].get_text(), alignment=ax.texts[0].get_ha(),
                           filename_size=ax.texts[0].get_fontsize(), score=ax.get_xlabel(),
                           frame=ax.spines['left'].get_edgecolor(),
                           line_width=ax.spines['left'].get_linewidth(),
                           row=ax.get_subplotspec().rowspan.start,
                           column=ax.get_subplotspec().colspan.start)
                      for ax in figure.axes if ax.images],
            'width':figure.bbox.width, 'height':figure.bbox.height,
        })
        return savefig(figure, *args, **kwargs)

    monkeypatch.setattr(Figure, 'savefig', capture)
    return captures


def images(root, records):
    for record in records:
        Image.new('RGB', (64, 128), 'orange').save(root / record.path)


def test_query_without_matches_still_renders(dataset_root, tmp_path, rendered):
    query = load_market1501(dataset_root).queries[0]
    output = tmp_path / 'empty.png'
    assert save_match_grid(dataset_root, query, [], [], output, 'No matches', gallery=[]) == 0
    with Image.open(output) as image:
        assert image.width >= 720 and image.height > 0
    assert [tile['rank'] for tile in rendered[0]['tiles']] == ['Query']


def test_missing_image_does_not_create_png(tmp_path):
    output = tmp_path / 'missing.png'
    with pytest.raises(ValueError, match='missing.jpg'):
        save_match_grid(tmp_path, ImageRecord('missing.jpg', 1, 1), [], [], output, 'test', gallery=[])
    assert not output.exists()


def test_every_match_needs_a_score(tmp_path):
    query = ImageRecord('missing.jpg', 1, 1)
    with pytest.raises(ValueError, match='score'):
        save_match_grid(tmp_path, query, [query], [], tmp_path / 'grid.png', 'test', gallery=[])


def test_grouping_and_summary_use_filtered_gallery(tmp_path, rendered):
    query = ImageRecord('0001_c1s1_000001_00.jpg', 1, 1)
    matches = [ImageRecord('0001_c3s1_000002_00.jpg', 1, 3),
               ImageRecord('0002_c2s1_000003_00.jpg', 2, 2),
               ImageRecord('0001_c3s1_000004_00.jpg', 1, 3)]
    excluded = [ImageRecord('0001_c1s1_000005_00.jpg', 1, 1),
                ImageRecord('-1_c4s1_000006_00.jpg', -1, 4)]
    images(tmp_path, [query, *matches])
    save_match_grid(tmp_path, query, matches, [1., 2., 3.], tmp_path / 'grid.png',
                    'Retrieval', gallery=[*matches, *excluded])
    text = '\n'.join(item[0] for item in rendered[0]['texts'])
    assert 'Query: ID1 / C1 | Gallery: 3 images | Same ID: 2' in text
    assert 'AP: 83.3% | Matches shown: 2/2 (100.0%)' in text
    assert '·' not in text and 'top 5' not in text and 'Eligible' not in text
    tiles = [tile for tile in rendered[0]['tiles'] if tile['rank'] != 'Query']
    assert [tile['rank'] for tile in tiles] == ['#2', '#1', '#3']
    assert tiles[0]['row'] < tiles[1]['row'] == tiles[2]['row']
    assert all(tile['alignment'] == 'center' for tile in tiles)
    assert all(tile['filename_size'] < 8 and tile['line_width'] >= 3 for tile in tiles)


@pytest.mark.parametrize('same_camera', [False, True])
def test_camera_rows_preserve_global_ranks_and_identity_colors(tmp_path, rendered, same_camera):
    query = ImageRecord('0001_c2s1_000000_00.jpg', 1, 2)
    cameras = [1] * 7 + ([2] * 7 if same_camera else []) + [3] * 2
    matches = [ImageRecord(f'{1 if i == 0 else 2:04}_c{camera}s1_{i+1:06}_00.jpg',
                           1 if i == 0 else 2, camera) for i, camera in enumerate(cameras)]
    images(tmp_path, [query, *matches])
    count = save_match_grid(tmp_path, query, matches, list(range(len(matches))),
                            tmp_path / 'grid.png', 'Retrieval', gallery=matches)
    tiles = rendered[0]['tiles']
    query_tile = next(tile for tile in tiles if tile['rank'] == 'Query')
    gallery = [tile for tile in tiles if tile['rank'] != 'Query']
    expected = list(range(1, 6)) + (list(range(8, 13)) if same_camera else []) + [len(matches)-1, len(matches)]
    assert [int(tile['rank'][1:]) for tile in gallery] == expected
    assert count == len(expected)
    assert query_tile['column'] == 1 and query_tile['row'] == 1
    assert sum(tile['row'] == query_tile['row'] for tile in gallery) == (5 if same_camera else 0)
    assert query_tile['title_color'] == QUERY_COLOR
    assert gallery[0]['title_color'] == MATCH_COLOR
    assert all(tile['title_color'] == OTHER_COLOR for tile in gallery[1:])
    labels = [item for item in rendered[0]['texts'] if item[0] in ['C1', 'C2', 'C3']]
    assert [item[0] for item in labels] == ['C1', 'C2', 'C3']
    assert all(item[2] == 'bold' for item in labels)


@pytest.mark.parametrize('higher,scores', [(False, [1.,2.,3.]), (True, [3.,2.,1.]), (False,[2.,2.,2.])])
def test_border_scale_direction_and_ties(dataset_root, tmp_path, rendered, higher, scores):
    data = load_market1501(dataset_root)
    save_match_grid(dataset_root, data.queries[0], data.gallery[:3], scores,
                    tmp_path / 'scale.png', 'Scale', gallery=data.gallery[:3], higher_is_better=higher)
    frames = [tile['frame'] for tile in rendered[0]['tiles'] if tile['rank'] != 'Query']
    if len(set(scores)) == 1:
        assert frames[0] == frames[1] == frames[2]
    else:
        assert np.allclose(frames[0][:3], np.array([239,248,33])/255, atol=1/255)
        assert np.allclose(frames[-1][:3], np.array([12,7,134])/255, atol=1/255)


def test_truncated_ranking_rejected(dataset_root, tmp_path):
    data = load_market1501(dataset_root)
    with pytest.raises(ValueError, match='complete eligible gallery ranking'):
        save_match_grid(dataset_root, data.queries[0], data.gallery[:1], [1.],
                        tmp_path / 'grid.png', 'Test', gallery=data.gallery)


@pytest.mark.parametrize('has_positive', [True, False])
def test_ap_uses_full_ranking_not_displayed_subset(tmp_path, rendered, has_positive):
    query = ImageRecord('0001_c1s1_000000_00.jpg', 1, 1)
    matches = [ImageRecord(f'{1 if i == 5 and has_positive else 2:04}_c2s1_{i+1:06}_00.jpg',
                           1 if i == 5 and has_positive else 2, 2) for i in range(6)]
    images(tmp_path, [query, *matches])
    assert save_match_grid(tmp_path, query, matches, list(range(6)), tmp_path / 'grid.png',
                           'Retrieval', gallery=matches) == 5
    header = next(item[0] for item in rendered[0]['texts'] if 'AP:' in item[0])
    assert ('AP: 16.7% | Matches shown: 0/1 (0.0%)' if has_positive else 'AP: N/A | Matches shown: N/A') in header


def test_six_camera_text_fits_inside_figure(tmp_path, rendered):
    query = ImageRecord('1035_c2s2_131252_00.jpg.jpg', 1035, 2)
    matches = [ImageRecord(f'{i+1:04}_c{camera}s1_{i:06}_00.jpg.jpg', i+1, camera)
               for camera in range(1,7) for i in range(6)]
    images(tmp_path, [query, *matches])
    output = tmp_path / 'grid.png'
    save_match_grid(tmp_path, query, matches, list(range(len(matches))), output,
                    'Market-1501 | OSNet-x1.0 | trained on MSMT17 combineall', gallery=matches)
    capture = rendered[0]
    for text, _, _, (x,y,width,height) in capture['texts']:
        assert -1 <= x and x+width <= capture['width']+1, text
        assert -1 <= y and y+height <= capture['height']+1, text
    with Image.open(output) as image:
        assert np.std(np.asarray(image)) > 10
