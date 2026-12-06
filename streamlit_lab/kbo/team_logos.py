"""확인된 구단 마크를 로컬 파일로 표시합니다. 원문 주소·해시는 sources.json에 보관합니다."""
import base64
from functools import lru_cache
from .config import ROOT

TEAM_CODES={'KT':'KT','삼성':'SS','KIA':'HT','LG':'LG','두산':'OB','SSG':'SK','롯데':'LT','NC':'NC','한화':'HH','키움':'WO'}


@lru_cache(maxsize=10)
def team_button_label(team):
    code=TEAM_CODES.get(team)
    path=ROOT/'static/team_logos'/f'{code}.png'
    if code and path.is_file():
        # 이미지가 차단된 네트워크에서도 표시되도록 로컬 PNG를 버튼에 포함합니다.
        image=base64.b64encode(path.read_bytes()).decode('ascii')
        return f'![{team} 구단 마크](data:image/png;base64,{image}) {team} →'
    return team+' →'
