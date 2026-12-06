"""최소 후보 수·무작위 축·통산 타율·생년·승수·신인왕 보완의 경계를 검증합니다."""
import csv,json
from collections import Counter
from pathlib import Path
import pytest
from kbo.config import ROOT,Settings
from kbo.data import PlayerRepository
from kbo.career import career_data,CareerData
from kbo.grid import load_cache,generate_grid,GridGame,player_matches,condition_catalog,DIFFICULTY_MAX_CANDIDATES
from sync_kbo_history import write_csv

@pytest.fixture(scope='module')
def repo():return PlayerRepository()
@pytest.fixture(scope='module')
def cache(repo):return load_cache(repo,Settings().cache_path)


@pytest.mark.parametrize('level,maximum',[('쉬움',None),('보통',None),('어려움',None)])
def test_all_cells_obey_candidate_cap_with_nine_distinct_answers(repo,cache,level,maximum):
    layouts=set();seen_kinds=set();team_pair=False;data=career_data(repo)
    for seed in range(40):
        grid=generate_grid(cache,level,seed)
        assert grid['maximum_candidates']==maximum
        minimum={'쉬움':20,'보통':10,'어려움':5}[level]
        assert grid['minimum_candidates']==minimum
        assert all(minimum<=len(candidates) and (maximum is None or len(candidates)<=maximum) for candidates in grid['candidates'].values())
        assert len(set(grid['solution'].values()))==9
        conditions=grid['rows']+grid['columns']
        assert len({c['family'] for c in conditions})==6
        assert not any(c['kind']=='position' for c in conditions)
        layouts.add(tuple(c['kind'] for c in conditions));seen_kinds.update('franchise' if c['kind'].startswith('franchise') else c['kind'] for c in conditions)
        for i,row in enumerate(grid['rows']):
            for j,col in enumerate(grid['columns']):
                if row['kind'].startswith('franchise') and col['kind'].startswith('franchise'):team_pair=True
                for pid in grid['candidates'][f'{i},{j}']:
                    assert player_matches(repo,pid,row,data) and player_matches(repo,pid,col,data)
        game=GridGame(grid)
        for cell,pid in grid['solution'].items():
            i,j=map(int,cell.split(','));assert game.submit(repo,i,j,pid)[0]
        assert game.finished
    assert len(layouts)>5
    # 현재 구단 사이 교집합이 상한보다 크면 팀×팀 배치를 강요할 수 없습니다.
    team_ids={c["id"] for c in cache["conditions"] if c["kind"]=="franchise"}
    if any(set(pair.split("|"))<=team_ids and minimum<=len(ids) and (maximum is None or len(ids)<=maximum) for pair,ids in cache["cells"].items()):
        assert team_pair
    assert {'franchise','career_stat','award'}<=seen_kinds
    assert seen_kinds&{'birth_year','birth_decade'}


def test_avg_has_no_at_bat_minimum_and_uses_unrounded_weighted_ratio(tmp_path,repo):
    base=dict(repo.players['KBO-52605'][0])
    rows=[dict(base,player_id='SMALL',season='2025',H='1',AB='2',AVG='0.500'),
          dict(base,player_id='WEIGHT',season='2024',H='1',AB='2',AVG='0.500'),
          dict(base,player_id='WEIGHT',season='2025',H='1',AB='10',AVG='0.100'),
          dict(base,player_id='ROUND',season='2025',H='2996',AB='10000',AVG='0.300'),
          dict(base,player_id='MISSING',season='2025',H='',AB='100',AVG='0.900')]
    path=tmp_path/'averages.csv';write_csv(path,rows,list(base));small=PlayerRepository(path);data=CareerData(small)
    condition={'kind':'career_stat','metric':'AVG','value':.300,'op':'ge'}
    assert player_matches(small,'SMALL',condition,data)
    assert not player_matches(small,'WEIGHT',condition,data)
    assert not player_matches(small,'ROUND',condition,data)
    assert not player_matches(small,'MISSING',condition,data)
    upper=dict(condition,op='le')
    assert not player_matches(small,'SMALL',upper,data)
    assert player_matches(small,'WEIGHT',upper,data)
    assert player_matches(small,'ROUND',upper,data)
    assert not player_matches(small,'MISSING',upper,data)


def test_pitchers_with_batting_records_are_excluded_from_avg(repo,cache):
    data=career_data(repo)
    pitchers=[pid for pid in repo.players if repo.primary_group(pid)=='Pitcher' and (pid,'Hitter') in data.totals
              and int(data.totals[pid,'Hitter'].get('AB') or 0)>0 and int(data.totals[pid,'Hitter'].get('H') or 0)>0]
    assert pitchers
    condition={'kind':'career_stat','metric':'AVG','value':0,'op':'ge'}
    assert all(not player_matches(repo,pid,condition,data) for pid in pitchers)
    average_ids={c['id'] for c in cache['conditions'] if c.get('metric')=='AVG'}
    for pair,candidates in cache['cells'].items():
        if average_ids.intersection(pair.split('|')):
            assert all(repo.primary_group(pid)=='Hitter' for pid in candidates)


def test_catalog_has_win_thresholds_and_exact_verified_birth_years(repo,cache):
    wins=[c['value'] for c in cache['conditions'] if c.get('metric')=='W']
    assert wins==[10,30,50,100,150,200]
    averages=[c for c in cache['conditions'] if c.get('metric')=='AVG']
    assert averages and all('min_ab' not in c for c in averages)
    assert not any(c['kind']=='birth_year' for c in cache['conditions'])
    condition=next(c for c in cache['conditions'] if c['kind']=='birth_decade' and c['value']==2000)
    expected={pid for pid,rows in repo.players.items() if any(r.get('birth_date','').startswith('200') for r in rows)}
    assert {pid for pid in repo.players if player_matches(repo,pid,condition)}==expected
    born_decade=next(c for c in cache['conditions'] if c['kind']=='birth_decade' and c['value']==1990)
    assert all(any(r.get('birth_date','').startswith('199') for r in repo.players[pid]) for pid in repo.players if player_matches(repo,pid,born_decade))
    kinds=set()
    # 엄격한 어려움 교집합 범위 때문에 특정 지표를 강제하지 않습니다.
    # 수집한 타율·승수·승률이 실제로 출제되는지는 전체 난이도에서 확인합니다.
    for level in ('어려움','보통','쉬움'):
        for seed in range(50):
            grid=generate_grid(cache,level,seed)
            kinds.update(c.get('metric') for c in grid['rows']+grid['columns'])
    assert {'AVG','W','WPCT'}<=kinds


def test_hint_lists_every_matching_player_and_marks_used(repo,cache):
    game=GridGame(generate_grid(cache,'쉬움',5));candidates=game.grid['candidates']['0,0']
    used=candidates[0];game.answers['2,2']=used
    hint=game.hint(0,0,repo)
    assert f'정답 후보 {len(candidates)}명:' in hint
    assert all(repo.players[pid][0]['name'] in hint for pid in candidates)
    assert '이미 사용' in hint
    game.hint(0,0,repo);assert game.hints=={'0,0'}


def test_rookie_awards_have_all_confirmed_years_and_2025_id(repo):
    data=career_data(repo);rookies=[a for awards in data.awards.values() for a in awards if a['award']=='신인상']
    assert len(rookies)==43
    assert Counter(r['season'] for r in rookies)==Counter(str(year) for year in range(1983,2026))
    row=next(r for r in rookies if r['season']=='2025')
    assert row['player_id']=='KBO-52001' and row['name']=='안현민' and row['team']=='KT'
    assert row['source_url'].startswith('https://ko.wikipedia.org/w/index.php?oldid=')
    audit=json.loads((ROOT/'data/awards_audit.json').read_text(encoding='utf-8'))
    assert audit['ok'] and audit['primary_source_rows_verified']==522 and audit['errors']==[]
    assert not any(a['season']=='2026' for a in rookies)


def test_rookie_supplement_recollection_keeps_verified_award(tmp_path):
    from refresh_enrichment import restore_cache
    from collect_enrichment import collect
    cache=tmp_path/'source';restore_cache(cache)
    output=tmp_path/'collected';output.mkdir()
    collect(cache,cache/'standings.json',cache/'profiles.json',output)
    with (output/'awards.csv').open(encoding='utf-8-sig',newline='') as file:rows=list(csv.DictReader(file))
    assert any(r['award']=='신인상' and r['season']=='2025' and r['player_id']=='KBO-52001' for r in rows)
    assert len(rows)==523


def test_multiple_team_history_search_requires_all_teams(repo):
    from kbo.services import search_players,QueryError
    data=career_data(repo)
    result=search_players(repo,'삼성과 기아에서 뛰었던 선수')
    expected={pid for pid in repo.players if {'삼성','KIA'}<=data.franchises(pid)}
    assert len(result)==len(expected)==len({r['player_id'] for r in result})
    assert {r['player_id'] for r in result}==expected
    assert all('삼성' in r['matched_teams'] and 'KIA' in r['matched_teams'] for r in result)
    triple=search_players(repo,'LG와 두산과 SSG를 모두 거친 선수')
    assert triple and all({'LG','두산','SSG'}<=data.franchises(r['player_id']) for r in triple)
    assert search_players(repo,'삼성과 기아에서 뛰었던 선수들 찾아줘')
    old=search_players(repo,'OB와 SK에서 뛰었던 선수')
    assert old and all({'두산','SSG'}<=data.franchises(r['player_id']) for r in old)
    with pytest.raises(QueryError):search_players(repo,'삼성 또는 KIA에서 뛰었던 선수')


def test_bingo_asks_one_team_per_condition_without_repeated_teams(repo,cache):
    assert not any(c['kind']=='franchise_all' for c in cache['conditions'])
    for level in DIFFICULTY_MAX_CANDIDATES:
        for seed in range(40):
            grid=generate_grid(cache,level,seed)
            conditions=grid['rows']+grid['columns']
            teams=[c['value'] for c in conditions if c['kind']=='franchise']
            assert len(teams)==len(set(teams))
            assert all(isinstance(team,str) for team in teams)
            assert not any(c['kind']=='franchise_all' for c in conditions)


def test_debut_label_uses_verified_year_or_explicit_first_record():
    from types import SimpleNamespace
    from kbo.catalog import player_debut_label
    repo=SimpleNamespace(players={'P':[{'season':'2022','debut_year':''},{'season':'2020','debut_year':''}]})
    assert player_debut_label(repo,'P')=='첫 기록 2020년'
    repo.players['P'][0]['debut_year']='2019'
    assert player_debut_label(repo,'P')=='데뷔 2019년'
    repo.players['P'][1]['debut_year']='2018'
    assert player_debut_label(repo,'P')=='첫 기록 2020년'


def test_pitching_win_percentage_weighted_total_and_zero_decisions(repo,tmp_path):
    from kbo.data import pitching_win_percentage
    from kbo.services import search_players,stat_answer
    assert pitching_win_percentage('0','0') is None
    assert pitching_win_percentage('','5') is None
    assert pitching_win_percentage('1','0')==1
    base=next(r for r in repo.rows if r['position_group']=='Pitcher' and r.get('primary_group')=='Pitcher')
    rows=[dict(base,player_id='P',season='2024',W='1',L='0',WPCT=''),dict(base,player_id='P',season='2025',W='0',L='9',WPCT=''),
          dict(base,player_id='ZERO',season='2025',W='0',L='0',WPCT=''),dict(base,player_id='ROUND',season='2025',W='2',L='1',WPCT='')]
    path=tmp_path/'rates.csv';write_csv(path,rows,list(base));small=PlayerRepository(path);data=CareerData(small)
    assert data.record('P')['WPCT']=='0.100'
    assert data.record('ZERO')['WPCT']==''
    condition={'kind':'career_stat','metric':'WPCT','op':'ge','value':.667}
    assert not player_matches(small,'ROUND',condition,data)
    condition['value']=.666
    assert player_matches(small,'ROUND',condition,data)
    result=search_players(repo,'통산 승률 0.600 이상')
    assert result and all(r['position_group']=='Pitcher' and float(r['WPCT'])>=.600 for r in result)
    answer,_=stat_answer(repo,result[0]['player_id'],'통산 승률은?');assert 'WPCT:' in answer


def test_exported_ratios_use_original_numerators_and_denominators():
    with (ROOT/'data/batting_career_averages.csv').open(encoding='utf-8-sig',newline='') as file:batters=list(csv.DictReader(file))
    assert len(batters)==2042 and any(int(r['AB'])<10 for r in batters)
    assert all(abs(int(r['H'])/int(r['AB'])-float(r['AVG']))<=.00051 for r in batters)
    with (ROOT/'data/pitching_win_percentages.csv').open(encoding='utf-8-sig',newline='') as file:pitchers=list(csv.DictReader(file))
    assert len(pitchers)==7289
    assert all(int(r['W'])+int(r['L'])>0 and abs(int(r['W'])/(int(r['W'])+int(r['L']))-float(r['WPCT']))<=.00051 for r in pitchers)


def test_rookie_query_does_not_report_other_awards(repo):
    from kbo.services import stat_answer
    for query in ['신인왕 수상 기록','신인상 기록']:
        answer,_=stat_answer(repo,'KBO-52001',query)
        assert '2025 신인상' in answer and '골든글러브' not in answer
    answer,_=stat_answer(repo,'KBO-52605','신인왕 수상 기록')
    assert '확보한 수상 자료가 없습니다' in answer and '골든글러브' not in answer
