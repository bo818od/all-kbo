"""수업 step7의 실제 인용 문서만 표시하는 코드를 이어 사용합니다."""
import re
CITE_PATTERN = re.compile(r'\[근거\s*([\d,\s]+)\]')

def cited_sources(answer, sources):
    numbers = {int(n) for group in CITE_PATTERN.findall(answer)
               for n in group.split(',') if n.strip().isdigit()}
    return [(i,s) for i,s in enumerate(sources,1) if i in numbers]

def valid_citations(answer, sources):
    groups = CITE_PATTERN.findall(answer)
    numbers = [int(n) for g in groups for n in g.split(',') if n.strip().isdigit()]
    return bool(numbers) and all(1 <= n <= len(sources) for n in numbers)
