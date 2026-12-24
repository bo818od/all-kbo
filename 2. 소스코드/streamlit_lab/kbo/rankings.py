"""승·패·이닝 순위는 CSV 수치로 계산합니다. 이닝은 아웃 수로 비교합니다."""
from collections import Counter
from .data import innings_outs,number


def rank_pitchers(rows,metric,limit=None):
    if metric not in ('W','L','IP'):raise ValueError('순위 지표는 승·패·이닝 중에서 선택하세요.')
    pitchers=[r for r in rows if r['position_group']=='Pitcher']
    counts=Counter((r['player_id'],r['season']) for r in pitchers)
    # 한 시즌에 여러 팀 행이 있으면 합계/분할 여부를 알 수 없어 순위에서 제외합니다.
    eligible=[r for r in pitchers if counts[(r['player_id'],r['season'])]==1 and r.get(metric) not in ('',None)]
    value=lambda r:innings_outs(r[metric]) if metric=='IP' else number(r[metric])
    eligible.sort(key=lambda r:(-value(r),r['player_id']))
    result=[];previous=None;rank=0
    for index,row in enumerate(eligible,1):
        current=value(row)
        if current!=previous:rank=index;previous=current
        if limit is not None and rank>limit:break
        result.append(dict(row,rank=rank,ranking_metric=metric,ranking_value=row[metric],ranking_scope='확보 데이터 기준'))
    return result
