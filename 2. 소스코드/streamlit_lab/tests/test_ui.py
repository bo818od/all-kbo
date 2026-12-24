"""공식 기록 전용 화면과 테스트 전용 보드의 상호작용을 각각 실행합니다."""
from pathlib import Path
from dataclasses import replace
import io
import pytest
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'app.py'

@pytest.fixture(autouse=True)
def windows_cp949_default(monkeypatch):
    """Linux에서도 인코딩을 생략하면 Windows처럼 CP949로 읽게 합니다."""
    original=io.text_encoding
    def text_encoding(encoding, stacklevel=2):
        return 'cp949' if encoding in (None,'locale') else original(encoding,stacklevel)
    monkeypatch.setattr(io,'text_encoding',text_encoding)

def by_label(widgets,label):return next(w for w in widgets if w.label==label)
def by_key(widgets,key):return next(w for w in widgets if w.key==key)

def test_search_is_submitted_and_current_roster_has_photo():
    at=AppTest.from_file(str(APP),default_timeout=30).run()
    assert not at.exception
    assert [t.label for t in at.tabs]==['선수 기록','크보빙고']
    by_key(at.button,'team_KT').click().run()
    first=next(b.key for b in at.button if (b.key or '').startswith('open_'))
    assert first=='open_KBO-56034'
    by_key(at.text_input,'player_search').set_value('없는 선수').run()
    # 입력만 하고 검색 버튼을 누르지 않으면 목록은 그대로입니다.
    assert by_key(at.button,first)
    by_label(at.button,'검색').click().run()
    assert any('검색 결과가 없습니다' in i.value for i in at.info)
    by_key(at.selectbox,'roster_team').select('전체')
    by_key(at.text_input,'player_search').set_value('김도영')
    by_label(at.button,'검색').click().run()
    by_key(at.button,'open_KBO-52605').click().run()
    assert at.session_state['active_player']=='KBO-52605'
    assert any('시즌' in frame.value and list(frame.value['시즌'])==['2026','2025','2024','2023','2022'] for frame in at.dataframe)
    assert len(at.get('image'))>=1
    at.chat_input[0].set_value('2026 홈런은?').run()
    assert 'HR: 45' in at.session_state['conversations']['KBO-52605'][-1]['content']
    assert not at.exception


def test_production_bingo_loads_and_accepts_actual_answer():
    at=AppTest.from_file(str(APP),default_timeout=30).run()
    assert not at.exception and not at.error
    game=at.session_state['grid_game'];pid=game.grid['solution']['0,0']
    from kbo.data import PlayerRepository
    name=PlayerRepository().players[pid][0]['name']
    by_key(at.button,'cell_0_0').click().run()
    by_key(at.text_input,'bingo_search_0,0').set_value(name).run()
    from kbo.catalog import player_debut_label
    assert player_debut_label(PlayerRepository(),pid) in by_key(at.button,'guess_'+pid).label
    by_key(at.button,'guess_'+pid).click().run()
    assert at.session_state['grid_game'].answers['0,0']==pid
    assert not at.exception


def test_bingo_search_keeps_exact_name_visible_before_partial_matches():
    at=AppTest.from_file(str(APP),default_timeout=30).run()
    by_key(at.button,'cell_0_0').click().run()
    by_key(at.text_input,'bingo_search_0,0').set_value('정훈').run()
    guesses=[button for button in at.button if (button.key or '').startswith('guess_')]
    assert guesses[0].key=='guess_KBO-60523'
    assert not at.exception


def test_bingo_solved_name_remains_clickable_and_opens_photo(tmp_path):
    # 공개 보관본은 자동으로 앱에 넣지 않습니다. 이 화면 테스트에서만 명시적으로 주입합니다.
    script=f'''import streamlit as st
from dataclasses import replace
from app import render_bingo
from kbo.data import PlayerRepository
from kbo.config import Settings
repo=PlayerRepository()
render_bingo(repo,replace(Settings(),cache_path=__import__('pathlib').Path({str(tmp_path/'cache.json')!r})))
'''
    at=AppTest.from_string(script,default_timeout=30).run()
    game=at.session_state['grid_game'];pid=game.grid['solution']['0,0']
    from kbo.data import PlayerRepository
    name=PlayerRepository().players[pid][0]['name']
    by_key(at.button,'cell_0_0').click().run()
    by_key(at.text_input,'bingo_search_0,0').set_value(name).run()
    by_key(at.button,'guess_'+pid).click().run()
    assert at.session_state['grid_game'].answers['0,0']==pid
    assert not by_key(at.button,'cell_0_0').disabled
    by_key(at.button,'cell_0_0').click().run()
    assert at.session_state['bingo_photo_player']==pid
    assert not at.exception


def test_current_team_marks_have_verified_local_images():
    import json,hashlib
    from kbo.teams import CURRENT_TEAMS
    from kbo.team_logos import team_button_label
    folder=ROOT/'static/team_logos'
    sources=json.loads((folder/'sources.json').read_text(encoding='utf-8'))['teams']
    assert {r['team'] for r in sources}==set(CURRENT_TEAMS)
    for source in sources:
        raw=(folder/source['file']).read_bytes()
        assert raw.startswith(b'\x89PNG\r\n\x1a\n')
        assert hashlib.sha256(raw).hexdigest()==source['sha256']
        assert 'data:image/png;base64,' in team_button_label(source['team'])
