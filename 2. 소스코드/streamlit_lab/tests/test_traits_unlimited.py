"""새 속성의 원문과 빙고 판정, 무제한 시도·오답 감점을 함께 검증합니다."""
import csv,hashlib,json
from pathlib import Path
import pytest
from kbo.config import ROOT,Settings
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.traits import condition_values
from kbo.grid import load_cache,generate_grid,player_matches,GridGame
from collect_player_traits import first_round,school_name,handed_values,bind_draft

@pytest.fixture(scope='module')
def repo():return PlayerRepository()

def test_trait_sources_and_confirmed_ids(repo):
    manifest=json.loads((ROOT/'data/player_traits_manifest.json').read_text(encoding='utf-8'))
    for source in manifest['sources']:
        assert hashlib.sha256((ROOT/source['proof_path']).read_bytes()).hexdigest()==source['sha256']
    rows=list(csv.DictReader((ROOT/'data/player_traits.csv').open(encoding='utf-8-sig')))
    assert len(rows)==manifest['rows'] and len({(r['player_id'],r['attribute'],r['value']) for r in rows})==len(rows)
    assert all(r['player_id'] in repo.players and r['source_url'] and r['evidence'] for r in rows)
    assert manifest['counts']['draft_round']>=200 and manifest['counts']['high_school']>=1000
    assert manifest['counts']['throws']>=590 and manifest['counts']['bats']>=590
    assert first_round('2007년 2차 1라운드 1순위')
    assert not first_round('2022년 1차 지명') and not first_round('2010년 11라운드')
    assert school_name('대구고')=='대구고등학교' and school_name('서울대학교') is None
    assert school_name('샌디에이고') is None
    assert handed_values('투수(우언우타)','throws')=={'우투'}
    assert handed_values('투수(우사좌타)','throws')=={'우투'}
    assert handed_values('외야수(우투양타)','bats')=={'양타'}
    data=career_data(repo)
    assert data.traits['KBO-77637']['draft_round']=={'1'}  # 양현종: 2차 1라운드
    assert not data.traits['KBO-52605']['draft_round']  # 김도영: 1차 지명
    assert data.traits['KBO-67119']['high_school']=={'충암고등학교'}
    assert data.traits['KBO-79402']['high_school']=={'경북고등학교'}
    assert data.traits['KBO-50902']['high_school']=={'배재고등학교'}
    schools={pid:attributes['high_school'] for pid,attributes in data.traits.items()}
    assert bind_draft(repo,2006,'삼성','김상수','신일고등학교','투수',schools) is None
    assert bind_draft(repo,2016,'NC','김한별','유신고등학교','내야',schools) is None


def test_all_new_traits_appear_and_candidates_match_real_facts(repo):
    cache=load_cache(repo,Settings().cache_path);data=career_data(repo);seen=set()
    expected={'throws','bats','bats_throws'}
    assert {c['attribute'] for c in cache['conditions'] if c['kind']=='trait'}==expected
    for seed in range(120):
        grid=generate_grid(cache,'어려움',seed)
        assert grid['minimum_candidates']==5 and grid['maximum_candidates'] is None and all(5<=len(v) for v in grid['candidates'].values())
        assert len(set(grid['solution'].values()))==9
        for i,row in enumerate(grid['rows']):
            for j,col in enumerate(grid['columns']):
                for condition in (row,col):
                    if condition['kind']=='trait':
                        seen.add(condition['attribute'])
                        assert all(condition['value'] in condition_values(repo,data,pid,condition['attribute']) and player_matches(repo,pid,condition,data) for pid in grid['candidates'][f'{i},{j}'])
    assert 'bats_throws' in seen


def test_unlimited_mistakes_deduct_ten_then_allow_full_completion(repo):
    game=GridGame(generate_grid(load_cache(repo,Settings().cache_path),'어려움',42))
    assert game.guess_limit is None and game.guesses_left is None
    for count in range(1,26):
        ok,message=game.submit(repo,0,0,'not-a-player')
        assert not ok and '-10점' in message
        assert game.score==-10*count and not game.finished
    for cell,pid in game.grid['solution'].items():
        i,j=map(int,cell.split(','));assert game.submit(repo,i,j,pid)[0]
    assert game.finished and game.mistakes==25
    assert game.score==sum(game.earned.values())-250


def test_runtime_cache_preserves_git_tracked_file(repo,tmp_path,monkeypatch):
    import kbo.config
    import kbo.grid
    monkeypatch.setattr(kbo.config,'ROOT',tmp_path)
    path=tmp_path/'data/grid_cache.json';path.parent.mkdir();original=b'{"version":0}'
    path.write_bytes(original)
    loaded=load_cache(repo,path)
    runtime=path.with_name('grid_cache.runtime.json')
    assert path.read_bytes()==original and runtime.exists()
    assert loaded['version']==kbo.grid.CACHE_VERSION
    def no_rebuild(*args,**kwargs):raise AssertionError('유효한 실행용 캐시를 다시 만들면 안 됩니다.')
    monkeypatch.setattr(kbo.grid,'build_cache',no_rebuild)
    assert load_cache(repo,path)==loaded
