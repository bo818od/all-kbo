"""올스타 명단과 MVP는 별도 이벤트로 보관하고 횟수는 중복 없는 연도로 셉니다."""


def records(data,pid,event='all',season=None):
    rows=data.allstars[pid]
    return [r for r in rows if (event=='all' or r['event']==event) and (season is None or r['season']==str(season))]


def years(data,pid,event='all',season=None):
    # MVP 수상도 그 해의 참여 근거입니다. 명단+MVP 두 행이 있어도 1회입니다.
    return {r['season'] for r in records(data,pid,event,season)}


def event_label(event):
    return '올스타전 MVP' if event=='mvp' else '올스타 명단'
