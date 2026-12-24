"""흰색 배경·네이비 포인트·직각 모서리로 공통 화면을 통일합니다."""
import html
import streamlit as st

NAVY='#102A43'
CSS='''
<style>
/* 폰트를 프로젝트에서 직접 제공해 외부 폰트 서버 연결 없이도 같은 글꼴을 씁니다. */
@font-face {font-family:'Pretendard';src:url('app/static/fonts/PretendardVariable.woff2') format('woff2');font-weight:100 900;font-style:normal;font-display:swap;}
html,body,[data-testid="stAppViewContainer"],.stApp {background:#FFFFFF;color:#172B4D;font-family:'Pretendard','Malgun Gothic','Apple SD Gothic Neo',sans-serif;}
[data-testid="stAppViewContainer"] :is(h1,h2,h3,h4,h5,h6,p,a,label,button,input,textarea,select) {font-family:'Pretendard','Malgun Gothic','Apple SD Gothic Neo',sans-serif;}
*,*::before,*::after {border-radius:0!important;box-shadow:none!important;text-shadow:none!important;}
[data-testid="stAppViewContainer"] *,[data-testid="stHeader"] {background-image:none!important;}
[data-testid="stHeader"] {background:#FFFFFF;}
.block-container {max-width:1240px;padding-top:2rem;padding-bottom:4rem;}
h1,h2,h3 {color:#102A43;letter-spacing:-.04em;font-weight:800!important;}
h1 {font-size:2.7rem!important;} h2 {font-size:1.7rem!important;}
.brand {display:flex;align-items:center;gap:12px;background:#102A43;border-bottom:4px solid #54799A;padding:24px;margin-bottom:20px;}
.brand-mark {display:flex;align-items:center;justify-content:center;width:42px;height:42px;background:#D7E5F2;color:#102A43;font-size:24px;font-weight:900;}
.brand-name {font-size:25px;font-weight:850;letter-spacing:-1px;color:#fff;}
.brand-sub {margin-left:auto;color:#C3D4E5;font-size:11px;letter-spacing:2px;}
.eyebrow {font-size:11px;font-weight:750;letter-spacing:2px;color:#3D5873;margin-top:26px;}
.intro {font-size:15px;color:#61758A;line-height:1.7;margin-bottom:24px;}
.summary-tile {background:#F5F6F8;border:1px solid #B3C6D8;border-left:4px solid #102A43;padding:17px 20px;margin-bottom:18px;}
.summary-value {font-size:27px;font-weight:800;color:#102A43;line-height:1.2;}
.summary-label {font-size:12px;color:#425C76;margin-top:8px;}
[role="tablist"] {gap:0;border-bottom:2px solid #102A43;background:#F4F5F7;}
[role="tab"] {font-size:16px;font-weight:700;padding:15px 28px;background:#F4F5F7;color:#243F5C;}
[role="tab"][aria-selected="true"] {color:#fff;background:#102A43;}
[data-baseweb="tab-highlight"] {background:#102A43;height:3px;}
[data-testid="stTextInput"] input {min-height:46px;background:#fff;color:#172B4D;}
/* 검색·질문 입력창은 같은 진한 네이비 테두리로 구분합니다. */
[data-testid="stTextInputRootElement"], [data-testid="stTextArea"] [data-baseweb="textarea"], [data-testid="stChatInput"] {border:2px solid #102A43!important;}
[data-testid="stTextInputRootElement"]:focus-within, [data-testid="stTextArea"] [data-baseweb="textarea"]:focus-within, [data-testid="stChatInput"]:focus-within {border-color:#06172C!important;outline:1px solid #06172C;outline-offset:1px;}
[data-testid="stButton"] button {min-height:42px;font-weight:650;border:1px solid #CCD5DF;}
[data-testid="stButton"] button[kind="primary"] {background:#102A43;border-color:#102A43;color:#fff;}
[data-testid="stButton"] button:hover {border-color:#102A43;color:#102A43;background:#F0F4F8;}
.roster-head {color:#294563;font-size:12px;padding:12px 0;border-bottom:2px solid #102A43;margin-top:10px;}
[class*="st-key-rosteritem_"] {background:#F5F8FB;border-bottom:1px solid #C2D0DE;padding:6px 12px;}
[class*="st-key-rosteritem_"] [data-testid="stButton"] button {border:0;justify-content:flex-start;padding-left:0;background:#F5F8FB;color:#102A43;font-size:16px;}
.roster-cell {font-size:14px;color:#52687E;padding-top:11px;}
.tag {display:inline-block;border:1px solid #D5DDE5;padding:4px 8px;font-size:11px;font-weight:650;color:#52687E;}
.source-note {background:#F5F6F8;font-size:12px;color:#344F6A;line-height:1.7;border-left:4px solid #102A43;padding:14px 16px;margin:20px 0;}
.photo-placeholder {height:160px;width:140px;background:#EFF3F6;display:flex;justify-content:center;align-items:center;color:#7A8C9E;font-size:36px;font-weight:800;border:1px solid #DCE3E9;}
.matchup-item {border-top:1px solid #DFE5EB;padding:14px 0;}
.matchup-item strong {color:#102A43;}
.bingo-label {height:72px;display:flex;align-items:center;justify-content:center;text-align:center;padding:8px;font-size:14px;font-weight:750;background:#102A43;color:white;border:1px solid white;}
.bingo-row {height:116px;background:#C9D9E9;color:#102A43;border:1px solid #D5DFE8;}
.st-key-bingo_board {gap:0!important;}
.st-key-bingo_board [data-testid="stHorizontalBlock"] {gap:0!important;flex-wrap:nowrap!important;flex-direction:row!important;}
.st-key-bingo_board [data-testid="stColumn"] {min-width:0!important;max-width:none!important;width:0!important;flex:1 1 0!important;}
.st-key-bingo_board [data-testid="stVerticalBlock"] {gap:0!important;}
.st-key-bingo_board [data-testid="stButton"] button {width:100%;height:116px;border:1px solid #92A9C0;font-size:24px;background:#F0F5FA;color:#102A43;}
.bingo-panel {padding:18px;border:1px solid #A4B9CE;background:#DCE7F1;color:#294563;font-size:14px;line-height:1.7;}
[data-testid="stCaptionContainer"] {color:#415A74;}
footer {visibility:hidden;}
[class*="st-key-rosteritem_"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap!important;}
[class*="st-key-rosteritem_"] [data-testid="stColumn"] {min-width:0!important;}
@media(max-width:640px) {.brand-sub{display:none}.block-container{padding-left:14px;padding-right:14px}h1{font-size:2rem!important}.bingo-label{font-size:11px}.bingo-row,.st-key-bingo_board [data-testid="stButton"] button{height:90px;font-size:17px}}

.hero-title {font-size:clamp(32px,5vw,62px);font-weight:750;letter-spacing:-3px;line-height:1.35;margin:28px 0 16px;color:#102A43;}
.hero-title strong {display:inline-block;background:#102A43;color:white;padding:0 12px;transform:rotate(-3deg);margin-left:8px;border-bottom:5px solid #E05248;}
.hero-ticket {display:inline-block;color:#102A43;border:1px solid #102A43;padding:5px 12px;font-size:11px;letter-spacing:2px;transform:rotate(-3deg);}
.brand {background:white;padding:12px 0;border-bottom:3px solid #102A43;}
.brand-name {color:#102A43;font-size:30px;}.brand-mark {background:#102A43;color:white;transform:rotate(-5deg);border-bottom:3px solid #E05248;}
.brand-sub {color:#5F6B7A;}.summary-tile {background:white;border:1px solid #D9DEE5;border-top:4px solid #102A43;}
[class*="st-key-rosteritem_"] {background:white;border:1px solid #DCE1E7;border-left:4px solid #102A43;padding:12px;margin-bottom:12px;}
[class*="st-key-rosteritem_"] [data-testid="stButton"] button {background:white;}
[data-testid="stForm"]:has(.st-key-player_search) {border:0!important;padding:12px 0!important;}
[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stHorizontalBlock"] {align-items:flex-end;}
[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stTextInputRootElement"] {height:64px!important;min-height:64px!important;border:2px solid #102A43!important;}
[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stTextInput"] input {height:100%!important;min-height:0!important;font-size:22px!important;border:0!important;}
[data-testid="stForm"]:has(.st-key-player_search) .react-aria-ComboBox [role="group"] {height:64px!important;}
[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stFormSubmitButton"] button {height:64px;width:100%;background:#102A43;color:white;}
.data-footer {border-top:1px solid #DDE2E8;margin-top:48px;padding-top:14px;color:#6D7784;font-size:11px;line-height:1.8;}
.pitch-score {display:inline-block;padding:5px 10px;border:1px solid #102A43;color:#102A43;font-size:12px;}
@media(max-width:640px) {.hero-title {letter-spacing:-1px}[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stHorizontalBlock"]{gap:6px;flex-wrap:wrap}[data-testid="stForm"]:has(.st-key-player_search) [data-testid="stTextInput"] input{font-size:17px!important}.brand-sub{display:none}}

.brand a {color:inherit;text-decoration:none;}.brand a:hover {text-decoration:underline;}.brand-name:focus-visible,.brand-sub a:focus-visible{outline:2px solid #102A43;outline-offset:4px}
.team-card {padding:14px 4px;border-bottom:1px solid #DCE1E7;}.team-rank {font-size:25px;font-weight:850;color:#102A43;}
/* 이름 띠 높이를 먼저 비웁니다. 사진은 남은 영역에서 비율을 유지해 최대한 키우므로 잘리지 않습니다. */
.st-key-bingo_board [data-testid="stButton"] button {overflow:hidden;box-sizing:border-box;min-width:0;}
.st-key-bingo_board button [data-testid="stMarkdownContainer"] {width:100%;min-width:0;max-height:100%;overflow:hidden;}
.st-key-bingo_board button p {display:flex;flex-direction:column;align-items:center;justify-content:center;margin:0!important;font-size:14px;line-height:20px;max-width:100%;overflow:hidden;}
.st-key-bingo_board button p br {display:none;}
.st-key-bingo_board button:has(img) {position:relative;isolation:isolate;padding:0!important;font-size:14px!important;}
.st-key-bingo_board button:has(img)>div,.st-key-bingo_board button:has(img) [data-has-shortcut],.st-key-bingo_board button:has(img) [data-testid="stMarkdownContainer"] {width:100%;height:100%;}
.st-key-bingo_board button:has(img) p {height:100%;box-sizing:border-box;justify-content:flex-end;padding:0 4px 3px!important;color:#FFFFFF!important;font-weight:750;}
.st-key-bingo_board button img {display:block;position:absolute;inset:0 0 26px;height:calc(100% - 26px)!important;max-height:none!important;width:100%!important;max-width:none!important;object-fit:contain;object-position:center center;margin:0!important;z-index:-2;}
.st-key-bingo_board button:has(img)::after {content:'';position:absolute;left:0;right:0;bottom:0;height:26px;background:#102A43;z-index:-1;}
.st-key-bingo_answer_panel {min-height:340px;}
.hero-play {display:inline-block;color:inherit;text-decoration:none;cursor:pointer;}
.hero-play:hover strong {background:#243F5C;}
.hero-play:focus-visible {outline:2px solid #102A43;outline-offset:6px;}
[class*="st-key-team_"] button p {display:flex;align-items:center;justify-content:flex-start;gap:10px;}
[class*="st-key-team_"] button img {width:44px!important;height:44px!important;max-width:none!important;max-height:none!important;object-fit:contain;margin:0!important;flex-shrink:0;}
@media(max-width:640px){.brand-sub{display:block!important;font-size:10px;letter-spacing:0}.brand{gap:7px}.brand-name{font-size:22px}.brand-mark{width:30px;height:32px}[class*="st-key-team_"] button img{width:30px!important;height:30px!important}[class*="st-key-team_"] button p{gap:4px}}
</style>
'''

def esc(value):
    return html.escape(str(value),quote=True)


def apply_theme():
    st.markdown(CSS,unsafe_allow_html=True)
    st.markdown('<div class="brand"><div class="brand-mark">A</div><a class="brand-name" href="?view=home" data-allkbo-nav="home">Allkbo</a><nav class="brand-sub"><a href="?view=home" data-allkbo-nav="home">구단·선수</a> · <a href="?view=records" data-allkbo-nav="records">선수 기록</a> · <a href="?view=bingo" data-allkbo-nav="bingo">크보빙고</a></nav></div>',unsafe_allow_html=True)


def tile(label,value):
    st.markdown(f'<div class="summary-tile"><div class="summary-value">{esc(value)}</div><div class="summary-label">{esc(label)}</div></div>',unsafe_allow_html=True)


def condition_label(condition):
    if condition['kind']=='career_stat':
        direction='이하' if condition.get('op')=='le' else '이상'
        if condition['metric'] in ('AVG','WPCT'):
            name='타율' if condition['metric']=='AVG' else '승률'
            return f"통산 {name} {condition['value']:.3f} {direction}"
        aliases={'HR':'홈런','H':'안타','RBI':'타점','SB':'도루','W':'승','SV':'세이브','HLD':'홀드','SO':'탈삼진','IP':'이닝','G':'경기'}
        return '통산 '+f"{condition['value']:,}"+' '+aliases.get(condition['metric'],condition['metric'])+' '+direction
    if condition['kind']!='stat':
        return condition['label']
    aliases={'HR':'홈런','H':'안타','RBI':'타점','SB':'도루','AVG':'타율','W':'승리',
             'SV':'세이브','HLD':'홀드','IP':'이닝','ERA':'평균자책점','G':'경기'}
    value=condition['value']
    formatted=f'{value:.3f}' if condition['metric']=='AVG' else f'{value:g}'
    return f"{aliases.get(condition['metric'],condition['metric'])} {formatted} {'이상' if condition['op']=='ge' else '이하'}"


def portrait(photo,name,compact=False):
    """사진은 no-referrer로 읽고, 원문 이미지가 막히면 다른 원문 또는 이니셜로 대체합니다."""
    from pathlib import Path
    from .config import ROOT
    local=photo.get('local_photo','')
    if local:
        path=(ROOT/local).resolve()
        if path.is_relative_to((ROOT/'data/photos').resolve()) and path.is_file():
            st.image(str(path),width=72 if compact else 140)
            return
    import json
    from streamlit.components.v1 import html as component_html
    # 공식 프로필이 명시한 사진만 사용하며 다른 서비스의 추정 URL은 만들지 않습니다.
    sources=[photo['photo_url']]
    encoded=json.dumps(list(dict.fromkeys(sources))).replace('<','\\u003c')
    width,height=(72,82) if compact else (140,160)
    component_html(f"""<div style="width:{width}px;height:{height}px;position:relative;background:#F4F5F7;border:1px solid #A4B9CE;font-family:'Malgun Gothic',sans-serif;display:flex;align-items:center;justify-content:center;color:#294563;font-size:36px;font-weight:800;box-sizing:border-box">
    <span>{esc(name[:1])}</span><img id="portrait" alt="{esc(name)} 선수 사진" referrerpolicy="no-referrer" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border:0;border-radius:0;box-shadow:none" /></div>
    <script>const sources={encoded};const image=document.getElementById('portrait');let index=0;
    image.onerror=()=>{{index++;if(index<sources.length)image.src=sources[index];else image.style.display='none';}};
    image.src=sources[0];</script>""",height=height+4,scrolling=False)


def bingo_player_label(photo,name):
    """Markdown 이미지를 버튼 안에 넣습니다. 바깥 열/패널에 사진을 따로 띄우지 않습니다."""
    import base64
    from pathlib import Path
    from .config import ROOT
    if not photo:return name
    url=photo.get('photo_url','')
    if photo.get('local_photo'):
        path=(ROOT/photo['local_photo']).resolve()
        if path.is_relative_to((ROOT/'data/photos').resolve()) and path.is_file():
            url='data:image/jpeg;base64,'+base64.b64encode(path.read_bytes()).decode()
    if not (url.startswith('https://') or url.startswith('data:image/')):return name
    # 닫는 괄호를 인코딩하여 외부 URL이 Markdown 링크 문법을 깨뜨리지 않게 합니다.
    url=url.replace(')','%29').replace('(','%28')
    return f'![선수 사진]({url})  \n{name}'
