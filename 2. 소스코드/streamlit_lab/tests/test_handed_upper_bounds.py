"""역할별 손 조건·조합 우선·자연어 검색 및 이하 조건의 누락 방지를 검증합니다."""
from fractions import Fraction
import pytest
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.config import Settings
from kbo.grid import load_cache,generate_grid,player_matches
from kbo.traits import condition_values
from kbo.services import search_players,tokenize_query
from kbo.query_router import query_router
from kbo.ui import condition_label

@pytest.fixture(scope='module')
def repo():return PlayerRepository()


@pytest.mark.parametrize('query,attribute,value,group',[
    ('우투좌타 선수','bats_throws','우투좌타',None),
    ('우투 좌타 타자','bats_throws','우투좌타','Hitter'),
    ('우투좌타 투수','bats_throws','우투좌타','Pitcher'),
    ('좌투 선수','throws','좌투','Pitcher'),('우타 선수','bats','우타','Hitter')])
def test_search_matches_same_handedness_rules_as_bingo(repo,query,attribute,value,group):
    data=career_data(repo)
    expected={pid for pid in repo.players if value in condition_values(repo,data,pid,attribute) and (group is None or repo.primary_group(pid)==group)}
    result=search_players(repo,query)
    assert expected and {r['player_id'] for r in result}==expected
    assert len(result)==len(expected) and all(r.get('bats_throws') for r in result)
    assert query_router(query)=='STAT'
    assert query_router(query+' 비교')=='COMPARE'
    assert tokenize_query('우투좌타')==['우투','좌타']


def test_combined_handedness_is_preferred_without_duplicate_hand_conditions(repo):
    cache=load_cache(repo,Settings().cache_path);counts={'bats_throws':0,'single':0};data=career_data(repo)
    for seed in range(100):
        grid=generate_grid(cache,'어려움',seed)
        hands=[c for c in grid['rows']+grid['columns'] if c.get('attribute') in ('throws','bats','bats_throws')]
        assert len(hands)<=1
        for c in hands:counts['bats_throws' if c['attribute']=='bats_throws' else 'single']+=1
    # 현재 포지션 등 다른 유형도 출제하므로 전체 판수의 고정 비율을 강제하지 않습니다.
    # 손 조건이 선택된 경우에는 단일 손보다 투타 조합이 더 자주 나와야 합니다.
    assert counts['bats_throws']>counts['single']
    for c in cache['conditions']:
        if c.get('attribute')=='throws':
            assert all(repo.primary_group(pid)=='Pitcher' for pid in repo.players if player_matches(repo,pid,c,data))
        if c.get('attribute')=='bats':
            assert all(repo.primary_group(pid)=='Hitter' for pid in repo.players if player_matches(repo,pid,c,data))


def test_numeric_catalog_uses_minimum_stats_and_caps_answer_counts(repo):
    cache=load_cache(repo,Settings().cache_path);data=career_data(repo)
    numeric=[c for c in cache['conditions'] if c['kind'] in ('career_stat','award','allstar')]
    assert numeric and all(c.get('op')=='ge' for c in numeric)
    assert all('이하' not in condition_label(c) for c in numeric)
    for level,maximum in [('쉬움',None),('보통',None),('어려움',None)]:
        for seed in range(40):
            grid=generate_grid(cache,level,seed)
            assert grid['maximum_candidates']==maximum
            assert grid['minimum_candidates']=={'쉬움':20,'보통':10,'어려움':5}[level]
            assert all(grid['minimum_candidates']<=len(ids) and (maximum is None or len(ids)<=maximum) for ids in grid['candidates'].values())
            assert len(set(grid['solution'].values()))==9
    sb={'kind':'career_stat','metric':'SB','op':'ge','value':50}
    assert player_matches(repo,'KBO-50500',sb,data)  # 황성빈 확인 하한95로 50이상 증명 가능
    assert not player_matches(repo,'KBO-50500',dict(sb,value=100),data)
    assert player_matches(repo,'KBO-67304',dict(sb,value=211),data)
    assert not player_matches(repo,'KBO-67304',dict(sb,value=212),data)
