"""사용자 표에는 한글 항목과 필요한 지표만 보여 주고 출처는 별도로 보존합니다."""
LABELS={'matched_teams':'조건 충족 팀','team_history':'소속 경험','rank':'순위','birth_date':'생년월일','ranking_scope':'순위 범위','season':'시즌','team':'팀','name':'선수','G':'경기','PA':'타석','AB':'타수','R':'득점','H':'안타','2B':'2루타','3B':'3루타','HR':'홈런','RBI':'타점','SB':'도루','BB':'볼넷','SO':'삼진','AVG':'타율','OBP':'출루율','SLG':'장타율','OPS':'OPS','GS':'선발','W':'승','L':'패','WPCT':'승률','SV':'세이브','HLD':'홀드','IP':'이닝','ERA':'평균자책점','WHIP':'WHIP','HBP':'사구','SF':'희생플라이','IBB':'고의사구','ER':'자책점','award':'수상','position':'포지션','source_url':'출처','position_group':'유형'}
def display_rows(rows,columns=None):
    if columns is None:columns=['rank','name','bats_throws','allstar_count','allstar_years','matched_teams','team_history','birth_date','season','team','position_group','G','HR','H','RBI','SB','AVG','W','L','WPCT','SV','HLD','IP','ERA']
    columns=[c for c in columns if any(r.get(c) not in ('',None) for r in rows)]
    return [{LABELS.get(k,k):('타자' if r.get(k)=='Hitter' else '투수' if r.get(k)=='Pitcher' else r.get(k,'') or '—') for k in columns} for r in rows]

LABELS.update(bats_throws='확인된 투타',allstar_count='확인된 올스타 횟수',allstar_years='확인된 올스타 연도')
