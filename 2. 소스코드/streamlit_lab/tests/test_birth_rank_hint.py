"""이름 힌트·포지션 제외·생년 검색·실제 투구 순위를 검증합니다."""
import csv,hashlib,json
import pytest
from kbo.config import ROOT,Settings
from kbo.data import PlayerRepository,innings_outs
from kbo.career import career_data
from kbo.services import search_players,stat_answer,QueryError
from kbo.grid import load_cache,generate_grid,GridGame,player_matches
from kbo.rankings import rank_pitchers
from kbo.query_router import query_router
from kbo.search_help import SEARCH_GUIDE

@pytest.fixture(scope='module')
def repo():return PlayerRepository()


def test_birth_year_filter_deduplicates_and_preserves_season(repo):
    short=search_players(repo,'02년생 야구선수');long=search_players(repo,'2002년생 선수')
    expected={pid for pid,rows in repo.players.items() if any(r.get('birth_date','').startswith('2002-') for r in rows)}
    assert {r['player_id'] for r in short}==expected=={r['player_id'] for r in long}
    assert len(short)==len(expected)>0
    assert all(r['position_group']=='Pitcher' for r in search_players(repo,'2002년생 투수'))
    assert all(r['season']=='2025' for r in search_players(repo,'2002년생 2025 홈런 1개 이상'))
    assert search_players(repo,'2002년생 통산 최다 승')


def test_all_help_examples_are_executable(repo):
    for kind,examples in SEARCH_GUIDE:
        if kind=='단어·비교':continue
        for query in examples.split(' / '):assert search_players(repo,query),query


@pytest.mark.parametrize('question,metric',[('최다 승','W'),('최다 패','L'),('통산 최다 이닝','IP')])
def test_career_leaders_use_exact_existing_totals(repo,question,metric):
    result=search_players(repo,question);assert result
    totals=[r for r in career_data(repo).totals.values() if r['position_group']=='Pitcher' and r.get(metric) not in ('',None)]
    value=lambda r:innings_outs(r[metric]) if metric=='IP' else int(r[metric])
    assert all(value(r)==max(value(t) for t in totals) and r['rank']==1 and r['season']=='통산' for r in result)
    assert result[0]['name']=='송진우'
    answer,sources=stat_answer(repo,'KBO-52605',question)
    assert '송진우' in answer and sources and '확보 데이터' in answer


def test_innings_sort_ties_and_ambiguous_rows_are_safe():
    def row(pid,ip):return {'player_id':pid,'name':pid,'position_group':'Pitcher','season':'2025','IP':ip}
    result=rank_pitchers([row('A','100.1'),row('B','100.2'),row('C','100.2'),row('D','99.2'),row('X',''),row('Y','150'),row('Y','30')],'IP')
    assert [(r['player_id'],r['rank']) for r in result]==[('B',1),('C',1),('A',3),('D',4)]
    assert len(rank_pitchers([row('A','1.2'),row('B','1.2')],'IP',1))==2


def test_birth_provenance_and_no_guessed_dates(repo):
    with (ROOT/'data/player_metadata.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)>=607
    assert len(rows)==len({r['player_id'] for r in rows})
    for row in rows:
        assert hashlib.sha256((ROOT/row['proof_path']).read_bytes()).hexdigest()==row['source_sha256']
        assert all(r['birth_date']==row['birth_date'] for r in repo.players[row['player_id']])
    assert query_router('생일은 언제야?')=='STAT'
    answer,_=stat_answer(repo,'KBO-52605','생년월일 알려줘');assert '2003-10-02' in answer
    assert '생년월일: 2003-10-02' in repo.text('KBO-52605')
    unknown=next(pid for pid,rs in repo.players.items() if all(not r.get('birth_date') for r in rs))
    answer,_=stat_answer(repo,unknown,'몇 년생?');assert '확인된 생년월일이 없습니다' in answer


def test_bingo_never_uses_position_and_hint_is_valid_unused_name(repo):
    cache=load_cache(repo,Settings().cache_path)
    assert all(c['kind']!='position' for c in cache['columns'])
    for style in ['통산·수상','통산·수상·포지션','팀·포지션 × 기록']:
        grid=generate_grid(cache,'어려움',42,style)
        assert all(c['kind']!='position' for c in grid['columns'])
        game=GridGame(grid);pid=grid['solution']['0,0']
        game.submit(repo,0,0,pid)
        hint=game.hint(0,1,repo)
        names={repo.players[p][0]['name'] for p in grid['candidates']['0,1'] if p!=pid}
        assert all(name in hint for name in names)
        assert hint.startswith('정답 후보 ')
        game.hint(0,1,repo);assert len(game.hints)==1


def test_season_ranking_and_invalid_conditions(repo):
    rows=search_players(repo,'2025 최다 이닝 상위 5명')
    assert rows and all(r['season']=='2025' and r['position_group']=='Pitcher' for r in rows)
    assert [innings_outs(r['IP']) for r in rows]==sorted((innings_outs(r['IP']) for r in rows),reverse=True)
    for query in ['2099년생 선수','02년생 또는 03년생','타자 최다 승','최다 패 상위 0명','최다 승 연봉 10억 이하']:
        with pytest.raises(QueryError):search_players(repo,query)


def test_condition_search_ui_and_bingo_hint(repo):
    from streamlit.testing.v1 import AppTest
    script='from app import render_condition_search\nfrom kbo.data import PlayerRepository\nrender_condition_search(PlayerRepository())'
    at=AppTest.from_string(script,default_timeout=30).run()
    assert any('출생연도' in str(d.value) for d in at.dataframe)
    at.text_input[0].set_value('02년생 야구선수')
    next(b for b in at.button if b.label=='조건 검색').click().run()
    assert not at.exception
    assert any('생년월일' in d.value and all(str(x).startswith('2002-') for x in d.value['생년월일']) for d in at.dataframe)


def test_bingo_name_hint_button_and_style_ui(repo):
    from streamlit.testing.v1 import AppTest
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not at.exception
    assert not any(s.label=='조건 유형' for s in at.selectbox)
    assert any(s.label=='난이도' for s in at.selectbox)
    assert at.session_state['grid_game'].guesses_left is None
    next(b for b in at.button if b.key=='cell_0_0').click().run()
    next(b for b in at.button if b.label=='전체 후보 힌트 (-10점)').click().run()
    message=at.session_state['bingo_feedback']['message']
    assert message.startswith('정답 후보 ')
    assert all(repo.players[pid][0]['name'] in message for pid in at.session_state['grid_game'].grid['candidates']['0,0'])
    assert at.session_state['grid_game'].hints=={'0,0'}
    assert not at.exception
