import telebot
from telebot import types
import requests
import json
import time
import logging
import os
import re
import unicodedata
import html
import threading
import sys

# ==========================================
# ⚙️ الإعدادات
# ==========================================
def _load_dotenv():
    """يقرا ملف .env جنب البوت (لو موجود) من غير مكتبات إضافية."""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        if not os.path.exists(path):
            path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line: continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if not os.environ.get(k):   # متغير البيئة الحقيقي له الأولوية، والفاضي بيتعوّض من الملف
                        os.environ[k] = v.strip().strip('"').strip("'")
    except Exception:
        pass

_load_dotenv()

BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "9225271411:AAGBYP8QaQqp5BjL3_8Dl3GSoQbOYmIIbvI").strip()
OWNER_ID = int(os.environ.get("OWNER_ID") or "9166252307")
OWNER_IDS = [int(x) for x in re.split(r"[,\s]+", os.environ.get("OWNER_IDS", str(OWNER_ID))) if x.strip()]   # كل مالك بيشوف لوحته بس، ومش بيظهر للتاني في أي قايمة


def is_owner(uid):
    try:
        return int(uid) in OWNER_IDS
    except Exception:
        return False


OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "@hfjdvsksv")
OWNER_USERNAME_TG = OWNER_USERNAME.lstrip("@") # يوزر حسابك للتوجيه للشراء

CHANNEL_USERNAME = os.environ.get("CHANNEL_USERNAME", "")      # مفيش قناة اشتراك
WELCOME_IMG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "welcome.jpg")   # صورة الترحيب

BASE = "https://egy.app.spx-learning-square.com"
SUBJECT = 7
QUREO_BASE = "https://me-tp.qureo.education"
QUREO_PORTAL = "https://me-portal.qureo.education"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
USERS = {}

# ==========================================
# 🌐 جلسة اتصال مرنة: إعادة محاولة تلقائية + مهلة قابلة للتعديل (تشتغل على أي استضافة)
# بتحترم متغيرات HTTP_PROXY / HTTPS_PROXY لو الاستضافة محتاجة بروكسي.
# ==========================================
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:
    Retry = None

HTTP_TIMEOUT = int(os.environ.get("HTTP_TIMEOUT", "30"))

def make_session():
    sess = requests.Session()
    if Retry is not None:
        try:
            retry = Retry(total=4, connect=4, read=3, backoff_factor=0.7,
                          status_forcelist=(429, 500, 502, 503, 504),
                          allowed_methods=None, respect_retry_after_header=True)
        except TypeError:  # urllib3 قديمة
            retry = Retry(total=4, connect=4, read=3, backoff_factor=0.7,
                          status_forcelist=(429, 500, 502, 503, 504), method_whitelist=None)
        ad = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=50)
        sess.mount("https://", ad); sess.mount("http://", ad)
    return sess


# ==========================================
# 💾 حفظ وتحميل المستخدمين والإحصائيات والفرص والحظر
# ==========================================
# يخلّي كل الملفات (max.json وغيره) تتقرا من فولدر البوت مهما كان مكان التشغيل في الاستضافة
try:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    os.chdir(BASE_DIR)
except Exception:
    BASE_DIR = os.getcwd()
for _f in ("max.json", "javascript_final_db.json", "study_data.json", "answers_by_level.json"):
    if not os.path.exists(os.path.join(BASE_DIR, _f)):
        print(f"⚠️ ملف ناقص جنب البوت: {_f}  (ارفع فولدر bot كله مش bot.py لوحده)  — المسار: {BASE_DIR}")

DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
try: os.makedirs(DATA_DIR, exist_ok=True)
except Exception: DATA_DIR = BASE_DIR
USERS_FILE = os.path.join(DATA_DIR, "users_db.json")

def load_db():
    try:
        if os.path.exists(USERS_FILE):
            with open(USERS_FILE, "r", encoding="utf-8") as f: 
                data = json.load(f)
                if "users" not in data: data["users"] = []
                if "success" not in data: data["success"] = 0
                if "failed" not in data: data["failed"] = 0
                if "credits" not in data: data["credits"] = {}
                if "banned" not in data: data["banned"] = {}
                return data
    except: pass
    return {"users": [], "success": 0, "failed": 0, "credits": {}, "banned": {}}

DB_LOCK = threading.RLock()

def save_db(data):
    try:
        with DB_LOCK:
            tmp = USERS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, USERS_FILE)
    except: pass

DB = load_db()
DB.setdefault("settings", {})
DB["settings"].setdefault("channel", CHANNEL_USERNAME)
DB["settings"].setdefault("force_sub", False)        # الاشتراك الإجباري على كل الأزرار
DB["settings"].setdefault("maintenance", False)     # وضع الصيانة
DB["settings"].setdefault("admins", [])             # أدمنز إضافيين
DB["settings"].setdefault("free_trial", True)       # المحاولة المجانية شغالة؟
DB["settings"].setdefault("free_attempts", 1)       # عدد المحاولات المجانية
DB["settings"].setdefault("free_chapters", 3)       # عدد الفصول في كل محاولة مجانية
DB["settings"].setdefault("native_colors", True)    # الأزرار الملونة الأصلية (style)
DB["settings"].setdefault("buy_text", "")           # فاضية = الرسالة الافتراضية
DB.setdefault("info", {})        # اسم/يوزر/انضمام/آخر ظهور
DB.setdefault("blocked", {})     # اللي سابوا البوت
DB.setdefault("trial_used", {})  # كام محاولة مجانية استخدمها كل مستخدم
DB.setdefault("vip_until", {})   # تاريخ انتهاء اشتراك VIP المؤقت
DB.setdefault("ustats", {})      # إحصائيات كل مستخدم (محاولات / نجاح) للمسابقة
DB["settings"].setdefault("contest_text", "")   # نص المسابقة (الأدمن يقدر يغيره)

def is_admin(uid):
    try:
        return is_owner(uid) or int(uid) in [int(x) for x in DB["settings"].get("admins", [])]
    except Exception:
        return False


# ==========================================
# 💎 نظام الاشتراكات والمحاولة المجانية (يتحكم فيه الأدمن من /admin)
# ==========================================
DEFAULT_BUY_TEXT = (
    "⚠️ <b>عذراً يا صديقي!</b>\n\n"
    "لقد استنفدت المحاولة المجانية المتاحة لك.\n"
    "<i>(المحاولة المجانية: حل {chapters} فصول فقط من منصة واحدة)</i>\n\n"
    "💳 <b>متاح شراء الأداة وتفعيل المحاولات فوراً:</b>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "🐍 بايثون (Qureo): <b>50 ج</b>\n"
    "💰 الثقافة المالية (SPX): <b>50 ج</b>\n"
    "☕ جافا سكريبت (Qureo): <b>50 ج</b>\n\n"
    "🔥 <b>عرض خاص:</b> جافا + الثقافة + بايثون معاً بـ <b>100 ج فقط!</b>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "👇 اضغط على زر <b>OWNER</b> أدناه للتواصل مع المالك وتفعيل حسابك:"
)

SUB_CACHE = {}          # uid -> وقت آخر تحقق ناجح (يوفر طلبات get_chat_member)
SUB_CACHE_TTL = 120


def user_plan(cid):
    """
    بيرجّع (النوع, تفاصيل):
      admin  → أدمن (بدون حدود)
      vip    → اشتراك VIP (التفاصيل = وقت الانتهاء أو None لو دائم)
      paid   → عنده فرص مدفوعة (التفاصيل = العدد)
      trial  → محاولة مجانية (التفاصيل = عدد الفصول المسموحة)
      none   → مفيش رصيد
    """
    if is_admin(cid):
        return ("admin", None)
    k = str(cid)
    st = DB["settings"]
    cr = DB["credits"].get(k)
    if cr == "max":
        until = DB["vip_until"].get(k)
        if until and until < time.time():            # اشتراك منتهي
            DB["credits"][k] = 0
            DB["vip_until"].pop(k, None)
            save_db(DB)
            cr = 0
        else:
            return ("vip", until)
    if isinstance(cr, int) and cr > 0:
        return ("paid", cr)
    if (cr is None and st.get("free_trial", True)
            and DB["trial_used"].get(k, 0) < int(st.get("free_attempts", 1))):
        return ("trial", int(st.get("free_chapters", 3)))
    return ("none", None)


def consume_attempt(cid, plan):
    with DB_LOCK:
        kind = plan[0]
        k = str(cid)
        if kind == "paid":
            cur = DB["credits"].get(k)
            if isinstance(cur, int) and cur > 0:
                DB["credits"][k] = cur - 1
        elif kind == "trial":
            DB["trial_used"][k] = DB["trial_used"].get(k, 0) + 1
        save_db(DB)


def trial_footer(plan):
    if plan[0] != "trial":
        return ""
    return T("trial_footer", chapters=plan[1])


def plan_text(cid):
    kind, d = user_plan(cid)
    if kind == "admin":
        return "👑 أدمن — بدون حدود"
    if kind == "vip":
        left = ""
        if d:
            days = max(0, int((d - time.time()) // 86400))
            left = f" (باقي {days} يوم)"
        return "💎 اشتراك VIP" + (left if d else " دائم")
    if kind == "paid":
        return f"🎟 رصيدك: {d} فرصة"
    if kind == "trial":
        return f"🎁 معاك محاولة مجانية: حل {d} فصول من منصة واحدة"
    return "🔒 مفيش رصيد — تواصل مع المالك للتفعيل"


def show_buy(cid, message_id=None):
    n = DB["settings"].get("free_chapters", 3)
    text = (DB["settings"].get("buy_text") or DEFAULT_BUY_TEXT).replace("{chapters}", str(n))
    markup = _kbn([BT("buy_owner", url=f"https://t.me/{owner_tg()}")], [BT("buy_stats", "my_stats")])
    if message_id:
        try:
            bot.edit_message_caption(caption=text, chat_id=cid, message_id=message_id,
                                     reply_markup=markup, parse_mode="HTML")
            return
        except Exception:
            pass
    try:
        bot.send_message(cid, text, reply_markup=markup, parse_mode="HTML")
    except Exception:
        pass


def _gate_say(cid, call, text):
    try:
        if call:
            bot.answer_callback_query(call.id, text, show_alert=True)
        else:
            bot.send_message(cid, text)
    except Exception:
        pass


def user_gate(cid, call=None):
    """
    البوابة اللي كل زر ورسالة بتعدّي عليها: حظر ← صيانة ← اشتراك القناة.
    الأدمن بيعدّي دايمًا. True = مسموح.
    """
    if is_admin(cid):
        return True
    if DB["banned"].get(str(cid)):
        _gate_say(cid, call, T("alert_banned"))
        return False
    if DB["settings"].get("maintenance"):
        _gate_say(cid, call, T("alert_maint"))
        return False
    if not check_subscription(cid):
        if call:
            _gate_say(cid, call, T("alert_sub"))
        send_subscribe_msg(cid)
        return False
    return True


# ==========================================
# 🛡️ التحقق من الاشتراك
# ==========================================
def check_subscription(user_id):
    if is_admin(user_id):                       # الأدمن مستثنى
        return True
    if not DB.get("settings", {}).get("force_sub", False):
        return True
    if not DB.get("settings", {}).get("channel", CHANNEL_USERNAME):      # مفيش قناة = مفيش اشتراك إجباري
        return True
    hit = SUB_CACHE.get(int(user_id))
    if hit and time.time() - hit < SUB_CACHE_TTL:
        return True
    channel = DB.get("settings", {}).get("channel", CHANNEL_USERNAME)
    try:
        member = bot.get_chat_member(channel, user_id)
        if member.status in ['creator', 'administrator', 'member']:
            SUB_CACHE[int(user_id)] = time.time()
            return True
    except Exception as e:
        print(f"Sub Check Error: {e}")
    SUB_CACHE.pop(int(user_id), None)
    return False

def send_subscribe_msg(cid):
    channel = DB.get("settings", {}).get("channel", CHANNEL_USERNAME)
    channel_url = "https://t.me/" + channel.lstrip("@")
    markup = _kbn([BT("sub_join", url=channel_url)], [BT("sub_check", "check_sub")])
    try:
        bot.send_message(cid, T("subscribe"), reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Error sending subscribe msg: {e}")

@bot.callback_query_handler(func=lambda call: call.data == "check_sub")
def callback_check_sub(call):
    cid = call.message.chat.id
    if check_subscription(cid):
        bot.answer_callback_query(call.id, T("sub_ok"))
        bot.delete_message(cid, call.message.message_id)
        cmd_start_for(cid, call.from_user.first_name, call.message.chat)
    else:
        bot.answer_callback_query(call.id, T("sub_fail"), show_alert=True)

# ==========================================
# 🧹 دوال المطابقة (SPX)
# ==========================================
def canon(t):
    if not t: return ""
    t = html.unescape(str(t))
    t = re.sub(r'\[\[.*?\]\]', '', t)
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', t)).strip()

def norm(t):
    return canon(t).replace(' ', '').replace('"', '').replace("'", '').replace('`', '').lower()

def find_spx_answer(question_text, study=None, answers=None):
    study = STUDY_DATA if study is None else study
    answers = ANSWERS_LEVEL if answers is None else answers
    q_clean = canon(question_text)
    if 'levels' in study:
        for lvl in study['levels'].values():
            for q in lvl.get('questions', []):
                if canon(q.get('question', '')) == q_clean: return q.get('answer', '')
    for level, qs in answers.items():
        if isinstance(qs, list):
            for item in qs:
                if isinstance(item, dict) and item.get('answer'):
                    if len(q_clean) > 20 and canon(item['answer'])[:30] in q_clean: return item['answer']
    return None

def match_option(options, answer_text, is_spx=True):
    if not answer_text: return None
    ans_clean = norm(answer_text)
    for opt in options:
        txt = opt.get('text', '') if is_spx else opt.get('content', '')
        if norm(txt) == ans_clean: return opt['id']
    for opt in options:
        txt = opt.get('text', '') if is_spx else opt.get('content', '')
        if ans_clean in norm(txt): return opt['id']
    return None

# ==========================================
# 📂 تحميل الملفات
# ==========================================
def load_json(path):
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: pass
    return {}

STUDY_DATA = load_json("study_data.json")
ANSWERS_LEVEL = load_json("answers_by_level.json")

# ==========================================
# 🤖 محرك SPX (الثقافة المالية)
# ==========================================
class SPXSolver:
    def __init__(self, login_id, password, subject=None, study=None, answers=None):
        self.login_id = login_id
        self.password = password
        self.subject = subject or SUBJECT
        self.study = study
        self.answers = answers
        self.s = make_session()
        self.s.headers.update({
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "origin": BASE,
            "referer": f"{BASE}/subjects/{self.subject}/curriculum",
            "user-agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/139.0.0.0 Mobile Safari/537.36",
        })
        self.token = None

    def _req(self, method, path, **kw):
        url = path if path.startswith("http") else f"{BASE}{path}"
        kw.setdefault("timeout", HTTP_TIMEOUT)
        for _i in range(2):
            try: return self.s.request(method, url, **kw)
            except Exception: time.sleep(1)
        return None

    def _get(self, path):
        r = self._req("GET", path)
        if r and r.status_code == 200:
            try: return r.json()
            except: return None
        return None

    def _post(self, path, payload=None): return self._req("POST", path, json=payload or {})
    def _put(self, path, payload=None): return self._req("PUT", path, json=payload or {})

    def login(self):
        r = self._post("/api/v1/auth/login", {"login_id": self.login_id, "password": self.password})
        if not r or r.status_code != 200: return False
        try: body = r.json()
        except: return False
        self.token = body.get("token") or (body.get("data") or {}).get("token")
        if not self.token:
            for c in self.s.cookies:
                if c.name == "learning_token":
                    self.token = c.value
                    break
        if not self.token: return False
        self.s.headers["authorization"] = f"Bearer {self.token}"
        return True

    def find_next(self):
        cur = self._get(f"/api/v1/subjects/{self.subject}/curriculum")
        if not cur or 'data' not in cur: return None, 0, 0
        total, completed, next_item = 0, 0, None
        for unit in cur['data']:
            for item in unit.get('items', []):
                total += 1
                if item.get('is_completed'): completed += 1
                elif not next_item: next_item = item
        return ("DONE", completed, total) if not next_item else (next_item, completed, total)

    def solve_chapter(self, chapter_id):
        d = self._get(f"/api/v1/chapters/{chapter_id}/blocks")
        if not d or 'data' not in d: return {"ok": False, "total": 0, "solved": 0}
        blocks = d['data'].get('blocks', [])
        cleared = set(d['data'].get('chapter', {}).get('cleared_block_ids', []))
        questions = [b for b in blocks if b.get('type') == 'question']
        
        solved = 0
        for q in questions:
            if q['id'] in cleared:
                solved += 1; continue
            for opt in q.get('options', []):
                r = self._post(f"/api/v1/chapters/{chapter_id}/answer", {"block_id": q['id'], "selected_option_id": opt['id'], "hint_used": 0})
                if r and r.status_code == 200:
                    try:
                        ans = r.json().get('data', {})
                        if ans.get('is_correct'): solved += 1; break
                        if ans.get('correct_option_id'):
                            self._post(f"/api/v1/chapters/{chapter_id}/answer", {"block_id": q['id'], "selected_option_id": ans['correct_option_id'], "hint_used": 0})
                            solved += 1; break
                    except: pass
        self._post(f"/api/v1/chapters/{chapter_id}/complete")
        return {"ok": solved >= len(questions), "solved": solved, "total": len(questions)}

    def solve_review(self, review_id):
        r = self._post(f"/api/v1/reviews/{review_id}/complete")
        return {"ok": r and r.status_code == 200, "solved": 1, "total": 1}

    def solve_test(self, test_id):
        r = self._post(f"/api/v1/tests/{test_id}/start")
        if not r or r.status_code != 200: return {"ok": False, "solved": 0, "total": 0}
        try:
            data = r.json()['data']
            questions_map = data.get('questions', {})
            options_map = data.get('options', {})
            test_questions = data.get('test_questions', [])
        except: return {"ok": False, "solved": 0, "total": 0}
        
        solved = 0
        answers_batch = []
        for tq in test_questions:
            t_id = tq['id']
            q_id = str(tq['question_id'])
            q_text = questions_map.get(q_id, {}).get('question_text', '')
            options = options_map.get(q_id, [])
            if not q_text or not options: continue
            
            ans_text = find_spx_answer(q_text, self.study, self.answers)
            chosen_id = match_option(options, ans_text, True) if ans_text else options[0]['id']
            answers_batch.append((t_id, chosen_id))
            if chosen_id: solved += 1
        
        for t_id, chosen_id in answers_batch:
            self._put(f"/api/v1/tests/{test_id}/questions/{t_id}/answer", {"selected_option_id": chosen_id})
        
        time.sleep(0.5)
        self._post(f"/api/v1/tests/{test_id}/submit")
        time.sleep(1)
        h = self._get(f"/api/v1/tests/{test_id}/history")
        passed, score = False, 0
        if h and 'data' in h:
            for e in h['data']:
                if e.get('status') == 'completed':
                    passed, score = e.get('passed'), e.get('correct_count', 0); break
        return {"ok": passed, "solved": score, "total": len(test_questions)}

# ==========================================
# 🐍 محرك Qureo (بايثون + JavaScript)
# ==========================================
def _contact_kb():
    try: return _kbn([BT("buy_owner", url=f"https://t.me/{owner_tg()}")])
    except Exception: return None


def _finish_msg(cid_tg, message_id, text, ok=True):
    """يعرض الرسالة النهائية؛ وقت الفشل بيضيف زر التواصل مع المالك."""
    try: bot.edit_message_text(text, cid_tg, message_id, reply_markup=None if ok else _contact_kb(), parse_mode="HTML")
    except Exception: pass


def run_qureo_tool(cid_tg, message_id, STUDENT_ID, PASSWORD, course, platform_name):
    json_file = course["file"]
    _plan = user_plan(cid_tg)
    _limit = _plan[1] if _plan[0] == "trial" else None   # محاولة مجانية = عدد فصول محدود
    def load_json_tool(p):
        if not os.path.exists(p): return {}
        try:
            with open(p, encoding="utf-8") as f: return json.load(f)
        except: return {}

    max_data = load_json_tool(json_file)
    # رقم الكورس: من الملف نفسه لو موجود، وإلا من سجل المواد
    content_id = (max_data.get("content_id") or (max_data.get("section") or {}).get("course_id")
                  or course.get("content_id"))
    if not max_data:
        try: bot.edit_message_text(f"❌ ملف {json_file} مش موجود!", cid_tg, message_id)
        except: pass
        return

    try: bot.edit_message_text(f"⏳ جاري تسجيل الدخول لـ {platform_name}...", cid_tg, message_id)
    except: pass

    s = make_session()
    _orig_req = s.request
    def _req_with_timeout(method, url, **kw):
        kw.setdefault("timeout", max(60, HTTP_TIMEOUT))
        return _orig_req(method, url, **kw)
    s.request = _req_with_timeout
    s.headers.update({
        "authority": "me-tp.qureo.education",
        "content-type": "application/json",
        "origin": QUREO_BASE,
        "referer": f"{QUREO_BASE}/",
        "user-agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/139.0.0.0 Safari/537.36"
    })
    lh = s.headers.copy()
    lh["origin"] = QUREO_PORTAL
    lh["referer"] = f"{QUREO_PORTAL}/"
    
    r = None
    for _try in range(3):
        try:
            r = s.post(f"{QUREO_PORTAL}/oauth2/password-login", json={"student_id": STUDENT_ID, "password": PASSWORD}, headers=lh)
            break
        except Exception as e:
            log_error("qureo-login", f"{type(e).__name__}: {e}")
            time.sleep(1.5 * (_try + 1))
    token = s.cookies.get("egy_student_access_token") if r is not None else None
    
    if not token: 
        if r is None:
            _finish_msg(cid_tg, message_id, T("platform_down"), ok=False)
        else:
            _finish_msg(cid_tg, message_id, T("login_fail", code=r.status_code), ok=False)
        DB["failed"] += 1
        save_db(DB)
        return
    
    s.headers["authorization"] = f"Bearer {token}"
    s.cookies.set("student_selected_content_id", content_id, domain="me-tp.qureo.education")

    def fix_indentation(code):
        if not code or not isinstance(code, str): return code
        lines = code.split('\n')
        fixed_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                fixed_lines.append("")
            elif stripped.startswith("//") or stripped.startswith("console.log") or stripped.startswith("let ") or stripped.startswith("if ") or stripped.startswith("for ") or stripped.startswith("function ") or stripped.startswith("while "):
                if not line.startswith("  "):
                    fixed_lines.append("  " + stripped)
                else:
                    fixed_lines.append(line)
            else:
                fixed_lines.append(line)
        return '\n'.join(fixed_lines)

    def check_status(cid):
        s.cookies.set("_cf_s_path", f"/contents/chapter/{cid}", domain="me-tp.qureo.education")
        try:
            res = s.get(f"{QUREO_BASE}/api/study/students/chapters/{cid}")
            if res.status_code == 200:
                data = res.json()
                return data.get('best_correct_count', 0), data.get('completed_at') is not None
        except: pass
        return 0, False

    def solve_lectures(cid):
        s.cookies.set("_cf_s_path", f"/contents/chapter/{cid}", domain="me-tp.qureo.education")
        try:
            r = s.get(f"{QUREO_BASE}/api/study/chapters/{cid}")
            if r.status_code == 200:
                lectures = r.json().get('lectures', [])
                for lec in lectures:
                    s.put(f"{QUREO_BASE}/api/study/students/lectures/{lec['id']}", json={})
                    s.put(f"{QUREO_BASE}/api/study/students/lectures/{lec['id']}/complete", json={})
        except: pass

    def solve_chapter(cid):
        s.cookies.set("_cf_s_path", f"/contents/chapter/{cid}", domain="me-tp.qureo.education")
        
        best, is_completed = check_status(cid)
        if is_completed and best > 0: return True, best, best, True
        
        try: r = s.get(f"{QUREO_BASE}/api/study/chapters/{cid}/test")
        except: return False, 0, 0, False
        
        if r.status_code == 403: return False, 0, -1, False
        if r.status_code != 200: return False, 0, 0, False
        
        try: qs_data = r.json()
        except: return False, 0, 0, False
        
        s.put(f"{QUREO_BASE}/api/study/students/chapters/{cid}/test", json={})
        s.put(f"{QUREO_BASE}/api/study/students/chapters/{cid}/test", json={})
        
        solved = 0
        chapter_answers = max_data.get('chapters', {}).get(str(cid), {}).get('answers', {})
        if not chapter_answers:
            chapter_answers = max_data.get('chapters', {}).get(str(cid), {}).get('questions', {})
        
        for i, q in enumerate(qs_data):
            q_info = q['question']
            q_id = str(q_info['id'])
            q_type = q_info['type']
            
            item = chapter_answers.get(q_id, {})
            if isinstance(item, dict): ans = item.get('answer')
            elif isinstance(item, (tuple, list)): ans = item[1]
            else: ans = item
            
            if ans is None:
                # مفيش إجابة محفوظة: نجاوب بأقرب تخمين عشان الفصل يكتمل على المنصة (النتيجة بتتعرض بصدق)
                if q_type == 'choice' and q.get('choices'):
                    ans = q['choices'][0]['id']
                elif q_type == 'description':
                    ans = 'console.log("");' if content_id == "javascript_ar" else 'print("")'
                else:
                    continue
            
            if q_type == 'description' and isinstance(ans, str):
                if content_id == "javascript_ar":
                    ans = fix_indentation(ans)
                
            if q_type == 'description':
                url = f"{QUREO_BASE}/api/study/students/test-questions/{q_id}/answer/description"
                payload = {"answer_code": str(ans)}
            else:
                url = f"{QUREO_BASE}/api/study/students/test-questions/{q_id}/answer/choice"
                payload = {"choice_id": int(ans)}
            
            res = s.put(url, json=payload)
            
            if res.status_code != 200 and q_type == 'choice' and q.get('choices'):
                for ch in q['choices']:
                    res2 = s.put(url, json={"choice_id": int(ch['id'])})
                    if res2.status_code == 200:
                        res = res2
                        break
            
            if res.status_code in (200, 400):
                solved += 1
            else:
                if q_type == 'description': url_rev = f"{QUREO_BASE}/api/study/students/review-questions/{q_id}/answer/description"
                else: url_rev = f"{QUREO_BASE}/api/study/students/review-questions/{q_id}/answer/choice"
                if s.put(url_rev, json=payload).status_code == 200: solved += 1
                
            time.sleep(0.1)
        
        time.sleep(0.5)
        best, is_completed = check_status(cid)
        # النتيجة الحقيقية من المنصة: best = عدد الإجابات الصح اللي المنصة حسبتها
        return (is_completed and best >= len(qs_data)), best, len(qs_data), is_completed

    if course.get("start") and course.get("count"):
        chapter_ids = list(range(course["start"], course["start"] + course["count"]))
    else:   # مراحل جديدة: الفصول بتتاخد من مفاتيح ملف الإجابات نفسه
        chapter_ids = sorted(int(k) for k in max_data.get("chapters", {}) if str(k).isdigit())
    total_chapters = len(chapter_ids)
    if _limit:
        total_chapters = min(total_chapters, int(_limit))
    
    activities = ["🚀 بدء..."]
    last_update_time = 0
    fail_count = 0
    
    for chap_idx in range(total_chapters):
        if not USERS.get(cid_tg, {}).get('running'): break
        cid = chapter_ids[chap_idx]
        
        if time.time() - last_update_time > 2:
            percent = int(((chap_idx + 1) / total_chapters) * 100)
            progress_bar = "█" * (percent // 10) + "░" * (10 - (percent // 10))
            status_text = (
                f"{T('running_title', mat=platform_name)}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 كود: <code>{STUDENT_ID}</code>\n"
                f"📊 التقدم: <code>[{progress_bar}] {percent}%</code>\n"
                f"🎯 العنصر: <code>فصل {chap_idx + 1} من {total_chapters}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📝 <b>آخر النشاطات:</b>\n"
            )
            for act in activities[-4:]: status_text += f"• {act}\n"
            try: bot.edit_message_text(status_text, cid_tg, message_id)
            except: pass
            last_update_time = time.time()
        
        solve_lectures(cid)
        ok, solved, total, done = solve_chapter(cid)
        
        if total == -1: 
            activities.append(f"🔒 فصل {chap_idx + 1} (مقفول)")
            fail_count += 1
        elif total == 0: 
            activities.append(f"⚠️ فصل {chap_idx + 1} (خطأ)")
            fail_count += 1
        elif ok: activities.append(f"✅ فصل {chap_idx + 1} (PERFECT)")
        elif done: activities.append(f"☑️ فصل {chap_idx + 1} (مكتمل — {solved}/{total} صح)")
        else: 
            activities.append(f"❌ فصل {chap_idx + 1} ({solved}/{total})")
            fail_count += 1

    if fail_count == total_chapters:
        DB["failed"] += 1
    else:
        DB["success"] += 1
    bump_user(cid_tg, fail_count != total_chapters)
    
    # خصم المحاولة (باستثناء الـ VIP والأدمن) — مفيش خصم لو كل الفصول فشلت
    if fail_count != total_chapters:
        consume_attempt(cid_tg, _plan)

    save_db(DB)

    all_failed = (fail_count == total_chapters)
    if all_failed:
        head = T("solve_failed", mat=platform_name)
    elif fail_count > 0:
        head = T("solve_partial", mat=platform_name)
    else:
        head = f"{T('done_title', mat=platform_name)}\n{T('send_result')}"
    final_text = (
        f"{head}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 كود: <code>{STUDENT_ID}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📝 <b>ملخص النشاط:</b>\n"
    )
    for act in activities[-10:]: final_text += f"• {act}\n"
    final_text += trial_footer(_plan)
    _finish_msg(cid_tg, message_id, final_text, ok=(fail_count == 0))

# ==========================================
# 🧠 محرك SPX (الثالثة) - اللفة الرئيسية
# ==========================================
def run_spx_tool(cid_tg, message_id, login_id, password, course=None):
    _plan = user_plan(cid_tg)
    _limit = _plan[1] if _plan[0] == "trial" else None   # محاولة مجانية = عدد عناصر محدود
    _done_items = 0
    course = course or {}
    solver = SPXSolver(login_id, password, course.get("subject"),
                       load_json(course["study"]) if course.get("study") else None,
                       load_json(course["answers"]) if course.get("answers") else None)
    if not solver.login():
        _finish_msg(cid_tg, message_id, T("login_fail_spx"), ok=False)
        DB["failed"] += 1
        save_db(DB)
        return

    activities = ["🚀 بدء..."]
    last_update_time = 0
    fail_count = 0
    completed, total = 0, 0
    tries = {}      # عدد محاولات كل عنصر — يمنع اللف للأبد لو عنصر مش بيتحل
    stuck = False

    while USERS.get(cid_tg, {}).get('running'):
        item, completed, total = solver.find_next()
        if item == "DONE" or not item: break
        _k = item.get('id')
        tries[_k] = tries.get(_k, 0) + 1
        if tries[_k] > 2:
            stuck = True
            activities.append(f"⛔ وقفت عند: {item.get('title', '')[:20]}")
            break
        
        item_title = item.get('title', '')
        itype = item.get('item_type')
        item_id = item.get('id')
        
        if itype == "chapter":
            res = solver.solve_chapter(item_id)
        elif itype == "review":
            res = solver.solve_review(item_id)
        elif itype == "test":
            res = solver.solve_test(item_id)
        else:
            res = {}
        
        if res.get('ok', True):
            activities.append(f"✅ {item_title[:20]}")
        else:
            activities.append(f"❌ {item_title[:20]}")
            fail_count += 1
        _done_items += 1
        if _limit and _done_items >= int(_limit):
            break
        
        if time.time() - last_update_time > 2:
            percent = int((completed / total) * 100) if total > 0 else 0
            progress_bar = "█" * (percent // 10) + "░" * (10 - (percent // 10))
            
            status_text = (
                f"{T('running_title', mat='الثقافة المالية')}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 كود: <code>{login_id}</code>\n"
                f"📊 التقدم: <code>[{progress_bar}] {percent}%</code>\n"
                f"🎯 العنصر: <code>{item_title[:40]}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📝 <b>آخر النشاطات:</b>\n"
            )
            for act in activities[-4:]: status_text += f"• {act}\n"
            
            try: bot.edit_message_text(status_text, cid_tg, message_id)
            except: pass
            last_update_time = time.time()

    try:   # رقم حقيقي محدّث من المنصة
        _it, _c, _t = solver.find_next()
        if _t: completed, total = _c, _t
    except Exception: pass
    nothing_done = (_done_items == 0) or (fail_count >= _done_items)
    if nothing_done:
        DB["failed"] += 1
    else:
        DB["success"] += 1
    bump_user(cid_tg, not nothing_done)
        
    # خصم المحاولة (باستثناء الـ VIP والأدمن) — مفيش خصم لو ماتحلش حاجة
    if not nothing_done:
        consume_attempt(cid_tg, _plan)
        
    save_db(DB)

    _mat = 'الثقافة المالية'
    if nothing_done:
        head = T("solve_failed", mat=_mat)
    elif fail_count > 0 or stuck:
        head = T("solve_partial", mat=_mat)
    else:
        head = f"{T('done_title', mat=_mat)}\n{T('send_result')}"
    final_text = (
        f"{head}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 كود: <code>{login_id}</code>\n"
        f"📊 المكتمل على المنصة: <code>{completed}/{total}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
    )
    for act in activities[-8:]: final_text += f"• {act}\n"
    final_text += trial_footer(_plan)
    _finish_msg(cid_tg, message_id, final_text, ok=not (nothing_done or fail_count > 0 or stuck))

# ==========================================
# 🎨 الواجهة (الأزرار)
# ==========================================
# ==========================================
# 📚 المراحل والأنواع والمواد
# ==========================================
GRADES = {"g1": "أولى", "g2": "تانية"}
NO_TYPE_SYSTEMS = {"sana", "fani", "lugat"}      # الأنظمة دي مفيهاش عام/بكالوريا: الصف ← المادة على طول
TYPES = {"gen": "عام", "bac": "بكالوريا"}
SYSTEMS = {"gov": "حكومي", "azhar": "أزهر", "sana": "صنايع", "fani": "فني", "lugat": "لغات"}
MATERIALS = {
    "js":  {"name": "JavaScript"},
    "py":  {"name": "Python"},
    "spx": {"name": "الثقافة المالية"},
}

# سجل المواد: (المرحلة, المادة) — ولو النوع (عام/بكالوريا) ليه ملف مختلف تضيف (المرحلة, النوع, المادة)
#   kind=qureo → ملف إجابات بصيغة max.json (chapters → questions → answer)
#   kind=spx   → ملف study_data (levels → questions)
# تانية: الثلاث مواد. أولى: "عام" = حل منصة أولى (أول 42 فصل من كورس الجافا) — مفيش بايثون ولا ثقافة مالية لأولى.
COURSES = {
    ("g2", "js"):  {"kind": "qureo", "content_id": "javascript_ar", "file": "javascript_final_db.json", "start": 90001, "count": 54},
    ("g2", "py"):  {"kind": "qureo", "content_id": "python_short_ar", "file": "max.json", "start": 511001, "count": 25},
    ("g2", "spx"): {"kind": "spx", "subject": SUBJECT, "study": "study_data.json", "answers": "answers_by_level.json"},
    ("g1", "js"):  {"kind": "qureo", "content_id": "javascript_ar", "file": "javascript_final_db.json", "start": 90001, "count": 42,
                    "name": "عام"},
}


def get_course(grade, typ, mat, system=None):
    """الإجابات بتتاخد بالترتيب: (النظام,الصف,النوع,المادة) ← (النظام,الصف,المادة) ← (الصف,النوع,المادة) ← (الصف,المادة).
    يعني الأزهر/صنايع/فني/لغات بتحل من نفس إجابات تانية/أولى إلا لو ضفت مفتاح خاص بيها في COURSES."""
    for k in ((system, grade, typ, mat), (system, grade, mat), (grade, typ, mat), (grade, mat)):
        if k in COURSES:
            return COURSES[k]
    return None


def system_enabled(system):
    return system not in (DB["settings"].get("system_off") or [])


def course_name(course, mat):
    return (course or {}).get("name") or MATERIALS[mat]["name"]


def course_ready(c):
    """المادة جاهزة لو ملف إجاباتها موجود جنب البوت."""
    if not c:
        return False
    f = c.get("file") or c.get("study")
    return bool(f) and os.path.exists(f) and os.path.getsize(f) > 2


def course_enabled(grade, mat):
    return f"{grade}:{mat}" not in (DB["settings"].get("course_off") or [])


# ==========================================
# 📝 كل نصوص البوت (الأدمن يعدلها من اللوحة)
# ==========================================
# key: (الاسم في اللوحة, النص الأصلي, المتغيرات المتاحة)
LINE = "━━━━━━━━━━━━━━━━━━━━"
TEXTS = {
    "welcome": ("🏠 الترحيب (مستخدم عادي)",
                f"🏴‍☠️ <b>Hamo Bot</b>\n{LINE}\n👋 أهلاً بك يا <b>{{name}}</b>\n{{plan}}\n{LINE}\n🎓 اختر نظام التعليم:",
                ["name", "plan"]),
    "welcome_vip": ("🏠 الترحيب (VIP)",
                    f"🏴‍☠️ <b>Hamo Bot</b>\n{LINE}\n💎 أهلاً بك يا <b>{{name}}</b>\n(عضو VIP - فرص لا نهائية)\n{LINE}\n🎓 اختر نظام التعليم:",
                    ["name"]),
    "welcome_owner": ("🏠 الترحيب (المالك)",
                      f"🏴‍☠️ <b>Hamo Bot</b>\n{LINE}\n👑 أهلاً بك يا مالك البوت، <b>{{name}}</b>\n{LINE}\n🎓 اختر نظام التعليم:",
                      ["name"]),
    "pick_grade": ("📚 اختيار الصف", "✅ اخترت <b>{system}</b>\n\nاختر الصف:", ["system"]),
    "pick_type": ("🏫 اختيار النوع", "✅ اخترت <b>{grade}</b> ({system})\n\nاختر النوع:", ["grade", "system"]),
    "pick_mat": ("📖 اختيار المادة", "✅ اخترت <b>{type}</b> ({system} - {grade})\n\nاختر المادة:", ["grade", "type", "system"]),
    "ask_id": ("🆔 طلب كود الطالب", "✅ اخترت <b>{mat}</b> ({system} - {grade} - {type})\n\n📝 أرسل كود الطالب:", ["mat", "system", "grade", "type"]),
    "pick_mat2": ("📖 اختيار المادة (صنايع/فني/لغات)", "✅ اخترت <b>{grade}</b> ({system})\n\nاختر المادة:", ["grade", "system"]),
    "ask_id2": ("🆔 طلب كود الطالب (صنايع/فني/لغات)", "✅ اخترت <b>{mat}</b> ({system} - {grade})\n\n📝 أرسل كود الطالب:", ["mat", "system", "grade"]),
    "ask_pass": ("🔑 طلب كلمة المرور", "🔑 أرسل كلمة المرور:", []),
    "saved": ("💾 بعد حفظ البيانات", "✅ <b>تم حفظ البيانات!</b>\n\nاضغط لبدء الحل.", []),
    "trial_note": ("🎁 ملاحظة المحاولة المجانية", "🎁 <i>محاولة مجانية: هيتم حل {chapters} فصول فقط.</i>", ["chapters"]),
    "soon": ("🔜 المادة قيد التجهيز",
             "🔜 <b>{mat} — {grade}</b> ({system})\n\nالمادة دي لسه بتتجهز وهتتفتح قريباً.\nكلّم {owner} لمعرفة الموعد.",
             ["mat", "grade", "system", "owner"]),
    "cancelled": ("↩️ رسالة الإلغاء", "↩️ تم الإلغاء. ابعت /start للبدء من جديد.", []),
    "expired": ("⌛ انتهاء الجلسة", "⚠️ الجلسة انتهت، يرجى إرسال /start من جديد.", []),
    "banned": ("🚫 رسالة الحظر", "🚫 <b>عذراً، أنت محظور من استخدام البوت.</b>", []),
    "maintenance": ("🛠 رسالة الصيانة", "🛠 <b>البوت تحت الصيانة حاليًا، جرب بعد شوية.</b>", []),
    "subscribe": ("📢 رسالة الاشتراك الإجباري",
                  "⚠️ <b>عذراً عزيزي،</b>\n\nللاستفادة من البوت، يجب عليك الاشتراك في قناتنا أولاً.\n\n👇 اضغط على اشترك ثم تحقق:", []),
    "alert_banned": ("🚫 تنبيه الحظر (منبثق)", "🚫 أنت محظور من استخدام البوت.", []),
    "alert_maint": ("🛠 تنبيه الصيانة (منبثق)", "🛠 البوت تحت الصيانة حاليًا، جرب بعد شوية.", []),
    "alert_sub": ("📢 تنبيه الاشتراك (منبثق)", "⚠️ لازم تشترك في القناة الأول عشان تستخدم البوت.", []),
    "sub_ok": ("✅ تم التحقق من الاشتراك", "✅ تم التحقق بنجاح!", []),
    "sub_fail": ("❌ لم يشترك", "❌ أنت لم تشترك في القناة بعد!", []),
    "busy": ("⏳ في عملية شغالة", "⏳ في عملية شغالة بالفعل", []),
    "busy_server": ("⏳ البوت مشغول", "⏳ البوت مشغول دلوقتي، جرب بعد دقيقة.", []),
    "data_missing": ("⚠️ بيانات ناقصة", "⚠️ البيانات ناقصة. ابعت /start من جديد.", []),
    "started": ("🚀 بدء الحل (منبثق)", "🚀 بدأ الحل!", []),
    "started_trial": ("🎁 بدء التجربة المجانية (منبثق)", "🎁 تجربة مجانية: حل {chapters} فصول فقط", ["chapters"]),
    "login_fail": ("❌ فشل الدخول (Qureo)", "❌ فشل الدخول! رد السيرفر: {code}.", ["code"]),
    "login_fail_spx": ("❌ فشل الدخول (الثقافة المالية)", "❌ فشل الدخول للثقافة المالية!", []),
    "running_title": ("⏳ عنوان أثناء الحل", "⏳ <b>جاري الحل ({mat})...</b>", ["mat"]),
    "done_title": ("🎉 عنوان بعد الانتهاء", "🎉 <b>تم إنهاء {mat}!</b>", ["mat"]),
    "solve_failed": ("❌ تعذر الحل", "❌ <b>تعذر إتمام الحل ({mat}).</b>\nمفيش حاجة اتحسبت عليك. جرب تاني بعد شوية أو تواصل مع {owner}.", ["mat", "owner"]),
    "solve_partial": ("⚠️ حل جزئي", "⚠️ <b>الحل اكتمل جزئياً ({mat}).</b>\nاللي ظاهر تحت هو النتيجة الفعلية على المنصة. للمساعدة تواصل مع {owner}.", ["mat", "owner"]),
    "platform_down": ("🌐 المنصة مش بترد", "🌐 المنصة مش بترد دلوقتي. جرب بعد شوية، أو تواصل مع {owner}.", ["owner"]),
    "send_result": ("📸 طلب صورة النتيجة", "📸 <b>أرسل صورة النتيجة لـ</b> {owner}", ["owner"]),
    "trial_footer": ("🎁 ذيل المحاولة المجانية",
                     f"\n{LINE}\n🎁 <b>دي كانت محاولتك المجانية ({{chapters}} فصول فقط).</b>\nلحل باقي المادة تواصل مع {{owner}} لتفعيل حسابك.",
                     ["chapters", "owner"]),
    "stats_title": ("📊 عنوان إحصائياتي", "📊 <b>إحصائياتي</b>", []),
    "contest_title": ("🎉 عنوان المسابقة", "🎉 <b>مسابقة Hamo</b>", []),
    "contest_extra": ("🎉 نص المسابقة (الجوايز/الشروط)",
                      "الترتيب بعدد مرات الحل الناجحة. للتفاصيل والجوايز تواصل مع {owner}.", ["owner"]),
    "contest_empty": ("🎉 المسابقة فاضية", "لسه مفيش متصدرين — كون أول واحد! 🔥", []),
}

SAMPLE_VARS = {"system": "حكومي", "name": "أحمد", "plan": "🎁 معاك محاولة مجانية", "grade": "أولى", "type": "عام",
               "mat": "عام", "chapters": "3", "code": "401"}


def owner_un():
    u = (DB["settings"].get("owner_username") or OWNER_USERNAME or "").strip()
    return u if u.startswith("@") else "@" + u


def owner_tg():
    return owner_un().lstrip("@")


def T(key, **kw):
    s = (DB["settings"].get("texts") or {}).get(key) or TEXTS[key][1]
    kw.setdefault("owner", owner_un())
    for k, v in kw.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def render_sample(s):
    vals = dict(SAMPLE_VARS, owner=owner_un())
    for k, v in vals.items():
        s = s.replace("{" + k + "}", str(v))
    return s


# ==========================================
# 🔘 كل أزرار البوت (الاسم واللون والإخفاء من اللوحة)
# ==========================================
# key: (المجموعة, الاسم الأصلي, اللون الأصلي: success=أخضر primary=أزرق danger=أحمر ""=بدون)
BUTTONS = {
    "home_gov":     ("home", "🏫 حكومي", "success"),
    "home_azhar":   ("home", "🕌 أزهر", "primary"),
    "home_sana":    ("home", "🏭 صنايع", "danger"),
    "home_fani":    ("home", "🛠 فني", "success"),
    "home_lugat":   ("home", "🌐 لغات", "primary"),
    "home_stats":   ("home", "📊 إحصائياتي", "primary"),
    "home_contest": ("home", "🎉 مسابقة", "danger"),
    "home_dev":     ("home", "DEV 💲", ""),
    "back":         ("nav", "رجوع ⬅️", ""),
    "grade_g1":     ("grade", "📚 أولى", "success"),
    "grade_g2":     ("grade", "📚 تانية", "primary"),
    "type_gen":     ("type", "🏫 عام", "primary"),
    "type_bac":     ("type", "🎓 بكالوريا", "success"),
    "mat_g1_js":    ("mat", "🌐 عام", "success"),
    "mat_g2_js":    ("mat", "☕ JavaScript", "primary"),
    "mat_g2_py":    ("mat", "🐍 Python (Arabic)", "success"),
    "mat_g2_spx":   ("mat", "💼 الثقافة المالية", "danger"),
    "start_solve":  ("flow", "🚀 بدء الحل التلقائي", "success"),
    "sub_join":     ("flow", "📢 اشترك في القناة", "primary"),
    "sub_check":    ("flow", "✅ تحقق من الاشتراك", "success"),
    "buy_owner":    ("flow", "👨‍💻 OWNER (شراء الأداة)", "success"),
    "buy_stats":    ("flow", "📊 إحصائياتي", "primary"),
}
BTN_GROUPS = {"home": "🏠 الرئيسية", "nav": "↩️ التنقل", "grade": "📚 المراحل", "type": "🏫 الأنواع",
              "mat": "📖 المواد", "flow": "🚀 الحل والاشتراك"}


def btn_override(key):
    return (DB["settings"].get("btn") or {}).get(key, {})


def btn_label(key):
    return btn_override(key).get("l") or BUTTONS[key][1]


def btn_style(key):
    ov = btn_override(key)
    return ov["s"] if "s" in ov else BUTTONS[key][2]


def BT(key, data=None, url=None, force=False):
    """زر من السجل: بيطبق الاسم/اللون/الإخفاء اللي الأدمن ظابطهم. بيرجّع None لو مخفي."""
    if btn_override(key).get("h") and not force:
        return None
    return _b(btn_label(key), data, url=url, style=btn_style(key) or None)


def _kbn(*rows):
    """زي _kb بس بيتجاهل الأزرار المخفية (None) والصفوف الفاضية."""
    k = types.InlineKeyboardMarkup()
    for r in rows:
        r = [b for b in r if b is not None]
        if r:
            k.row(*r)
    return k


# ==========================================
# 📊 إحصائيات المستخدمين + المسابقة
# ==========================================
def bump_user(cid, ok):
    try:
        with DB_LOCK:
            u = DB["ustats"].setdefault(str(cid), {"runs": 0, "ok": 0})
            u["runs"] += 1
            if ok:
                u["ok"] += 1
            save_db(DB)
    except Exception:
        pass


def contest_rows():
    rows = [(int(v.get("ok", 0)), k) for k, v in DB["ustats"].items() if int(v.get("ok", 0)) > 0]
    rows.sort(key=lambda r: (-r[0], r[1]))
    return rows


def stats_text(cid, name):
    u = DB["ustats"].get(str(cid), {"runs": 0, "ok": 0})
    rows = contest_rows()
    rank = next((n for n, (_, k) in enumerate(rows, 1) if k == str(cid)), None)
    return (f"{T('stats_title')}\n"
            f"{LINE}\n"
            f"👤 الاسم: <b>{html.escape(name or '—')}</b>\n"
            f"{plan_text(cid)}\n"
            f"🔁 مرات التشغيل: <b>{u.get('runs', 0)}</b>\n"
            f"✅ مرات الحل الناجحة: <b>{u.get('ok', 0)}</b>\n"
            f"🏆 ترتيبك في المسابقة: <b>{('#' + str(rank)) if rank else '—'}</b>")


def contest_text():
    rows = contest_rows()[:10]
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for n, (ok, k) in enumerate(rows, 1):
        nm = html.escape((DB["info"].get(k, {}).get("name") or "مجهول")[:18])
        lines.append(f"{medals[n - 1] if n <= 3 else str(n) + '.'} {nm} — <b>{ok}</b>")
    board = "\n".join(lines) if lines else T("contest_empty")
    return (f"{T('contest_title')}\n"
            f"{LINE}\n"
            f"🏆 <b>المتصدرين:</b>\n{board}\n"
            f"{LINE}\n{T('contest_extra')}")


# ==========================================
# 🎨 الواجهة (الأزرار)
# ==========================================
def kb_home():
    sb = {s: (BT(f"home_{s}", f"n:sys:{s}") if system_enabled(s) else None) for s in SYSTEMS}
    return _kbn(
        [sb["gov"], sb["azhar"]],
        [sb["sana"], sb["fani"]],
        [sb["lugat"]],
        [BT("home_stats", "n:stats")],
        [BT("home_contest", "n:contest")],
        [BT("home_dev", url=f"https://t.me/{owner_tg()}")],
    )


def kb_grades(sy):
    return _kbn(
        [BT("grade_g1", f"g:{sy}:g1"), BT("grade_g2", f"g:{sy}:g2")],
        [BT("back", "b:n:home")],
    )


def kb_types(sy, grade):
    return _kbn(
        [BT("type_gen", f"t:{sy}:{grade}:gen"), BT("type_bac", f"t:{sy}:{grade}:bac")],
        [BT("back", f"b:n:sys:{sy}")],
    )


def kb_materials(sy, grade, typ, back=None):
    rows = []
    for m in MATERIALS:
        c = get_course(grade, typ, m, sy)
        key = f"mat_{grade}_{m}"
        if c is None or key not in BUTTONS or not course_enabled(grade, m):   # المادة مش موجودة/مقفولة من اللوحة
            continue
        b = BT(key, f"s:{sy}:{grade}:{typ}:{m}")
        if b is not None and not course_ready(c):
            b.text += "  🔜"
        rows.append([b])
    rows.append([BT("back", back or f"b:g:{sy}:{grade}")])
    return _kbn(*rows)


def _send_media(cid, mtype, src, caption, kb):
    """بيبعت صورة/فيديو/GIF. الكابشن الطويل (>1000) بيتبعت رسالة لوحده بعد الميديا."""
    short = len(caption) <= 1000
    kw = dict(caption=caption, reply_markup=kb, parse_mode="HTML") if short else {}
    fn = {"photo": bot.send_photo, "video": bot.send_video}.get(mtype, bot.send_animation)
    m = fn(cid, src, **kw)
    if not short:
        bot.send_message(cid, caption, reply_markup=kb, parse_mode="HTML")
    return m


def _send_default_welcome(cid, caption, kb):
    """صورة الترحيب الجاهزة (welcome.jpg): بتترفع مرة وبعدها بتتبعت بالـ file_id."""
    st = DB["settings"]
    key = str(os.path.getsize(WELCOME_IMG))
    fid = st.get("welcome_default_fid") if st.get("welcome_default_key") == key else None
    if fid:
        try:
            return _send_media(cid, "photo", fid, caption, kb)
        except Exception as e:
            print(f"Welcome cached file_id failed, re-uploading: {e}")
    with open(WELCOME_IMG, "rb") as f:
        m = _send_media(cid, "photo", f, caption, kb)
    try:
        with DB_LOCK:
            st["welcome_default_fid"] = m.photo[-1].file_id
            st["welcome_default_key"] = key
            save_db(DB)
    except Exception:
        pass
    return m


def send_home(cid, name, is_vip=False):
    key = "welcome_owner" if is_owner(cid) else ("welcome_vip" if is_vip else "welcome")
    plan_line = "" if is_owner(cid) else plan_text(cid)
    caption = T(key, name=html.escape(name or ""), plan=plan_line)
    kb = kb_home()
    media = DB["settings"].get("welcome_media")          # None = الصورة الجاهزة | {"type": "none"} = نص بس
    mtype = (media or {}).get("type", "default")
    if mtype != "none":
        try:
            if media is None or mtype == "default":
                if os.path.exists(WELCOME_IMG):
                    _send_default_welcome(cid, caption, kb)
                    return
            else:
                _send_media(cid, mtype, media["id"], caption, kb)
                return
        except Exception as e:
            print(f"Welcome media error: {e}")
    try:
        bot.send_message(cid, caption, reply_markup=kb, parse_mode="HTML")
    except Exception as e2:
        print(f"Msg Error: {e2}")


def cmd_start_for(cid, name, chat=None):
    # ⭐ التأكد إن الشخص مش محظور
    if DB.get("banned", {}).get(str(cid)):
        try: bot.send_message(cid, T("banned"), parse_mode="HTML")
        except Exception: pass
        return

    if DB["settings"].get("maintenance") and not is_admin(cid):
        try: bot.send_message(cid, T("maintenance"), parse_mode="HTML")
        except Exception: pass
        return

    if not is_owner(cid) and not check_subscription(cid):
        send_subscribe_msg(cid)
        return

    if chat is not None:
        track_user(chat)
    USERS[cid] = {"running": bool(USERS.get(cid, {}).get("running"))}   # الحل الشغال ميتقطعش
    if cid not in DB["users"]:
        DB["users"].append(cid)
        save_db(DB)

    is_vip = (DB.get("credits", {}).get(str(cid)) == "max")
    send_home(cid, name, is_vip)


@bot.message_handler(commands=["start"])
def cmd_start(msg):
    cmd_start_for(msg.chat.id, msg.from_user.first_name, msg.chat)


# ==========================================
# 👑 أوامر الأونر
# ==========================================
@bot.message_handler(commands=["cmds"])
def cmd_owner_commands(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    text = (
        f"👑 <b>أوامر المالك</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎛 <code>/admin</code> - لوحة التحكم الكاملة\n"
        f"📊 <code>/cmd</code> - الإحصائيات\n"
        f"➕ <code>/solve [ID] [العدد]</code> - إضافة فرص\n"
        f"💎 <code>/vip [ID]</code> - تفعيل VIP\n"
        f"❌ <code>/unvip [ID]</code> - إزالة VIP\n"
        f"🔄 <code>/reset [ID]</code> - تصفير الفرص\n"
        f"🚫 <code>/ban [ID]</code> - حظر مستخدم\n"
        f"📢 <code>/broadcast [رسالتك]</code> - إذاعة\n"
    )
    bot.send_message(cid, text, parse_mode="HTML")

@bot.message_handler(commands=["vip"])
def cmd_owner_vip(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    try:
        args = msg.text.replace("/vip", "").strip().split()
        if len(args) < 1:
            bot.reply_to(msg, "⚠️ <b>الاستخدام الصحيح:</b>\n<code>/vip 8549348815</code>", parse_mode="HTML")
            return
        target_id = args[0]
        if "credits" not in DB: DB["credits"] = {}
        DB["credits"][target_id] = "max"
        DB.setdefault("vip_until", {}).pop(target_id, None)
        save_db(DB)
        bot.reply_to(msg, f"💎 تم تفعيل <b>العضوية اللانهائية (VIP)</b> للطالب <code>{target_id}</code>.", parse_mode="HTML")
    except Exception as e:
        bot.reply_to(msg, f"⚠️ خطأ: {e}")

@bot.message_handler(commands=["unvip"])
def cmd_owner_unvip(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    try:
        args = msg.text.replace("/unvip", "").strip().split()
        if len(args) < 1: return
        target_id = args[0]
        if "credits" in DB and target_id in DB["credits"]:
            del DB["credits"][target_id]
            save_db(DB)
            bot.reply_to(msg, f"✅ تم إزالة الـ VIP من الطالب <code>{target_id}</code>.", parse_mode="HTML")
        else:
            bot.reply_to(msg, f"⚠️ هذا الطالب ليس VIP بالفعل.")
    except Exception as e:
        bot.reply_to(msg, f"⚠️ خطأ: {e}")

@bot.message_handler(commands=["ban"])
def cmd_owner_ban(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    try:
        args = msg.text.replace("/ban", "").strip().split()
        if len(args) < 1: return
        target_id = args[0]
        if "banned" not in DB: DB["banned"] = {}
        DB["banned"][target_id] = True
        save_db(DB)
        bot.reply_to(msg, f"🚫 تم حظر الطالب <code>{target_id}</code> من استخدام البوت.", parse_mode="HTML")
    except Exception as e:
        bot.reply_to(msg, f"⚠️ خطأ: {e}")

@bot.message_handler(commands=["reset"])
def cmd_owner_reset(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    try:
        args = msg.text.replace("/reset", "").strip().split()
        if len(args) < 1: return
        target_id = args[0]
        if "credits" not in DB: DB["credits"] = {}
        DB["credits"][target_id] = 0
        save_db(DB)
        bot.reply_to(msg, f"🔄 تم تصفير فرص الطالب <code>{target_id}</code>.", parse_mode="HTML")
    except Exception as e:
        bot.reply_to(msg, f"⚠️ خطأ: {e}")

@bot.message_handler(commands=["solve"])
def cmd_owner_add_credit(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    try:
        args = msg.text.replace("/solve", "").strip().split()
        if len(args) < 2:
            bot.reply_to(msg, "⚠️ <b>الاستخدام الصحيح:</b>\n<code>/solve 8549348815 10</code>", parse_mode="HTML")
            return
        target_id = args[0]
        amount = int(args[1])
        if "credits" not in DB: DB["credits"] = {}
        if DB["credits"].get(target_id) == "max":
            bot.reply_to(msg, f"⚠️ هذا الطالب VIP بالفعل.")
            return
        if target_id not in DB["credits"]: DB["credits"][target_id] = 0
        DB["credits"][target_id] += amount
        save_db(DB)
        bot.reply_to(msg, f"✅ تم إضافة <code>{amount}</code> فرصة للطالب <code>{target_id}</code>.", parse_mode="HTML")
    except ValueError:
        bot.reply_to(msg, "⚠️ <b>الاستخدام الصحيح:</b>\n<code>/solve 8549348815 10</code>", parse_mode="HTML")

@bot.message_handler(commands=["cmd"])
def cmd_owner_stats(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    db = load_db()
    text = (
        f"👑 <b>لوحة تحكم البوت</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 إجمالي المستخدمين: <code>{len(db.get('users', []))}</code>\n"
        f"✅ عمليات ناجحة: <code>{db.get('success', 0)}</code>\n"
        f"❌ عمليات فاشلة: <code>{db.get('failed', 0)}</code>\n"
    )
    bot.send_message(cid, text, parse_mode="HTML")

@bot.message_handler(commands=["broadcast"])
def cmd_owner_broadcast(msg):
    cid = msg.chat.id
    if not is_owner(cid): return
    text_to_send = msg.text.replace("/broadcast", "").strip()
    if not text_to_send:
        bot.reply_to(msg, "⚠️ <b>الاستخدام:</b> <code>/broadcast رسالتك هنا</code>", parse_mode="HTML")
        return
    db = load_db()
    users = db.get("users", [])
    if not users:
        bot.reply_to(msg, "⚠️ مفيش مستخدمين مسجلين.")
        return
    sent_count = 0
    failed_count = 0
    status_msg = bot.reply_to(msg, f"⏳ جاري الإرسال لـ {len(users)} مستخدم...")
    for user_id in users:
        try:
            bot.send_message(user_id, f"📢 <b>رسالة إدارية:</b>\n\n{text_to_send}", parse_mode="HTML")
            sent_count += 1
            time.sleep(0.05)
        except: failed_count += 1
    bot.edit_message_text(
        f"✅ <b>تمت الإذاعة!</b>\n\n📤 تم الإرسال لـ: <code>{sent_count}</code>\n🚫 فشل الإرسال لـ: <code>{failed_count}</code>",
        chat_id=cid, message_id=status_msg.message_id, parse_mode="HTML"
    )

# ==========================================
# 🎛 لوحة الأدمن (Admin Panel)  —  /admin
# ==========================================
import queue
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("Africa/Cairo")
except Exception:
    _TZ = timezone(timedelta(hours=2))

AP_PAGE_SIZE = 8          # عدد المستخدمين في الصفحة
AP_BC_WORKERS = 5         # خيوط الإذاعة
AP_BC_DELAY = 0.2         # تأخير كل خيط (≈ 25 رسالة/ثانية)
AP_STATE = {}             # uid -> حالة انتظار إدخال نصي من الأدمن
AP_PENDING = {}           # uid -> رسالة إذاعة منتظرة التأكيد
AP_BC = {"running": False, "stop": False}
AP_ALL_TYPES = ["text", "photo", "video", "document", "audio", "voice",
                "animation", "sticker", "video_note"]


def _esc(s):
    return html.escape(str(s or ""))


def _ts(t):
    if not t:
        return "—"
    return datetime.fromtimestamp(t, _TZ).strftime("%Y-%m-%d %H:%M")


_STYLE_EMOJI = {"success": "🟢", "danger": "🔴", "primary": "🔵"}


class _StyledBtn(types.InlineKeyboardButton):
    """زر إنلاين بيبعت حقل style (أخضر/أحمر/أزرق) لتيليجرام مباشرة،
    من غير ما نعتمد على إصدار المكتبة."""
    def __init__(self, *args, _style=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._style = _style

    def to_dict(self):
        d = super().to_dict()
        if self._style:
            d["style"] = self._style
        return d

    def to_dic(self):                      # نسخ telebot القديمة
        return self.to_dict()

    def to_json(self):
        import json as _json
        return _json.dumps(self.to_dict())


def _b(text, data=None, url=None, style=None):
    """زر ملون: style = success (أخضر) / danger (أحمر) / primary (أزرق).
    الوضع الأصلي (الافتراضي): بيبعت style لتيليجرام. لو الأدمن قفله من الإعدادات
    بنحط إيموجي ملون في النص بدل كده."""
    native = bool(DB["settings"].get("native_colors", True))
    if style and not native:
        text = f"{_STYLE_EMOJI.get(style, '')} {text}".strip()
    kw = {"text": text}
    if url:
        kw["url"] = url
    else:
        kw["callback_data"] = data
    if style and native:
        return _StyledBtn(_style=style, **kw)
    return types.InlineKeyboardButton(**kw)


def _kb(*rows):
    k = types.InlineKeyboardMarkup()
    for r in rows:
        k.row(*r)
    return k


def _show(chat, mid, text, kb=None):
    try:
        bot.edit_message_text(text, chat, mid, reply_markup=kb,
                              parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:
        if "message is not modified" not in str(e):
            raise


def _del(chat, mid):
    try:
        bot.delete_message(chat, mid)
    except Exception:
        pass


def _back(to="adm:home"):
    return [_b("🔙 رجوع", to)]


def _credit_label(c, until=None):
    if c == "max":
        return "💎 VIP " + (f"حتى {_ts(until)}" if until else "(دائم)")
    if c is None:
        return "لا يوجد رصيد"
    return f"{c} فرصة"


# ---------------- تتبع المستخدمين ----------------
_last_save = [0]


def track_user(chat):
    """بيسجل الاسم واليوزر ووقت الانضمام/آخر ظهور. chat = message.chat."""
    try:
        k = str(chat.id)
        now = int(time.time())
        info = DB["info"].get(k) or {"joined": now}
        info.update(name=getattr(chat, "first_name", "") or "",
                    username=getattr(chat, "username", "") or "",
                    last_seen=now)
        DB["info"][k] = info
        DB["blocked"].pop(k, None)
        if now - _last_save[0] > 30:        # حفظ كل 30 ثانية بحد أقصى
            _last_save[0] = now
            save_db(DB)
    except Exception:
        pass


# ---------------- الصفحات ----------------
def ap_stats():
    now = int(time.time())
    users = [u for u in DB["users"] if int(u) not in OWNER_IDS]
    credits = DB["credits"]
    vip = sum(1 for v in credits.values() if v == "max")
    with_chances = sum(1 for v in credits.values() if isinstance(v, int) and v > 0)
    trials = sum(1 for v in DB["trial_used"].values() if v)
    banned = sum(1 for v in DB["banned"].values() if v)
    infos = DB["info"].values()
    act24 = sum(1 for i in infos if now - i.get("last_seen", 0) < 86400)
    act7 = sum(1 for i in infos if now - i.get("last_seen", 0) < 7 * 86400)
    n_today = sum(1 for i in infos if i.get("joined", 0) >= int(
        datetime.now(_TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()))
    running = sum(1 for u in USERS.values() if u.get("running"))
    ok, bad = DB.get("success", 0), DB.get("failed", 0)
    rate = (ok * 100 // (ok + bad)) if (ok + bad) else 0
    text = (
        "📊 <b>الإحصائيات</b>\n\n"
        f"👥 إجمالي المستخدمين: <b>{len(users)}</b>\n"
        f"🟢 نشطين آخر 24 ساعة: <b>{act24}</b>\n"
        f"🔥 نشطين آخر 7 أيام: <b>{act7}</b>\n"
        f"🆕 جداد النهاردة: <b>{n_today}</b>\n"
        f"🚪 سابوا البوت: <b>{len(DB['blocked'])}</b>\n"
        f"🚫 محظورين: <b>{banned}</b>\n\n"
        f"💎 VIP: <b>{vip}</b>\n"
        f"🎟 معاهم فرص: <b>{with_chances}</b>\n"
        f"🎁 استخدموا المحاولة المجانية: <b>{trials}</b>\n\n"
        f"✅ عمليات ناجحة: <b>{ok}</b>\n"
        f"❌ عمليات فاشلة: <b>{bad}</b>\n"
        f"📈 نسبة النجاح: <b>{rate}%</b>\n"
        f"⚡ جلسات شغالة دلوقتي: <b>{running}</b>\n\n"
        "<i>النشطين والجداد بيتحسبوا من وقت تفعيل اللوحة.</i>"
    )
    return text, _kb([_b("🔄 تحديث", "adm:stats")], _back())


def _ap_filter_ids(flt):
    ids = [u for u in reversed(DB["users"]) if int(u) not in OWNER_IDS]
    if flt == "v":
        ids = [u for u in ids if DB["credits"].get(str(u)) == "max"]
    elif flt == "b":
        ids = [u for u in ids if DB["banned"].get(str(u))]
    return ids


def _ap_ubtn(uid, flt, page):
    k = str(uid)
    icon = "🚫" if DB["banned"].get(k) else ("💎" if DB["credits"].get(k) == "max" else "🟢")
    info = DB["info"].get(k, {})
    name = (info.get("name") or info.get("username") or "بدون اسم")[:18]
    return [_b(f"{icon} {name} • {uid}", f"adm:user:{uid}:{flt}:{page}")]


def ap_users(flt, page):
    ids = _ap_filter_ids(flt)
    total = len(ids)
    pages = max(1, -(-total // AP_PAGE_SIZE))
    page = max(0, min(page, pages - 1))
    chunk = ids[page * AP_PAGE_SIZE:(page + 1) * AP_PAGE_SIZE]
    title = {"a": "👥 المستخدمين", "v": "💎 الـ VIP", "b": "🚫 المحظورين"}[flt]
    text = f"{title}\nالإجمالي: <b>{total}</b> • صفحة {page + 1}/{pages}"
    if not chunk:
        text += "\n\nمفيش نتائج."
    keys = [_ap_ubtn(u, flt, page) for u in chunk]
    nav = []
    if page > 0:
        nav.append(_b("⬅️ السابق", f"adm:users:{flt}:{page - 1}"))
    nav.append(_b(f"{page + 1}/{pages}", "adm:noop"))
    if page < pages - 1:
        nav.append(_b("التالي ➡️", f"adm:users:{flt}:{page + 1}"))
    keys.append(nav)
    keys.append([_b("👥 الكل", "adm:users:a:0"), _b("💎 VIP", "adm:users:v:0"),
                 _b("🚫 محظورين", "adm:users:b:0")])
    keys.append([_b("🔎 بحث", "adm:search")])
    keys.append(_back())
    return text, _kb(*keys)


def ap_user_card(uid, flt="a", page=0):
    k = str(uid)
    if int(uid) not in DB["users"] and k not in DB["info"]:
        return "❌ المستخدم مش موجود.", _kb(_back(f"adm:users:{flt}:{page}"))
    info = DB["info"].get(k, {})
    cr = DB["credits"].get(k)
    banned = bool(DB["banned"].get(k))
    status = "🚫 محظور" if banned else ("🚪 سابق البوت" if k in DB["blocked"] else "🟢 نشط")
    uname = f"@{_esc(info.get('username'))}" if info.get("username") else "—"
    text = (
        "👤 <b>بيانات المستخدم</b>\n\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"📛 الاسم: {_esc(info.get('name')) or '—'}\n"
        f"🔗 اليوزر: {uname}\n"
        f"📅 انضم: {_ts(info.get('joined'))}\n"
        f"🕐 آخر ظهور: {_ts(info.get('last_seen'))}\n"
        f"🎟 الرصيد: <b>{_credit_label(cr, DB['vip_until'].get(k))}</b>\n"
        f"🎁 المحاولة المجانية: <b>{DB['trial_used'].get(k, 0)}/{DB['settings'].get('free_attempts', 1)}</b>\n"
        f"الحالة: {status}"
    )
    tail = f":{flt}:{page}"
    if cr == "max":
        vip_row = [_b("إلغاء VIP", f"adm:unvip:{uid}{tail}", style="danger"),
                   _b("تجديد 30 يوم", f"adm:vip:{uid}:30{tail}", style="success")]
    else:
        vip_row = [_b("VIP دائم", f"adm:vip:{uid}:0{tail}", style="success"),
                   _b("30 يوم", f"adm:vip:{uid}:30{tail}", style="primary"),
                   _b("7 أيام", f"adm:vip:{uid}:7{tail}", style="primary")]
    ban_btn = (_b("فك الحظر", f"adm:unban:{uid}{tail}", style="success") if banned
               else _b("حظر المستخدم", f"adm:ban:{uid}{tail}", style="danger"))
    return text, _kb(
        vip_row,
        [_b("+1 فرصة", f"adm:cr:{uid}:1{tail}", style="success"),
         _b("+5", f"adm:cr:{uid}:5{tail}", style="success"),
         _b("+10", f"adm:cr:{uid}:10{tail}", style="success")],
        [_b("إعادة المحاولة المجانية", f"adm:trial:{uid}{tail}", style="primary"),
         _b("تصفير", f"adm:reset:{uid}{tail}", style="danger")],
        [ban_btn],
        [_b("✉️ مراسلة", f"adm:dm:{uid}"), _b("🔗 فتح الحساب", url=f"tg://user?id={uid}")],
        _back(f"adm:users:{flt}:{page}"))


def ap_settings():
    st = DB["settings"]
    on = lambda v: "🟢 شغال" if v else "🔴 مقفول"
    sty = lambda v: "success" if v else "danger"
    text = (
        "⚙️ <b>الإعدادات</b>\n\n"
        f"📢 قناة الاشتراك: <code>{_esc(st.get('channel') or '— مفيش قناة')}</code>\n"
        f"📢 الاشتراك الإجباري (على كل الأزرار): {on(st.get('force_sub', True))}\n"
        f"🛠 وضع الصيانة: {on(st.get('maintenance'))}\n\n"
        f"🎁 المحاولة المجانية: {on(st.get('free_trial', True))}\n"
        f"🔢 عدد المحاولات المجانية: <b>{st.get('free_attempts', 1)}</b>\n"
        f"📚 فصول كل محاولة مجانية: <b>{st.get('free_chapters', 3)}</b>\n\n"
        f"🎨 الأزرار الملونة الأصلية: {on(st.get('native_colors', True))}\n\n"
        "<i>أي تغيير بيتطبق فورًا بدون إعادة تشغيل.</i>"
    )
    return text, _kb(
        [_b("الاشتراك الإجباري", "adm:tog:force_sub", style=sty(st.get("force_sub", False))),
         _b("الصيانة", "adm:tog:maintenance", style="danger" if st.get("maintenance") else "success")],
        [_b("المحاولة المجانية", "adm:tog:free_trial", style=sty(st.get("free_trial", True)))],
        [_b("➖ فصل", "adm:num:free_chapters:-1"),
         _b(f"📚 {st.get('free_chapters', 3)} فصول", "adm:noop"),
         _b("➕ فصل", "adm:num:free_chapters:1")],
        [_b("➖ محاولة", "adm:num:free_attempts:-1"),
         _b(f"🔢 {st.get('free_attempts', 1)} محاولات", "adm:noop"),
         _b("➕ محاولة", "adm:num:free_attempts:1")],
        [_b("✏️ تغيير القناة", "adm:chan"), _b("✏️ رسالة الشراء", "adm:ask_buy")],
        [_b("الأزرار الملونة الأصلية", "adm:tog:native_colors", style=sty(st.get("native_colors", True)))],
        _back())


def ap_admins():
    adm = [a for a in DB["settings"].get("admins", []) if int(a) not in OWNER_IDS]
    text = f"🛡 <b>الأدمنز</b>\n\n👑 المالك: <b>أنت</b>\n"
    text += "\n".join(f"• <code>{a}</code>" for a in adm) or "مفيش أدمنز تانيين."
    keys = [[_b(f"حذف {a}", f"adm:adm_del:{a}", style="danger")] for a in adm]
    keys.append([_b("إضافة أدمن", "adm:adm_add", style="success")])
    keys.append(_back())
    return text, _kb(*keys)


# ---------------- الإذاعة ----------------
def _bc_targets(mode):
    out = []
    for uid in DB["users"]:
        k = str(uid)
        if DB["banned"].get(k) or k in DB["blocked"] or int(uid) in OWNER_IDS:
            continue
        cr = DB["credits"].get(k)
        if mode == "vip" and cr != "max":
            continue
        if mode == "free" and cr == "max":
            continue
        out.append(uid)
    return out


def _bc_bar(done, total):
    n = int(10 * done / total) if total else 10
    return "█" * n + "░" * (10 - n)


def _bc_text(final=False):
    done = AP_BC["sent"] + AP_BC["failed"] + AP_BC["blocked"]
    if final:
        head = "⏹ <b>الإذاعة اتوقفت</b>" if AP_BC["stop"] else "✅ <b>خلصت الإذاعة</b>"
    else:
        head = "📢 <b>الإذاعة شغالة...</b>"
    el = max(1, int(time.time() - AP_BC["t0"]))
    return (f"{head}\n\n{_bc_bar(done, AP_BC['total'])} {done}/{AP_BC['total']}\n\n"
            f"✅ وصلت: <b>{AP_BC['sent']}</b>\n🚪 سابوا البوت: <b>{AP_BC['blocked']}</b>\n"
            f"⚠️ فشلت: <b>{AP_BC['failed']}</b>\n⏱ {el} ثانية")


def _bc_send_one(uid, src_chat, src_msg):
    for _ in range(3):
        try:
            bot.copy_message(uid, src_chat, src_msg)
            return "ok"
        except telebot.apihelper.ApiTelegramException as e:
            desc = (e.description or "").lower()
            if e.error_code == 429:
                wait = 5
                try:
                    wait = e.result_json.get("parameters", {}).get("retry_after", 5)
                except Exception:
                    pass
                time.sleep(wait + 1)
                continue
            if e.error_code == 403 or "chat not found" in desc or "deactivated" in desc:
                DB["blocked"][str(uid)] = 1
                return "blocked"
            return "fail"
        except Exception:
            time.sleep(1)
    return "fail"


def ap_run_broadcast(chat, panel, src_chat, src_msg, mode):
    ids = _bc_targets(mode)
    AP_BC.update(running=True, stop=False, total=len(ids), sent=0, failed=0,
                 blocked=0, t0=time.time())
    lock = threading.Lock()
    qu = queue.Queue()
    for i in ids:
        qu.put(i)

    def worker():
        while not AP_BC["stop"]:
            try:
                uid = qu.get_nowait()
            except queue.Empty:
                break
            res = _bc_send_one(uid, src_chat, src_msg)
            with lock:
                AP_BC[{"ok": "sent", "blocked": "blocked"}.get(res, "failed")] += 1
            time.sleep(AP_BC_DELAY)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(AP_BC_WORKERS)]
    for t in threads:
        t.start()
    stop_kb = _kb([_b("إيقاف", "adm:bc_stop", style="danger")])
    while any(t.is_alive() for t in threads):
        time.sleep(3)
        try:
            _show(chat, panel, _bc_text(), stop_kb)
        except Exception:
            pass
    AP_BC["running"] = False
    save_db(DB)
    try:
        _show(chat, panel, _bc_text(final=True), _kb(_back()))
    except Exception:
        pass


# ---------------- الأوامر ----------------
@bot.message_handler(commands=["admin"], chat_types=["private"])
def ap_cmd_admin(m):
    if not is_admin(m.from_user.id):
        return
    AP_STATE.pop(m.from_user.id, None)
    bot.send_message(m.chat.id, ap_home_text(), reply_markup=ap_home_kb(m.from_user.id))


@bot.message_handler(commands=["cancel"], chat_types=["private"])
def ap_cmd_cancel(m):
    if AP_STATE.pop(m.from_user.id, None):
        bot.send_message(m.chat.id, "تم الإلغاء ✅")


def _ap_ask(uid, chat, mid, action, text, data=None, back="adm:home"):
    AP_STATE[uid] = {"a": action, "chat": chat, "msg": mid, "d": data}
    _show(chat, mid, text + "\n\n<i>ابعتلي دلوقتي 👇</i>", _kb(_back(back)))


# ---------------- الأزرار ----------------
@bot.callback_query_handler(func=lambda c: c.data.startswith("adm:"))
def ap_callback(c):
    uid = c.from_user.id
    if not is_admin(uid):
        return bot.answer_callback_query(c.id, "⛔ مش مسموحلك", show_alert=True)
    p = c.data.split(":")[1:]
    act, a = p[0], p[1:]
    chat, mid = c.message.chat.id, c.message.message_id
    AP_STATE.pop(uid, None)
    if act.startswith("x"):                     # لوحة التحكم الكبيرة (للمالك)
        return ap2_dispatch(c, uid, act, a, chat, mid)
    answer, alert = "", False

    try:
        with DB_LOCK:
            if act in ("vip", "unvip", "cr", "reset", "ban", "unban", "trial"):
                target = a[0]
                tail = a[2:] if act in ("cr", "vip") else a[1:]
                flt, page = tail[0], int(tail[1])
                if act == "vip":
                    days = int(a[1])
                    DB["credits"][target] = "max"
                    if days > 0:
                        DB["vip_until"][target] = int(time.time()) + days * 86400
                    else:
                        DB["vip_until"].pop(target, None)
                    answer = "💎 تم تفعيل VIP " + (f"{days} يوم" if days else "دائم")
                elif act == "unvip":
                    DB["credits"][target] = 0
                    DB["vip_until"].pop(target, None)
                    answer = "تم إلغاء VIP"
                elif act == "trial":
                    DB["trial_used"].pop(target, None)
                    if DB["credits"].get(target) == 0:
                        DB["credits"].pop(target, None)
                    answer = "🎁 تم إعادة المحاولة المجانية"
                elif act == "reset":
                    DB["credits"][target] = 0
                    answer = "🔄 تم تصفير الفرص"
                elif act == "cr":
                    cur = DB["credits"].get(target)
                    if cur == "max":
                        answer = "الطالب VIP بالفعل"
                    else:
                        DB["credits"][target] = (cur if isinstance(cur, int) else 0) + int(a[1])
                        answer = f"✅ تمت إضافة {a[1]} فرصة"
                elif act == "ban":
                    if is_admin(int(target)):
                        answer, alert = "مينفعش تحظر أدمن", True
                    else:
                        DB["banned"][target] = True
                        answer = "🚫 تم الحظر"
                else:
                    DB["banned"].pop(target, None)
                    answer = "✅ تم فك الحظر"
                save_db(DB)
                _show(chat, mid, *ap_user_card(int(target), flt, page))
            elif act == "tog":
                if a[0] in ("force_sub", "maintenance", "free_trial", "native_colors"):
                    cur = DB["settings"].get(a[0], a[0] in ("free_trial", "native_colors"))
                    DB["settings"][a[0]] = not cur
                    save_db(DB)
                _show(chat, mid, *ap_settings())
            elif act == "num":
                key, d = a[0], int(a[1])
                if key in ("free_chapters", "free_attempts"):
                    lo, hi = (1, 20) if key == "free_chapters" else (0, 10)
                    dflt = 3 if key == "free_chapters" else 1
                    DB["settings"][key] = max(lo, min(hi, int(DB["settings"].get(key, dflt)) + d))
                    save_db(DB)
                _show(chat, mid, *ap_settings())
            elif act == "adm_del":
                if not is_owner(uid):
                    answer, alert = "⛔ للمالك فقط", True
                else:
                    DB["settings"]["admins"] = [x for x in DB["settings"].get("admins", [])
                                                if str(x) != a[0]]
                    save_db(DB)
                    _show(chat, mid, *ap_admins())

        if act == "noop":
            pass
        elif act == "home":
            _show(chat, mid, ap_home_text(), ap_home_kb(uid))
        elif act == "close":
            _del(chat, mid)
        elif act == "stats":
            _show(chat, mid, *ap_stats())
        elif act == "users":
            _show(chat, mid, *ap_users(a[0], int(a[1])))
        elif act == "user":
            _show(chat, mid, *ap_user_card(int(a[0]), a[1], int(a[2])))
        elif act == "search":
            _ap_ask(uid, chat, mid, "search", "🔎 ابعت ID أو يوزرنيم أو جزء من الاسم:",
                    back="adm:users:a:0")
        elif act == "dm":
            _ap_ask(uid, chat, mid, "dm",
                    f"✉️ ابعت الرسالة اللي هتتبعت للمستخدم <code>{a[0]}</code>:",
                    data=int(a[0]), back=f"adm:user:{a[0]}:a:0")
        elif act == "bc":
            if AP_BC["running"]:
                _show(chat, mid, _bc_text(), _kb([_b("إيقاف", "adm:bc_stop", style="danger")]))
            else:
                _ap_ask(uid, chat, mid, "broadcast",
                        "📢 <b>إذاعة</b>\nابعت الرسالة اللي عايز تذيعها (نص/صورة/فيديو/ملف...):")
        elif act == "bc_go":
            pend = AP_PENDING.pop(uid, None)
            if not pend:
                answer = "مفيش رسالة جاهزة"
                _show(chat, mid, ap_home_text(), ap_home_kb(uid))
            elif AP_BC["running"]:
                answer = "في إذاعة شغالة بالفعل"
            else:
                threading.Thread(target=ap_run_broadcast,
                                 args=(chat, mid, pend["chat"], pend["msg"], a[0]),
                                 daemon=True).start()
                answer = "بدأت الإذاعة 🚀"
        elif act == "bc_stop":
            AP_BC["stop"] = True
            answer = "جاري الإيقاف..."
        elif act == "bc_cancel":
            AP_PENDING.pop(uid, None)
            _show(chat, mid, ap_home_text(), ap_home_kb(uid))
        elif act == "set":
            _show(chat, mid, *ap_settings())
        elif act == "ask_buy":
            _ap_ask(uid, chat, mid, "buy",
                    "✏️ ابعت نص <b>رسالة الشراء</b> الجديدة (HTML مسموح).\n"
                    "تقدر تكتب <code>{chapters}</code> وهيتبدل بعدد فصول المحاولة المجانية.",
                    back="adm:set")
        elif act == "chan":
            _ap_ask(uid, chat, mid, "chan",
                    "📺 ابعت يوزر القناة الجديدة (<code>@channel</code>) أو الـ ID (<code>-100...</code>).\n"
                    "لازم البوت يكون أدمن فيها.\nابعت <code>-</code> لمسح القناة وإلغاء الاشتراك الإجباري.", back="adm:set")
        elif act in ("admins", "adm_add"):
            if not is_owner(uid):
                answer, alert = "⛔ للمالك فقط", True
            elif act == "admins":
                _show(chat, mid, *ap_admins())
            else:
                _ap_ask(uid, chat, mid, "adm_add", "🛡 ابعت ID الأدمن الجديد:", back="adm:admins")
        elif act == "backup":
            with DB_LOCK:
                save_db(DB)
                tmp = f"backup_{int(time.time())}.json"
                with open(USERS_FILE, "rb") as src, open(tmp, "wb") as dst:
                    dst.write(src.read())
            with open(tmp, "rb") as f:
                bot.send_document(chat, f, caption="💾 نسخة احتياطية " + _ts(int(time.time())))
            os.remove(tmp)
            answer = "اتبعتت ✅"
    except Exception as e:
        answer, alert = "⚠️ حصل خطأ: " + str(e)[:150], True
    try:
        bot.answer_callback_query(c.id, answer, show_alert=alert)
    except Exception:
        pass


# ---------------- استقبال الإدخال النصي من الأدمن ----------------
_AP_TEXT_ACTIONS = ("search", "chan", "adm_add", "buy")


@bot.message_handler(
    func=lambda m: m.chat.type == "private" and m.from_user.id in AP_STATE and is_admin(m.from_user.id),
    content_types=AP_ALL_TYPES)
def ap_on_state(m):
    uid = m.from_user.id
    st = AP_STATE.pop(uid)
    a, chat, mid = st["a"], st["chat"], st["msg"]
    if a.startswith("x"):
        return ap2_on_state(m, st)
    if a in _AP_TEXT_ACTIONS and not m.text:
        AP_STATE[uid] = st
        return bot.reply_to(m, "⚠️ ابعت نص بس.")
    if a not in ("broadcast", "dm"):          # الإذاعة والمراسلة محتاجين الرسالة الأصلية للنسخ
        _del(m.chat.id, m.message_id)
    t = (m.text or "").strip()

    try:
        if a == "broadcast":
            AP_PENDING[uid] = {"chat": m.chat.id, "msg": m.message_id}
            n_all, n_vip, n_free = (len(_bc_targets(x)) for x in ("all", "vip", "free"))
            _show(chat, mid, "📢 <b>تأكيد الإذاعة</b>\nالرسالة اللي فوق هي اللي هتتبعت. اختار الجمهور:",
                  _kb([_b(f"للكل ({n_all})", "adm:bc_go:all", style="success")],
                      [_b(f"VIP بس ({n_vip})", "adm:bc_go:vip", style="primary"),
                       _b(f"غير VIP ({n_free})", "adm:bc_go:free", style="primary")],
                      [_b("إلغاء", "adm:bc_cancel", style="danger")]))
        elif a == "dm":
            try:
                bot.copy_message(st["d"], m.chat.id, m.message_id)
                res = "✅ الرسالة اتبعتت.\n\n"
            except Exception as e:
                res = "⚠️ فشل الإرسال: " + _esc(str(e)[:100]) + "\n\n"
            text, kb = ap_user_card(st["d"])
            _show(chat, mid, res + text, kb)
        elif a == "search":
            rows = []
            if t.lstrip("-").isdigit():
                if (int(t) in DB["users"] or t in DB["info"]) and int(t) not in OWNER_IDS:
                    rows = [int(t)]
            else:
                needle = t.lstrip("@").lower()
                for k, i in DB["info"].items():
                    if int(k) in OWNER_IDS:
                        continue
                    if needle in (i.get("username") or "").lower() or needle in (i.get("name") or "").lower():
                        rows.append(int(k))
                        if len(rows) >= 8:
                            break
            if len(rows) == 1:
                _show(chat, mid, *ap_user_card(rows[0]))
            elif rows:
                keys = [_ap_ubtn(u, "a", 0) for u in rows] + [_back("adm:users:a:0")]
                _show(chat, mid, f"🔎 نتائج البحث ({len(rows)}):", _kb(*keys))
            else:
                _show(chat, mid, "❌ مفيش نتائج.", _kb([_b("🔎 بحث تاني", "adm:search")],
                                                      _back("adm:users:a:0")))
        elif a == "chan":
            if t in ("-", "0"):                      # مسح القناة = إلغاء الاشتراك الإجباري
                with DB_LOCK:
                    DB["settings"]["channel"] = ""
                    SUB_CACHE.clear()
                    save_db(DB)
                return _show(chat, mid, *ap_settings())
            ref = t if t.startswith("@") or t.lstrip("-").isdigit() else "@" + t
            bot.get_chat(ref)                       # يتأكد إن القناة موجودة والبوت شايفها
            with DB_LOCK:
                DB["settings"]["channel"] = ref
                SUB_CACHE.clear()
                save_db(DB)
            _show(chat, mid, *ap_settings())
        elif a == "buy":
            with DB_LOCK:
                DB["settings"]["buy_text"] = getattr(m, "html_text", None) or t
                save_db(DB)
            _show(chat, mid, "✅ تم حفظ رسالة الشراء. دي المعاينة:\n\n" +
                  DB["settings"]["buy_text"].replace("{chapters}", str(DB["settings"].get("free_chapters", 3))),
                  _kb(_back("adm:set")))
        elif a == "adm_add":
            if t.isdigit():
                with DB_LOCK:
                    adm = DB["settings"].setdefault("admins", [])
                    if int(t) not in adm:
                        adm.append(int(t))
                    save_db(DB)
            _show(chat, mid, *ap_admins())
    except Exception as e:
        _show(chat, mid, "⚠️ حصل خطأ: " + _esc(str(e)[:200]), _kb(_back()))


@bot.message_handler(commands=["colors"], chat_types=["private"])
def ap_cmd_colors(m):
    if not is_owner(m.from_user.id):
        return
    arg = (m.text or "").split()[1:2]
    if not arg or arg[0] not in ("on", "off"):
        cur = "شغالة" if DB["settings"].get("native_colors", True) else "مقفولة"
        return bot.send_message(m.chat.id, f"🎨 الألوان الأصلية حاليًا: {cur}\nاستخدم: /colors on أو /colors off")
    DB["settings"]["native_colors"] = (arg[0] == "on")
    save_db(DB)
    bot.send_message(m.chat.id, "🎨 الألوان الأصلية: " + ("✅ اتفعلت" if arg[0] == "on" else "⛔ اتقفلت (إيموجي ملون بدلها)"))


# ==========================================
# 🎛 لوحة التحكم الكبيرة للمالك
#    النصوص / الأزرار والألوان / المراحل والمواد / الترحيب / المسابقة / الأسعار / الأدوات / النظام
# ==========================================
def _to_owners(text, **kw):
    """إشعار لكل المالكين (كل واحد بيوصله لوحده)."""
    for o in OWNER_IDS:
        try:
            bot.send_message(o, text, **kw)
        except Exception:
            pass


def _n_users():
    return sum(1 for u in DB["users"] if int(u) not in OWNER_IDS)


START_TIME = time.time()
ERRORS = []
AP2_PAGE = 8
_STY_ICON = {"success": "🟢", "primary": "🔵", "danger": "🔴", "": "⚪"}
_STY_NAME = {"success": "أخضر", "primary": "أزرق", "danger": "أحمر", "": "بدون لون"}
_STY_CODE = {"s": "success", "p": "primary", "d": "danger", "n": ""}


def log_error(where, err):
    ERRORS.append((int(time.time()), str(where), str(err)[:220]))
    del ERRORS[:-15]


def _nav(prefix, page, pages):
    nav = []
    if page > 0:
        nav.append(_b("⬅️", f"{prefix}:{page - 1}"))
    nav.append(_b(f"{page + 1}/{pages}", "adm:noop"))
    if page < pages - 1:
        nav.append(_b("➡️", f"{prefix}:{page + 1}"))
    return nav


def _uptime():
    s = int(time.time() - START_TIME)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, _ = divmod(s, 60)
    return (f"{d}ي " if d else "") + f"{h}س {m}د"


# ---------------- الرئيسية ----------------
def ap_home_kb(uid):
    if not is_owner(uid):
        return _kb(
            [_b("📊 الإحصائيات", "adm:stats", style="primary"), _b("👥 المستخدمين", "adm:users:a:0", style="success")],
            [_b("📢 إذاعة", "adm:bc", style="success"), _b("⚙️ الإعدادات", "adm:set", style="primary")],
            [_b("إغلاق", "adm:close", style="danger")])
    return _kb(
        [_b("📊 الإحصائيات", "adm:stats", style="primary"), _b("👥 المستخدمين", "adm:users:a:0", style="success")],
        [_b("📝 النصوص", "adm:xt:0", style="success"), _b("🔘 الأزرار والألوان", "adm:xb:0", style="danger")],
        [_b("📚 المراحل والمواد", "adm:xc", style="primary"), _b("🖼 الترحيب", "adm:xw", style="success")],
        [_b("💰 الأسعار والتواصل", "adm:xm", style="danger"), _b("🎉 المسابقة", "adm:xk", style="primary")],
        [_b("📢 إذاعة", "adm:bc", style="success"), _b("⚙️ الإعدادات", "adm:set", style="primary")],
        [_b("🧰 أدوات سريعة", "adm:xtool", style="danger"), _b("🖥 حالة النظام", "adm:xs", style="success")],
        [_b("🛡 الأدمنز", "adm:admins"), _b("💾 نسخة احتياطية", "adm:backup")],
        [_b("إغلاق", "adm:close", style="danger")])


def ap_home_text():
    st = DB["settings"]
    running = sum(1 for u in USERS.values() if u.get("running"))
    ok, bad = DB.get("success", 0), DB.get("failed", 0)
    rate = (ok * 100 // (ok + bad)) if (ok + bad) else 0
    flags = []
    if st.get("maintenance"):
        flags.append("🛠 صيانة")
    if st.get("force_sub", False) and st.get("channel"):
        flags.append("📢 اشتراك إجباري")
    return (f"👑 <b>لوحة تحكم Hamo</b>\n{LINE}\n"
            f"👥 المستخدمين: <b>{_n_users()}</b>   ⚡ شغال الآن: <b>{running}</b>\n"
            f"✅ ناجح: <b>{ok}</b>   ❌ فاشل: <b>{bad}</b>   📈 <b>{rate}%</b>\n"
            f"⏱ مدة التشغيل: <b>{_uptime()}</b>\n"
            + (f"⚠️ {' • '.join(flags)}\n" if flags else "")
            + f"{LINE}\nاختر القسم اللي عايز تتحكم فيه 👇")


# ---------------- 📝 النصوص ----------------
def ap2_texts(page=0):
    keys = list(TEXTS)
    pages = max(1, -(-len(keys) // AP2_PAGE))
    page = max(0, min(page, pages - 1))
    ov = DB["settings"].get("texts") or {}
    rows = [[_b(("✏️ " if k in ov else "") + TEXTS[k][0], f"adm:xtk:{k}", style="primary" if k in ov else "success")]
            for k in keys[page * AP2_PAGE:(page + 1) * AP2_PAGE]]
    rows.append(_nav("adm:xt", page, pages))
    rows.append(_back())
    text = (f"📝 <b>نصوص البوت</b>\n{LINE}\nكل رسالة المستخدم بيشوفها تقدر تغيّرها حرف بحرف.\n"
            f"✏️ = معدّلة عن الأصل • عدد النصوص: <b>{len(keys)}</b>")
    return text, _kb(*rows)


def ap2_text_card(key):
    label, default, vars_ = TEXTS[key]
    ov = DB["settings"].get("texts") or {}
    cur = ov.get(key) or default
    raw = html.escape(cur if len(cur) < 1500 else cur[:1500] + "…")
    text = f"📝 <b>{label}</b>\n{LINE}\n<b>النص الحالي (بالكود):</b>\n<pre>{raw}</pre>"
    if vars_:
        text += "\n<b>المتغيرات:</b> " + " ".join("<code>{" + v + "}</code>" for v in vars_)
    text += "\n<i>HTML مسموح: &lt;b&gt; &lt;i&gt; &lt;code&gt; &lt;u&gt;</i>"
    if key in ov:
        text += "\n✏️ <i>معدّل عن الأصل</i>"
    return text, _kb(
        [_b("✏️ تعديل", f"adm:xte:{key}", style="success"), _b("👁 معاينة", f"adm:xtp:{key}", style="primary")],
        [_b("♻️ رجوع للأصلي", f"adm:xtr:{key}", style="danger")],
        _back("adm:xt:0"))


# ---------------- 🔘 الأزرار ----------------
def ap2_btns(page=0):
    keys = list(BUTTONS)
    pages = max(1, -(-len(keys) // AP2_PAGE))
    page = max(0, min(page, pages - 1))
    rows = []
    for k in keys[page * AP2_PAGE:(page + 1) * AP2_PAGE]:
        ov = btn_override(k)
        icon = "🙈" if ov.get("h") else _STY_ICON[btn_style(k)]
        rows.append([_b(f"{icon} {btn_label(k)}", f"adm:xbk:{k}")])
    rows.append(_nav("adm:xb", page, pages))
    rows.append([_b("🎨 ألوان تلقائية متنوعة", "adm:xbauto", style="success"),
                 _b("♻️ كل الأزرار للأصل", "adm:xbreset", style="danger")])
    rows.append(_back())
    text = (f"🔘 <b>الأزرار والألوان</b>\n{LINE}\nاضغط على أي زرار تغيّر اسمه، لونه، أو تخفيه.\n"
            "🟢 أخضر  🔵 أزرق  🔴 أحمر  ⚪ بدون لون  🙈 مخفي")
    return text, _kb(*rows)


def ap2_btn_card(key):
    grp, d_label, d_style = BUTTONS[key]
    ov = btn_override(key)
    page = list(BUTTONS).index(key) // AP2_PAGE
    text = (f"🔘 <b>زرار: {html.escape(btn_label(key))}</b>\n{LINE}\n"
            f"📂 المجموعة: {BTN_GROUPS[grp]}\n"
            f"🎨 اللون: {_STY_ICON[btn_style(key)]} {_STY_NAME[btn_style(key)]}\n"
            f"👁 الحالة: {'🙈 مخفي' if ov.get('h') else '✅ ظاهر'}\n"
            f"<i>الزرار اللي تحت هو معاينة حية بنفس اللون.</i>")
    prev = _b(btn_label(key), "adm:noop", style=btn_style(key) or None)
    return text, _kb(
        [prev],
        [_b("✏️ تغيير الاسم", f"adm:xbe:{key}", style="primary")],
        [_b("🟢 أخضر", f"adm:xbc:{key}:s", style="success"), _b("🔵 أزرق", f"adm:xbc:{key}:p", style="primary"),
         _b("🔴 أحمر", f"adm:xbc:{key}:d", style="danger"), _b("⚪ بدون", f"adm:xbc:{key}:n")],
        [_b("👁 إظهار" if ov.get("h") else "🙈 إخفاء", f"adm:xbh:{key}", style="success" if ov.get("h") else "danger"),
         _b("♻️ الأصلي", f"adm:xbr:{key}")],
        _back(f"adm:xb:{page}"))


# ---------------- 📚 المراحل والمواد ----------------
def ap2_courses():
    rows = []
    lines = []
    for (g, m), c in [(k, v) for k, v in COURSES.items() if len(k) == 2]:
        on = course_enabled(g, m)
        ready = course_ready(c)
        nm = f"{GRADES[g]} • {course_name(c, m)}"
        lines.append(f"{'🟢' if on else '🔴'} {nm} — {'✅ الملف جاهز' if ready else '⚠️ الملف ناقص'}")
        rows.append([_b(f"{'🟢 شغالة' if on else '🔴 مقفولة'} | {nm}", f"adm:xct:{g}:{m}",
                        style="success" if on else "danger")])
    rows.append([_b("— الأنظمة —", "adm:noop")])
    for sy, nm in SYSTEMS.items():
        on = system_enabled(sy)
        rows.append([_b(f"{'🟢 شغال' if on else '🔴 مقفول'} | {nm}", f"adm:xsy:{sy}", style="success" if on else "danger")])
    rows.append(_back())
    text = (f"📚 <b>المراحل والمواد والأنظمة</b>\n{LINE}\n" + "\n".join(lines) +
            f"\n{LINE}\nاضغط على مادة أو نظام تقفله/تفتحه (المقفول بيختفي من القوائم).\n"
            "<i>الأزهر/صنايع/فني/لغات بتحل من نفس إجابات تانية وأولى.</i>")
    return text, _kb(*rows)


# ---------------- 🖼 الترحيب ----------------
def ap2_welcome():
    media = DB["settings"].get("welcome_media")
    cur = "الافتراضي (الصورة الجاهزة)" if media is None else ("بدون صورة (نص فقط)" if media.get("type") == "none"
                                                      else {"photo": "صورة", "video": "فيديو", "animation": "GIF"}.get(media.get("type"), "؟"))
    text = (f"🖼 <b>الترحيب</b>\n{LINE}\nالميديا الحالية: <b>{cur}</b>\n"
            "ابعتلي صورة أو GIF أو فيديو وهتبقى هي رسالة البداية.")
    return text, _kb(
        [_b("🖼 تغيير الصورة / GIF / فيديو", "adm:xwm", style="success")],
        [_b("📝 تعديل نص الترحيب", "adm:xtk:welcome", style="primary"),
         _b("💎 نص الـ VIP", "adm:xtk:welcome_vip", style="primary")],
        [_b("🗑 بدون صورة (نص فقط)", "adm:xwx", style="danger"), _b("♻️ الافتراضي", "adm:xwr")],
        [_b("👁 معاينة", "adm:xwp", style="success")],
        _back())


# ---------------- 🎉 المسابقة ----------------
def ap2_contest():
    rows = contest_rows()
    text = (f"🎉 <b>المسابقة</b>\n{LINE}\nعدد المتسابقين: <b>{len(rows)}</b>\n\n"
            + contest_text())
    return text, _kb(
        [_b("✏️ تعديل نص الجوايز/الشروط", "adm:xtk:contest_extra", style="success")],
        [_b("🔘 زرار المسابقة (إخفاء/لون)", "adm:xbk:home_contest", style="primary")],
        [_b("🏆 تصفير الترتيب", "adm:xk2", style="danger")],
        _back())


# ---------------- 💰 الأسعار والتواصل ----------------
def ap2_money():
    st = DB["settings"]
    buy = st.get("buy_text") or "(الافتراضية)"
    text = (f"💰 <b>الأسعار والتواصل</b>\n{LINE}\n"
            f"👤 يوزر التواصل (DEV/الشراء): <b>{_esc(owner_un())}</b>\n"
            f"🎁 المحاولة المجانية: <b>{'شغالة' if st.get('free_trial', True) else 'مقفولة'}</b> "
            f"({st.get('free_attempts', 1)} محاولة × {st.get('free_chapters', 3)} فصول)\n\n"
            f"<b>رسالة الشراء الحالية:</b>\n{_esc(buy)[:900]}")
    return text, _kb(
        [_b("✏️ رسالة الشراء/الأسعار", "adm:ask_buy", style="success")],
        [_b("👤 تغيير يوزر التواصل", "adm:xme", style="primary")],
        [_b("🔘 زرار الشراء", "adm:xbk:buy_owner", style="primary"), _b("🔘 زرار DEV", "adm:xbk:home_dev", style="primary")],
        [_b("🎁 إعدادات المحاولة المجانية", "adm:set", style="danger")],
        _back())


# ---------------- 🧰 الأدوات ----------------
def ap2_tools():
    text = (f"🧰 <b>أدوات سريعة</b>\n{LINE}\n"
            "عمليات جماعية على كل المستخدمين. كل زرار بيطلب تأكيد.")
    return text, _kb(
        [_b("🎁 فرص لكل المستخدمين", "adm:xgive", style="success")],
        [_b("🔄 تصفير المحاولات المجانية للكل", "adm:xtool2:trials", style="primary")],
        [_b("🔓 فك حظر الكل", "adm:xtool2:unban", style="primary")],
        [_b("⏹ إيقاف كل الجلسات الشغالة", "adm:xtool2:stop", style="danger")],
        [_b("🧹 مسح كاش الاشتراك", "adm:xtool2:cache")],
        _back())


# ---------------- 🖥 حالة النظام ----------------
def ap2_sys():
    mp = int(DB["settings"].get("max_parallel", 0) or 0)
    running = [(k, u) for k, u in USERS.items() if u.get("running")]
    try:
        size = os.path.getsize(USERS_FILE) // 1024
    except Exception:
        size = 0
    courses = "\n".join(f"{'✅' if course_ready(c) else '⚠️'} {GRADES[k[0]]} • {course_name(c, k[1])}"
                        for k, c in COURSES.items() if len(k) == 2)
    errs = "\n".join(f"• {_ts(t)} [{_esc(w)}] <code>{_esc(e)[:90]}</code>" for t, w, e in ERRORS[-5:]) or "مفيش أخطاء ✅"
    text = (f"🖥 <b>حالة النظام</b>\n{LINE}\n"
            f"⏱ مدة التشغيل: <b>{_uptime()}</b>\n"
            f"⚡ جلسات شغالة: <b>{len(running)}</b>\n"
            f"🔢 حد التشغيل المتزامن: <b>{mp if mp else 'بلا حد'}</b>\n"
            f"💾 حجم القاعدة: <b>{size} KB</b> • 👥 {_n_users()}\n"
            f"🐍 Python {sys.version.split()[0]}\n\n"
            f"📚 <b>المواد:</b>\n{courses}\n\n"
            f"📜 <b>آخر الأخطاء:</b>\n{errs}")
    return text, _kb(
        [_b("➖", "adm:xnum:max_parallel:-1"), _b(f"🔢 حد التشغيل: {mp if mp else '∞'}", "adm:noop"),
         _b("➕", "adm:xnum:max_parallel:1")],
        [_b("🔄 تحديث", "adm:xs", style="primary"), _b("🗑 مسح الأخطاء", "adm:xserr", style="danger")],
        _back())


# ---------------- الموزّع ----------------
def ap2_dispatch(c, uid, act, a, chat, mid):
    answer, alert = "", False
    try:
        if not is_owner(uid):
            answer, alert = "⛔ للمالك فقط", True
        elif act == "xt":
            _show(chat, mid, *ap2_texts(int(a[0])))
        elif act == "xtk":
            assert a[0] in TEXTS
            _show(chat, mid, *ap2_text_card(a[0]))
        elif act == "xte":
            assert a[0] in TEXTS
            vars_ = TEXTS[a[0]][2]
            _ap_ask(uid, chat, mid, "xtext",
                    f"✏️ ابعت النص الجديد لـ <b>{TEXTS[a[0]][0]}</b>\n"
                    "(HTML مسموح، والمتغيرات بين أقواس: " + (" ".join("<code>{" + v + "}</code>" for v in vars_) or "مفيش") + ")",
                    data=a[0], back=f"adm:xtk:{a[0]}")
        elif act == "xtr":
            with DB_LOCK:
                (DB["settings"].get("texts") or {}).pop(a[0], None)
                save_db(DB)
            _show(chat, mid, *ap2_text_card(a[0]))
            answer = "♻️ رجع للأصلي"
        elif act == "xtp":
            cur = (DB["settings"].get("texts") or {}).get(a[0]) or TEXTS[a[0]][1]
            bot.send_message(chat, render_sample(cur), parse_mode="HTML")
            answer = "👁 اتبعتت المعاينة"
        # ---- الأزرار ----
        elif act == "xb":
            _show(chat, mid, *ap2_btns(int(a[0])))
        elif act == "xbk":
            assert a[0] in BUTTONS
            _show(chat, mid, *ap2_btn_card(a[0]))
        elif act == "xbe":
            assert a[0] in BUTTONS
            _ap_ask(uid, chat, mid, "xbtn", f"✏️ ابعت الاسم الجديد للزرار (إيموجي مسموح، بحد أقصى 40 حرف):\n"
                    f"الحالي: <b>{html.escape(btn_label(a[0]))}</b>", data=a[0], back=f"adm:xbk:{a[0]}")
        elif act in ("xbc", "xbh", "xbr"):
            assert a[0] in BUTTONS
            with DB_LOCK:
                ov = DB["settings"].setdefault("btn", {}).setdefault(a[0], {})
                if act == "xbc":
                    ov["s"] = _STY_CODE[a[1]]
                elif act == "xbh":
                    ov["h"] = not ov.get("h")
                else:
                    DB["settings"]["btn"].pop(a[0], None)
                save_db(DB)
            _show(chat, mid, *ap2_btn_card(a[0]))
        elif act == "xbauto":
            cyc = ["success", "primary", "danger"]
            with DB_LOCK:
                bt = DB["settings"].setdefault("btn", {})
                counters = {}
                for k, (grp, _l, _s) in BUTTONS.items():
                    n = counters.get(grp, 0)
                    counters[grp] = n + 1
                    if k in ("back", "home_dev"):
                        bt.setdefault(k, {})["s"] = ""
                    else:
                        bt.setdefault(k, {})["s"] = cyc[n % 3]
                save_db(DB)
            _show(chat, mid, *ap2_btns(0))
            answer = "🎨 اتلونت الأزرار بألوان متنوعة"
        elif act == "xbreset":
            with DB_LOCK:
                DB["settings"]["btn"] = {}
                save_db(DB)
            _show(chat, mid, *ap2_btns(0))
            answer = "♻️ رجعت كل الأزرار للأصل"
        # ---- المواد ----
        elif act == "xc":
            _show(chat, mid, *ap2_courses())
        elif act == "xct":
            with DB_LOCK:
                off = DB["settings"].setdefault("course_off", [])
                k = f"{a[0]}:{a[1]}"
                if k in off:
                    off.remove(k)
                else:
                    off.append(k)
                save_db(DB)
            _show(chat, mid, *ap2_courses())
        elif act == "xsy":
            assert a[0] in SYSTEMS
            with DB_LOCK:
                off = DB["settings"].setdefault("system_off", [])
                if a[0] in off:
                    off.remove(a[0])
                else:
                    off.append(a[0])
                save_db(DB)
            _show(chat, mid, *ap2_courses())
        # ---- الترحيب ----
        elif act == "xw":
            _show(chat, mid, *ap2_welcome())
        elif act == "xwm":
            _ap_ask(uid, chat, mid, "xmedia", "🖼 ابعت <b>صورة</b> أو <b>GIF</b> أو <b>فيديو</b> للترحيب:", back="adm:xw")
        elif act in ("xwx", "xwr"):
            with DB_LOCK:
                if act == "xwx":
                    DB["settings"]["welcome_media"] = {"type": "none"}
                else:
                    DB["settings"].pop("welcome_media", None)
                save_db(DB)
            _show(chat, mid, *ap2_welcome())
        elif act == "xwp":
            send_home(chat, c.from_user.first_name)
            answer = "👁 اتبعتت المعاينة"
        # ---- المسابقة ----
        elif act == "xk":
            _show(chat, mid, *ap2_contest())
        elif act == "xk2":
            _show(chat, mid, "🏆 <b>تأكيد تصفير ترتيب المسابقة؟</b>\nكل نقاط المتسابقين هتتمسح (إحصائيات الحل الشخصية كمان).",
                  _kb([_b("✅ أيوه صفّر", "adm:xk3", style="danger"), _b("إلغاء", "adm:xk", style="success")]))
        elif act == "xk3":
            with DB_LOCK:
                DB["ustats"] = {}
                save_db(DB)
            _show(chat, mid, *ap2_contest())
            answer = "🏆 اتصفّر الترتيب"
        # ---- الأسعار والتواصل ----
        elif act == "xm":
            _show(chat, mid, *ap2_money())
        elif act == "xme":
            _ap_ask(uid, chat, mid, "xowner", "👤 ابعت يوزر التواصل الجديد (مثال: <code>@Hamo_fun</code>):", back="adm:xm")
        # ---- الأدوات ----
        elif act == "xtool":
            _show(chat, mid, *ap2_tools())
        elif act == "xgive":
            _ap_ask(uid, chat, mid, "xgive", "🎁 ابعت عدد الفرص اللي هتتضاف لكل مستخدم (رقم من 1 لـ 50):", back="adm:xtool")
        elif act == "xtool2":
            names = {"trials": "تصفير المحاولات المجانية للكل", "unban": "فك حظر الكل",
                     "stop": "إيقاف كل الجلسات الشغالة", "cache": "مسح كاش الاشتراك"}
            _show(chat, mid, f"⚠️ <b>تأكيد: {names[a[0]]}؟</b>",
                  _kb([_b("✅ تأكيد", f"adm:xtool3:{a[0]}", style="danger"), _b("إلغاء", "adm:xtool", style="success")]))
        elif act == "xtool3":
            with DB_LOCK:
                if a[0] == "trials":
                    DB["trial_used"] = {}
                    answer = "🔄 اتصفّرت المحاولات المجانية"
                elif a[0] == "unban":
                    DB["banned"] = {}
                    answer = "🔓 اتفك الحظر عن الكل"
                elif a[0] == "stop":
                    for u in USERS.values():
                        u["running"] = False
                    answer = "⏹ اتوقفت الجلسات"
                elif a[0] == "cache":
                    SUB_CACHE.clear()
                    answer = "🧹 اتمسح الكاش"
                save_db(DB)
            _show(chat, mid, *ap2_tools())
        # ---- النظام ----
        elif act == "xs":
            _show(chat, mid, *ap2_sys())
        elif act == "xserr":
            del ERRORS[:]
            _show(chat, mid, *ap2_sys())
        elif act == "xnum":
            if a[0] == "max_parallel":
                with DB_LOCK:
                    DB["settings"]["max_parallel"] = max(0, min(200, int(DB["settings"].get("max_parallel", 0) or 0) + int(a[1])))
                    save_db(DB)
            _show(chat, mid, *ap2_sys())
    except Exception as e:
        log_error("panel:" + act, e)
        answer, alert = "⚠️ حصل خطأ: " + str(e)[:150], True
    try:
        bot.answer_callback_query(c.id, answer, show_alert=alert)
    except Exception:
        pass


# ---------------- استقبال الإدخال (نص/ميديا) من المالك ----------------
def ap2_on_state(m, st):
    uid = m.from_user.id
    a, chat, mid, d = st["a"], st["chat"], st["msg"], st.get("d")
    t = (m.text or "").strip()
    try:
        if a == "xtext":
            if not m.text:
                AP_STATE[uid] = st
                return bot.reply_to(m, "⚠️ ابعت نص بس.")
            new = getattr(m, "html_text", None) or t
            _del(m.chat.id, m.message_id)
            try:
                bot.send_message(m.chat.id, render_sample(new), parse_mode="HTML")      # معاينة + تحقق من صحة الـ HTML
            except Exception as e:
                AP_STATE[uid] = st
                return _show(chat, mid, "⚠️ النص فيه خطأ في الـ HTML:\n<code>" + _esc(str(e)[:200]) +
                             "</code>\nابعت نص تاني 👇", _kb(_back(f"adm:xtk:{d}")))
            with DB_LOCK:
                texts = DB["settings"].setdefault("texts", {})
                if new == TEXTS[d][1]:
                    texts.pop(d, None)
                else:
                    texts[d] = new
                save_db(DB)
            _show(chat, mid, *ap2_text_card(d))
        elif a == "xbtn":
            if not m.text:
                AP_STATE[uid] = st
                return bot.reply_to(m, "⚠️ ابعت نص بس.")
            _del(m.chat.id, m.message_id)
            with DB_LOCK:
                DB["settings"].setdefault("btn", {}).setdefault(d, {})["l"] = t[:40]
                save_db(DB)
            _show(chat, mid, *ap2_btn_card(d))
        elif a == "xmedia":
            if m.content_type == "photo":
                media = {"type": "photo", "id": m.photo[-1].file_id}
            elif m.content_type == "animation":
                media = {"type": "animation", "id": m.animation.file_id}
            elif m.content_type == "video":
                media = {"type": "video", "id": m.video.file_id}
            else:
                AP_STATE[uid] = st
                return bot.reply_to(m, "⚠️ ابعت صورة أو GIF أو فيديو.")
            _del(m.chat.id, m.message_id)
            with DB_LOCK:
                DB["settings"]["welcome_media"] = media
                save_db(DB)
            _show(chat, mid, *ap2_welcome())
        elif a == "xowner":
            u = t.lstrip("@")
            if not re.fullmatch(r"[A-Za-z0-9_]{4,32}", u):
                AP_STATE[uid] = st
                return bot.reply_to(m, "⚠️ يوزر غير صالح. مثال: @Hamo_fun")
            _del(m.chat.id, m.message_id)
            with DB_LOCK:
                DB["settings"]["owner_username"] = "@" + u
                save_db(DB)
            _show(chat, mid, *ap2_money())
        elif a == "xgive":
            _del(m.chat.id, m.message_id)
            if not t.isdigit() or not (1 <= int(t) <= 50):
                AP_STATE[uid] = st
                return _show(chat, mid, "⚠️ ابعت رقم من 1 لـ 50 👇", _kb(_back("adm:xtool")))
            n = 0
            with DB_LOCK:
                for u in DB["users"]:
                    k = str(u)
                    cur = DB["credits"].get(k)
                    if cur == "max":
                        continue
                    DB["credits"][k] = (cur if isinstance(cur, int) else 0) + int(t)
                    n += 1
                save_db(DB)
            _show(chat, mid, f"🎁 اتضاف <b>{t}</b> فرصة لـ <b>{n}</b> مستخدم ✅", _kb(_back("adm:xtool")))
    except Exception as e:
        log_error("panel-input:" + str(a), e)
        _show(chat, mid, "⚠️ حصل خطأ: " + _esc(str(e)[:200]), _kb(_back()))



# ==========================================
# 🧯 تشغيل آمن للحل: أي خطأ بيتعرض بدل ما يفضل "جاري تسجيل الدخول" للأبد
# ==========================================
def _safe_run(fn, cid, message_id, *args):
    try:
        fn(cid, message_id, *args)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        print("RUN ERROR:", err)
        log_error("solve", err)
        try:
            bot.edit_message_text(f"❌ <b>حصل خطأ أثناء الحل:</b>\n<code>{html.escape(err[:300])}</code>",
                                  cid, message_id, reply_markup=_contact_kb(), parse_mode="HTML")
        except Exception:
            pass
        try:
            _to_owners(f"⚠️ خطأ في الحل للمستخدم <code>{cid}</code>:\n<code>{html.escape(err[:500])}</code>",
                             parse_mode="HTML")
        except Exception:
            pass
    finally:
        try:
            USERS[cid]["running"] = False
        except Exception:
            pass


# ==========================================
# 🧠 استقبال الأزرار
# ==========================================
def _ack(call, text=None, alert=False):
    try:
        bot.answer_callback_query(call.id, text, show_alert=alert) if text else bot.answer_callback_query(call.id)
    except Exception:
        pass


def _say(cid, text, kb=None):
    try:
        bot.send_message(cid, text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:
        print(f"Send Error: {e}")


def _drop(call):
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: not (c.data or "").startswith("adm:"))
def cb(call):
    cid = call.message.chat.id
    d = call.data or ""
    track_user(call.message.chat)
    if not user_gate(cid, call):          # حظر / صيانة / اشتراك القناة — على كل زر
        return
    if cid not in USERS:
        USERS[cid] = {"running": False}

    # زر رجوع: نمسح الرسالة الحالية ونرجّع الشاشة اللي قبلها
    if d.startswith("b:"):
        _drop(call)
        d = d[2:]

    # ---------- الرئيسية ----------
    if d == "n:home":
        _ack(call)
        send_home(cid, call.from_user.first_name, DB.get("credits", {}).get(str(cid)) == "max")

    elif d in ("n:stats", "my_stats"):
        _ack(call)
        _say(cid, stats_text(cid, call.from_user.first_name), _kbn([BT("back", "b:n:home")]))

    elif d == "n:contest":
        _ack(call)
        _say(cid, contest_text(), _kbn([BT("back", "b:n:home")]))

    # ---------- النظام ← الصف ← النوع ← المادة ----------
    elif d.startswith("n:sys:"):
        sy = d.split(":")[2]
        if sy not in SYSTEMS or not system_enabled(sy):
            return _ack(call)
        _ack(call)
        _say(cid, T("pick_grade", system=SYSTEMS[sy]), kb_grades(sy))

    elif d.startswith("g:"):
        _, sy, g = (d.split(":") + ["", ""])[:3]
        if sy not in SYSTEMS or g not in GRADES:
            return _ack(call)
        _ack(call)
        if sy in NO_TYPE_SYSTEMS:
            _say(cid, T("pick_mat2", grade=GRADES[g], system=SYSTEMS[sy]), kb_materials(sy, g, "gen", back=f"b:n:sys:{sy}"))
        else:
            _say(cid, T("pick_type", grade=GRADES[g], system=SYSTEMS[sy]), kb_types(sy, g))

    elif d.startswith("t:"):
        _, sy, g, t = (d.split(":") + ["", "", ""])[:4]
        if sy not in SYSTEMS or g not in GRADES or t not in TYPES:
            return _ack(call)
        _ack(call)
        _say(cid, T("pick_mat", grade=GRADES[g], type=TYPES[t], system=SYSTEMS[sy]), kb_materials(sy, g, t))

    elif d.startswith("s:"):
        _, sy, g, t, m = (d.split(":") + ["", "", "", ""])[:5]
        if sy not in SYSTEMS or g not in GRADES or t not in TYPES or m not in MATERIALS:
            return _ack(call)
        _ack(call)
        course = get_course(g, t, m, sy)
        mname = course_name(course, m)
        back = _kbn([BT("back", f"b:g:{sy}:{g}" if sy in NO_TYPE_SYSTEMS else f"b:t:{sy}:{g}:{t}")])
        if course is None or not course_enabled(g, m) or not system_enabled(sy):
            return
        if not course_ready(course):
            _say(cid, T("soon", mat=mname, grade=GRADES[g], system=SYSTEMS[sy]), back)
            return
        # خلص رصيده؟ نوقفه قبل ما يكتب بياناته
        if user_plan(cid)[0] == "none":
            show_buy(cid)
            return
        if USERS.get(cid, {}).get("running"):
            return _ack(call, T("busy"), True)
        USERS[cid] = {"running": False, "sys": sy, "grade": g, "typ": t, "mat": m}   # بيانات دخول جديدة لكل مرة
        if sy in NO_TYPE_SYSTEMS:
            _say(cid, T("ask_id2", mat=mname, system=SYSTEMS[sy], grade=GRADES[g]))
        else:
            _say(cid, T("ask_id", mat=mname, system=SYSTEMS[sy], grade=GRADES[g], type=TYPES[t]))

    # ---------- بدء الحل ----------
    elif d == "start_solve":
        plan, _x = user_plan(cid)
        if plan == "none":
            _ack(call)
            show_buy(cid)
            return
        st = USERS.get(cid, {})
        if st.get("running"):
            return _ack(call, T("busy"), True)
        course = get_course(st.get("grade"), st.get("typ"), st.get("mat"), st.get("sys"))
        if "login_id" not in st or "password" not in st or not course:
            return _ack(call, T("data_missing"), True)
        if not course_ready(course):
            return _ack(call, "🔜", True)
        mp = int(DB["settings"].get("max_parallel", 0) or 0)       # حد التشغيل المتزامن (0 = بلا حد)
        if mp and sum(1 for u in USERS.values() if u.get("running")) >= mp:
            return _ack(call, T("busy_server"), True)

        st["running"] = True
        _ack(call, T("started") if plan != "trial" else T("started_trial", chapters=_x))
        msg_id = call.message.message_id
        if course["kind"] == "spx":
            threading.Thread(target=_safe_run, args=(run_spx_tool, cid, msg_id, st["login_id"], st["password"], course)).start()
        else:
            threading.Thread(target=_safe_run, args=(run_qureo_tool, cid, msg_id, st["login_id"], st["password"],
                                                     course, course_name(course, st["mat"]))).start()
    else:
        _ack(call)


# ==========================================
# 🆔 استقبال الكود والباسورد
# ==========================================
def _waiting_id(msg):
    st = USERS.get(msg.chat.id)
    return bool(st) and st.get("mat") and "login_id" not in st


@bot.message_handler(func=_waiting_id, content_types=["text"])
def step_id(msg):
    cid = msg.chat.id
    if not user_gate(cid):
        return
    USERS[cid]['login_id'] = msg.text.strip()
    m = bot.send_message(cid, T("ask_pass"), parse_mode="HTML")
    bot.register_next_step_handler(m, step_pass)


def step_pass(msg):
    cid = msg.chat.id
    if not user_gate(cid):
        return
    if not getattr(msg, "text", None) or msg.text.startswith("/"):
        USERS.get(cid, {}).pop("login_id", None)
        bot.send_message(cid, T("cancelled"), parse_mode="HTML")
        return
    pw = msg.text.strip()
    try: bot.delete_message(cid, msg.message_id)
    except Exception: pass
    if cid not in USERS or 'mat' not in USERS[cid]:
        bot.send_message(cid, T("expired"), parse_mode="HTML")
        return
    USERS[cid]['password'] = pw

    plan, _x = user_plan(cid)
    if plan == "none":
        show_buy(cid)
        return

    note = ("\n" + T("trial_note", chapters=_x)) if plan == "trial" else ""
    markup = _kbn([BT("start_solve", "start_solve")])
    bot.send_message(cid, T("saved") + note, reply_markup=markup, parse_mode="HTML")


# ==========================================
# 🚀 تشغيل البوت
# ==========================================
def _start_keepalive():
    """سيرفر خفيف بيفتح بورت لو الاستضافة (Render/Railway/Replit/Koyeb...) طالبة PORT."""
    port = os.environ.get("PORT")
    if not port:
        return
    from http.server import BaseHTTPRequestHandler, HTTPServer
    class _H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8"); self.end_headers()
            self.wfile.write(b"Hamo Bot is running")
        do_HEAD = do_GET
        def log_message(self, *a): pass
    def _run():
        try: HTTPServer(("0.0.0.0", int(port)), _H).serve_forever()
        except Exception as e: print(f"⚠️ keepalive: {e}")
    threading.Thread(target=_run, daemon=True).start()


if __name__ == "__main__":
    print("👑 Hamo Bot (JS + Python + SPX) Started...")
    _start_keepalive()
    try: bot.remove_webhook()
    except Exception: pass
    _delay = 5
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60, skip_pending=True)
            _delay = 5
        except Exception as e:
            print(f"⚠️ انقطع الاتصال: {e}")
            time.sleep(_delay)
            _delay = min(_delay * 2, 60)
