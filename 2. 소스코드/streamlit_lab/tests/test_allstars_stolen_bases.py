"""올스타 원문·동명이인·중복 연도와 황성빈 도루 누락의 재발을 막습니다."""
import hashlib,json
from pathlib import Path
import pytest
from kbo.config import ROOT,Settings
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.grid import load_cache,generate_grid,player_matches,GridGame,pair_key
from kbo.allstar import years
from kbo.services import search_players,stat_answer
from kbo.query_router import query_router
from collect_allstars import extract,strict_bind


@pytest.fixture(scope='module')
def repo():return PlayerRepository()


def test_allstar_sources_bind_to_exact_season_and_team(repo):
    manifest=json.loads((ROOT/'data/allstars_manifest.json').read_text(encoding='utf-8'))
    expected=set();unmatched=0
    for source in manifest['sources']:
        raw=(ROOT/'data/allstar_sources'/(source['sha256']+'.json')).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==source['sha256']
        for season,name,team,position,event in extract(json.loads(raw)['parse']):
            pid=strict_bind(repo,name,team,season,position)
            if pid:expected.add((pid,season,event))
    data=career_data(repo)
    actual=[(pid,r['season'],r['event']) for pid,rows in data.allstars.items() for r in rows]
    assert len(actual)==len(set(actual))==manifest['rows']
    assert set(actual)==expected
    assert not any(year in ('2020','2021','2026') for _,year,_ in actual)


def test_allstar_search_and_mvp_are_distinct_with_correct_year_filter(repo):
    data=career_data(repo)
    for query,event,minimum,season in [('올스타 선정 선수','all',1,None),('올스타 3회 이상','all',3,None),
                                      ('2024 올스타 선수','all',1,2024),('올스타전 MVP 수상자','mvp',1,None)]:
        result=search_players(repo,query)
        expected={pid for pid in repo.players if len(years(data,pid,event,season))>=minimum}
        assert {r['player_id'] for r in result}==expected
        assert len(result)==len(expected)
        assert all(r['allstar_count']>=minimum for r in result)
        assert query_router(query)=='STAT'
    assert all(r['season']=='2024' for r in search_players(repo,'2024 올스타 선수'))
    mvp_ids={r['player_id'] for r in search_players(repo,'올스타전 MVP 수상자')}
    regular_ids={r['player_id'] for r in search_players(repo,'MVP 수상자')}
    assert mvp_ids!=regular_ids
    pid='KBO-79365'  # 박동원: 2025 올스타전 MVP
    assert 2025 in {int(y) for y in years(data,pid,'mvp')}
    answer,sources=stat_answer(repo,pid,'2025 올스타전 MVP 기록')
    assert '2025 올스타전 MVP' in answer and sources


def test_allstar_bingo_conditions_are_real_and_keep_all_limits(repo):
    cache=load_cache(repo,Settings().cache_path);data=career_data(repo);seen=False
    assert any(c['kind']=='allstar' for c in cache['conditions'])
    assert not any(c['kind'] in ('birth_year','franchise_all','position') for c in cache['conditions'])
    for seed in range(50):
        grid=generate_grid(cache,'어려움',seed)
        for condition in grid['rows']+grid['columns']:
            if condition['kind']=='allstar':
                seen=True
                assert any(player_matches(repo,pid,condition,data) for pid in repo.players)
        assert all(5<=len(ids) for ids in grid['candidates'].values())
    assert seen


def test_hwang_verified_stolen_base_lower_bound_qualifies_for_at_least_condition(repo):
    pid='KBO-50500';data=career_data(repo);cache=load_cache(repo,Settings().cache_path)
    season_sb={int(r['season']):r.get('SB') for r in repo.players[pid]}
    assert {year:season_sb[year] for year in range(2022,2026)}=={2022:'10',2023:'9',2024:'51',2025:'25'}
    assert season_sb[2026]==''
    assert data.record(pid)['SB']=='' and data.record(pid)['lower_bounds']['SB']==95
    rows={c['id']:c for c in cache['conditions']}
    team=rows['team:롯데'];steals=rows['career:SB:50']
    assert player_matches(repo,pid,team,data) and player_matches(repo,pid,steals,data)
    assert pid in cache['cells'][pair_key(team['id'],steals['id'])]
    assert not player_matches(repo,pid,rows['career:SB:100'],data)
    game=GridGame({'rows':[team],'columns':[steals],'candidates':{'0,0':cache['cells'][pair_key(team['id'],steals['id'])]},'difficulty':'어려움','data_sha256':cache['data_sha256'],'csv_sha256':cache['csv_sha256']})
    assert game.submit(repo,0,0,pid)[0]


def test_sb_audit_identifies_summary_conflict_and_no_known_value_overwrite(repo):
    report=json.loads((ROOT/'data/stolen_bases_audit.json').read_text(encoding='utf-8'))
    assert report['ok'] and not report['known_value_conflicts']
    assert any(r['player_id']=='KBO-67304' and r.get('season_sum')==211 and r.get('summary')=='181' for r in report['source_issues'])
    assert career_data(repo).record('KBO-67304')['SB']=='211'
    hwang=next(r for r in report['verification_rows'] if r['player_id']=='KBO-50500' and r['season']=='2022')
    assert hwang['verification']=='season_G_H_and_verified_career_G_H_AB_SB'
