"""구단 계보. 현대→키움, 쌍방울→SSG처럼 별도 창단을 같은 구단으로 잇지 않습니다."""
from .config import ROOT
import json
CURRENT_TEAMS=('KT','삼성','KIA','LG','두산','SSG','롯데','NC','한화','키움')
LINEAGES={'두산':('OB','두산'),'한화':('빙그레','한화'),'LG':('MBC','LG'),'SSG':('SK','SSG'),'KIA':('해태','KIA'),'키움':('우리','히어로즈','넥센','키움'),'KT':('KT',),'삼성':('삼성',),'롯데':('롯데',),'NC':('NC',),'현대':('삼미','청보','태평양','현대'),'쌍방울':('쌍방울',)}
ALIASES={'기아':'KIA','엘지':'LG','케이티':'KT','kt':'KT','kt wiz':'KT','KT WIZ':'KT','엔씨':'NC','에스에스지':'SSG','OB 베어스':'OB','두산 베어스':'두산','빙그레 이글스':'빙그레','한화 이글스':'한화','MBC 청룡':'MBC','LG 트윈스':'LG','SK 와이번스':'SK','SSG 랜더스':'SSG','해태 타이거즈':'해태','KIA 타이거즈':'KIA','우리 히어로즈':'우리','넥센 히어로즈':'넥센','키움 히어로즈':'키움','삼성 라이온즈':'삼성','롯데 자이언츠':'롯데','NC 다이노스':'NC','KT 위즈':'KT','kt 위즈':'KT','현대 유니콘스':'현대','태평양 돌핀스':'태평양','쌍방울 레이더스':'쌍방울'}
def short_team(team):return ALIASES.get(str(team).strip(),str(team).strip())
def franchise(team):
    team=short_team(team)
    return next((now for now,history in LINEAGES.items() if team in history),team)
def ancestors(team):return LINEAGES.get(franchise(team),(short_team(team),))
def standings():
    # Windows의 기본 CP949 대신 파일의 UTF-8을 사용합니다. BOM도 허용합니다.
    p=ROOT/'data/team_standings.json'
    return sorted(json.loads(p.read_text(encoding='utf-8-sig'))['teams'],key=lambda r:int(r['rank'])) if p.exists() else []
def current_order():
    found=[r['team'] for r in standings() if r['team'] in CURRENT_TEAMS]
    return found+[t for t in CURRENT_TEAMS if t not in found]
