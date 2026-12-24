"""학교명 분열·동명이인 지명 오연결이 게임에 재유입되지 않는지 확인합니다."""
from collect_player_traits import verified_school_aliases,school_name,draft_school_details
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.traits import condition_values
from kbo.grid import condition_catalog
from validate_player_traits import validate


def test_school_aliases_use_saved_redirects_and_preserve_ambiguous_names():
    aliases,proofs,ambiguous=verified_school_aliases()
    assert school_name('선린인고',aliases)=='선린인터넷고등학교'
    assert school_name('대구상고',aliases)=='대구상원고등학교'
    assert school_name('부산상고',aliases)=='개성고등학교'
    assert school_name('군산상고',aliases)=='군산상고등학교'  # 근거 없는 약칭은 임의로 통합하지 않음
    assert school_name('군산상업고등학교',aliases)=='군산상일고등학교'
    assert school_name('군산상고',dict(aliases,군산상고='군산상업고등학교'))=='군산상일고등학교'
    assert '동성고등학교' in ambiguous and '동성고' not in aliases
    assert '신흥고등학교' in ambiguous
    assert proofs and all(p['proof_path'] and p['sha256'] for p in proofs)


def test_full_school_in_same_draft_resolves_local_abbreviation():
    parsed={'text':'<ul><li>광주동성고등학교 - 최성민(KT, 6라운드), 이재홍(고려대-키움, 9라운드)</li></ul>'}
    found=draft_school_details(parsed)
    assert found['최성민','KT',6]=={'광주동성고등학교'}
    assert found['이재홍','키움',9]=={'광주동성고등학교'}


def test_ambiguous_drafts_and_regionless_schools_do_not_become_answers():
    repo=PlayerRepository();data=career_data(repo)
    # 김성민의 2014·2017·2020 지명을 같은 ID로 간주하던 값은 확인 전까지 보류합니다.
    assert not data.traits['KBO-50848']['high_school']
    assert not data.traits['KBO-50848']['draft_round']
    _,conditions=condition_catalog(repo)
    assert not any(c.get('attribute')=='draft_round' for c in conditions)
    assert not any(c.get('attribute')=='high_school' for c in conditions)
    assert data.traits['KBO-67119']['high_school']=={'충암고등학교'}  # 학교 원자료도 보존합니다.
    assert data.traits['KBO-77637']['draft_round']=={'1'}  # 원자료는 삭제하지 않습니다.
    assert not any(c.get('attribute')=='high_school' and c['value'] in data.ambiguous_school_names for c in conditions)
    for pid in repo.players:
        assert not condition_values(repo,data,pid,'high_school')&data.ambiguous_school_names
    result=validate()
    assert result['ok'] and result['school_players']>=1000 and result['held_draft_players']>=1
    assert result['bingo_usable_school_players']==0
    assert result['school_players_with_resolved_names']>0
