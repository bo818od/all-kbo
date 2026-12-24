"""최신 프로필 대신 실제 수비 G로 판정하고, 자료 부족은 추정하지 않는지 검사합니다."""
from types import SimpleNamespace
import hashlib,json
import pytest
from kbo.config import Settings,ROOT
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.dominant_position import classify_positions,load_dominant_positions,POSITION_GROUPS
from kbo.grid import load_cache,generate_grid,player_matches


def record(pid,year,position,games):
    return dict(player_id=pid,season=str(year),position=position,games=str(games),source_url='https://www.koreabaseball.com/Record/Player/Defense/Basic.aspx')


def repo_for(*pids,start=2024,end=2025):
    return SimpleNamespace(players={pid:[{'season':str(start)},{'season':str(end)}] for pid in pids})


def test_career_raw_position_maximum_precedes_grouping_and_latest():
    repo=repo_for('A','B')
    rows=[record('A',2024,'포수',100)]
    # 세부 포지션을 먼저 비교합니다. 내야 300+200을 더해 중견수400보다 크다고 하지 않습니다.
    rows=rows[:1]+[record('A',2025,'좌익수',10),record('B',2024,'1루수',300),record('B',2025,'2루수',200),record('B',2025,'중견수',400)]
    positions,evidence,_=classify_positions(repo,rows,[2024,2025])
    assert positions=={'A':'포수','B':'외야수'}
    assert evidence['B']['leading_games']==400
    assert evidence['B']['position_games']=={'중견수':400,'1루수':300,'2루수':200}


def test_sum_seasons_and_identical_page_duplicates_once():
    repo=repo_for('A');row=record('A',2024,'포수',70)
    positions,evidence,_=classify_positions(repo,[row,dict(row),record('A',2025,'포수',50),record('A',2025,'좌익수',100)],[2024,2025])
    assert positions=={'A':'포수'} and evidence['A']['leading_games']==120


def test_same_group_tie_allowed_cross_group_tie_excluded():
    repo=repo_for('A','B')
    rows=[record('A',2024,'1루수',10),record('A',2025,'2루수',10),record('B',2024,'포수',10),record('B',2025,'좌익수',10)]
    positions,_,excluded=classify_positions(repo,rows,[2024,2025])
    assert positions=={'A':'내야수'} and '동률' in excluded['B']


@pytest.mark.parametrize('mode',['coverage','debut','negative','conflict','dh'])
def test_incomplete_or_conflicting_sources_never_use_profile_position(mode):
    repo=repo_for('A');rows=[record('A',2025,'포수',10)];years=[2024,2025];profiles={}
    if mode=='coverage':years=[2025]
    if mode=='debut':repo.players['A'][0]['debut_year']='2000'
    if mode=='negative':rows[0]['games']='-1'
    if mode=='conflict':rows.append(record('A',2025,'포수',11))
    if mode=='dh':rows[0]['position']='지명타자'
    positions,_,excluded=classify_positions(repo,rows,years,profiles)
    assert not positions and 'A' in excluded


def test_missing_and_modified_data_do_not_use_fallback(tmp_path):
    repo=repo_for('A');assert load_dominant_positions(repo,tmp_path)==({},{})
    (tmp_path/'fielding_games.csv').write_text('modified',encoding='utf-8')
    (tmp_path/'fielding_manifest.json').write_text(json.dumps({'csv_sha256':hashlib.sha256(b'original').hexdigest(),'complete_years':[2024,2025]}),encoding='utf-8')
    assert load_dominant_positions(repo,tmp_path)==({},{})


def test_catalog_has_only_plain_four_position_names_and_exact_candidates():
    repo=PlayerRepository();data=career_data(repo);cache=load_cache(repo,Settings().cache_path)
    conditions=[c for c in cache['conditions'] if c['kind']=='dominant_position']
    assert {c['label'] for c in conditions}==set(POSITION_GROUPS)
    for c in conditions:
        expected={pid for pid,p in data.dominant_positions.items() if p==c['value']}
        assert {pid for pid in repo.players if player_matches(repo,pid,c,data)}==expected
    assert not any(c['kind']=='latest_position' or c.get('attribute') in ('high_school','draft_round') for c in cache['conditions'])
    for pid,e in data.dominant_position_sources.items():
        assert max(e['position_games'].values())==e['leading_games']
        assert all(row['source_url'].startswith('https://www.koreabaseball.com/') for row in e['sources'])


@pytest.mark.parametrize('level,minimum',[('쉬움',20),('보통',10),('어려움',5)])
def test_grids_use_real_position_and_uncapped_candidate_minimum(level,minimum):
    repo=PlayerRepository();data=career_data(repo);cache=load_cache(repo,Settings().cache_path);seen=False;over_five=False
    for seed in range(50):
        grid=generate_grid(cache,level,seed)
        assert grid['minimum_candidates']==minimum and grid['maximum_candidates'] is None
        assert len(set(grid['solution'].values()))==9
        assert all(len(ids)>=minimum for ids in grid['candidates'].values())
        over_five|=any(len(ids)>5 for ids in grid['candidates'].values())
        for i,row in enumerate(grid['rows']):
            for j,col in enumerate(grid['columns']):
                for c in (row,col):
                    if c['kind']=='dominant_position':
                        seen=True
                        assert all(data.dominant_positions[pid]==c['value'] for pid in grid['candidates'][f'{i},{j}'])
    assert seen and over_five
