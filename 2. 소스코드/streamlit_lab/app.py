"""Allkbo: 선수 이름 검색 → 시즌별 상세 기록 / 실제 CSV 기반 크보빙고."""
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import math
import streamlit as st
from kbo.config import Settings, get_model
from kbo.data import PlayerRepository, fingerprint,repository_fingerprint, HITTER_STATS, PITCHER_STATS
from kbo.catalog import find_players, folded, season_records, ProfileRepository, MatchupRepository, team_order, player_debut_label
from kbo.ui import apply_theme, esc, tile, condition_label, portrait, bingo_player_label
from kbo.grid import load_cache, generate_grid, GridGame, CACHE_VERSION, DIFFICULTY_MIN_CANDIDATES, DIFFICULTY_MAX_CANDIDATES, candidate_range_label
from kbo.citations import cited_sources
from kbo.services import search_players,compare_players,QueryError,tokenize_query
from kbo.career import career_data,data_hash
from kbo.teams import standings,ancestors,franchise,current_order
from kbo.team_logos import team_button_label
from kbo.presentation import display_rows,LABELS as COLUMN_LABELS


@st.cache_resource
def get_repository(csv_hash,csv_path):
    # CSV를 갱신하면 캐시 키가 바뀌어 목록과 기록을 다시 읽습니다.
    repo=PlayerRepository(csv_path)
    # 출처별 기록을 허용합니다. UI는 CSV 검증을 통과한 실제 확보 자료를 읽습니다.
    return repo


@st.cache_resource
def rag_resources(backend,db_path):
    # 선수 목록/빙고는 Chroma나 LLM 초기화 실패와 무관하게 사용할 수 있습니다.
    from kbo.vector_store import VectorStore
    return VectorStore(),get_model()


def back_to_list():
    st.session_state.pop('active_player',None)
    st.session_state['roster_page']=0


def go_home():
    back_to_list()
    st.session_state.pop('selected_team',None)
    st.session_state['roster_filters']=('','전체','전체',False)
    st.session_state['roster_team']='전체';st.session_state['roster_group']='전체'
    st.session_state['player_search']='';st.session_state['include_history']=False


def open_player(pid):
    st.session_state['active_player']=pid
    st.rerun()


def render_sources(answer,sources):
    used=cited_sources(answer,sources)
    if not used:
        st.caption('답변에 인용된 근거가 없습니다.')
        return
    with st.expander(f'사용한 근거 {len(used)}건'):
        for number,source in used:
            st.markdown(f"**[근거 {number}] {source['title']}** · {source['source_type']}")
            if source['url'].startswith('https://'):
                st.link_button('원문 보기',source['url'])
            else:
                st.caption('원문: '+source['url'])
            st.text(source['text'])


def select_team(team):
    # 버튼 콜백은 다음 렌더 전에 실행되므로 검색 필터 위젯 상태를 안전하게 바꿀 수 있습니다.
    st.session_state['selected_team']=team;st.session_state['roster_team']=team
    st.session_state['roster_filters']=('','전체',team,False)
    st.session_state['roster_group']='전체';st.session_state['player_search']=''
    st.session_state['include_history']=False;st.session_state['roster_page']=0


def render_teams(repo):
    st.subheader('구단 순위')
    st.caption('2026 정규시즌 · 2026-10-22 공개 보관본 기준. 실시간 순위는 아닙니다.')
    for team in standings():
        cols=st.columns([.6,2.2,2,2])
        cols[0].markdown(f'<div class="team-rank">{team["rank"]}</div>',unsafe_allow_html=True)
        with cols[1]:
            st.button(team_button_label(team['team']),key='team_'+team['team'],width='stretch',on_click=select_team,args=(team['team'],))
        cols[2].write(f"{team['W']}승 {team['D']}무 {team['L']}패")
        cols[3].write('승률 '+team['PCT'])
    if standings():st.caption('순위 출처: '+__import__('json').loads((__import__('kbo.config',fromlist=['ROOT']).ROOT/'data/team_standings.json').read_text(encoding='utf-8-sig'))['source_url'])


def render_roster(repo):
    # form 안에 검색창·유형·팀·버튼을 배치해 제출할 때만 검색합니다.
    with st.form('player_search_form'):
        fields=st.columns([4.5,1.3,1.5,1])
        with fields[0]:
            typed=st.text_input('선수 검색',placeholder='누구의 기록을 볼까요?',key='player_search')
        with fields[1]:
            chosen_group=st.selectbox('선수 유형',['전체','타자','투수'],key='roster_group')
        with fields[2]:
            chosen_team=st.selectbox('소속 팀',['전체']+team_order(repo),key='roster_team')
        with fields[3]:
            submitted=st.form_submit_button('검색',type='primary',width='stretch')
        history=st.checkbox('이전 시즌 선수 포함',value=False,key='include_history')
    if submitted:
        if chosen_team=='전체':st.session_state.pop('selected_team',None)
        else:st.session_state['selected_team']=chosen_team
        st.session_state['roster_filters']=(typed,chosen_group,chosen_team,history)
        back_to_list()
    query,group,team,include_history=st.session_state.get('roster_filters',('','전체','전체',False))
    found=find_players(repo,query,group,team,active_only=not include_history)
    st.caption(f'선수 {len(found):,}명 · 현재 10개 구단 우선 · 이름을 눌러 선수별 기록 보기')
    selected=st.session_state.get('selected_team')
    if selected:
        if st.button('← 구단 순위',key='back_teams',on_click=go_home):st.rerun()
        st.subheader(selected+' 선수')
        st.caption('함께 보는 전신 구단: '+' → '.join(ancestors(selected)))
    sort_options=['홈런','안타','도루','타율','승리','세이브','탈삼진','출전 경기']
    sort_label=st.selectbox('선수 정렬 기록',sort_options,key='roster_sort_metric')
    sort_metrics={'홈런':'HR','안타':'H','도루':'SB','타율':'AVG','승리':'W','세이브':'SV','탈삼진':'SO','출전 경기':'G'}
    metric=sort_metrics[sort_label]
    ranks={team:i for i,team in enumerate(current_order())}
    def rank_record(player):
        records=season_records(repo,player['player_id']);row=records[0]
        value=row.get(metric)
        if metric in ('HR','H','SB','AVG') and player['position']=='투수':value=''
        if metric in ('W','SV') and player['position']=='타자':value=''
        player['sort_value']=value or '—'
        return (0 if team!='전체' else ranks.get(franchise(player['team']),99),value in ('',None),-float(value or 0),player['player_id'])
    found.sort(key=rank_record)
    profiles=ProfileRepository()
    if not selected and not query and team=='전체':
        render_teams(repo);render_condition_search(repo);return
    if not found:
        st.info('검색 결과가 없습니다. 선수 이름의 일부나 팀 이름으로 다시 검색하세요.')
        return
    page_size=12
    total_pages=math.ceil(len(found)/page_size)
    page=min(st.session_state.get('roster_page',0),total_pages-1)
    st.session_state['roster_page']=page
    for player in found[page*page_size:(page+1)*page_size]:
        with st.container(key='rosteritem_'+player['player_id']):
            cols=st.columns([1,4.5,1.5,1.3])
            with cols[0]:
                photo=profiles.photo(player['player_id'])
                if photo:portrait(photo,player['name'],compact=True)
                else:st.markdown(f'<div class="photo-placeholder" style="width:72px;height:82px">{esc(player["name"][:1])}</div>',unsafe_allow_html=True)
            with cols[1]:
                if st.button(player['name']+' →',key='open_'+player['player_id'],width='stretch'):
                    open_player(player['player_id'])
                st.caption(player['latest_season']+' 시즌 · '+str(player['season_count'])+'개 시즌 기록 · '+sort_label+' '+player.get('sort_value','—'))
            for col,value in zip(cols[2:],[player['team'],player['position']]):
                col.markdown(f'<div class="roster-cell">{esc(value)}</div>',unsafe_allow_html=True)
    prev,caption,nxt=st.columns([1,3,1])
    with prev:
        if st.button('← 이전',disabled=page==0):
            st.session_state['roster_page']=page-1;st.rerun()
    caption.caption(f'{page+1} / {total_pages} 페이지')
    with nxt:
        if st.button('다음 →',disabled=page+1==total_pages):
            st.session_state['roster_page']=page+1;st.rerun()
    render_condition_search(repo)


def render_condition_search(repo):
    with st.expander('기록 조건으로 찾기'):
        from kbo.search_help import SEARCH_GUIDE,SEARCH_NOTE
        st.caption('자연어 검색: 출생연도 · 팀 · 시즌/통산 · 기록 순위 · 숫자 조건 · 수상')
        st.dataframe([{'조건':kind,'검색 예시':example} for kind,example in SEARCH_GUIDE],hide_index=True,width='stretch')
        st.caption(SEARCH_NOTE)
        with st.form('condition_search'):
            condition=st.text_input('자연어 기록 조건')
            run=st.form_submit_button('조건 검색')
        if run:
            try:
                st.caption('해석 단어: '+' / '.join(tokenize_query(condition)))
                results=search_players(repo,condition)
                if results:
                    st.dataframe(display_rows(results),hide_index=True,width='stretch')
                    if any('rank' in row for row in results):st.caption('확보 데이터 기준 순위입니다. 누락 수치·중복 합계가 불명확한 시즌은 제외합니다.')
                else:
                    st.info('조건에 맞는 기록이 없습니다.')
            except (QueryError,ValueError) as exc:
                st.warning(str(exc))


def render_matchups(repo,pid):
    st.subheader('상대전적')
    st.caption('직접 확보한 KBO 공식 타자 대 투수 원기록만 표시합니다.')
    left,right=st.columns(2)
    for col,title in [(left,'강한 상대'),(right,'약한 상대')]:
        with col:
            st.markdown('#### '+title)
            st.markdown('<div class="bingo-panel">공식 상대전적 원자료를 아직 확보하지 못했습니다.</div>',unsafe_allow_html=True)


def render_analysis(repo,pid,settings):
    with st.expander('두 선수 기록 비교'):
        ids=[p['player_id'] for p in find_players(repo) if p['player_id']!=pid]
        other=st.selectbox('비교 대상 선수',ids,format_func=lambda p:repo.players[p][0]['name']+' · '+p)
        question=st.text_input('비교할 시즌·지표',value='기록 비교')
        if st.button('두 선수 비교',disabled=not ids):
            try:
                answer,sources=compare_players(repo,pid,other,question)
                st.markdown(answer);render_sources(answer,sources)
            except QueryError:
                st.warning('한 번에 한 시즌을 지정하세요.')
    with st.expander('위키백과 자료 검색'):
        from kbo.collector import WikiClient,DocumentCollector
        query=st.text_input('위키 검색어',value=repo.players[pid][0]['name']+' 야구 선수',key='wiki_query_'+pid)
        if st.button('위키백과 검색'):
            try:
                with st.spinner('위키백과 검색 중...'):
                    st.session_state['wiki_candidates_'+pid]=WikiClient().search(query)
            except Exception:
                st.warning('검색에 실패했습니다. 네트워크와 연락처 설정을 확인하세요.')
        candidates=st.session_state.get('wiki_candidates_'+pid,[])
        if candidates:
            chosen=st.selectbox('색인할 위키 문서',range(len(candidates)),format_func=lambda i:candidates[i]['title'])
            st.write(candidates[chosen]['snippet'])
            if st.button('선택 문서 수집·색인'):
                try:
                    with st.spinner('본문 수집·색인 중...'):
                        store,model=rag_resources(settings.embedding_backend,str(settings.db_path))
                        result=DocumentCollector(repo,store,model).collect_title(pid,candidates[chosen]['title'])
                    st.success(f"{result['title']} · {result['chunks']}청크 수집 완료")
                except Exception:
                    st.warning('수집에 실패했습니다. 연결·임베딩 설정을 확인하세요.')
    st.subheader('기록 질문과 근거 해설')
    histories=st.session_state.setdefault('conversations',{})
    messages=histories.setdefault(pid,[])
    if st.button('이 선수 대화 지우기'):
        histories[pid]=[];st.rerun()
    for message in messages:
        with st.chat_message(message['role']):
            st.markdown(message['content'])
            if message['role']=='assistant':
                render_sources(message['content'],message.get('sources',[]))
    question=st.chat_input('이 선수의 기록이나 배경을 질문하세요',key='question_'+pid)
    if question:
        from kbo.pipeline import RAGPipeline
        from kbo.query_router import query_router
        try:
            with st.spinner('기록과 근거를 확인하고 있습니다...'):
                history=[{'role':m['role'],'content':m['content']} for m in messages]
                # 숫자 조회는 LLM·외부 API·벡터 색인 없이 CSV로만 처리합니다.
                if query_router(question)!='RAG':
                    pipeline=RAGPipeline(repo,None,None)
                else:
                    from kbo.collector import DocumentCollector
                    store,model=rag_resources(settings.embedding_backend,str(settings.db_path))
                    if not store.meta.get(ids=[pid])['ids']:
                        st.info('선수 메타데이터 색인이 없어 CSV 기록을 먼저 색인합니다.')
                        store.index_players(repo)
                    if model:
                        try:
                            DocumentCollector(repo,store,model).collect(pid,question)
                        except Exception:
                            st.warning('외부 자료 수집에 실패해 기존 자료만 사용합니다.')
                    pipeline=RAGPipeline(repo,store,model)
                result=pipeline.ask(pid,question,history)
            messages.extend([{'role':'user','content':question},
                             {'role':'assistant','content':result['answer'],'sources':result['sources']}])
            st.rerun()
        except QueryError:
            st.warning('한 번에 한 시즌을 지정하세요.')
        except Exception:
            st.warning('답변을 만들지 못했습니다. 데이터·색인·키 설정을 확인하세요.')


def render_detail(repo,pid,settings):
    if st.button('← 선수 목록',key='back_roster'):
        back_to_list();st.rerun()
    records=season_records(repo,pid);latest=records[0]
    profiles=ProfileRepository();photo=profiles.photo(pid)
    image,heading=st.columns([1,5])
    with image:
        if photo:
            portrait(photo,latest['name'])
            st.caption((photo.get('photo_credit','')+' · '+photo['photo_license']) if photo['photo_license'].startswith('CC ') else 'KBO·구단 프로필 이미지')
            st.link_button('사진 출처',photo['photo_source_url'])
        else:
            st.markdown(f'<div class="photo-placeholder">{esc(latest["name"][:1])}</div>',unsafe_allow_html=True)
            st.caption('확인된 선수 사진 없음')
    with heading:
        st.markdown('<div class="eyebrow">PLAYER RECORD</div>',unsafe_allow_html=True)
        st.title(latest['name'])
        st.caption(f"{latest['team']} · {'타자' if latest['position_group']=='Hitter' else '투수'} · 수집 시즌 {len({r['season'] for r in records})}개 · {records[-1]['season']}–{records[0]['season']}")
        st.caption('선수 ID: '+pid)
    metrics=['G','HR','AVG','OPS'] if latest['position_group']=='Hitter' else ['G','W','ERA','IP']
    for col,key in zip(st.columns(4),metrics):
        with col:
            tile(f"{latest['season']} {COLUMN_LABELS.get(key,key)}",latest.get(key) or '자료 없음')
    data=career_data(repo);total=data.record(pid)
    st.subheader('통산 기록')
    total_stats=HITTER_STATS if repo.primary_group(pid)=='Hitter' else PITCHER_STATS
    st.dataframe(display_rows([total],['G']+list(k for k in total_stats if k!='G')),hide_index=True,width='stretch')
    if total['missing']:
        st.caption('빈칸은 누락 시즌이 있는 항목입니다. 0으로 채우지 않습니다. 확인 하한: '+', '.join(k+' '+str(v) for k,v in total['lower_bounds'].items() if k in total['missing']))
    st.subheader('수상 기록·확인 포지션')
    birth=next((r.get('birth_date') for r in reversed(records) if r.get('birth_date')),None)
    st.caption('생년월일: '+(birth or '미확인'))
    st.caption('확인된 포지션: '+(' · '.join(sorted(data.positions[pid])) or '자료 없음'))
    from kbo.traits import evidence_rows
    if data.trait_sources[pid]:st.dataframe(evidence_rows(data,pid),hide_index=True,width='stretch')
    if data.awards[pid]:st.dataframe(display_rows(sorted(data.awards[pid],key=lambda a:-int(a['season'])),['season','award','position','team','source_url']),hide_index=True,width='stretch')
    else:st.caption('확보한 수상 기록이 없습니다. 수상 이력이 없다는 뜻은 아닙니다.')
    st.subheader('올스타 기록')
    from kbo.allstar import event_label
    if data.allstars[pid]:
        allstars=[dict(row,award=event_label(row['event'])) for row in sorted(data.allstars[pid],key=lambda r:-int(r['season']))]
        st.dataframe(display_rows(allstars,['season','award','team','source_url']),hide_index=True,width='stretch')
    else:st.caption('확보한 올스타 자료가 없습니다. 미선정·미수상을 뜻하지 않습니다.')
    st.caption('명단 선정은 실제 경기 출전을 뜻하지 않습니다. 확보하지 못한 연도는 횟수에 포함하지 않습니다.')
    st.subheader('시즌별 기록')
    st.caption('최신 시즌부터 표시합니다. 수집되지 않은 시즌과 누락된 수치는 채우지 않습니다.')
    available=sorted({r['position_group'] for r in repo.players[pid]})
    display_group=repo.primary_group(pid)
    if len(available)>1:
        display_group=st.radio('기록 유형',available,index=available.index(display_group),
                               format_func=lambda value:'타격 기록' if value=='Hitter' else '투구 기록',horizontal=True,key='record_type_'+pid)
        records=season_records(repo,pid,display_group)
    stats=HITTER_STATS if display_group=='Hitter' else PITCHER_STATS
    columns=['season','team','source_site']+[key for key in stats if any(r.get(key) for r in records)]
    if any(r.get('source_url') for r in records):
        columns.append('source_url')
    if any(r.get('snapshot_url') for r in records):
        columns.append('snapshot_url')
    table=display_rows(records,['season','team']+[key for key in stats if any(r.get(key) for r in records)])
    st.dataframe(table,hide_index=True,width='stretch',column_config={'source_url':st.column_config.LinkColumn('KBO 원문'),'snapshot_url':st.column_config.LinkColumn('수집 보관본')})
    st.caption('출처: '+ ' · '.join(dict.fromkeys(r.get('source_site','출처 미확인') for r in records)))
    for url in sorted({r.get('supplement_source_url') for r in records if r.get('supplement_source_url')}):st.caption('빈칸 보완 수치 원문: '+url)
    if display_group=='Pitcher':
        st.caption('투구 기록의 H·HR은 피안타·피홈런이며 SO는 탈삼진입니다.')
    if any(r.get('quality_notes','').startswith('원본 WHIP=0') for r in records):
        st.caption('일부 과거 시즌 WHIP은 원문의 값을 확인할 수 없어 비워 두었습니다.')
    render_matchups(repo,pid)
    st.divider()
    render_analysis(repo,pid,settings)


def new_bingo(repo,settings,difficulty,style,daily=False):
    if len(repo.players)<9:
        raise ValueError('서로 다른 선수 9명 이상의 공식 기록이 필요합니다.')
    cache=load_cache(repo,settings.cache_path)
    seed=None
    if daily:
        date=datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
        seed=int(hashlib.sha256((date+difficulty+style+cache['data_sha256']).encode()).hexdigest()[:16],16)
    game=GridGame(generate_grid(cache,difficulty,seed=seed,style=style))
    st.session_state['grid_game']=game
    st.session_state['active_cell']=None
    st.session_state['bingo_feedback']=None
    st.session_state.pop('bingo_photo_player',None)
    st.session_state['bingo_mode']='오늘의 빙고' if daily else '랜덤 빙고'
    return game


def select_bingo_cell(key,pid=None):
    # 콜백에서 상태를 먼저 바꾸면 새로 그릴 때 보드와 검색창이 동시에 갱신됩니다.
    if pid:st.session_state['bingo_photo_player']=pid
    else:
        st.session_state['active_cell']=key
        st.session_state.pop('bingo_photo_player',None)
    st.session_state['bingo_feedback']=None


def submit_bingo_answer(repo,row,col,pid):
    game=st.session_state['grid_game']
    correct,message=game.submit(repo,row,col,pid)
    st.session_state['bingo_feedback']={'ok':correct,'message':message}
    if correct:
        st.session_state['active_cell']=None
        st.session_state['bingo_photo_player']=pid


def show_bingo_hint(repo,row,col):
    message=st.session_state['grid_game'].hint(row,col,repo)
    st.session_state['bingo_feedback']={'ok':True,'message':message}


@st.fragment
def render_bingo(repo,settings):
    # 검색 입력은 빙고 영역만 갱신해 전체 페이지의 스크롤 위치가 밀리지 않게 합니다.
    st.markdown('<div class="eyebrow">NINE CELLS. NINE PLAYERS.</div>',unsafe_allow_html=True)
    st.title('크보빙고')
    st.markdown('<div class="intro">행과 열의 조건을 모두 만족하는 선수를 찾아보세요.<br>횟수 제한 없이 도전하세요. 오답은 -10점, 한 선수는 한 번만. 빈칸을 누르면 선수 이름으로 답을 검색할 수 있습니다.</div>',unsafe_allow_html=True)
    controls=st.columns([1.5,1,1])
    style='구단·통산·수상·출생'
    with controls[0]:
        difficulty=st.selectbox('난이도',['쉬움','보통','어려움'],index=2)
    try:
        with controls[1]:
            random_clicked=st.button('새 랜덤 빙고',width='stretch',type='primary')
        with controls[2]:
            daily_clicked=st.button('오늘의 빙고',width='stretch')
        current=st.session_state.get('grid_game')
        stale=current and (current.grid.get('version')!=CACHE_VERSION or current.grid.get('difficulty')!=difficulty or current.grid.get('minimum_candidates')!=DIFFICULTY_MIN_CANDIDATES[difficulty] or current.grid.get('maximum_candidates')!=DIFFICULTY_MAX_CANDIDATES[difficulty] or current.grid.get('data_sha256')!=data_hash(repo) or any(c['kind']=='position' for c in current.grid['columns']))
        if random_clicked or daily_clicked or current is None or stale:
            with st.spinner('정답이 있는 9칸을 만들고 있습니다...'):
                new_bingo(repo,settings,difficulty,style,daily=daily_clicked or (bool(stale) and not random_clicked and st.session_state.get('bingo_mode')=='오늘의 빙고'))
    except Exception:
        if len(repo.players)<9:
            st.info(f'직접 확보한 공식 기록은 현재 {len(repo.players)}명입니다. 크보빙고는 서로 다른 정답 선수 9명을 확보하면 열립니다.')
        else:
            st.info('선택한 조건으로 서로 다른 정답 9명을 만들 수 없습니다. 다른 조건을 선택하세요.')
        return
    game=st.session_state['grid_game']
    metrics=st.columns(3)
    for col,label,value in zip(metrics,['맞힌 칸','오답 횟수','점수'],[f'{len(game.answers)} / 9',game.mistakes,game.score]):
        with col:
            tile(label,value)
    st.caption(f"{st.session_state.get('bingo_mode','랜덤 빙고')} · {game.grid['difficulty']} · {game.grid.get('style','랜덤')} · 칸마다 {candidate_range_label(game.grid['difficulty'])}")
    board,answer_panel=st.columns([2.2,1],gap='large')
    with board:
        with st.container(key='bingo_board'):
            headings=st.columns([.9,1,1,1])
            headings[0].markdown('<div class="bingo-label">ALLKBO<br>⚾</div>',unsafe_allow_html=True)
            for col,condition in zip(headings[1:],game.grid['columns']):
                col.markdown(f'<div class="bingo-label">{esc(condition_label(condition))}</div>',unsafe_allow_html=True)
            for i,row in enumerate(game.grid['rows']):
                columns=st.columns([.9,1,1,1])
                columns[0].markdown(f'<div class="bingo-label bingo-row">{esc(condition_label(row))}</div>',unsafe_allow_html=True)
                for j,col in enumerate(columns[1:]):
                    key=f'{i},{j}';pid=game.answers.get(key)
                    label=bingo_player_label(ProfileRepository().photo(pid),repo.players[pid][0]['name']) if pid else '＋'
                    active=st.session_state.get('active_cell')==key
                    with col:
                        with st.container(key=f'bingo_cell_{i}_{j}'):
                            if active or pid:
                                color='#E8EFF5' if pid else '#102A43';text='#102A43' if pid else '#FFFFFF'
                                st.markdown(f'<style>.st-key-bingo_cell_{i}_{j} button{{background:{color}!important;color:{text}!important;}}</style>',unsafe_allow_html=True)
                            st.button(label,key=f'cell_{i}_{j}',width='stretch',disabled=game.finished and not pid,
                                      on_click=select_bingo_cell,args=(key,pid))
    with answer_panel,st.container(key='bingo_answer_panel'):
        active=st.session_state.get('active_cell')
        if game.finished:
            st.subheader('빙고 완료' if len(game.answers)==9 else '게임 종료')
            st.write(f'{len(game.answers)}칸 정답 · 최종 {game.score}점')
            if st.button('정답 예시 보기'):
                for cell,pid in game.grid['solution'].items():
                    i,j=map(int,cell.split(','))
                    st.caption(f'{i+1}행 {j+1}열 · {repo.players[pid][0]["name"]}')
            st.caption('새 랜덤 빙고로 다시 도전해 보세요.')
        elif active is None:
            st.markdown('<div class="bingo-panel"><strong>빈칸을 선택하세요.</strong><br>이름을 검색하고 선수를 선택하면 정답을 제출합니다. 오답은 10점 차감되며 횟수 제한 없이 다시 시도할 수 있습니다.</div>',unsafe_allow_html=True)
        else:
            i,j=map(int,active.split(','))
            st.subheader(f'{i+1}행 · {j+1}열')
            st.write(condition_label(game.grid['rows'][i])+' × '+condition_label(game.grid['columns'][j]))
            query=st.text_input('정답 선수 검색',placeholder='선수 이름 입력',key='bingo_search_'+active)
            if query.strip():
                matches=find_players(repo,query)
                normalized_query=folded(query)
                exact=[player for player in matches if folded(player['name'])==normalized_query]
                partial=[player for player in matches if folded(player['name'])!=normalized_query]
                visible=exact+partial[:max(0,6-len(exact))]
                if not matches:
                    st.caption('일치하는 선수가 없습니다.')
                for player in visible:
                    st.button(f"{player['name']} · {player_debut_label(repo,player['player_id'])} · {player['team']} · {player['position']}",key='guess_'+player['player_id'],width='stretch',
                              on_click=submit_bingo_answer,args=(repo,i,j,player['player_id']))
                if len(matches)>len(visible):
                    st.caption('이름을 더 입력해 결과를 좁혀 주세요.')
                if matches:st.caption('데뷔연도가 미확인인 선수는 확보한 시즌 중 가장 이른 연도를 ‘첫 기록’으로 표시합니다.')
            st.button('전체 후보 힌트 (-10점)',key='hint_'+active,on_click=show_bingo_hint,args=(repo,i,j))
    feedback=st.session_state.get('bingo_feedback')
    if feedback:
        (st.success if feedback['ok'] else st.warning)(feedback['message'])
    with st.expander('크보빙고 규칙과 데이터 기준'):
        st.write('현재 10개 구단의 소속 경험(전신 구단 포함), 통산 기록·수상·출생연도·포지션 조건을 행과 열에 무작위로 섞습니다. 팀 조건 하나에는 한 팀만 묻고 같은 팀을 반복 출제하지 않습니다. 수상은 그 구단에서 받았을 필요가 없습니다. 수치 조건은 이상입니다. 통산 누락은 0으로 채우지 않으며 확인된 하한이 이미 기준 이상이면 정답으로 인정합니다. 수상·올스타 횟수는 이력이 있는 선수의 확보 자료 기준으로 표시합니다.')
        st.write('각 칸의 두 조건을 동시에 만족하는 선수가 쉬움 20명 이상, 보통 10명 이상, 어려움 5명 이상인 문제만 생성합니다. 서로 다른 9명으로 완주 가능해야 하며, 같은 지표를 중복 배치하지 않습니다. 투수의 단일 손 조건은 좌투/우투, 타자의 단일 타석 조건은 좌타/우타이며, 두 값이 확인되면 우투좌타 같은 조합을 우선 출제합니다. 양타는 확인된 경우에만 유지합니다. 포지션은 통산 수비 출장 경기 수(G)가 가장 많은 실제 포지션을 투수·내야수·외야수·포수로 분류합니다. 통산 활동 기간의 수비 자료가 부족하거나 서로 다른 분류가 최다 동률이면 추정하지 않습니다. 출신 고등학교·드래프트·1차 지명 조건은 빙고에서 제외합니다. 통산 타율은 타자만 대상으로 타수 제한 없이 안타 합계 ÷ 타수 합계로 판정합니다. 미확인 속성은 추정하지 않습니다.')
        st.write('횟수 제한은 없습니다. 9칸을 모두 맞히면 완료됩니다. 기본 100점 + 100/후보 수, 난이도 배수 1/1.5/2. 오답 -10점, 힌트 -10점이며 음수 점수도 표시합니다. 희소성은 전체 이용자의 정답률이 아니라 수집 데이터의 후보 수 기준입니다.')
    if game.answers:
        with st.expander('내 정답의 기록 근거'):
            for cell,pid in game.answers.items():
                i,j=map(int,cell.split(','))
                data=career_data(repo)
                st.write(f'{i+1}행 {j+1}열 · {repo.players[pid][0]["name"]}')
                st.write('구단 이력: '+' · '.join(sorted(data.franchises(pid))))
                current=data.dominant_position_sources.get(pid)
                if current:
                    st.markdown(f"포지션: **{current['position']}** · [KBO 수비 기록]({current['source_url']})")
                    st.caption(f"통산 최다 수비 출장: {', '.join(current['leading_positions'])} · {current['leading_games']}경기 ({current['career_start']}~{current['career_end']})")
                    st.dataframe([{'포지션':p,'수비 출장 경기':g} for p,g in current['position_games'].items()],hide_index=True)
                from kbo.traits import evidence_rows
                if data.trait_sources[pid]:st.dataframe(evidence_rows(data,pid),hide_index=True)
                # 타율 조건에 쓰인 실제 타격 통산과 투구 통산을 구분해 근거로 보여 줍니다.
                for group in ('Hitter','Pitcher'):
                    record=data.totals.get((pid,group))
                    if record is None:continue
                    cols=['name','team','position_group','H','AB','AVG','HR','RBI','SB'] if group=='Hitter' else ['name','team','position_group','W','L','WPCT','SV','HLD','IP','SO','ERA']
                    st.dataframe(display_rows([record],cols),hide_index=True)
                birth=next((r.get('birth_date') for r in repo.players[pid] if r.get('birth_date')),None)
                if birth:st.caption('생년월일: '+birth)
                if data.awards[pid]:st.dataframe(display_rows(sorted(data.awards[pid],key=lambda a:-int(a['season'])),['season','award','position','team','source_url']),hide_index=True)
                if data.allstars[pid]:
                    from kbo.allstar import event_label
                    st.dataframe(display_rows([dict(r,award=event_label(r['event'])) for r in sorted(data.allstars[pid],key=lambda a:-int(a['season']))],['season','award','team','source_url']),hide_index=True)


def main():
    st.set_page_config(page_title='Allkbo',page_icon='⚾',layout='wide')
    apply_theme()
    try:
        settings=Settings()
        repo=get_repository(repository_fingerprint(settings.csv_path),str(settings.csv_path))
    except Exception:
        st.error('선수 데이터를 열 수 없습니다. data/players.csv를 확인하세요.')
        st.stop()
    from kbo.navigation import navigation_event
    action=navigation_event()
    if action:
        st.session_state['main_tabs']='크보빙고' if action=='bingo' else '선수 기록'
        if action=='home':
            go_home()
    tabs=st.tabs(['선수 기록','크보빙고'],key='main_tabs',on_change='rerun')
    with tabs[0]:
        st.markdown('<div class="hero-ticket">RECORDS / PLAY / REPEAT ⚾</div>',unsafe_allow_html=True)
        st.markdown('<div class="hero-title">선수의 기록을 보고, <a class="hero-play" href="?view=bingo" data-allkbo-nav="bingo" aria-label="크보빙고 풀자"><strong>풀자</strong></a></div>',unsafe_allow_html=True)
        st.markdown('<div class="intro">이름으로 찾고, 기록으로 알아보세요.<br>선수 목록에서 이름을 누르면 수집된 시즌 기록과 상대전적을 확인할 수 있습니다.</div>',unsafe_allow_html=True)
        pid=st.session_state.get('active_player')
        if pid and pid in repo.players:
            render_detail(repo,pid,settings)
        else:
            render_roster(repo)
    with tabs[1]:
        render_bingo(repo,settings)
    years=sorted({r['season'] for r in repo.rows})
    period=(years[0]+'–'+years[-1]) if years else '없음'
    st.markdown(f'<div class="data-footer">기록: KBO 기록·공개 보관본·위키백과 수상/수치 보완 · 선수 {len(repo.players):,}명 / {len(repo.rows):,}행 / {esc(period)} 시즌<br>최신 확보 시즌의 현재 10개 구단 선수를 우선 표시합니다. 공개 보관본은 행별 원문·보관본 주소로 구분하며 실시간 엔트리 명단은 아닙니다.<br>사진: KBO·구단 공식 원문 이미지 연결 · 구단 마크: 네이버 스포츠, 각 구단 권리 보유 · 확보된 시즌 기록만 표시하며 공식 사이트 전체 전수 수집본은 아닙니다.</div>',unsafe_allow_html=True)
    from kbo.baseball import render_baseball
    render_baseball()


if __name__=='__main__':
    main()
