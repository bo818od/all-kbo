"""전신 구단·통산·수상·단어 검색·어려운 빙고의 실제 데이터 경계를 검증합니다."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.career import career_data,CareerData,data_hash
from kbo.services import tokenize_query,search_players,stat_answer,QueryError
from kbo.teams import franchise,ancestors,standings,CURRENT_TEAMS
from kbo.grid import load_cache,generate_grid,GridGame,player_matches
from kbo.config import Settings
from sync_kbo_history import write_csv
from collect_enrichment import expanded_rows
from bs4 import BeautifulSoup

@pytest.fixture(scope='module')
def repo():return PlayerRepository()
@pytest.fixture(scope='module')
def cache(repo):return load_cache(repo,Settings().cache_path)

@pytest.mark.parametrize('old,now',[('OB','두산'),('빙그레','한화'),('MBC','LG'),('SK','SSG'),('해태','KIA'),('우리','키움'),('넥센','키움')])
def test_lineages(old,now):assert franchise(old)==now and old in ancestors(now)

def test_separate_foundations_are_not_merged():
    assert franchise('현대')!='키움' and franchise('쌍방울')!='SSG'

def test_standings_are_verified_rank_order():
    rows=standings();assert len(rows)==10 and {r['team'] for r in rows}==set(CURRENT_TEAMS)
    assert [int(r['rank']) for r in rows]==list(range(1,11))
    assert rows[0]['team']=='KT' and rows[0]['W']=='90'

def test_tokenization_preserves_team_and_metric_words():
    assert tokenize_query('LG 통산 홈런200개이상')==['LG','통산','홈런','200','개','이상']
    assert tokenize_query('SSG 골든글러브 3회 이상 유격수')==['SSG','골든글러브','3','회','이상','유격수']

@pytest.mark.parametrize('question',['LG 통산 홈런 200개 이상','골든글러브 3회 이상 유격수','통산 도루 300개 이상','SSG MVP 수상자','OB 타자 홈런 20개 이상','타자 OBP 0.4 이상'])
def test_real_extended_search_returns_supported_conditions(repo,question):
    result=search_players(repo,question);assert result
    if '통산' in question:assert all(r['season']=='통산' for r in result)
    if '수상자' in question:assert len(result)==len({r['player_id'] for r in result})
    if question=='LG 통산 홈런 200개 이상':
        assert all(r['position_group']=='Hitter' for r in search_players(repo,'홈런 20개 이상'))
        wins=search_players(repo,'통산 100승 이상')
        assert wins and all(r['position_group']=='Pitcher' for r in wins)

def test_unknown_word_is_not_ignored(repo):
    with pytest.raises(QueryError,match='연봉'):search_players(repo,'LG 통산 홈런 200개 이상 연봉 10억 이하')

def test_awards_are_bound_to_correct_player_and_have_revision(repo):
    data=career_data(repo)
    assert any(a['award']=='MVP' and a['season']=='2024' and 'oldid=' in a['source_url'] for a in data.awards['KBO-52605'])
    assert sum(len(a) for a in data.awards.values())>=500
    assert all(a['player_id'] in repo.players for awards in data.awards.values() for a in awards)

def test_career_count_and_no_average_of_averages(tmp_path,repo):
    base=dict(repo.players['KBO-52605'][0],HBP='',SF='')
    rows=[dict(base,player_id='T',season='2024',H='1',AB='2',PA='2',AVG='0.500',HR='0'),
          dict(base,player_id='T',season='2025',H='1',AB='10',PA='10',AVG='0.100',HR='0')]
    p=tmp_path/'small.csv';write_csv(p,rows,list(base));data=CareerData(PlayerRepository(p));record=data.record('T')
    assert record['H']=='2' and record['AB']=='12' and record['AVG']=='0.167'
    assert record.get('OBP') is None and record.get('OPS') is None

def test_ambiguous_multiple_teams_same_season_do_not_double_count(tmp_path,repo):
    base=repo.players['KBO-52605'][0]
    rows=[dict(base,player_id='T',season='2025',team='LG',HR='20'),dict(base,player_id='T',season='2025',team='두산',HR='20')]
    p=tmp_path/'overlap.csv';write_csv(p,rows,list(base));record=CareerData(PlayerRepository(p)).record('T')
    assert record['HR']=='' and record['lower_bounds']['HR']==20

def test_missing_stolen_bases_never_become_zero_and_external_reference_kept(repo):
    data=career_data(repo);record=next(row for row in data.totals.values() if row['position_group']=='Hitter' and row.get('SB')=='' and row['missing'].get('SB',0)>0 and not row.get('external_metrics'))
    assert record['SB']=='' and record['missing']['SB']>0
    retired=data.record('KBO-93607')
    assert retired['SB']=='510' and retired['external_metrics']['SB']['source_url'].startswith('https://ko.wikipedia')

def test_career_and_award_stats_use_data_without_model(repo):
    answer,sources=stat_answer(repo,'KBO-52605','통산 홈런은?')
    assert '통산' in answer and 'HR:' in answer and sources[0]['source_type']=='선수 통산 집계'
    answer,sources=stat_answer(repo,'KBO-52605','MVP 수상 기록')
    assert '2024 MVP' in answer and '[근거 1]' in answer

@pytest.mark.parametrize('seed',[1,10,20261022])
def test_hard_bingo_has_candidate_floor_and_mixed_current_clubs(repo,cache,seed):
    grid=generate_grid(cache,'어려움',seed,'통산·수상');game=GridGame(grid)
    conditions=grid['rows']+grid['columns']
    assert all(set(c['value'])<=set(CURRENT_TEAMS) if c['kind']=='franchise_all' else c['value'] in CURRENT_TEAMS for c in conditions if c['kind'].startswith('franchise'))
    assert sum(c['kind'].startswith('franchise') for c in conditions)>=2
    assert any(c['kind']=='career_stat' for c in conditions)
    assert any(c['kind'] in ('award','allstar','trait','birth_decade') for c in conditions)
    assert len({c['family'] for c in conditions})==6
    assert all(5<=len(pids) for pids in grid['candidates'].values())
    assert len(set(grid['solution'].values()))==9
    for cell,pid in grid['solution'].items():
        i,j=map(int,cell.split(','));assert game.submit(repo,i,j,pid)[0]
    assert len(game.answers)==9

def test_rowspan_is_expanded_before_binding_awards():
    s=BeautifulSoup('<table><tr><td>1988</td><td rowspan="2">선동열</td></tr><tr><td>1989</td></tr></table>','html.parser')
    rows=expanded_rows(s.table);assert rows[1][1].text=='선동열'


def test_pitching_career_uses_outs_for_weighted_era_and_whip(tmp_path,repo):
    base=next(r for r in repo.rows if r['position_group']=='Pitcher')
    rows=[dict(base,player_id='T',season='2024',IP='1.1',ER='1',H='1',BB='1'),dict(base,player_id='T',season='2025',IP='2.2',ER='0',H='0',BB='2')]
    p=tmp_path/'pitch.csv';write_csv(p,rows,list(base));record=CareerData(PlayerRepository(p)).record('T')
    assert record['IP']=='4.0' and record['ERA']=='2.25' and record['WHIP']=='1.000'


def test_supplements_only_fill_empty_fields_with_source(tmp_path,repo,monkeypatch):
    import kbo.config
    monkeypatch.setattr(kbo.config,'ROOT',tmp_path)
    (tmp_path/'data').mkdir()
    base=dict(repo.players['KBO-52605'][0],player_id='T',SB='',HR='45')
    p=tmp_path/'players.csv';write_csv(p,[base],list(base))
    supplements=[{'player_id':'T','season':base['season'],'position_group':base['position_group'],'metric':'SB','value':'11','source_url':'https://ko.wikipedia.org/w/index.php?oldid=1'},
                 {'player_id':'T','season':base['season'],'position_group':base['position_group'],'metric':'HR','value':'999','source_url':'https://example.org/incorrect'}]
    write_csv(tmp_path/'data/season_supplements.csv',supplements,list(supplements[0]))
    row=PlayerRepository(p).rows[0]
    assert row['SB']=='11' and row['HR']=='45' and row['supplement_source_url'].startswith('https://ko.wikipedia')


def test_unimplemented_career_cutoff_is_not_silently_ignored(repo):
    with pytest.raises(QueryError,match='전체 확보 시즌'):search_players(repo,'2024년 통산 홈런 100개 이상')
    answer,_=stat_answer(repo,'KBO-52605','2024년까지 통산 홈런은?')
    assert '나누어' in answer
