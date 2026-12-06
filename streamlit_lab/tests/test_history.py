"""공식 원문 경계, 선수 ID 병합, 구단 정렬 및 삼진 초기화를 검증합니다."""
from pathlib import Path
import csv,json
import pytest
from kbo.data import PlayerRepository
from kbo.catalog import season_records,find_players,team_order,CURRENT_TEAMS,ProfileRepository
from kbo.grid import matches
from kbo.baseball import PitchCounter
from sync_kbo_history import innings,numeric,write_csv
from import_kbo import SOURCE,official_url,parse_page,import_page
from validate_data import validate

ROOT=Path(__file__).resolve().parents[1]

def test_production_contains_large_traceable_history():
    repo=PlayerRepository()
    assert len(repo.players)>=300 and len(repo.rows)>=10000
    assert {r['source_site'] for r in repo.rows}=={SOURCE,'KBO 공개 미러'}
    assert all(official_url(r['source_url']) for r in repo.rows)
    assert all(p.startswith('KBO-') for p in repo.players)
    assert validate()['ok']
    assert repo.players['KBO-52605'][-1]['HR']=='45'
    assert len(season_records(repo,'KBO-52605'))==5
    active=find_players(repo,active_only=True)
    assert len(active)>=300 and {r['team'] for r in active}==set(CURRENT_TEAMS)
    ranks={t:i for i,t in enumerate(team_order(repo))}
    assert [ranks[r['team']] for r in active]==sorted(ranks[r['team']] for r in active)
    assert active[0]['team']=='KT'


def official_page():return next((ROOT/'data/official_pages').glob('*.html'))
URL='https://www.koreabaseball.com/Record/Player/HitterDetail/Basic.aspx?playerId=52605'

def test_official_html_keeps_season_totals_separate_from_recent_games(tmp_path):
    rows,photo=parse_page(official_page().read_bytes(),URL)
    assert len(rows)==1 and rows[0]['G']=='135' and rows[0]['HR']=='45'
    assert rows[0]['AVG']=='0.308' and rows[0]['OPS']=='1.060'
    assert photo['photo_url'].endswith('/2026/52605.jpg')
    a=import_page(official_page(),URL,tmp_path)
    b=import_page(official_page(),URL,tmp_path)
    assert a['total_rows']==b['total_rows']==1
    assert PlayerRepository(tmp_path/'players.csv').players['KBO-52605'][0]['HR']=='45'


def test_untrusted_url_and_postseason_rejected():
    with pytest.raises(ValueError):parse_page(official_page().read_bytes(),'https://example.com/?playerId=52605')
    with pytest.raises(ValueError,match='정규시즌'):
        parse_page(official_page().read_bytes().replace(b'<h6>2026',b'<select id="ddlSeries"><option selected value="3">Postseason</option></select><h6>2026'),URL.replace('Basic.aspx','Total.aspx'))


def test_one_player_can_keep_multiple_teams_and_seasons(tmp_path):
    row=PlayerRepository().players['KBO-52605'][0]
    rows=[dict(row,season='2025',team='LG'),dict(row,season='2026',team='KIA'),dict(row,season='2025',team='KIA')]
    path=tmp_path/'multi.csv';write_csv(path,rows,list(row))
    repo=PlayerRepository(path)
    assert len(repo.players)==1 and len(find_players(repo))==1
    assert [r['season'] for r in season_records(repo,'KBO-52605')]==['2026','2025','2025']
    assert {r['team'] for r in repo.players['KBO-52605']}=={'KIA','LG'}


def test_current_ten_teams_first_then_defunct_by_latest_year(tmp_path):
    base=PlayerRepository().rows[0]
    cases=[('old1','현대','2007'),('old2','SK','2020'),('now1','키움','2026'),('now2','KIA','2026'),('old3','해태','2001')]
    rows=[dict(base,player_id='KBO-'+pid,name=pid,team=team,season=year) for pid,team,year in cases]
    path=tmp_path/'teams.csv';write_csv(path,rows,list(base));repo=PlayerRepository(path)
    assert team_order(repo)[:10]==list(CURRENT_TEAMS)
    assert team_order(repo)[10:]==['현대']
    assert [r['team'] for r in find_players(repo)]==['KIA','KIA','SSG','키움','현대']
    assert {r['team'] for r in find_players(repo,active_only=True)}=={'KIA','키움'}


def test_real_official_photo_is_local_and_has_attribution():
    profile=ProfileRepository().photo('KBO-52605')
    assert official_url(profile['photo_source_url'])
    data=(ROOT/profile['local_photo']).read_bytes()
    assert data.startswith(b'\xff\xd8')


def test_three_strikes_reset_and_ball_does_not_increase_count():
    count=PitchCounter()
    assert count.catch('STRIKE')=='STRIKE' and count.strikes==1
    assert count.catch('BALL')=='BALL' and count.strikes==1
    assert count.catch('STRIKE')=='STRIKE' and count.strikes==2
    assert count.catch('STRIKE')=='StrikeOut' and count.strikes==0 and count.strikeouts==1
    assert count.catch('STRIKE')=='STRIKE' and count.strikes==1


def test_pitch_random_probability_boundary(monkeypatch):
    # 난수 구간 0~0.699...는 STRIKE, 0.7~0.999...는 BALL입니다.
    from kbo import baseball
    for value,expected in [(0,'STRIKE'),(.699999,'STRIKE'),(.7,'BALL'),(.999999,'BALL')]:
        monkeypatch.setattr(baseball.random,'random',lambda:value)
        assert PitchCounter().catch()==expected


def test_baseball_fraction_normalization_and_pitcher_hr_boundary():
    assert innings('224 2/3')=='224.2'
    assert innings('1/3')=='0.1'
    assert numeric('-', 'ERA')==''
    assert not matches({'position_group':'Pitcher','HR':'30'},{'kind':'stat','metric':'HR','op':'ge','value':20})


@pytest.mark.parametrize('difficulty',['쉬움','보통','어려움'])
@pytest.mark.parametrize('style',['팀 × 기록','팀·포지션 × 기록'])
def test_production_grid_all_modes_complete_nine(difficulty,style):
    from kbo.grid import build_cache,generate_grid,GridGame
    repo=PlayerRepository();grid=generate_grid(build_cache(repo),difficulty,seed=20261022,style=style)
    assert len(set(grid['solution'].values()))==9
    game=GridGame(grid)
    for cell,pid in grid['solution'].items():
        i,j=map(int,cell.split(','))
        assert game.submit(repo,i,j,pid)[0]
    assert game.finished and len(game.answers)==9


def test_importing_official_page_does_not_delete_other_players(tmp_path):
    from shutil import copyfile
    copyfile(ROOT/'data/players.csv',tmp_path/'players.csv')
    count=len(PlayerRepository().players)
    result=import_page(official_page(),URL,tmp_path)
    assert result['unique_players']==count
    assert len(PlayerRepository(tmp_path/'players.csv').players['KBO-52605'])==5
