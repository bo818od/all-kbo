"""수집되지 않은 실데이터를 꾸미지 않고, 임시 CSV로 가져오기·상대전적을 검증합니다."""
import csv
from pathlib import Path
import pytest
from kbo.catalog import find_players,season_records,MatchupRepository,ProfileRepository
from kbo.data import PlayerRepository
from kbo.grid import GridGame,build_cache,generate_grid
from import_statiz import import_export

@pytest.fixture
def repo():
    return PlayerRepository(Path(__file__).parent/'fixtures/players_sample.csv')

def write_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def test_player_partial_name_team_and_empty_search(repo):
    assert len(find_players(repo))==101
    assert find_players(repo,'김도')[0]['name']=='김도영'
    assert all(r['team']=='LG' for r in find_players(repo,'LG'))
    assert find_players(repo,'없는 이름')==[]
    assert all(r['position']=='투수' for r in find_players(repo,group='투수'))

def test_seasons_latest_first_without_mutating_internal_rows(repo,tmp_path):
    rows=[dict(repo.rows[0]),dict(repo.rows[0],season='2024')]
    path=tmp_path/'multi.csv';write_csv(path,rows)
    records=season_records(PlayerRepository(path),rows[0]['player_id'])
    assert [r['season'] for r in records]==['2026','2024']

def test_statiz_season_import_repeats_without_duplicate_and_dry_run(repo,tmp_path):
    (tmp_path/'players.csv').write_bytes(repo.path.read_bytes())
    incoming=[dict(repo.rows[0],player_id='12345',season='2025',name='테스트선수',source_url='https://statiz.co.kr/example')]
    file=tmp_path/'export.csv';write_csv(file,incoming)
    original=(tmp_path/'players.csv').read_bytes()
    report=import_export('seasons',file,'https://statiz.co.kr/example',tmp_path,dry_run=True)
    assert report['unique_players']==102 and (tmp_path/'players.csv').read_bytes()==original
    import_export('seasons',file,'https://statiz.co.kr/example',tmp_path)
    import_export('seasons',file,'https://statiz.co.kr/example',tmp_path)
    imported=PlayerRepository(tmp_path/'players.csv')
    assert len(imported.players)==102 and 'STATIZ-12345' in imported.players
    assert len(imported.players['STATIZ-12345'])==1
    assert imported.players['STATIZ-12345'][0]['source_site']=='STATIZ'
    assert list((tmp_path/'backups').glob('*.csv'))

def test_import_rejects_missing_id_bad_source_and_negative_record(repo,tmp_path):
    (tmp_path/'players.csv').write_bytes(repo.path.read_bytes())
    file=tmp_path/'export.csv';write_csv(file,[dict(repo.rows[0],player_id='이름만')])
    with pytest.raises(ValueError):import_export('seasons',file,'https://statiz.co.kr/example',tmp_path)
    with pytest.raises(ValueError):import_export('seasons',file,'https://other.example/example',tmp_path)
    write_csv(file,[dict(repo.rows[0],player_id='12345',HR='-1')])
    with pytest.raises(ValueError):import_export('seasons',file,'https://statiz.co.kr/example',tmp_path)
    assert (tmp_path/'players.csv').read_bytes()==repo.path.read_bytes()

def test_actual_matchup_rows_rank_hitter_and_pitcher_oppositely(repo,tmp_path):
    hitter='KBO-53123'
    opponents=['KBO-54640','KBO-56531','KBO-61101','KBO-64001']
    rows=[{'batter_id':hitter,'pitcher_id':pid,'season':'2025','PA':'20','AB':'18','H':str(h),'HR':'1',
           'BB':'2','SO':'3','source_url':'https://statiz.co.kr/example','source_site':'STATIZ'} for pid,h in zip(opponents,[9,6,3,1])]
    # 투수 관점에서 상대가 2명 이상이 되도록 다른 타자의 실제 행 형태를 추가합니다.
    rows.append(dict(rows[0],batter_id='KBO-52605',H='1'))
    path=tmp_path/'matchups.csv';write_csv(path,rows)
    matchups=MatchupRepository(path)
    result=matchups.opponents(repo,hitter)
    assert result['good'][0]['player_id']==opponents[0]
    assert result['bad'][0]['player_id']==opponents[-1]
    result=matchups.opponents(repo,opponents[0])
    assert result['good'][0]['player_id']=='KBO-52605'
    assert result['bad'][0]['player_id']==hitter
    assert not matchups.opponents(repo,hitter,min_pa=30)['good']

def test_matchup_import_requires_real_player_ids_and_upserts(repo,tmp_path):
    (tmp_path/'players.csv').write_bytes(repo.path.read_bytes())
    rows=[{'batter_id':'KBO-53123','pitcher_id':'KBO-54640','season':'2025','PA':'20','AB':'18','H':'5'}]
    file=tmp_path/'match.csv';write_csv(file,rows)
    for _ in range(2):import_export('matchups',file,'https://statiz.co.kr/example',tmp_path)
    imported=MatchupRepository(tmp_path/'matchups.csv')
    assert len(imported.rows)==1
    write_csv(file,[dict(rows[0],pitcher_id='unknown')])
    with pytest.raises(ValueError):import_export('matchups',file,'https://statiz.co.kr/example',tmp_path)

def test_no_fake_matchup_or_photo_when_missing(repo,tmp_path):
    assert MatchupRepository(tmp_path/'missing.csv').opponents(repo,'KBO-53123')['good']==[]
    assert ProfileRepository(tmp_path/'missing.csv').photo('KBO-53123') is None

def test_bingo_unlimited_guesses_and_daily_seed_repeatable(repo):
    repo=PlayerRepository()
    cache=build_cache(repo)
    a=generate_grid(cache,'보통',seed=20261022)
    b=generate_grid(cache,'보통',seed=20261022)
    assert a['solution']==b['solution']
    game=GridGame(a)
    assert game.guess_limit is None and game.guesses_left is None
    for _ in range(9):assert not game.submit(repo,0,0,'unknown')[0]
    assert not game.finished and game.guesses_left is None
    for _ in range(3):assert not game.submit(repo,0,0,'unknown')[0]
    assert not game.finished and game.guesses_left is None and game.mistakes==12
    assert game.score==-120
    assert game.submit(repo,0,0,a['solution']['0,0'])[0]


def test_statiz_collector_obeys_robots_and_keeps_raw_table_links(tmp_path):
    from collect_statiz import TablesAndLinks,collect
    from types import SimpleNamespace
    html='<table><tr><th>선수</th><th>HR</th></tr><tr><td><a href="/player/123">김선수</a></td><td>12</td></tr></table>'
    parsed=TablesAndLinks();parsed.feed(html)
    assert parsed.tables[0][1][0]['links']==['/player/123']
    assert parsed.tables[0][1][1]['text']=='12'
    class Denied:
        def __init__(self):self.headers={};self.calls=[]
        def get(self,url,**kwargs):
            self.calls.append(url)
            return SimpleNamespace(status_code=200,text='User-agent: *\nDisallow: /',headers={})
    session=Denied();report=collect('https://www.statiz.co.kr/',tmp_path,max_pages=1,session=session)
    assert report['status']=='blocked' and report['pages']==0
    assert session.calls==['https://www.statiz.co.kr/robots.txt']


def test_photos_require_license_and_source(tmp_path):
    path=tmp_path/'photos.csv'
    write_csv(path,[{'player_id':'p1','photo_url':'https://example.org/photo.jpg','photo_source_url':'','photo_license':''}])
    assert ProfileRepository(path).photo('p1') is None
    write_csv(path,[{'player_id':'p1','photo_url':'https://example.org/photo.jpg','photo_source_url':'https://example.org/license','photo_license':'CC BY 4.0'}])
    assert ProfileRepository(path).photo('p1')['photo_license']=='CC BY 4.0'


def test_statiz_replace_backs_up_original_and_uses_stable_external_ids(repo,tmp_path):
    (tmp_path/'players.csv').write_bytes(repo.path.read_bytes())
    incoming=[dict(row,player_id=str(i+10000),season='2025',source_url='https://statiz.co.kr/example') for i,row in enumerate(repo.rows)]
    file=tmp_path/'real_export_shape.csv';write_csv(file,incoming)
    result=import_export('seasons',file,'https://statiz.co.kr/example',tmp_path,replace=True)
    assert result['replace'] and result['total_rows']==101
    assert all(pid.startswith('STATIZ-') for pid in PlayerRepository(tmp_path/'players.csv').players)
    backups=list((tmp_path/'backups').glob('*.csv'))
    assert any(p.read_bytes()==repo.path.read_bytes() for p in backups)


def test_photo_discovery_skips_unrelated_people_and_writes_mapping(repo,tmp_path,monkeypatch):
    import collect_photos
    class FakeWiki:
        def request(self,params):
            return {'query':{'pages':[{'title':'오스틴','extract':'KBO 야구 타자 선수입니다.'},
                                      {'title':'김도영','extract':'배우입니다.'},
                                      {'title':'박찬호','extract':'야구 투수이며 타자를 상대했다.'}]}}
    monkeypatch.setattr(collect_photos,'WikiClient',FakeWiki)
    monkeypatch.setattr(collect_photos,'PlayerRepository',lambda:repo)
    path=tmp_path/'mapping.csv'
    assert collect_photos.discover_mapping(path)==1
    assert 'KBO-53123' in path.read_text(encoding='utf-8-sig')
    assert 'KBO-52605' not in path.read_text(encoding='utf-8-sig')
