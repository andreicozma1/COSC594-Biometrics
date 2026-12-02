"""Paired identity resampling, query weighting, and saved-result contracts."""

from dataclasses import replace
import json

import numpy as np
import pytest
from scipy.stats import bootstrap

from reid_baseline.analysis import (
    BootstrapSettings, IntervalStatus, RetrievalMetric, analyze_pairs,
)
from reid_baseline.evaluation import QueryResult
from reid_baseline.cli import main


def fixture_scores():
    reference = [
        QueryResult(f'{i}.jpg', pid, 1 + i % 2, ap, rank)
        for i, (pid, ap, rank) in enumerate([
            (1,.2,4),(1,.4,2),(1,.6,1),(2,1.,1),
            (3,.8,1),(3,.5,3),(4,.1,10),(4,.3,6),
        ])
    ]
    candidate = [replace(q, ap=ap, first_match_rank=rank) for q,ap,rank in zip(
        reference,[.4,.6,.8,.8,.7,.6,.2,.3],[2,1,1,2,1,2,8,6],strict=True)]
    return reference,candidate


def metric(result, name):
    return next(item for item in result.metrics if item.metric is name)


def test_query_weighting_and_paired_changes():
    reference = [QueryResult(str(i),pid,1,ap,1) for i,(pid,ap) in enumerate(
        [(1,.2),(1,.4),(1,.6),(2,1.)])]
    candidate = [replace(q,ap=ap) for q,ap in zip(reference,[.4,.6,.8,.8],strict=True)]
    result = analyze_pairs(reference,candidate,BootstrapSettings(resamples=499))
    ap = metric(result,RetrievalMetric.MAP)
    assert ap.reference.estimate == pytest.approx(.55)
    assert ap.candidate.estimate == pytest.approx(.65)
    assert ap.difference.estimate == pytest.approx(.10)
    assert result.identities == 2
    assert result.ap_changes.improved == 3 and result.ap_changes.regressed == 1
    assert result.ap_changes.positive_contribution == pytest.approx(.15)
    assert result.ap_changes.negative_contribution == pytest.approx(-.05)


def test_duplicate_observations_within_identities_do_not_narrow_interval():
    reference,candidate = fixture_scores()
    settings = BootstrapSettings(resamples=999,seed=17)
    first = metric(analyze_pairs(reference,candidate,settings),RetrievalMetric.MAP)
    def repeat(rows):
        return [replace(q,filename=f'{copy}-{q.filename}') for q in rows for copy in range(8)]
    repeated = metric(analyze_pairs(repeat(reference),repeat(candidate),settings),RetrievalMetric.MAP)
    assert repeated.difference.lower == pytest.approx(first.difference.lower,abs=1e-12)
    assert repeated.difference.upper == pytest.approx(first.difference.upper,abs=1e-12)


def test_pair_reversal_and_candidate_order_preserve_paired_intervals():
    reference,candidate = fixture_scores()
    settings = BootstrapSettings(resamples=999,seed=31)
    forward = analyze_pairs(reference,candidate,settings)
    assert analyze_pairs(reference,list(reversed(candidate)),settings) == forward
    reverse = analyze_pairs(candidate,reference,settings)
    for a,b in zip(forward.metrics,reverse.metrics,strict=True):
        assert b.difference.estimate == pytest.approx(-a.difference.estimate)
        assert b.difference.lower == pytest.approx(-a.difference.upper,abs=1e-12)
        assert b.difference.upper == pytest.approx(-a.difference.lower,abs=1e-12)


def test_identical_runs_have_explicit_constant_zero_difference():
    reference,_ = fixture_scores()
    result = analyze_pairs(reference,reference,BootstrapSettings(resamples=199))
    for item in result.metrics:
        assert item.difference.status is IntervalStatus.CONSTANT
        assert item.difference.estimate == item.difference.lower == item.difference.upper == 0


@pytest.mark.parametrize('mutation', ['missing','pid','camera','skip','duplicate','nan','rank_bool'])
def test_incompatible_or_invalid_inputs_are_rejected(mutation):
    reference,candidate = fixture_scores()
    match mutation:
        case 'missing': candidate.pop()
        case 'pid': candidate[0] = replace(candidate[0],pid=99)
        case 'camera': candidate[0] = replace(candidate[0],camera=99)
        case 'skip': candidate[0] = replace(candidate[0],ap=None,first_match_rank=None)
        case 'duplicate': candidate[-1] = candidate[0]
        case 'nan': candidate[0] = replace(candidate[0],ap=float('nan'))
        case 'rank_bool': candidate[0] = replace(candidate[0],first_match_rank=True)
    with pytest.raises(ValueError):
        analyze_pairs(reference,candidate,BootstrapSettings(resamples=99))


def test_matching_skips_are_counted_and_excluded_without_dropping_valid_queries():
    reference,candidate = fixture_scores()
    skipped = QueryResult('skip.jpg',7,1,None,None)
    result = analyze_pairs(reference+[skipped],candidate+[skipped],BootstrapSettings(resamples=99))
    assert result.total_queries == 9 and result.valid_queries == 8 and result.skipped_queries == 1
    assert result.queries[-1].ap_delta is None


def test_cli_writes_new_files_and_preserves_inputs(tmp_path,capsys):
    from dataclasses import asdict
    from reid_baseline.evaluation import _aggregate_metrics
    reference,candidate = fixture_scores()
    roots = [tmp_path/'reference',tmp_path/'candidate']
    for directory,rows in zip(roots,(reference,candidate),strict=True):
        directory.mkdir()
        (directory/'per-query.json').write_text(json.dumps([asdict(q) for q in rows]))
        (directory/'metrics.json').write_text(json.dumps(asdict(_aggregate_metrics(rows))))
    before = {p:p.read_bytes() for directory in roots for p in directory.iterdir()}
    output = tmp_path/'analysis'
    args = ['compare-evaluations','--reference',str(roots[0]),'--candidate',str(roots[1]),
            '--output',str(output),'--resamples','199','--seed','42']
    assert main(args) == 0
    saved = json.loads((output/'analysis.json').read_text())
    assert saved['analysis']['identities'] == 4
    assert saved['analysis']['settings']['resamples'] == 199
    assert (output/'query-changes.json').exists()
    assert all(p.read_bytes() == value for p,value in before.items())
    assert 'mAP' in capsys.readouterr().out and '95%' in saved['scope']
    assert main(args) == 2


def test_saved_metric_disagreement_rejected_before_output_creation(tmp_path):
    rows = [QueryResult('a',1,1,.5,1),QueryResult('b',2,1,.5,1)]
    from dataclasses import asdict
    directory = tmp_path/'input';directory.mkdir()
    (directory/'per-query.json').write_text(json.dumps([asdict(q) for q in rows]))
    (directory/'metrics.json').write_text(json.dumps({'mAP':.9,'rank1':1.,'rank5':1.,'rank10':1.,
         'total_queries':2,'valid_queries':2,'skipped_queries':0}))
    output = tmp_path/'invalid-output'
    assert main(['compare-evaluations','--reference',str(directory),'--candidate',str(directory),
                 '--output',str(output),'--resamples','99']) == 2
    assert not output.exists()


def test_vectorized_bca_matches_brute_force_whole_identity_resampling():
    reference, candidate = fixture_scores()
    identities = sorted({q.pid for q in reference})
    clusters = [[i for i,q in enumerate(reference) if q.pid == pid] for pid in identities]
    delta = np.array([b.ap-a.ap for a,b in zip(reference,candidate,strict=True)])

    def brute_force(sample):
        selected = [i for group in sample for i in clusters[int(group)]]
        return delta[selected].mean()

    expected = bootstrap((np.arange(len(identities)),),brute_force,vectorized=False,
                         n_resamples=999,method='BCa',rng=np.random.default_rng(23))
    actual = metric(analyze_pairs(reference,candidate,BootstrapSettings(resamples=999,seed=23)),
                    RetrievalMetric.MAP).difference
    assert actual.lower == pytest.approx(expected.confidence_interval.low,abs=1e-12)
    assert actual.upper == pytest.approx(expected.confidence_interval.high,abs=1e-12)


@pytest.mark.parametrize('values',[{'resamples':1},{'seed':-1},{'seed':True},
                                 {'confidence_level':0},{'confidence_level':1},
                                 {'confidence_level':float('nan')}])
def test_invalid_bootstrap_settings_are_rejected(values):
    with pytest.raises(ValueError):
        BootstrapSettings(**values)


def test_one_evaluated_identity_cannot_produce_an_interval():
    rows = [QueryResult('a',1,1,.5,1),QueryResult('b',1,2,.7,2)]
    with pytest.raises(ValueError,match='at least two evaluated identities'):
        analyze_pairs(rows,rows)


def test_compare_evaluations_parser_and_help_follow_bootstrap_defaults(monkeypatch, capsys):
    from reid_baseline import cli

    defaults = BootstrapSettings(resamples=321, confidence_level=.9, seed=7)
    monkeypatch.setattr(cli, "BootstrapSettings", lambda: defaults)
    parser = cli._parser()
    args = parser.parse_args(["compare-evaluations", "--reference", "ref", "--candidate", "candidate",
                              "--output", "out"])
    assert (args.resamples, args.confidence_level, args.seed) == (321, .9, 7)
    with pytest.raises(SystemExit) as stopped:
        parser.parse_args(["compare-evaluations", "--help"])
    assert stopped.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    for value in ("321", "0.9", "7"):
        assert f"(default: {value})" in help_text
    assert "95%" in help_text
    assert "default: None" not in help_text


def test_compare_evaluations_dispatch_preserves_defaults_and_explicit_overrides(monkeypatch):
    from reid_baseline import cli

    observed = []
    monkeypatch.setattr(cli, "save_paired_analysis", lambda a, b, output, settings: observed.append(settings))
    args = ["compare-evaluations", "--reference", "ref", "--candidate", "candidate", "--output", "out"]
    assert cli.main(args) == 0
    assert observed[-1] == BootstrapSettings()
    assert cli.main(args + ["--resamples", "123", "--confidence-level", ".9", "--seed", "0"]) == 0
    assert observed[-1] == BootstrapSettings(resamples=123, confidence_level=.9, seed=0)
