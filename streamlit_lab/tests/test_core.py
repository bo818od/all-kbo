"""테스트 전용 공개 보관본 CSV와 임시 Chroma를 사용합니다. 운영 화면에는 주입하지 않습니다. 외부 LLM/위키만 명시적 테스트 더블입니다."""
from pathlib import Path
import csv
import json
from dataclasses import replace
from types import SimpleNamespace
import pytest
from kbo.config import Settings
from kbo.data import PlayerRepository, innings_outs, DataError
from kbo.vector_store import VectorStore
from kbo.query_router import query_router
from kbo.services import search_players, stat_answer, compare_players, QueryError
from kbo.pipeline import RAGPipeline
from kbo.citations import cited_sources
from kbo.grid import build_cache,generate_grid,GridGame,matches,load_cache,player_matches
from kbo.collector import DocumentCollector
from validate_data import validate

@pytest.fixture(scope='module')
def repo():
    return PlayerRepository(Path(__file__).parent/'fixtures/players_sample.csv')

@pytest.fixture(scope='module')
def store(tmp_path_factory,repo):
    settings=replace(Settings(),db_path=tmp_path_factory.mktemp('chroma'),embedding_backend='local')
    store=VectorStore(settings); store.index_players(repo)
    return store


def test_real_data_100_unique(repo):
    assert len(repo.players)==101
    result=validate(repo.path); assert result['ok'] and not result['errors']
    assert len(set(repo.players))==101


def test_baseball_innings():
    assert innings_outs('40.1')==121
    assert innings_outs('7.2')==23
    with pytest.raises(ValueError): innings_outs('40.3')


def test_index_is_idempotent(repo,store):
    assert store.index_players(repo)==101
    assert store.meta.count()==101
    assert len(store.meta.get()['ids'])==101


def test_multi_season_fixed_id(repo,tmp_path):
    rows=[dict(r) for r in repo.rows]
    old=dict(rows[0],season='2025',HR='10')
    rows.append(old)
    path=tmp_path/'multi.csv'
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    multi=PlayerRepository(path)
    assert len(multi.players)==101
    text=multi.text(rows[0]['player_id'])
    assert '2025시즌' in text and '2026시즌' in text and 'HR=10' in text and 'HR=41' in text
    assert validate(path)['ok']
    db=VectorStore(replace(Settings(),db_path=tmp_path/'db'))
    assert db.index_players(multi)==101
    assert '2025시즌' in db.metadata_source(rows[0]['player_id'])['text']


def test_duplicate_row_and_id_conflict(repo,tmp_path):
    def write(rows):
        path=tmp_path/'bad.csv'
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=repo.rows[0]);w.writeheader();w.writerows(rows)
        return path
    path=write(repo.rows+[repo.rows[0]])
    assert not validate(path)['ok']
    with pytest.raises(DataError): PlayerRepository(path)
    path=write(repo.rows+[dict(repo.rows[0],season='2025',name='다른 이름')])
    assert not validate(path)['ok']


@pytest.mark.parametrize('question,route',[
    ('오스틴 홈런 몇 개야?','STAT'),('김도영과 오스틴 타율 비교','COMPARE'),
    ('2026 ERA 알려줘','STAT'),('성장 배경을 알려줘','RAG'),('통산 기록은?','STAT')])
def test_router(question,route):
    assert query_router(question)==route


def test_stat_never_calls_llm(repo,store):
    class Never:
        def invoke(self,prompt): raise AssertionError('STAT에서 LLM을 호출했습니다.')
    result=RAGPipeline(repo,store,Never()).ask('KBO-53123','2026 홈런은?')
    assert result['route']=='STAT' and 'HR: 41' in result['answer']
    missing=RAGPipeline(repo,store,Never()).ask('KBO-53123','2025 홈런은?')
    assert '확인되지' in missing['answer'] and '41' not in missing['answer']
    assert 'HR: 41' in RAGPipeline(repo,store,Never()).ask('KBO-53123','통산 홈런')['answer']


def test_compare_direct_csv_and_wrong_position(repo,store):
    result=RAGPipeline(repo,store,None).ask('KBO-53123','김도영과 홈런 비교')
    assert result['route']=='COMPARE' and 'HR: 41' in result['answer'] and 'HR: 45' in result['answer']
    assert len(cited_sources(result['answer'],result['sources']))==2
    answer,_=compare_players(repo,'KBO-53123','KBO-54640','홈런 비교')
    assert '직접 우열 비교하지 않습니다' in answer


@pytest.mark.parametrize('query', ['LG 타자 홈런 20개 이상','타자 타율 3할 이상','투수 ERA 3.5 이하',
                                    'LG 타자 20홈런 이상','2026 삼성 타자 홈런 20개 이상 그리고 타율 0.3 이상'])
def test_search_real_rows(repo,query):
    result=search_players(repo,query)
    assert result
    for row in result:
        if 'LG' in query: assert row['team']=='LG'
        if '홈런' in query: assert float(row['HR'])>=20
        if '타율' in query: assert float(row['AVG'])>=.3
        if 'ERA' in query: assert float(row['ERA'])<=3.5 and row['position_group']=='Pitcher'


@pytest.mark.parametrize('query',['수비가 좋은 선수','LG 또는 KIA 타자','외계인 홈런 20개 이상','LG 타자 홈런 20개 이상 연봉 10억 이하'])
def test_search_unsupported_is_not_silently_ignored(repo,query):
    with pytest.raises(QueryError): search_players(repo,query)


def test_external_collections_chunking_and_merge(repo,store):
    a,b='KBO-53123','KBO-52605'
    doc={'page_id':777,'title':'테스트 외부 문서','url':'https://example.org/test',
         'text':'테스트 문서 내용입니다. '*150,'query':'테스트','license':'test fixture','collected_at':'test'}
    before=store.external(a).count()
    store.index_documents(a,[doc]);count=store.external(a).count()
    store.index_documents(a,[doc]);assert store.external(a).count()==count
    store.index_documents(b,[dict(doc,text='다른 선수 전용 문서')])
    assert store.external(a).name!=store.external(b).name
    assert all(m['player_id']==a for m in store.external(a).get()['metadatas'])
    result=store.retrieve(a,'테스트 내용')
    assert result[0]['source_type']=='선수 메타데이터'
    assert result[0]['id']==a
    assert 1<len(result)<=store.settings.top_k+1
    assert len({s['text'] for s in result})==len(result)
    store.index_documents(a,[dict(doc,text='짧게 수정')])
    assert store.external(a).count()==before+1


def test_actual_langgraph_and_citations(repo,store):
    class Fake:
        def invoke(self,prompt):
            assert 'KBO-53123' in prompt and '선수 메타데이터' in prompt
            return SimpleNamespace(content='선수의 시즌과 소속은 CSV에 있습니다. [근거 1]')
    pipeline=RAGPipeline(repo,store,Fake())
    assert {'retrieve','generate'}.issubset(pipeline.graph.get_graph().nodes)
    result=pipeline.ask('KBO-53123','배경 자료를 알려줘')
    assert result['route']=='RAG' and result['mode']=='llm'
    used=cited_sources(result['answer'],result['sources'])
    assert len(used)==1 and used[0][1]['id']=='KBO-53123'
    assert cited_sources('인용 없음',result['sources'])==[]
    assert cited_sources('[근거 999]',result['sources'])==[]
    assert len(cited_sources('[근거 1, 2] [근거 1]',result['sources']))==2


def test_invalid_citation_and_no_key(repo,store):
    class Fake:
        def invoke(self,prompt): return SimpleNamespace(content='없는 주장 [근거 999]')
    result=RAGPipeline(repo,store,Fake()).ask('KBO-53123','배경 설명')
    assert '확인되지' in result['answer']
    result=RAGPipeline(repo,store).ask('KBO-53123','배경 설명')
    assert result['mode']=='offline' and '키가 없어' in result['answer']


def test_collector_three_prompts_own_priority_cache(repo,store,tmp_path):
    calls=[]
    class Model:
        def invoke(self,prompt):
            calls.append(prompt)
            if '검색어를 최대' in prompt:
                return SimpleNamespace(content='{"queries":[]}')
            return SimpleNamespace(content='{"page_ids":[]}')
    class Wiki:
        searches=0;fetches=0
        def search(self,q):
            self.searches+=1
            return [{'page_id':42,'title':'오스틴 (야구 선수)','snippet':'야구 선수'}]
        def fetch_page(self,title):
            self.fetches+=1
            return {'page_id':42,'title':title,'url':'https://example.org/fixture','text':'짧은 자체 문서'}
    wiki=Wiki();collector=DocumentCollector(repo,store,Model(),wiki,tmp_path/'cache.json')
    first=collector.collect('KBO-53123','성장 배경')
    assert first['documents']==1 and wiki.searches==1 and wiki.fetches==1
    model_calls=len(calls)
    second=collector.collect('KBO-53123','성장 배경')
    assert second['cached']==1 and wiki.searches==1 and wiki.fetches==1
    assert len(calls)==model_calls  # 재질문 때 검색어가 변하는 LLM 호출부터 생략합니다.
    assert any('문헌 선별' in prompt for prompt in calls)
    assert store.external('KBO-53123').get(where={'document_id':'42'})['documents']==['짧은 자체 문서']


@pytest.fixture(scope='module')
def grid_cache(repo):
    return build_cache(PlayerRepository())


@pytest.mark.parametrize('difficulty',['쉬움','보통','어려움'])
@pytest.mark.parametrize('seed',range(10))
def test_grid_all_cells_solvable_with_nine_distinct_players(repo,grid_cache,difficulty,seed):
    repo=PlayerRepository()
    grid=generate_grid(grid_cache,difficulty,seed)
    from kbo.career import career_data
    data=career_data(repo)
    assert len(grid['solution'])==9 and len(set(grid['solution'].values()))==9
    for i,row in enumerate(grid['rows']):
        for j,col in enumerate(grid['columns']):
            candidates=grid['candidates'][f'{i},{j}'];assert {'쉬움':20,'보통':10,'어려움':5}[difficulty]<=len(candidates)
            assert difficulty!='어려움' or len(candidates)>=5
            for pid in candidates:
                assert player_matches(repo,pid,row,data) and player_matches(repo,pid,col,data)
    game=GridGame(grid)
    for cell,pid in grid['solution'].items():
        i,j=map(int,cell.split(','));assert game.submit(repo,i,j,pid)[0]
    assert len(game.answers)==9 and game.score>0
    assert not game.submit(repo,0,0,grid['solution']['0,0'])[0]


def test_grid_bad_answer_score_hint_and_cache(repo,grid_cache,tmp_path):
    repo=PlayerRepository()
    path=tmp_path/'cache.json';path.write_text('{"version":0}',encoding='utf-8')
    assert load_cache(repo,path)['csv_sha256']==grid_cache['csv_sha256']
    game=GridGame(generate_grid(grid_cache,'보통',1))
    assert not game.submit(repo,0,0,'unknown-id')[0] and game.mistakes==1
    game.hint(0,0,repo);game.hint(0,0,repo);assert len(game.hints)==1
    pid=game.grid['solution']['0,0'];assert game.submit(repo,0,0,pid)[0]
    assert game.score==game.earned['0,0']-20
    assert not game.submit(repo,0,1,pid)[0]

@pytest.mark.parametrize('difficulty',['쉬움','보통','어려움'])
@pytest.mark.parametrize('style',['팀 × 기록','팀·포지션 × 기록'])
def test_grid_styles(grid_cache,difficulty,style):
    grid=generate_grid(grid_cache,difficulty,seed=23,style=style)
    conditions=grid['rows']+grid['columns']
    assert sum(c['kind'].startswith('franchise') for c in conditions)>=2
    assert any(c['kind']=='career_stat' for c in conditions)
    assert any(c['kind'] in ('award','allstar','trait','birth_decade') for c in conditions)
    assert all(c['kind']!='position' for c in conditions)
    assert len(set(grid['solution'].values()))==9


def test_router_comparative_korean():
    assert query_router('오스틴과 김도영 중 누가 홈런이 많아?')=='COMPARE'

@pytest.mark.parametrize('field,value',[('H','abc'),('AVG','NaN'),('HR','-1'),('IP','40.3'),('ERA','inf')])
def test_validator_bad_values_do_not_crash(repo,tmp_path,field,value):
    rows=[dict(r) for r in repo.rows]
    index=67 if field in ('IP','ERA') else 0
    rows[index][field]=value
    path=tmp_path/'bad_value.csv'
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    result=validate(path)
    assert not result['ok'] and result['errors']


def test_named_players_cannot_leak_selected_player_answer(repo,store):
    pipeline=RAGPipeline(repo,store)
    assert '먼저 선택' in pipeline.ask('KBO-53123','김도영 배경은?')['answer']
    result=pipeline.ask('KBO-53123','오스틴과 김도영 홈런 알려줘')
    assert result['route']=='COMPARE' and 'HR: 41' in result['answer'] and 'HR: 45' in result['answer']


def test_empty_evidence_never_calls_model(repo,store):
    class EmptyStore:
        def retrieve(self,pid,question): return []
    class Never:
        def invoke(self,prompt): raise AssertionError('근거 없이 생성했습니다.')
    result=RAGPipeline(repo,EmptyStore(),Never()).ask('KBO-53123','배경은?')
    assert result['mode']=='no_evidence' and '확인되지' in result['answer']


def test_era_label_is_not_confused_with_unsupported_career_aggregation(repo):
    answer,_=stat_answer(repo,'KBO-54640','평균자책점은?')
    assert 'ERA:' in answer and '지원하지' not in answer
    answer,_=stat_answer(repo,'KBO-54640','통산 평균자책점은?')
    assert 'ERA: 자료 없음' in answer and '지원하지' not in answer
    answer,_=compare_players(repo,'KBO-54640','KBO-56531','통산 평균자책점 비교')
    assert '자료 없음' in answer


def test_manual_wiki_collection_without_llm(repo,store):
    class Wiki:
        def fetch_page(self,title):
            return {'page_id':9876,'title':title,'url':'https://ko.wikipedia.org/wiki/test',
                    'text':'사용자 선택 문서 테스트 본문'}
    result=DocumentCollector(repo,store,None,Wiki()).collect_title('KBO-52605','선택 문서')
    assert result['selection_mode']=='사용자 직접 선택'
    assert store.external('KBO-52605').get(where={'document_id':'9876'})['documents']==['사용자 선택 문서 테스트 본문']
