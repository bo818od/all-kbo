"""한글 JSON과 수집 캐시에서 Windows 기본 인코딩 오류가 재발하지 않는지 검사합니다."""
import ast
import io
from pathlib import Path
import pytest

from kbo.teams import standings, current_order, CURRENT_TEAMS

ROOT=Path(__file__).resolve().parents[1]


def test_standings_with_windows_cp949_default(monkeypatch):
    original=io.text_encoding
    def windows_encoding(encoding, stacklevel=2):
        return 'cp949' if encoding in (None,'locale') else original(encoding,stacklevel)
    monkeypatch.setattr(io,'text_encoding',windows_encoding)
    # 패치가 실제로 기본 인코딩을 바꿨는지도 확인합니다.
    assert io.text_encoding(None)=='cp949'
    with pytest.raises(UnicodeDecodeError):
        (ROOT/'data/team_standings.json').read_text()
    rows=standings()
    assert len(rows)==10
    assert [int(row['rank']) for row in rows]==list(range(1,11))
    assert set(current_order())==set(CURRENT_TEAMS)


def test_all_project_text_io_declares_encoding():
    # 앱뿐 아니라 수집 스크립트도 한글 파일을 읽고 쓰므로 함께 검사합니다.
    paths=[*ROOT.glob('*.py'),*ROOT.joinpath('kbo').rglob('*.py'),
           *ROOT.joinpath('scripts').rglob('*.py')]
    missing=[]
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(node,ast.Call):continue
            function=node.func
            name=function.attr if isinstance(function,ast.Attribute) else getattr(function,'id','')
            if name not in {'read_text','write_text','open'}:continue
            keywords={item.arg:item.value for item in node.keywords}
            if 'encoding' in keywords:continue
            if name=='open':
                # 바이너리 파일 입출력에는 문자 인코딩이 필요하지 않습니다.
                mode=keywords.get('mode',node.args[0] if isinstance(function,ast.Attribute) and node.args else node.args[1] if len(node.args)>1 else None)
                if isinstance(mode,ast.Constant) and isinstance(mode.value,str) and 'b' in mode.value:continue
            missing.append(f'{path.relative_to(ROOT)}:{node.lineno}')
    assert not missing, '문자 인코딩 누락: '+', '.join(missing)
