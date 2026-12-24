"""기록 수치를 묻는 질문은 LLM에 맡기지 않고 CSV로 보냅니다."""
import re
from .data import LABELS, HITTER_STATS, PITCHER_STATS

def mentioned_metrics(question):
    found = []
    # 긴 한국어 별칭을 먼저 검사해 '출루율' 등 지표가 겹치지 않게 합니다.
    remaining=question
    for label,key in sorted(LABELS.items(),key=lambda x:-len(x[0])):
        if label in remaining and key not in found:
            found.append(key);remaining=remaining.replace(label,' ')
    for key in sorted(set(HITTER_STATS+PITCHER_STATS),key=lambda k:-len(k)):
        if re.search(r'(?<![A-Za-z])'+key+r'(?![A-Za-z])',question,re.I) and key not in found:
            found.append(key)
    return found

def query_router(question):
    if re.search(r'비교|대결|누가|누구.*더|어느\s*선수|더\s*(많|적|높|낮)|vs\.?|versus',question,re.I):
        return 'COMPARE'
    if mentioned_metrics(question) or re.search(r'[좌우양][투타]|생년월일|생일|년생|출생|올스타|수상|골든글러브|신인왕|MVP|기록|성적|몇\s*(개|점|승|패|경기)|통산|커리어|최고\s*시즌',question):
        return 'STAT'
    return 'RAG'
