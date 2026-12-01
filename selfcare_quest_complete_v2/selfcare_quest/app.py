import csv
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
import requests

from questions import QUESTION_BANK, STAGES

APP_DIR = Path(__file__).parent
IMAGE_DIR = APP_DIR / "images"
RECORD_DIR = APP_DIR / "records"
RECORD_DIR.mkdir(exist_ok=True)

ENEMY_IMAGES = {
    "grassland": IMAGE_DIR / "slime.png",
    "forest": IMAGE_DIR / "wolf.png",
    "dragon": IMAGE_DIR / "dragon.png",
}

st.set_page_config(
    page_title="セルフケアクエスト",
    page_icon="🛡️",
    layout="centered",
    initial_sidebar_state="collapsed",
)

if "participant_id" not in st.session_state:
    st.session_state.participant_id = str(uuid.uuid4())[:8]

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@400;500;700;900&display=swap');
html, body, [class*="css"] { font-family: 'Zen Maru Gothic', sans-serif; }
.block-container { max-width: 850px; padding-top: 1.5rem; padding-bottom: 3rem; }
.main-title { text-align:center; font-size:2.25rem; font-weight:900; color:#236b4a; margin-bottom:0; }
.sub-title { text-align:center; color:#64748b; margin-top:0.15rem; margin-bottom:1.4rem; }
.stage-panel { border:1px solid rgba(120,130,140,.25); border-radius:18px; padding:16px; margin:10px 0; background:rgba(120,130,140,.06); }
.danger-panel { background:linear-gradient(145deg,#250707,#650d16); color:#fff; border:2px solid #ef4444; border-radius:18px; padding:20px; text-align:center; }
.danger-text { color:#ff4545; font-weight:900; font-size:2.2rem; letter-spacing:.12em; }
.hp-label { display:flex; justify-content:space-between; font-weight:700; margin-bottom:4px; }
.small-note { color:#64748b; font-size:.85rem; }
</style>
""", unsafe_allow_html=True)


def init_state():
    defaults = {
        "screen": "home",
        "mode": "all",
        "mode_label": "全ステージ通しプレイ",
        "selected_stage_name": STAGES["grassland"]["name"],
        "stage_index": 0,
        "stage_order": [],
        "stage_questions": [],
        "q_index": 0,
        "answers": [],
        "stage_results": [],
        "player_hp": 100,
        "participant_id": str(uuid.uuid4())[:8],
        "participant_id_input": "",
        "session_id": str(uuid.uuid4()),
        "question_started": None,
        "last_feedback": None,
        "stage_correct": 0,
        "run_started": None,
        "results_written": set(),
        "last_answered_key": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_state()


def now_iso():
    return datetime.now(timezone.utc).isoformat()
def send_to_google_sheets(row):
    try:
        url = st.secrets["SHEETS_WEBHOOK_URL"]

        data = {
            "participant_id": row["participant_id"],
            "datetime": row["recorded_at"],
            "stage": row["stage_name"],
            "question_id": row["question_id"],
            "answer": row["selected_option"],
            "correct": row["is_correct"],
        }

        response = requests.post(
            url,
            json=data,
            timeout=20
        )
        response.raise_for_status()

        return True

    except Exception as e:
        print(f"Google Sheetsへの送信エラー: {e}")
        return False

def current_stage_id():
    return st.session_state.stage_order[st.session_state.stage_index]


def current_question_key():
    return f"{st.session_state.session_id}_{current_stage_id()}_{st.session_state.q_index}"


def append_csv(path: Path, fieldnames, rows):
    if not rows:
        return
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerows(rows)


def save_answer_record(row):
    fields = [
        "session_id", "participant_id", "recorded_at", "stage_id", "stage_name",
        "question_id", "question_text", "selected_option", "correct_option",
        "is_correct", "response_seconds", "hp_after_answer",
    ]
    append_csv(RECORD_DIR / "answers.csv", fields, [row])


def save_stage_result(result):
    written = st.session_state.results_written
    if result["stage_id"] in written:
        return
    fields = [
        "session_id", "participant_id", "started_at", "finished_at", "stage_id",
        "stage_name", "correct_count", "question_count", "clear", "remaining_hp",
    ]
    append_csv(RECORD_DIR / "results.csv", fields, [result])
    written.add(result["stage_id"])
    st.session_state.results_written = written


def load_stage():
    stage_id = current_stage_id()
    config = STAGES[stage_id]
    bank = QUESTION_BANK[stage_id]
    if len(bank) < config["draw_count"]:
        raise ValueError(f"{config['name']}の問題数が出題数より少なくなっています。")
    st.session_state.stage_questions = random.sample(bank, config["draw_count"])
    st.session_state.q_index = 0
    st.session_state.stage_correct = 0
    st.session_state.player_hp = 100
    st.session_state.last_feedback = None
    st.session_state.question_started = time.time()
    st.session_state.last_answered_key = None
    st.session_state.screen = "danger" if stage_id == "dragon" else "battle"


def reset_run(mode, selected_stage=None):
    st.session_state.mode = mode
    st.session_state.stage_order = [selected_stage] if mode == "single" else list(STAGES.keys())
    st.session_state.stage_index = 0
    st.session_state.stage_results = []
    st.session_state.answers = []
    st.session_state.results_written = set()
    st.session_state.player_hp = 100
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.run_started = now_iso()
    load_stage()


def start_new_run():
    participant_id = st.session_state.get(
        "participant_id_input", ""
    ).strip()

    if not participant_id:
        st.session_state.state.start_warning = True
        return
    
    st.session_state.participant_id = participant_id
    st.session_state.start_warning = False

    if st.session_state.mode_label == "ステージを選んでプレイ":
        selected = next(
            key for key, value in STAGES.items()
            if value["name"] == st.session_state.selected_stage_name
        )
        reset_run("single", selected)
    else:
        reset_run("all")


def finish_stage():
    stage_id = current_stage_id()
    cfg = STAGES[stage_id]
    correct = st.session_state.stage_correct
    count = cfg["draw_count"]
    result = {
        "session_id": st.session_state.session_id,
        "participant_id": st.session_state.participant_id,
        "started_at": st.session_state.run_started,
        "finished_at": now_iso(),
        "stage_id": stage_id,
        "stage_name": cfg["name"],
        "correct_count": correct,
        "question_count": count,
        "clear": correct >= cfg["required_correct"],
        "remaining_hp": st.session_state.player_hp,
    }
    st.session_state.stage_results.append(result)
    save_stage_result(result)
    st.session_state.screen = "stage_result"


def submit_answer():
    if st.session_state.screen != "battle":
        return
    stage_id = current_stage_id()
    cfg = STAGES[stage_id]
    q = st.session_state.stage_questions[st.session_state.q_index]
    qkey = current_question_key()
    if st.session_state.last_answered_key == qkey:
        return
    selected = st.session_state.get(f"choice_{qkey}")
    if selected not in q["choices"]:
        return
    elapsed = round(time.time() - (st.session_state.question_started or time.time()), 2)
    correct = selected == q["answer"]
    if correct:
        st.session_state.stage_correct += 1
    else:
        st.session_state.player_hp = max(0, st.session_state.player_hp - cfg["damage"])
    row = {
        "session_id": st.session_state.session_id,
        "participant_id": st.session_state.participant_id,
        "recorded_at": now_iso(),
        "stage_id": stage_id,
        "stage_name": cfg["name"],
        "question_id": q["id"],
        "question_text": q["question"],
        "selected_option": selected,
        "correct_option": q["answer"],
        "is_correct": correct,
        "response_seconds": elapsed,
        "hp_after_answer": st.session_state.player_hp,
    }
    st.session_state.answers.append(row)
    save_answer_record(row)
    send_to_google_sheets(row)
    st.session_state.last_answered_key = qkey
    st.session_state.last_feedback = {
        "correct": correct,
        "choice": selected,
        "question": q,
        "damage": 0 if correct else cfg["damage"],
    }
    st.session_state.question_started = None
    st.session_state.screen = "feedback"


def next_question():
    if st.session_state.screen != "feedback":
        return
    cfg = STAGES[current_stage_id()]
    st.session_state.q_index += 1
    if st.session_state.q_index >= cfg["draw_count"]:
        finish_stage()
    else:
        st.session_state.question_started = time.time()
        st.session_state.last_feedback = None
        st.session_state.last_answered_key = None
        st.session_state.screen = "battle"


def start_dragon_battle():
    if st.session_state.screen == "danger":
        st.session_state.screen = "battle"
        st.session_state.question_started = time.time()


def advance_stage():
    if st.session_state.stage_index + 1 < len(st.session_state.stage_order):
        st.session_state.stage_index += 1
        load_stage()
    else:
        st.session_state.screen = "final"


def return_home():
    st.session_state.screen = "home"
    st.session_state.stage_order = []
    st.session_state.stage_questions = []
    st.session_state.last_feedback = None
    st.session_state.question_started = None


def render_hp(hp):
    st.markdown(
        f'<div class="hp-label"><span>❤️ プレイヤー HP</span><span>{hp} / 100</span></div>',
        unsafe_allow_html=True,
    )
    st.progress(max(0, min(100, hp)) / 100)


def render_source(q):
    source = q.get("source") or {}
    if not source:
        st.warning("この問題の出典情報が未登録です。研究利用前に確認してください。")
        return
    with st.expander("📚 この問題の出典・参考資料", expanded=True):
        st.markdown(f"**資料名：** {source.get('title', '未登録')}")
        st.markdown(f"**発行機関：** {source.get('organization', '未登録')}")
        st.markdown(f"**この問題との関連：** {source.get('relevance', '未記載')}")
        url = source.get("url", "")
        if url:
            st.markdown(f"[参考資料を開く]({url})")
        st.caption("※出典候補を付与した段階です。研究参加者への公開前に、指導教員と資料・設問・解説の対応を最終確認してください。")


def show_home():
    st.markdown('<div class="main-title">🛡️ セルフケアクエスト</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">ゲームで楽しく学ぶヘルスリテラシー</div>', unsafe_allow_html=True)
    st.info("健康情報を読み解きながら、モンスターたちに挑戦しよう！")
    st.text_input(
        "研究用の匿名ID（例：P001）",
        key="participant_id_input",
        help="氏名やメールアドレスは入力しないでください。",
    )
    st.radio(
        "遊び方を選択",
        ["全ステージ通しプレイ", "ステージを選んでプレイ"],
        key="mode_label",
    )
    labels = [cfg["name"] for cfg in STAGES.values()]
    st.selectbox("挑戦するステージ（ステージ選択時のみ使用）", labels, key="selected_stage_name")
    st.markdown("#### ステージと討伐条件")
    for sid, cfg in STAGES.items():
        st.markdown(
            f'''<div class="stage-panel"><b>{cfg['emoji']} {cfg['name']}：{cfg['enemy']}</b><br>
            出題数：{cfg['draw_count']}問 ／ 討伐条件：{cfg['draw_count']}問中{cfg['required_correct']}問以上正解
            <div class="small-note">不正解時のダメージ：{cfg['damage']} HP</div></div>''',
            unsafe_allow_html=True,
        )
    st.caption("※ドラゴンの城は3問全問正解が必要です。")
    if st.session_state.get("start_warning"):
        st.warning("匿名の参加者IDを入力してください。")
    st.button("冒険を始める！", type="primary", use_container_width=True, on_click=start_new_run)


def show_danger():
    st.markdown('''<div class="danger-panel"><div class="danger-text">⚠ DANGER ⚠</div>
    <div style="font-size:1.05rem;font-weight:700;letter-spacing:.2em;">WARNING!!</div>
    <div style="font-size:1.4rem;font-weight:900;">DRAGON BOSS BATTLE</div>
    <p>強大な敵が現れた……</p></div>''', unsafe_allow_html=True)
    image_path = ENEMY_IMAGES["dragon"]
    if image_path.exists():
        st.image(str(image_path), use_container_width=True)
    st.markdown("### 🏰 最終討伐条件")
    st.error("3問全問正解で討伐成功。1問でも間違えるとプレイヤーHPが0になり、討伐失敗！")
    st.markdown("**覚悟を決めろ。最後の戦いが始まる！**")
    st.button("BATTLE START!", type="primary", use_container_width=True, on_click=start_dragon_battle)


def show_battle():
    stage_id = current_stage_id()
    cfg = STAGES[stage_id]
    q = st.session_state.stage_questions[st.session_state.q_index]
    st.markdown(f"## {cfg['emoji']} {cfg['name']}")
    st.markdown(f"**敵：{cfg['enemy']}**　|　問題 {st.session_state.q_index + 1} / {cfg['draw_count']}")
    image_path = ENEMY_IMAGES[stage_id]
    if image_path.exists():
        st.image(str(image_path), use_container_width=True)
    else:
        st.warning(f"敵画像が見つかりません：{image_path.name}")
    render_hp(st.session_state.player_hp)
    st.progress((st.session_state.q_index) / cfg["draw_count"])
    st.markdown("---")
    st.markdown(f"### Q{st.session_state.q_index + 1}. {q['question']}")
    st.caption("正しいと思うものを1つ選んでください。")
    qkey = current_question_key()
    choice_key = f"choice_{qkey}"
    if st.session_state.question_started is None:
        st.session_state.question_started = time.time()
    st.radio(
        "選択肢",
        list(q["choices"].keys()),
        format_func=lambda x: f"{x}. {q['choices'][x]}",
        key=choice_key,
    )
    st.button("回答する", type="primary", use_container_width=True, on_click=submit_answer)


def show_feedback():
    stage_id = current_stage_id()
    cfg = STAGES[stage_id]
    fb = st.session_state.last_feedback
    q = fb["question"]
    if fb["correct"]:
        st.success("⚔️ 正解！敵に攻撃を命中させた！")
    else:
        st.error(f"💥 不正解……プレイヤーは{fb['damage']}ダメージを受けた！")
    render_hp(st.session_state.player_hp)
    st.markdown(f"**正解：{q['answer']}**")
    st.markdown("#### 解説")
    for letter in ["A", "B", "C", "D"]:
        explanation = q["explanations"].get(letter, "解説未登録")
        label = "正解" if letter == q["answer"] else "この選択肢のポイント"
        st.markdown(f"**{letter}. {label}：** {explanation}")
    render_source(q)
    st.button("次へ", type="primary", use_container_width=True, on_click=next_question)


def show_stage_result():
    result = st.session_state.stage_results[-1]
    cfg = STAGES[result["stage_id"]]
    image_path = ENEMY_IMAGES[result["stage_id"]]
    if image_path.exists():
        st.image(str(image_path), use_container_width=True)
    if result["clear"]:
        st.success(f"🎉 討伐成功！ {cfg['enemy']}を倒した！")
        st.balloons()
    else:
        st.error(f"💀 討伐失敗…… {cfg['enemy']}を倒せなかった。")
    st.metric("正解数", f"{result['correct_count']} / {result['question_count']}")
    st.metric("残りHP", f"{result['remaining_hp']} / 100")
    st.markdown(f"**討伐条件：{cfg['required_correct']}問以上正解**")
    button_label = "次のステージへ" if st.session_state.stage_index + 1 < len(st.session_state.stage_order) else "最終結果を見る"
    st.button(button_label, type="primary", use_container_width=True, on_click=advance_stage)


def show_final():
    st.markdown("## 🏆 冒険結果")
    cleared = sum(1 for r in st.session_state.stage_results if r["clear"])
    total_correct = sum(r["correct_count"] for r in st.session_state.stage_results)
    total_questions = sum(r["question_count"] for r in st.session_state.stage_results)
    st.metric("討伐した敵", f"{cleared} / {len(st.session_state.stage_results)}")
    st.metric("総合正解数", f"{total_correct} / {total_questions}")
    for r in st.session_state.stage_results:
        st.write(f"{'✅' if r['clear'] else '❌'} {r['stage_name']}：{r['correct_count']}/{r['question_count']}問正解")
    st.info("プレイ記録は records フォルダにCSV形式で保存されています。")
    st.button("タイトルに戻る", use_container_width=True, on_click=return_home)


screen = st.session_state.screen
if screen == "home":
    show_home()
elif screen == "danger":
    show_danger()
elif screen == "battle":
    show_battle()
elif screen == "feedback":
    show_feedback()
elif screen == "stage_result":
    show_stage_result()
elif screen == "final":
    show_final()
