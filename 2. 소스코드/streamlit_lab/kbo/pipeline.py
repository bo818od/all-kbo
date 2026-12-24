"""LangGraph의 retrieve → generate를 실제로 연결합니다."""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from .prompts import ANSWER_PROMPT, fill
from .citations import valid_citations
from .query_router import query_router
from .services import stat_answer, compare_players, QueryError

class RAGState(TypedDict, total=False):
    player_id: str
    question: str
    history: list
    sources: list
    answer: str
    mode: str

class RAGPipeline:
    def __init__(self,repo,store,model=None):
        self.repo,self.store,self.model=repo,store,model
        graph=StateGraph(RAGState)
        graph.add_node('retrieve',self.retrieve)
        graph.add_node('generate',self.generate)
        graph.add_edge(START,'retrieve'); graph.add_edge('retrieve','generate'); graph.add_edge('generate',END)
        self.graph=graph.compile()

    def retrieve(self,state):
        return {'sources':self.store.retrieve(state['player_id'],state['question'])}

    def generate(self,state):
        sources=state.get('sources',[])
        if not sources:
            return {'answer':'문서에서 확인되지 않습니다.','mode':'no_evidence'}
        if self.model is None:
            # 오프라인 화면을 LLM 답변인 것처럼 보이지 않게 합니다.
            return {'answer':'LLM API 키가 없어 배경 해설을 생성하지 않았습니다. '
                    '기록 질문은 CSV 조회를 이용하세요. 외부 사실은 문서에서 확인되지 않습니다.',
                    'mode':'offline'}
        payload={'question':state['question'],'player_id':state['player_id'],
                 'history':state.get('history',[])[-6:],
                 'sources':[dict(s,number=i) for i,s in enumerate(sources,1)]}
        answer=str(self.model.invoke(fill(ANSWER_PROMPT,payload)).content)
        if not valid_citations(answer,sources):
            answer='문서에서 확인되지 않습니다. 유효한 근거 인용을 포함한 답변을 얻지 못했습니다.'
        return {'answer':answer,'mode':'llm'}

    def ask(self,pid,question,history=None,compare_id=None):
        route=query_router(question)
        # 다른 선수를 질문했을 때 선택 선수의 문서를 대신 답하지 않습니다.
        mentioned={p for p,rows in self.repo.players.items() if rows[0]['name'] in question}
        if mentioned and pid not in mentioned and (route!='COMPARE' or len(mentioned)>1):
            return {'route':route,'answer':'질문에 나온 선수를 먼저 선택하세요.','sources':[self.repo.source(pid)]}
        if len(mentioned)>=2:
            route='COMPARE'
        if route=='STAT':
            answer,sources=stat_answer(self.repo,pid,question)
            return {'route':route,'answer':answer,'sources':sources}
        if route=='COMPARE':
            candidates=[p for p,rows in self.repo.players.items() if p!=pid and rows[0]['name'] in question]
            target=compare_id or (candidates[0] if len(candidates)==1 else None)
            if not target:
                return {'route':route,'answer':'비교할 두 번째 선수를 선택하거나 이름을 정확히 입력하세요.',
                        'sources':[self.repo.source(pid)]}
            answer,sources=compare_players(self.repo,pid,target,question)
            return {'route':route,'answer':answer,'sources':sources}
        result=self.graph.invoke({'player_id':pid,'question':question,'history':history or []})
        return dict(result,route=route)
